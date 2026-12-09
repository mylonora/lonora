# Derived from Rakazo (Apache-2.0): packages/adapters/src/runs/tools/board-tools.ts
"""Tickets on the space's one board (08 §7): numbered LON-n, model-free to change, and a
reassignment starts the new owner agent with trigger ``tickets``. The same functions serve an
agent's tools and a person's board (the app's Tasks tab)."""

import base64
import json
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from lonora_bus.v2_events import publish_change
from lonora_contracts.domain import new_id
from lonora_db.client import Database
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..engine.tools import AgentToolResult, ToolArgs
from ..prompts import work_prompt as messages
from ..prompts.work_prompt import ticket_wake_prompt
from ..runs.service import RUN_READY_CHANNEL, create_run
from ..tools.run import ToolRun, tool_error, tool_result

TICKET_STATUSES = ("todo", "doing", "review", "blocked", "done", "closed")
TICKET_PRIORITIES = ("low", "normal", "high", "urgent")
TITLE_MAX = 200
DESCRIPTION_MAX = 20000
COMMENT_MAX = 10000
BOARD_PREFIX = "LON"
PAGE_SIZE = 50
_REF = re.compile(rf"^{BOARD_PREFIX}-(\d+)$", re.IGNORECASE)
_FIELDS = """t.id, t.number, t.title, t.description, t.status, t.priority,
    t.assignee_agent_id, t.created_by_agent_id, t.created_by_user_id, t.completed_at,
    t.archived_at, t.created_at, t.updated_at, t.version, t.origin_thread_id, t.origin_run_id,
    t.pinned_outputs"""


class Actor(Protocol):
    """Who changes the board: an agent's run, or a person (``agent_id`` None)."""

    @property
    def db(self) -> Database: ...
    @property
    def space_id(self) -> str: ...
    @property
    def user_id(self) -> str | None: ...
    @property
    def agent_id(self) -> str | None: ...


@dataclass(frozen=True)
class Person:
    db: Database
    space_id: str
    user_id: str
    agent_id: None = None


class TicketError(Exception):
    """A refusal the caller caused: ``message`` for an agent, ``code`` for the app."""

    def __init__(self, message: str, code: str, status: int = 404) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status = status


def _not_found() -> TicketError:
    return TicketError(messages.TICKET_NOT_FOUND, "ticket_not_found")


def _no_agent() -> TicketError:
    return TicketError(messages.TICKET_AGENT_NOT_FOUND, "ticket_agent_not_found", 422)


