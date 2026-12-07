"""Admission of a person's v2 message: the runs it starts, or a billing notice during a
hold (07 §4.11.3, 08 §13.4)."""

import json
from typing import Any

from lonora_agent.agents.groups import admit_group_message, group_members
from lonora_agent.models.billing.hold import HoldState
from lonora_agent.notifications.billing_notice import post_billing_notice
from lonora_agent.runs.steering import admit_message
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def admit_v2(
    session: AsyncSession,
    owner_id: str,
    thread_id: str,
    result: dict[str, Any],
    hold: HoldState | None,
    *,
    agent_id: str | None = None,
    run_nonce: str | None = None,
) -> list[str]:
    """Start the thread agent's run, or the group members' runs, for a v2 message; during a
    billing hold the message is stored with a notice instead (07 §4.11.3, 08 §13.4). A page's
    ask names its own agent and run nonce (09 §9.4.5)."""
    message = result["message"]
    # The message was written by the shared store; give it its v2 author, space and blocks.
    thread = (
        await session.execute(
            text("""UPDATE ln_messages m SET space_id = t.space_id, author_kind = 'user',
                    author_user_id = :owner, blocks = CAST(:blocks AS jsonb)
                FROM ln_threads t WHERE m.id = :id AND t.id = m.thread_id
                RETURNING t.agent_id, t.kind, t.group_id"""),
            {
                "id": message["id"],
                "owner": owner_id,
                "blocks": json.dumps([{"kind": "text", "text": message["content"]}]),
            },
        )
    ).one()
    asked, agent_id = agent_id, agent_id or thread.agent_id
    if (
        asked is None
        and agent_id is None
        and thread.kind == "group"
        and thread.group_id is not None
    ):
        members = await group_members(session, thread.group_id)
        agent_id = members[0].id if members and hold is not None else None
        if hold is None:
            runs = await admit_group_message(
                session,
                thread_id=thread_id,
                user_id=owner_id,
                message_id=message["id"],
                content=message["content"],
            )
            return await _record_runs(session, result, [run.id for run in runs])
    if agent_id is None:
        return []
    if hold is not None:
        await post_billing_notice(
            session,
            thread_id=thread_id,
            agent_id=agent_id,
            reason=hold.reason,
            stopped="message",
            run_id=None,
            hold_since=hold.since,
        )
        return []
    run = await admit_message(
        session,
        thread_id=thread_id,
        agent_id=agent_id,
        user_id=owner_id,
        message_id=message["id"],
        prompt=message["content"],
        client_nonce=run_nonce,
    )
    return await _record_runs(session, result, [] if run is None else [run.id])


async def _record_runs(
    session: AsyncSession, result: dict[str, Any], run_ids: list[str]
) -> list[str]:
    if not run_ids:
        return []
    result["run_ids"] = run_ids
    await session.execute(
        text("UPDATE ln_effect_receipts SET result = CAST(:result AS json) WHERE key = :key"),
        {"key": "message:" + result["message"]["id"], "result": json.dumps({"run_ids": run_ids})},
    )
    return run_ids
