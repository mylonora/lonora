# Derived from Rakazo (Apache-2.0): packages/adapters/src/runs/tools/board-tools.ts
"""Tickets on the space's one board (08 §7): numbered LON-n, model-free to change, and a
reassignment starts the new owner agent with trigger ``tickets``."""

import base64
import json
import re
from datetime import datetime
from typing import Any

from lonora_contracts.domain import new_id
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
    t.assignee_agent_id, t.created_by_agent_id, t.completed_at, t.archived_at, t.created_at,
    t.updated_at, t.version"""


def _ticket(row: Any) -> dict[str, Any]:
    def at(value: datetime | None) -> str | None:
        return value.isoformat() if value else None

    return {
        "id": row.id,
        "ref": f"{BOARD_PREFIX}-{row.number}",
        "title": row.title,
        "status": row.status,
        "priority": row.priority,
        "ownerAgentId": row.assignee_agent_id,
        "createdByAgentId": row.created_by_agent_id,
        "completedAt": at(row.completed_at),
        "archived": row.archived_at is not None,
        "updatedAt": at(row.updated_at),
    }


async def _board(session: AsyncSession, run: ToolRun) -> str:
    """The space's board, created on first use."""
    await session.execute(
        text("""INSERT INTO ln_boards (id, owner_id, space_id, name, ticket_prefix,
                next_number, payload, state, version, created_at, updated_at)
            SELECT :id, a.owner_id, :space, 'Board', :prefix, 1,
                json_build_object('title', 'Board'), '{}', 1, now(), now()
            FROM ln_agents a WHERE a.id = :agent
            ON CONFLICT (space_id) WHERE ticket_prefix IS NOT NULL DO NOTHING"""),
        {"id": new_id(), "space": run.space_id, "prefix": BOARD_PREFIX, "agent": run.agent_id},
    )
    board = await session.scalar(
        text("SELECT id FROM ln_boards WHERE space_id = :space AND ticket_prefix IS NOT NULL"),
        {"space": run.space_id},
    )
    assert board is not None
    return board


async def _find(session: AsyncSession, run: ToolRun, ref: Any, *, lock: bool = False) -> Any:
    match = _REF.match(str(ref).strip())
    return (
        await session.execute(
            text(f"""SELECT {_FIELDS} FROM ln_tickets t
                WHERE t.space_id = :space AND t.board_id IS NOT NULL
                  AND (t.id = :ref OR t.number = :number)
                {"FOR UPDATE" if lock else ""}"""),
            {
                "space": run.space_id,
                "ref": str(ref),
                "number": int(match.group(1)) if match else None,
            },
        )
    ).one_or_none()


async def _assignee(session: AsyncSession, run: ToolRun, agent_id: Any) -> bool:
    return bool(
        await session.scalar(
            text("""SELECT 1 FROM ln_agents WHERE id = :id AND space_id = :space
                AND archived_at IS NULL"""),
            {"id": str(agent_id), "space": run.space_id},
        )
    )


async def _wake(session: AsyncSession, run: ToolRun, ticket: Any) -> None:
    """Start the owner agent on the ticket, once per assignment revision."""
    thread = await session.scalar(
        text("""SELECT id FROM ln_threads WHERE agent_id = :agent AND kind = 'chat'
            ORDER BY created_at LIMIT 1"""),
        {"agent": ticket.assignee_agent_id},
    )
    if thread is None or run.user_id is None:
        return
    started = await create_run(
        session,
        thread_id=thread,
        agent_id=ticket.assignee_agent_id,
        user_id=run.user_id,
        trigger="tickets",
        prompt=ticket_wake_prompt(f"{BOARD_PREFIX}-{ticket.number}"),
        source_message_id=None,
        client_nonce=f"ticket:{ticket.id}:{ticket.assignee_agent_id}:{ticket.version}",
    )
    await session.execute(
        text("SELECT pg_notify(:channel, :id)"), {"channel": RUN_READY_CHANNEL, "id": started.id}
    )