def _at(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _ticket(row: Any) -> dict[str, Any]:
    return {
        "id": row.id,
        "ref": f"{BOARD_PREFIX}-{row.number}",
        "title": row.title,
        "status": row.status,
        "priority": row.priority,
        "ownerAgentId": row.assignee_agent_id,
        "createdByAgentId": row.created_by_agent_id,
        "completedAt": _at(row.completed_at),
        "archived": row.archived_at is not None,
        "updatedAt": _at(row.updated_at),
    }


def ticket_view(row: Any) -> dict[str, Any]:
    """The app's shape of a ticket (snake_case, with its description and times)."""
    return {
        "id": row.id,
        "ref": f"{BOARD_PREFIX}-{row.number}",
        "title": row.title,
        "description": row.description,
        "status": row.status,
        "priority": row.priority,
        "agent_id": row.assignee_agent_id,
        "created_by_agent_id": row.created_by_agent_id,
        "created_by_user_id": row.created_by_user_id,
        "completed_at": _at(row.completed_at),
        "archived": row.archived_at is not None,
        "created_at": _at(row.created_at),
        "updated_at": _at(row.updated_at),
        "version": row.version,
        "origin_thread_id": row.origin_thread_id,
        "origin_run_id": row.origin_run_id,
        "pinned_outputs": row.pinned_outputs or [],
    }


async def _changed(session: AsyncSession, actor: Actor) -> None:
    """Open apps re-read the board (a content-free signal sent when the write commits)."""
    members = await session.scalars(
        text("SELECT user_id FROM ln_space_members WHERE space_id = :space"),
        {"space": actor.space_id},
    )
    await publish_change(session, list(members), "tickets")


async def _board(session: AsyncSession, actor: Actor) -> str:
    """The space's board, created on first use."""
    await session.execute(
        text("""INSERT INTO ln_boards (id, owner_id, space_id, name, ticket_prefix,
                next_number, payload, state, version, created_at, updated_at)
            SELECT :id, a.owner_id, a.space_id, 'Board', :prefix, 1,
                json_build_object('title', 'Board'), '{}', 1, now(), now()
            FROM ln_agents a WHERE a.space_id = :space ORDER BY a.created_at LIMIT 1
            ON CONFLICT (space_id) WHERE ticket_prefix IS NOT NULL DO NOTHING"""),
        {"id": new_id(), "space": actor.space_id, "prefix": BOARD_PREFIX},
    )
    board = await session.scalar(
        text("SELECT id FROM ln_boards WHERE space_id = :space AND ticket_prefix IS NOT NULL"),
        {"space": actor.space_id},
    )
    assert board is not None
    return board


async def _find(session: AsyncSession, actor: Actor, ref: Any, *, lock: bool = False) -> Any:
    match = _REF.match(str(ref).strip())
    return (
        await session.execute(
            text(f"""SELECT {_FIELDS} FROM ln_tickets t
                WHERE t.space_id = :space AND t.board_id IS NOT NULL
                  AND (t.id = :ref OR t.number = :number)
                {"FOR UPDATE" if lock else ""}"""),
            {
                "space": actor.space_id,
                "ref": str(ref),
                "number": int(match.group(1)) if match else None,
            },
        )
    ).one_or_none()


async def _assignee(session: AsyncSession, actor: Actor, agent_id: Any) -> bool:
    return bool(
        await session.scalar(
            text("""SELECT 1 FROM ln_agents WHERE id = :id AND space_id = :space
                AND archived_at IS NULL"""),
            {"id": str(agent_id), "space": actor.space_id},
        )
    )


async def _wake(session: AsyncSession, actor: Actor, ticket: Any) -> None:
    """Start the owner agent on the ticket, once per assignment revision."""
    thread = await session.scalar(
        text("""SELECT id FROM ln_threads WHERE agent_id = :agent AND kind = 'chat'
            ORDER BY created_at LIMIT 1"""),
        {"agent": ticket.assignee_agent_id},
    )
    if thread is None or actor.user_id is None:
        return
    started = await create_run(
        session,
        thread_id=thread,
        agent_id=ticket.assignee_agent_id,
        user_id=actor.user_id,
        trigger="tickets",
        prompt=ticket_wake_prompt(f"{BOARD_PREFIX}-{ticket.number}"),
        source_message_id=None,
        client_nonce=f"ticket:{ticket.id}:{ticket.assignee_agent_id}:{ticket.version}",
    )
    await session.execute(
        text("SELECT pg_notify(:channel, :id)"), {"channel": RUN_READY_CHANNEL, "id": started.id}
    )


async def list_tickets(
    actor: Actor,
    *,
    status: str | None = None,
    archived: bool = False,
    owner_agent_id: str | None = None,
    cursor: str | None = None,
) -> tuple[list[Any], str | None]:
    offset = int(base64.urlsafe_b64decode(cursor).decode()) if cursor else 0
    async with actor.db.sessions() as session:
        rows = (
            await session.execute(
                text(f"""SELECT {_FIELDS} FROM ln_tickets t
                    WHERE t.space_id = :space AND t.board_id IS NOT NULL
                      AND (t.archived_at IS NOT NULL) = :archived
                      AND (CAST(:status AS varchar) IS NULL OR t.status = :status)
                      AND (CAST(:owner AS varchar) IS NULL OR t.assignee_agent_id = :owner)
                    ORDER BY t.number DESC LIMIT :limit OFFSET :offset"""),
                {
                    "space": actor.space_id,
                    "archived": archived,
                    "status": status,
                    "owner": owner_agent_id,
                    "limit": PAGE_SIZE + 1,
                    "offset": offset,
                },
            )
        ).all()
    more = len(rows) > PAGE_SIZE
    next_cursor = base64.urlsafe_b64encode(str(offset + PAGE_SIZE).encode()).decode()
    return list(rows[:PAGE_SIZE]), next_cursor if more else None


async def get_ticket(actor: Actor, ref: Any) -> tuple[Any, list[dict[str, Any]]]:
    async with actor.db.sessions() as session:
        row = await _find(session, actor, ref)
        if row is None:
            raise _not_found()
        comments = await session.execute(
            text("""SELECT id, author_agent_id, author_user_id, body, created_at
                FROM ln_ticket_comments WHERE ticket_id = :id ORDER BY created_at, id"""),
            {"id": row.id},
        )
        return row, [
            {
                "id": comment.id,
                "authorAgentId": comment.author_agent_id,
                "authorUserId": comment.author_user_id,
                "body": comment.body,
                "createdAt": comment.created_at.isoformat(),
            }
            for comment in comments
        ]


def _output(message_id: str, created_at: datetime, block: Any, n: int) -> dict[str, Any]:
    """One thing a ticket's run made: a page, file or chart block of its reply."""
    key = block.get("page_id") or block.get("artifact_id") or f"{message_id}:{n}"
    return {
        "id": key,
        "title": block.get("title") or block.get("name") or "",
        "kind": block["kind"],
        "preview": "",
        "updated_at": created_at.isoformat(),
        "message_id": message_id,
    }


async def newest_outputs(actor: Actor, rows: list[Any]) -> dict[str, dict[str, Any]]:
    """Each listed ticket's newest output (the list's thumbnail), in one query."""
    if not rows:
        return {}
    # shortcut: the origin run and the wakes, without the wakes' retries (ticket_story follows
    # those); index a ticket id on runs if the list grows slow.
    async with actor.db.sessions() as session:
        found = await session.execute(
            text("""WITH runs AS (
                    SELECT t.id AS ticket_id, r.id, r.thread_id, r.input_seq
                    FROM ln_tickets t JOIN ln_runs r ON r.id = t.origin_run_id
                    WHERE t.id = ANY(CAST(:ids AS varchar[]))
                    UNION
                    SELECT split_part(r.client_nonce, ':', 2), r.id, r.thread_id, r.input_seq
                    FROM ln_runs r
                    WHERE r.client_nonce LIKE 'ticket:%'
                      AND split_part(r.client_nonce, ':', 2) = ANY(CAST(:ids AS varchar[]))
                      AND r.thread_id IN (
                          SELECT id FROM ln_threads WHERE space_id = :space AND kind = 'chat')
                )
                SELECT DISTINCT ON (r.ticket_id) r.ticket_id, m.id, m.created_at, b.block, b.n
                FROM runs r
                JOIN ln_messages m
                  ON m.thread_id = r.thread_id AND m.seq > r.input_seq AND m.run_id = r.id
                CROSS JOIN LATERAL jsonb_array_elements(
                    CASE WHEN jsonb_typeof(m.blocks) = 'array' THEN m.blocks ELSE '[]' END
                ) WITH ORDINALITY AS b(block, n)
                WHERE b.block ->> 'kind' IN ('page', 'file', 'chart')
                ORDER BY r.ticket_id, m.created_at DESC, b.n DESC"""),
            {"ids": [row.id for row in rows], "space": actor.space_id},
        )
    return {ticket: _output(message, at, block, n) for ticket, message, at, block, n in found}


STORY_SIZE = 30
# The ticket's runs: the one that added it, each wake (`_wake`'s nonce) and their retries.
# shortcut: the wakes are found by nonce among the space's chat threads' runs; index a ticket
# id on runs if that grows slow.
_TICKET_RUNS = """WITH RECURSIVE runs AS (
    SELECT r.id, r.thread_id, r.input_seq, r.status, r.error_code, r.started_at, r.finished_at,
        r.retry_of_run_id, coalesce(r.id = :origin, false) AS origin
    FROM ln_runs r
    WHERE r.id = :origin OR (left(r.client_nonce, length(:nonce)) = :nonce AND r.thread_id IN (
        SELECT id FROM ln_threads WHERE space_id = :space AND kind = 'chat'))
    UNION
    SELECT c.id, c.thread_id, c.input_seq, c.status, c.error_code, c.started_at, c.finished_at,
        c.retry_of_run_id, false
    FROM ln_runs c JOIN runs ON c.retry_of_run_id = runs.id
)"""


async def ticket_story(
    actor: Actor, row: Any, comments: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """What the ticket's runs made (their page, file and chart blocks) and what happened to it
    (comments, runs, retries, approvals), newest first, from the records that already exist."""
    found = {"origin": row.origin_run_id, "nonce": f"ticket:{row.id}:", "space": actor.space_id}
    async with actor.db.sessions() as session:
        made = await session.execute(
            text(f"""{_TICKET_RUNS}
                SELECT m.id AS message_id, m.created_at, b.block, b.n
                FROM runs r
                JOIN ln_messages m
                  ON m.thread_id = r.thread_id AND m.seq > r.input_seq AND m.run_id = r.id
                CROSS JOIN LATERAL jsonb_array_elements(
                    CASE WHEN jsonb_typeof(m.blocks) = 'array' THEN m.blocks ELSE '[]' END
                ) WITH ORDINALITY AS b(block, n)
                WHERE b.block ->> 'kind' IN ('page', 'file', 'chart')
                ORDER BY m.created_at DESC, b.n DESC LIMIT :size"""),
            {**found, "size": STORY_SIZE},
        )
        happened = await session.execute(
            text(f"""{_TICKET_RUNS}
                SELECT at, kind, detail FROM (
                    SELECT started_at AS at, CASE WHEN retry_of_run_id IS NULL
                        THEN 'run_started' ELSE 'retry' END AS kind, NULL AS detail
                    FROM runs WHERE NOT origin AND started_at IS NOT NULL
                    UNION ALL
                    SELECT finished_at, CASE status WHEN 'completed' THEN 'run_done'
                        WHEN 'cancelled' THEN 'run_stopped' ELSE 'run_failed' END, error_code
                    FROM runs WHERE NOT origin AND finished_at IS NOT NULL
                    UNION ALL
                    SELECT e.created_at, 'approval_asked', e.tool
                    FROM ln_external_effects e JOIN runs ON e.run_id = runs.id
                    WHERE NOT runs.origin AND e.approval_message_id IS NOT NULL
                    UNION ALL
                    SELECT e.updated_at, CASE WHEN e.state = 'denied'
                        THEN 'approval_denied' ELSE 'approval_approved' END, e.tool
                    FROM ln_external_effects e JOIN runs ON e.run_id = runs.id
                    WHERE NOT runs.origin AND e.approval_message_id IS NOT NULL
                      AND (e.state = 'denied' OR e.approval_source = 'person')
                ) story ORDER BY at DESC LIMIT :size"""),
            {**found, "size": STORY_SIZE},
        )
    outputs: dict[str, dict[str, Any]] = {}
    for message_id, created_at, block, n in made:
        output = _output(message_id, created_at, block, n)
        outputs.setdefault(output["id"], output)
    timeline = [
        {"at": at.isoformat(), "kind": kind, "detail": detail} for at, kind, detail in happened
    ]
    timeline += [
        {"at": comment["createdAt"], "kind": "comment", "detail": comment["body"][:200]}
        for comment in comments
    ]
    timeline.sort(key=lambda event: event["at"], reverse=True)
    return list(outputs.values()), timeline[:STORY_SIZE]


async def create_ticket(
    actor: Actor,
    title: str,
    *,
    description: str = "",
    priority: str | None = None,
    owner_agent_id: str | None = None,
    origin_thread_id: str | None = None,
    origin_run_id: str | None = None,
) -> Any:
    async with actor.db.sessions.begin() as session:
        if owner_agent_id is not None and not await _assignee(session, actor, owner_agent_id):
            raise _no_agent()
        board = await _board(session, actor)
        number = await session.scalar(
            text("""UPDATE ln_boards SET next_number = next_number + 1, updated_at = now()
                WHERE id = :id RETURNING next_number - 1"""),
            {"id": board},
        )
        row = (
            await session.execute(
                text(f"""INSERT INTO ln_tickets AS t (id, owner_id, space_id, board_id, number,
                        title, description, status, priority, assignee_agent_id,
                        created_by_agent_id, created_by_user_id, payload, state, version,
                        origin_thread_id, origin_run_id, created_at, updated_at)
                    SELECT :id, b.owner_id, b.space_id, b.id, :number, :title, :description,
                        'todo', :priority, :owner, CAST(:agent AS varchar), :user,
                        CAST(:payload AS json), '{{}}',
                        1, :origin_thread, :origin_run, now(), now()
                    FROM ln_boards b WHERE b.id = :board
                    RETURNING {_FIELDS}"""),
                {
                    "id": new_id(),
                    "board": board,
                    "number": number,
                    "title": title,
                    "description": description,
                    "priority": priority or "normal",
                    "owner": owner_agent_id,
                    "agent": actor.agent_id,
                    "user": actor.user_id,
                    "origin_thread": origin_thread_id,
                    "origin_run": origin_run_id,
                    # Readable by the v1 ticket repository until the cut-over (12 §14).
                    "payload": json.dumps({"board_id": board, "title": title[:160]}),
                },
            )
        ).one()
        if owner_agent_id is not None and owner_agent_id != actor.agent_id:
            await _wake(session, actor, row)
        await _changed(session, actor)
    return row


_UPDATABLE = ("title", "description", "status", "priority", "archived", "owner_agent_id")


async def update_ticket(actor: Actor, ref: Any, changes: dict[str, Any]) -> Any:
    fields = {key: changes[key] for key in _UPDATABLE if changes.get(key) is not None}
    if not fields:
        raise TicketError(messages.TICKET_NOTHING, "ticket_nothing_to_change", 422)
    async with actor.db.sessions.begin() as session:
        before = await _find(session, actor, ref, lock=True)
        if before is None:
            raise _not_found()
        owner = fields.get("owner_agent_id", before.assignee_agent_id)
        if "owner_agent_id" in fields and not await _assignee(session, actor, owner):
            raise _no_agent()
        status = fields.get("status", before.status)
        row = (
            await session.execute(
                text(f"""UPDATE ln_tickets t SET title = :title, description = :description,
                        status = CAST(:status AS varchar), priority = :priority,
                        assignee_agent_id = :owner,
                        completed_at = CASE WHEN CAST(:status AS varchar) IN ('done', 'closed')
                            THEN coalesce(t.completed_at, now()) ELSE NULL END,
                        archived_at = CASE WHEN CAST(:archived AS boolean) IS NULL
                            THEN t.archived_at WHEN CAST(:archived AS boolean) THEN coalesce(t.archived_at, now())
                            ELSE NULL END,
                        version = t.version + 1, updated_at = now()
                    WHERE t.id = :id RETURNING {_FIELDS}"""),
                {
                    "id": before.id,
                    "title": fields.get("title", before.title),
                    "description": fields.get("description", before.description),
                    "status": status,
                    "priority": fields.get("priority", before.priority),
                    "owner": owner,
                    "archived": fields.get("archived"),
                },
            )
        ).one()
        restored = before.archived_at is not None and row.archived_at is None
        moved = owner != before.assignee_agent_id or restored
        if moved and owner is not None and owner != actor.agent_id:
            await _wake(session, actor, row)
        await _changed(session, actor)
    return row


async def pin_outputs(actor: Actor, ref: Any, outputs: list[str]) -> Any:
    """The person's pins on the ticket's outputs: his view of it, so neither its version nor its
    update time moves."""
    async with actor.db.sessions.begin() as session:
        before = await _find(session, actor, ref, lock=True)
        if before is None:
            raise _not_found()
        row = (
            await session.execute(
                text(f"""UPDATE ln_tickets t SET pinned_outputs = CAST(:pins AS jsonb)
                    WHERE t.id = :id RETURNING {_FIELDS}"""),
                {"id": before.id, "pins": json.dumps(list(dict.fromkeys(outputs)))},
            )
        ).one()
        await _changed(session, actor)
    return row


async def comment_ticket(actor: Actor, ref: Any, body: str) -> tuple[str, Any]:
    async with actor.db.sessions.begin() as session:
        ticket = await _find(session, actor, ref)
        if ticket is None:
            raise _not_found()
        comment_id = new_id()
        await session.execute(
            text("""INSERT INTO ln_ticket_comments (id, ticket_id, space_id, author_agent_id,
                    author_user_id, body)
                VALUES (:id, :ticket, :space, :agent, :user, :body)"""),
            {
                "id": comment_id,
                "ticket": ticket.id,
                "space": actor.space_id,
                "agent": actor.agent_id,
                # A person's comment names the person; an agent's names the agent alone.
                "user": actor.user_id if actor.agent_id is None else None,
                "body": body,
            },
        )
        await session.execute(
            text("UPDATE ln_tickets SET updated_at = now() WHERE id = :id"), {"id": ticket.id}
        )
        await _changed(session, actor)
    return comment_id, ticket


async def board_tickets(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    rows, cursor = await list_tickets(
        run,
        status=args.get("status"),
        archived=bool(args.get("archived")),
        owner_agent_id=args.get("owner_agent_id"),
        cursor=args.get("cursor"),
    )
    body: dict[str, Any] = {"tickets": [_ticket(row) for row in rows]}
    if cursor:
        body["cursor"] = cursor
    return tool_result(body)


async def ticket_get(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    try:
        row, comments = await get_ticket(run, args["ref"])
    except TicketError as error:
        return tool_error(error.message)
    return tool_result(
        {"ticket": {**_ticket(row), "description": row.description}, "comments": comments}
    )


async def ticket_create(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    try:
        row = await create_ticket(
            run,
            str(args["title"]),
            description=str(args.get("description") or ""),
            priority=args.get("priority"),
            owner_agent_id=args.get("owner_agent_id"),
            origin_thread_id=run.thread_id,
            origin_run_id=run.run_id,
        )
    except TicketError as error:
        return tool_error(error.message)
    return tool_result({"ticket": _ticket(row)})


async def ticket_update(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    try:
        row = await update_ticket(run, args["id"], dict(args))
    except TicketError as error:
        return tool_error(error.message)
    return tool_result({"ticket": _ticket(row)})


async def ticket_comment(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    try:
        comment_id, ticket = await comment_ticket(run, args["id"], str(args["body"]))
    except TicketError as error:
        return tool_error(error.message)
    return tool_result({"commentId": comment_id, "ticket": f"{BOARD_PREFIX}-{ticket.number}"})
