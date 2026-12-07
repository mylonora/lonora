# Derived from Rakazo (Apache-2.0): packages/adapters/src/runs/tasks/scratchpad-tools.ts
"""The scratchpad: open work an agent keeps for one user across turns (08 §5)."""

from typing import Any

from lonora_contracts.domain import new_id
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..engine.tools import AgentToolResult, ToolArgs
from ..prompts import work_prompt as messages
from ..prompts.prompt_data import escape_prompt_data
from ..tools.run import ToolRun, tool_error, tool_result

SCRATCHPAD_STATUSES = ("open", "parked", "done")
OPEN = ("open", "parked")
TITLE_MAX = 200
NOTES_MAX = 4000
# What the open scratchpad may take of a prompt (04 §3.3).
CONTEXT_BYTES = 4000
CONTEXT_ITEMS = 40
_FIELDS = "id, title, status, notes, created_at, updated_at"


def _item(row: Any) -> dict[str, Any]:
    return {
        "id": row.id,
        "title": row.title,
        "status": row.status,
        "notes": row.notes,
        "updatedAt": row.updated_at.isoformat(),
    }


def _scope(run: ToolRun) -> dict[str, str | None]:
    return {"space": run.space_id, "agent": run.agent_id, "user": run.user_id}


_OWN = "space_id = :space AND agent_id = :agent AND user_id = :user"


async def scratchpad_list(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    statuses = SCRATCHPAD_STATUSES if args.get("includeDone") else OPEN
    async with run.db.sessions() as session:
        rows = await session.execute(
            text(f"""SELECT {_FIELDS} FROM ln_scratchpad_items
                WHERE {_OWN} AND status = ANY(:statuses) ORDER BY created_at, id"""),
            {**_scope(run), "statuses": list(statuses)},
        )
        return tool_result({"items": [_item(row) for row in rows]})


async def scratchpad_add(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    async with run.db.sessions.begin() as session:
        row = (
            await session.execute(
                text(f"""INSERT INTO ln_scratchpad_items
                    (id, space_id, agent_id, user_id, title, status, notes)
                    VALUES (:id, :space, :agent, :user, :title, :status, :notes)
                    RETURNING {_FIELDS}"""),
                {
                    **_scope(run),
                    "id": new_id(),
                    "title": str(args["title"]),
                    "status": args.get("status") or "open",
                    "notes": str(args.get("notes") or ""),
                },
            )
        ).one()
        return tool_result({"item": _item(row)})


async def _change(run: ToolRun, item_id: Any, fields: dict[str, Any]) -> AgentToolResult:
    async with run.db.sessions.begin() as session:
        row = (
            await session.execute(
                text(f"""UPDATE ln_scratchpad_items SET
                    title = coalesce(:title, title), status = coalesce(:status, status),
                    notes = coalesce(:notes, notes), updated_at = now()
                    WHERE id = :id AND {_OWN} RETURNING {_FIELDS}"""),
                {
                    **_scope(run),
                    "id": str(item_id),
                    "title": fields.get("title"),
                    "status": fields.get("status"),
                    "notes": fields.get("notes"),
                },
            )
        ).one_or_none()
    if row is None:
        return tool_error(messages.SCRATCHPAD_NOT_FOUND)
    return tool_result({"item": _item(row)})


async def scratchpad_update(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    fields = {key: args[key] for key in ("title", "status", "notes") if args.get(key) is not None}
    if not fields:
        return tool_error(messages.SCRATCHPAD_NOTHING)
    return await _change(run, args["id"], fields)


async def scratchpad_complete(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    return await _change(run, args["id"], {"status": "done"})


async def scratchpad_remove(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    async with run.db.sessions.begin() as session:
        removed = await session.scalar(
            text(f"DELETE FROM ln_scratchpad_items WHERE id = :id AND {_OWN} RETURNING id"),
            {**_scope(run), "id": str(args["id"])},
        )
    if removed is None:
        return tool_error(messages.SCRATCHPAD_NOT_FOUND)
    return tool_result({"removed": removed})


async def open_scratchpad(
    session: AsyncSession, *, space_id: str, agent_id: str, user_id: str
) -> str | None:
    """The open items as the prompt shows them (04 §3.3), within 4 KB and 40 items; parked
    items are only counted."""
    rows = (
        await session.execute(
            text(f"""SELECT {_FIELDS} FROM ln_scratchpad_items
                WHERE {_OWN} AND status IN ('open', 'parked') ORDER BY created_at, id"""),
            {"space": space_id, "agent": agent_id, "user": user_id},
        )
    ).all()
    if not rows:
        return None
    open_rows = [row for row in rows if row.status == "open"]
    lines: list[str] = []
    cut = False
    for row in open_rows[:CONTEXT_ITEMS]:
        line = f"- {row.title} (id {row.id})"
        full = f"{line}: {row.notes}" if row.notes else line
        if _fits([*lines, full]):
            lines.append(full)
        elif _fits([*lines, line]):
            lines.append(line)
            cut = True
        else:
            break
    tail = messages.SCRATCHPAD_NOTES_CUT if cut else ""
    if parked := len(rows) - len(open_rows):
        tail += messages.SCRATCHPAD_PARKED.format(count=parked)
    if more := len(open_rows) - len(lines):
        tail += messages.SCRATCHPAD_MORE.format(count=more)
    return messages.SCRATCHPAD_CONTEXT.format(items=escape_prompt_data("\n".join(lines))) + tail


def _fits(lines: list[str]) -> bool:
    return len("\n".join(lines).encode()) <= CONTEXT_BYTES
