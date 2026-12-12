"""Build reply details from the public tool names and progress messages of a run."""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..tools.registry import META_TOOLS

HIDDEN_STEPS = META_TOOLS | {"message_react"}


async def steps_block(
    session: AsyncSession,
    run_id: str,
    steps: Sequence[dict[str, str]],
    *,
    routine_id: str | None = None,
    routine: bool = False,
) -> dict[str, Any]:
    seconds = await session.scalar(
        text("""SELECT COALESCE(sum(extract(epoch FROM coalesce(ended_at, now()) - started_at)), 0)
                FROM ln_attempts WHERE run_id = :id"""),
        {"id": run_id},
    )
    block: dict[str, Any] = {
        "kind": "steps",
        "steps": await public_steps(session, run_id, steps),
        "duration_ms": round(float(seconds) * 1000),
    }
    if routine:
        block["origin"] = "routine"
        if routine_id is not None:
            block["routine_title"] = await session.scalar(
                text("SELECT title FROM ln_routines WHERE id = :id"), {"id": routine_id}
            )
    return block


async def public_steps(
    session: AsyncSession, run_id: str, steps: Sequence[dict[str, str]]
) -> list[dict[str, str]]:
    updates = [s["execution_id"] for s in steps if s["name"] == "message_user"]
    notes = {}
    if updates:
        notes = dict(
            (row.client_nonce, row.content)
            for row in await session.execute(
                text("""SELECT client_nonce, content FROM ln_messages
                    WHERE run_id = :run AND client_nonce = ANY(:nonces)"""),
                dict(run=run_id, nonces=[f"user-progress:{run_id}:{i}" for i in updates]),
            )
        )
    result: list[dict[str, str]] = []
    for step in steps:
        name = step["name"]
        if name in HIDDEN_STEPS:
            continue
        row = {"name": name, "status": step["status"]}
        if name == "message_user":
            if note := notes.get(f"user-progress:{run_id}:{step['execution_id']}"):
                row["note"] = note
        result.append(row)
    return result


async def stopped_details(
    session: AsyncSession, thread_id: str, run_ids: Sequence[str]
) -> dict[str, dict[str, Any]]:
    if not run_ids:
        return {}
    rows = await session.execute(
        text("""SELECT run_id, payload->>'name' AS name, payload->>'execution_id' AS execution_id
            FROM ln_events WHERE thread_id = :thread AND run_id = ANY(:runs)
                AND kind = 'agent.tool.called' ORDER BY seq"""),
        dict(thread=thread_id, runs=list(run_ids)),
    )
    steps_by_run: dict[str, list[dict[str, str]]] = {}
    for row in rows:
        if row.name and row.execution_id:
            steps_by_run.setdefault(row.run_id, []).append(
                {"name": row.name, "execution_id": row.execution_id, "status": "called"}
            )
    return {
        run_id: await steps_block(session, run_id, steps) for run_id, steps in steps_by_run.items()
    }