async def board_tickets(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    offset = int(base64.urlsafe_b64decode(args["cursor"]).decode()) if args.get("cursor") else 0
    async with run.db.sessions() as session:
        rows = (
            await session.execute(
                text(f"""SELECT {_FIELDS} FROM ln_tickets t
                    WHERE t.space_id = :space AND t.board_id IS NOT NULL
                      AND (t.archived_at IS NOT NULL) = :archived
                      AND (CAST(:status AS varchar) IS NULL OR t.status = :status)
                      AND (CAST(:owner AS varchar) IS NULL OR t.assignee_agent_id = :owner)
                    ORDER BY t.number DESC LIMIT :limit OFFSET :offset"""),
                {
                    "space": run.space_id,
                    "archived": bool(args.get("archived")),
                    "status": args.get("status"),
                    "owner": args.get("owner_agent_id"),
                    "limit": PAGE_SIZE + 1,
                    "offset": offset,
                },
            )
        ).all()
    more = len(rows) > PAGE_SIZE
    body: dict[str, Any] = {"tickets": [_ticket(row) for row in rows[:PAGE_SIZE]]}
    if more:
        body["cursor"] = base64.urlsafe_b64encode(str(offset + PAGE_SIZE).encode()).decode()
    return tool_result(body)


async def ticket_get(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    async with run.db.sessions() as session:
        row = await _find(session, run, args["ref"])
        if row is None:
            return tool_error(messages.TICKET_NOT_FOUND)
        comments = await session.execute(
            text("""SELECT id, author_agent_id, author_user_id, body, created_at
                FROM ln_ticket_comments WHERE ticket_id = :id ORDER BY created_at, id"""),
            {"id": row.id},
        )
        return tool_result(
            {
                "ticket": {**_ticket(row), "description": row.description},
                "comments": [
                    {
                        "id": comment.id,
                        "authorAgentId": comment.author_agent_id,
                        "authorUserId": comment.author_user_id,
                        "body": comment.body,
                        "createdAt": comment.created_at.isoformat(),
                    }
                    for comment in comments
                ],
            }
        )


async def ticket_create(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    owner = args.get("owner_agent_id")
    async with run.db.sessions.begin() as session:
        if owner is not None and not await _assignee(session, run, owner):
            return tool_error(messages.TICKET_AGENT_NOT_FOUND)
        board = await _board(session, run)
        number = await session.scalar(
            text("""UPDATE ln_boards SET next_number = next_number + 1, updated_at = now()
                WHERE id = :id RETURNING next_number - 1"""),
            {"id": board},
        )
        ticket_id = new_id()
        title = str(args["title"])
        row = (
            await session.execute(
                text(f"""INSERT INTO ln_tickets AS t (id, owner_id, space_id, board_id, number,
                        title, description, status, priority, assignee_agent_id,
                        created_by_agent_id, created_by_user_id, payload, state, version,
                        created_at, updated_at)
                    SELECT :id, a.owner_id, :space, :board, :number, :title, :description,
                        'todo', :priority, :owner, CAST(:agent AS varchar), :user,
                        CAST(:payload AS json), '{{}}',
                        1, now(), now()
                    FROM ln_agents a WHERE a.id = CAST(:agent AS varchar)
                    RETURNING {_FIELDS}"""),
                {
                    "id": ticket_id,
                    "space": run.space_id,
                    "board": board,
                    "number": number,
                    "title": title,
                    "description": str(args.get("description") or ""),
                    "priority": args.get("priority") or "normal",
                    "owner": owner,
                    "agent": run.agent_id,
                    "user": run.user_id,
                    # Readable by the v1 ticket repository until the cut-over (12 §14).
                    "payload": json.dumps({"board_id": board, "title": title[:160]}),
                },
            )
        ).one()
        if owner is not None and owner != run.agent_id:
            await _wake(session, run, row)
    return tool_result({"ticket": _ticket(row)})


async def ticket_update(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    fields = {
        key: args[key]
        for key in ("title", "description", "status", "priority", "archived", "owner_agent_id")
        if args.get(key) is not None
    }
    if not fields:
        return tool_error(messages.TICKET_NOTHING)
    async with run.db.sessions.begin() as session:
        before = await _find(session, run, args["id"], lock=True)
        if before is None:
            return tool_error(messages.TICKET_NOT_FOUND)
        owner = fields.get("owner_agent_id", before.assignee_agent_id)
        if "owner_agent_id" in fields and not await _assignee(session, run, owner):
            return tool_error(messages.TICKET_AGENT_NOT_FOUND)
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
        if moved and owner is not None and owner != run.agent_id:
            await _wake(session, run, row)
    return tool_result({"ticket": _ticket(row)})


async def ticket_comment(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    async with run.db.sessions.begin() as session:
        ticket = await _find(session, run, args["id"])
        if ticket is None:
            return tool_error(messages.TICKET_NOT_FOUND)
        comment_id = new_id()
        await session.execute(
            text("""INSERT INTO ln_ticket_comments (id, ticket_id, space_id, author_agent_id,
                    author_user_id, body)
                VALUES (:id, :ticket, :space, :agent, NULL, :body)"""),
            {
                "id": comment_id,
                "ticket": ticket.id,
                "space": run.space_id,
                "agent": run.agent_id,
                "body": str(args["body"]),
            },
        )
        await session.execute(
            text("UPDATE ln_tickets SET updated_at = now() WHERE id = :id"), {"id": ticket.id}
        )
    return tool_result({"commentId": comment_id, "ticket": f"{BOARD_PREFIX}-{ticket.number}"})
