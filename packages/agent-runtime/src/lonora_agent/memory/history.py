# Derived from Rakazo (Apache-2.0): packages/db/src/history/history-retrieval.ts
"""`search_history` and `read_history`: earlier messages the run may read (06 §6.7)."""

import re
import unicodedata
from datetime import datetime
from typing import Any, cast

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..engine.tools import AgentToolResult, ToolArgs
from ..prompts.memory_prompt import (
    HISTORY_MESSAGE_NOT_FOUND,
    HISTORY_NEEDS_QUERY,
    HISTORY_QUERIES_TOO_LONG,
    HISTORY_THREAD_UNAVAILABLE,
    HISTORY_UNTRUSTED,
    MY_CHATS_UNAVAILABLE,
)
from ..tools.run import ToolRun, tool_error, tool_result
from .tool_definitions import (
    HISTORY_MAX_OFFSET,
    HISTORY_QUERIES_MAX_BYTES,
    HISTORY_SEARCH_COMPACT_PAGE_SIZE,
    HISTORY_SEARCH_MAX_RESULTS,
    READ_HISTORY_MAX_MESSAGES,
    READ_HISTORY_TEXT_PAGE,
)

EXCERPT_CHARS = 400
_TERM = re.compile(r"[^\W_]+")
# File and image names of a message, as a list and as searchable words.
_ATTACHMENTS = """SELECT coalesce(jsonb_agg(b ->> 'name'), '[]'::jsonb) AS list,
        coalesce(string_agg(b ->> 'name', ' '), '') AS names
    FROM jsonb_array_elements(CASE WHEN jsonb_typeof(m.blocks) = 'array'
        THEN m.blocks ELSE '[]'::jsonb END) b
    WHERE b ->> 'kind' IN ('file', 'image') AND b ->> 'name' IS NOT NULL"""
_KINDS = {
    "agent_messages": "(m.author_kind = 'agent' AND m.author_agent_id IS DISTINCT FROM :agent)",
    "user_messages": "m.author_kind = 'user'",
    "agent_replies": "(m.author_agent_id = :agent AND m.tool_history IS NULL)",
    "tool_work": "(m.author_agent_id = :agent AND m.tool_history IS NOT NULL)",
}
# Chats of this agent in this space; helper threads stay hidden.
_MY_CHATS = """SELECT t.id FROM ln_threads t
    WHERE t.space_id = :space AND t.kind IS DISTINCT FROM 'helper'
      AND (t.agent_id = :agent OR t.group_id IN (
          SELECT group_id FROM ln_chat_group_members WHERE agent_id = :agent))
      AND EXISTS (SELECT 1 FROM ln_space_members WHERE space_id = :space AND user_id = :user)"""


def history_my_chats_allowed(
    *, trigger: str, external: bool, source_role: str | None, source_in_thread: bool
) -> bool:
    return (
        not external
        and trigger in ("user", "follow_up")
        and source_role == "user"
        and source_in_thread
    )


def query_terms(query: str) -> list[str]:
    terms = _TERM.findall(unicodedata.normalize("NFKC", query).lower())
    return list(dict.fromkeys(terms))


def _ts_query(terms: list[str]) -> str:
    return " & ".join("'" + term.replace("'", "''") + "'" for term in terms)


