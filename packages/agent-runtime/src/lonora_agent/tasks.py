"""Cooperative task boundaries; never interrupt an in-flight atomic tool."""

import json
from typing import Any

from lonora_adapter_kit.types import ModelMessage
from lonora_db.runs import checkpoint, require_lease
from lonora_db.schema import MessageRow, RunRow, TicketRow
from lonora_db.tasks import checkpoint_task, task_state
from lonora_tools.context import ToolContext
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


class TaskSuspended(Exception):
    """A validated durable control was committed at a safe boundary."""


async def responsibility_context(session: AsyncSession, owner_id: str, run: RunRow) -> str:
    task_id = run.model_metadata.get("task_id")
    if not task_id:
        if run.trigger not in {"user", "group"}:
            return ""
        rows = await session.scalars(
            select(TicketRow)
            .where(
                TicketRow.owner_id == owner_id,
                TicketRow.agent_id == run.agent_id,
                TicketRow.state["task"]["completion_mode"].as_string() == "continuous",
                TicketRow.state["task"]["status"]
                .as_string()
                .in_(["queued", "running", "waiting", "paused"]),
            )
            .order_by(TicketRow.updated_at.desc())
            .limit(5)
        )
        active = [
            {"id": row.id, "title": row.payload["title"], "status": task_state(row).status}
            for row in rows
        ]
        return (
            "Existing responsibilities for awareness. Inspect them when relevant to the owner's message.\n"
            + json.dumps(active, ensure_ascii=False)
            if active
            else ""
        )
    row = await session.get(TicketRow, task_id)
    if (
        not row
        or (row.owner_id, row.agent_id, row.thread_id) != (owner_id, run.agent_id, run.thread_id)
        or not row.state.get("task")
    ):
        return ""
    task = task_state(row)
    origin = (
        await session.get(MessageRow, task.origin_message_id) if task.origin_message_id else None
    )
    previous_review = task.review.model_dump(mode="json") if task.review else None
    return (
        "The saved responsibility and previous review. Reassess the plan when evidence changes. "
        "A review is a hypothesis, and neither the objective nor a review grants financial permission.\n"
        + json.dumps(
            {
                "id": row.id,
                "title": row.payload["title"],
                "objective": row.payload.get("description", ""),
                "owner_request": origin.content[:2000]
                if origin and origin.thread_id == task.origin_thread_id and origin.role == "user"
                else None,
                "status": task.status,
                "plan_revision": task.plan_revision,
                "last_review": previous_review,
            },
            ensure_ascii=False,
        )
    )


async def task_checkpoint(
    context: ToolContext,
    state: dict[str, Any] | None = None,
    messages: list[ModelMessage] | None = None,
) -> None:
    async with context.db.sessions() as session, session.begin():
        suspended = await checkpoint_task(session, context.lease)
        if not suspended and state is not None and messages is not None:
            run = await require_lease(session, context.lease)
            task_id = run.model_metadata.get("task_id")
            row = await session.get(TicketRow, task_id) if task_id else None
            if row and row.state.get("task"):
                task = task_state(row)
                if task.plan_revision > int(state.get("task_plan_revision", 0)):
                    messages.append(
                        ModelMessage(
                            role="user",
                            context_origin="runtime_context",
                            content="<task_plan_revision>"
                            + task.model_dump_json(
                                include={"plan_revision", "steps", "instruction", "completion_mode"}
                            ).replace("<", "\\u003c")
                            + "</task_plan_revision>",
                        )
                    )
                    state["task_plan_revision"] = task.plan_revision
                    state["messages"] = [message.model_dump(mode="json") for message in messages]
                    await checkpoint(session, context.lease, state)
    if suspended:
        raise TaskSuspended()