def _excerpt(content: str, terms: list[str]) -> str:
    lowered = content.lower()
    hits = [index for term in terms if (index := lowered.find(term)) >= 0]
    start = max(0, (min(hits) if hits else 0) - EXCERPT_CHARS // 4)
    return content[start : start + EXCERPT_CHARS]


def _author(row: Any, agent_id: str) -> str:
    if row.author_kind == "user":
        return "user"
    if row.author_agent_id == agent_id:
        return "you"
    return row.agent_name or row.author_kind or "system"


async def _threads(session: AsyncSession, run: ToolRun, my_chats: bool) -> list[str]:
    if not my_chats:
        return [run.thread_id] if run.thread_id else []
    rows = await session.scalars(
        text(_MY_CHATS), {"space": run.space_id, "agent": run.agent_id, "user": run.user_id}
    )
    return list(rows)


async def search_history(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    my_chats = args.get("scope") == "my_chats"
    if my_chats and not run.my_chats_allowed:
        return tool_error(MY_CHATS_UNAVAILABLE)
    queries = [str(q) for q in cast(list[object], args.get("queries") or [])]
    if args.get("query"):
        queries.insert(0, str(args["query"]))
    if sum(len(q.encode()) for q in queries) > HISTORY_QUERIES_MAX_BYTES:
        return tool_error(HISTORY_QUERIES_TOO_LONG)
    term_sets = [terms for q in queries if (terms := query_terms(q))]
    kinds = [str(kind) for kind in cast(list[object], args.get("kinds") or [])]
    if not term_sets and not kinds:
        return tool_error(HISTORY_NEEDS_QUERY)
    page = HISTORY_SEARCH_MAX_RESULTS if term_sets else HISTORY_SEARCH_COMPACT_PAGE_SIZE
    limit = min(int(cast(int, args.get("limit") or page)), HISTORY_SEARCH_MAX_RESULTS)
    offset = int(cast(int, args.get("offset") or 0))
    params: dict[str, Any] = {
        "agent": run.agent_id,
        "limit": limit + 1,
        "offset": offset,
        "before": args.get("before"),
        "after": args.get("after"),
        "before_seq": args.get("before_seq"),
        "author": args.get("agent_id"),
    }
    matches: list[str] = []
    for index, terms in enumerate(term_sets):
        params[f"q{index}"] = _ts_query(terms)
        matches.append(
            f"""(to_tsvector('simple', coalesce(m.content, '')) @@ to_tsquery('simple', :q{index})
            OR to_tsvector('simple', a.names) @@ to_tsquery('simple', :q{index})) AS m{index}"""
        )
    match_columns = ", ".join(matches) or "true AS m0"
    where = [
        "m.thread_id = ANY(:threads)",
        "(CAST(:before AS timestamptz) IS NULL OR m.created_at < CAST(:before AS timestamptz))",
        "(CAST(:after AS timestamptz) IS NULL OR m.created_at > CAST(:after AS timestamptz))",
        "(CAST(:before_seq AS integer) IS NULL OR m.seq < CAST(:before_seq AS integer))",
        "(CAST(:author AS varchar) IS NULL OR m.author_agent_id = CAST(:author AS varchar))",
    ]
    if kinds:
        where.append("(" + " OR ".join(_KINDS[kind] for kind in kinds) + ")")
    hit = " OR ".join(f"hit.m{i}" for i in range(len(term_sets))) or "true"
    statement = f"""SELECT hit.*, ag.name AS agent_name, th.title FROM (
            SELECT m.id, m.thread_id, m.seq, m.content, m.created_at, m.author_kind,
                   m.author_agent_id, a.list AS attachments, {match_columns}
            FROM ln_messages m CROSS JOIN LATERAL ({_ATTACHMENTS}) a
            WHERE {" AND ".join(where)}
        ) hit
        JOIN ln_threads th ON th.id = hit.thread_id
        LEFT JOIN ln_agents ag ON ag.id = hit.author_agent_id
        WHERE {hit}
        ORDER BY hit.created_at DESC, hit.seq DESC LIMIT :limit OFFSET :offset"""
    async with run.db.sessions() as session:
        threads = await _threads(session, run, my_chats)
        rows = (await session.execute(text(statement), {**params, "threads": threads})).all()
    more = len(rows) > limit
    groups: dict[str, dict[str, Any]] = {}
    all_terms = [term for terms in term_sets for term in terms]
    for row in rows[:limit]:
        group = groups.setdefault(
            row.thread_id, {"thread_id": row.thread_id, "title": row.title, "messages": []}
        )
        found: dict[str, Any] = {
            "message_id": row.id,
            "seq": row.seq,
            "author": _author(row, run.agent_id),
            "created_at": cast(datetime, row.created_at).isoformat(),
            "excerpt": _excerpt(row.content or "", all_terms),
        }
        if row.attachments:
            found["attachments"] = row.attachments
        if len(term_sets) > 1:
            found["matched_query_indexes"] = [
                i for i in range(len(term_sets)) if getattr(row, f"m{i}")
            ]
        group["messages"].append(found)
    body: dict[str, Any] = {"note": HISTORY_UNTRUSTED, "results": list(groups.values())}
    if more and offset + limit <= HISTORY_MAX_OFFSET:
        body["next_search"] = {**args, "offset": offset + limit}
    return tool_result(body)


async def _authorized(session: AsyncSession, run: ToolRun, thread_id: str) -> bool:
    if thread_id == run.thread_id:
        return True
    return run.my_chats_allowed and thread_id in await _threads(session, run, True)


def _page(row: Any, agent_id: str, text_offset: int) -> dict[str, Any]:
    content = row.content or ""
    shown = content[text_offset : text_offset + READ_HISTORY_TEXT_PAGE]
    message: dict[str, Any] = {
        "message_id": row.id,
        "seq": row.seq,
        "author": _author(row, agent_id),
        "created_at": cast(datetime, row.created_at).isoformat(),
        "text": shown,
    }
    if text_offset + len(shown) < len(content):
        message["next_text_offset"] = text_offset + len(shown)
    if row.attachments:
        message["attachments"] = row.attachments
    if row.run_id:
        message["run_id"] = row.run_id
    return message


_READ = f"""SELECT m.id, m.seq, m.content, m.created_at, m.author_kind, m.author_agent_id,
        m.run_id, ag.name AS agent_name, a.list AS attachments
    FROM ln_messages m CROSS JOIN LATERAL ({_ATTACHMENTS}) a
    LEFT JOIN ln_agents ag ON ag.id = m.author_agent_id"""


async def read_history(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    thread_id = str(args.get("thread_id") or run.thread_id or "")
    limit = min(int(cast(int, args.get("limit") or READ_HISTORY_MAX_MESSAGES)), 5)
    async with run.db.sessions() as session:
        if not thread_id or not await _authorized(session, run, thread_id):
            return tool_error(HISTORY_THREAD_UNAVAILABLE)
        anchor = await session.scalar(
            text("SELECT seq FROM ln_messages WHERE id = :id AND thread_id = :thread"),
            {"id": args["message_id"], "thread": thread_id},
        )
        if anchor is None:
            return tool_error(HISTORY_MESSAGE_NOT_FOUND)
        if args.get("linked_run_id"):
            return await _linked_outcome(session, run, thread_id, args, limit)
        direction = args.get("direction") or "around"
        low, high = {
            "around": (anchor - (limit - 1) // 2, anchor + limit // 2),
            "older": (anchor - limit, anchor - 1),
            "newer": (anchor + 1, anchor + limit),
        }[str(direction)]
        rows = (
            await session.execute(
                text(
                    f"{_READ} WHERE m.thread_id = :thread AND m.seq BETWEEN :low AND :high "
                    "ORDER BY m.seq"
                ),
                {"thread": thread_id, "low": low, "high": high},
            )
        ).all()
    offset = int(cast(int, args.get("text_offset") or 0))
    messages = [_page(row, run.agent_id, offset if row.seq == anchor else 0) for row in rows]
    return tool_result({"note": HISTORY_UNTRUSTED, "thread_id": thread_id, "messages": messages})


async def _linked_outcome(
    session: AsyncSession, run: ToolRun, thread_id: str, args: ToolArgs, limit: int
) -> AgentToolResult:
    """Messages of background threads a run of this chat started (helpers, routines)."""
    after = int(cast(int, args.get("outcome_after_seq") or 0))
    rows = (
        await session.execute(
            text(f"""{_READ} JOIN ln_threads t ON t.id = m.thread_id
                JOIN ln_runs r ON r.id = t.parent_run_id
                WHERE r.id = :linked AND r.thread_id = :thread AND m.seq > :after
                ORDER BY m.seq LIMIT :limit"""),
            {
                "linked": args["linked_run_id"],
                "thread": thread_id,
                "after": after,
                "limit": limit + 1,
            },
        )
    ).all()
    body: dict[str, Any] = {
        "note": HISTORY_UNTRUSTED,
        "linked_run_id": args["linked_run_id"],
        "messages": [_page(row, run.agent_id, 0) for row in rows[:limit]],
    }
    if len(rows) > limit:
        body["next_outcome_seq"] = rows[limit - 1].seq
    return tool_result(body)
