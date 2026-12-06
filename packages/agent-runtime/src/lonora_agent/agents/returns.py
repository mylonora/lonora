"""Return a finished helper's or agent request's outcome to whoever waits on it, once
(08 §§11.4, 12.4); a billing hold defers a completed run's return until it is resolved."""

from typing import Any, cast

from lonora_bus.event_store import append_event
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.billing.hold import current_billing_hold
from ..prompts import agents_prompt as prompt_text
from ..runs.messages import create_message
from ..runs.service import RUN_READY_CHANNEL, create_run
from .lookup import agent_is_active

HELPER_RESULT_LIMIT = 12_000
AGENT_MESSAGE_MAX_LENGTH = 8000
AGENT_MESSAGE_MAX_HOPS = 100
AGENT_MESSAGE_WAKE_CUE = "[agent]"
ASKS = ("request", "question")


def next_hop(source: int) -> int:
    return source + 1 if source > 0 else 1


def hop_exhausted(hop: int) -> bool:
    return hop > AGENT_MESSAGE_MAX_HOPS


async def received_block(session: AsyncSession, run_id: str) -> dict[str, Any] | None:
    """The agent message that started a run; a person's message carries none (hop 0)."""
    blocks = await session.scalar(
        text("""SELECT m.blocks FROM ln_runs r JOIN ln_messages m ON m.id = r.source_message_id
            WHERE r.id = :id AND r.trigger = 'agent_message'"""),
        {"id": run_id},
    )
    stored = cast(list[dict[str, Any]], blocks or [])
    return next((block for block in stored if block.get("kind") == "agent_message_received"), None)


async def deliver(
    session: AsyncSession,
    *,
    sender_id: str,
    sender_name: str,
    sender_thread: str,
    target_id: str,
    target_thread: str,
    user_id: str,
    text_body: str,
    intent: str,
    hop: int,
    answers_own_request: bool,
    nonce: str,
) -> str:
    received = await create_message(
        session,
        thread_id=target_thread,
        agent_id=target_id,
        role="user",
        blocks=[
            {
                "kind": "agent_message_received",
                "from_agent_id": sender_id,
                "from_name": sender_name,
                "from_thread_id": sender_thread,
                "intent": intent,
                "hop": hop,
                "text": text_body,
            }
        ],
        client_nonce=nonce,
        automated=True,
    )
    started = await create_run(
        session,
        thread_id=target_thread,
        agent_id=target_id,
        user_id=user_id,
        trigger="agent_message",
        prompt=prompt_text.agent_message_wake_prompt(
            name=sender_name,
            agent_id=sender_id,
            text=text_body,
            intent=intent,
            answers_own_request=answers_own_request,
        ),
        source_message_id=received,
        client_nonce=nonce,
    )
    await session.execute(
        text("SELECT pg_notify(:channel, :id)"), {"channel": RUN_READY_CHANNEL, "id": started.id}
    )
    return started.id


async def _settle_card(
    session: AsyncSession, parent_thread: str, helper_run_id: str, status: str, **extra: Any
) -> str | None:
    card = (
        await session.execute(
            text("""SELECT id, agent_id, blocks FROM ln_messages
                WHERE thread_id = :thread AND client_nonce = :nonce"""),
            {"thread": parent_thread, "nonce": f"subagent:{helper_run_id}"},
        )
    ).one_or_none()
    if card is None:
        return None
    stored = cast(list[dict[str, Any]], card.blocks or [])
    blocks = [
        {**block, "status": status, **extra} if block.get("kind") == "subagent" else block
        for block in stored
    ]
    await session.execute(
        text("UPDATE ln_messages SET blocks = :blocks WHERE id = :id").bindparams(
            bindparam("blocks", type_=JSONB)
        ),
        {"blocks": blocks, "id": card.id},
    )
    await append_event(
        session,
        thread_id=parent_thread,
        agent_id=card.agent_id,
        kind="thread.message.updated",
        payload={"message_id": card.id, "blocks": blocks},
    )
    return next(
        (str(block.get("name", "")) for block in blocks if block.get("kind") == "subagent"), None
    )


async def return_helper_outcome(session: AsyncSession, helper: Any) -> None:
    """Settle the card and wake the parent once with the helper's private result."""
    completed = helper.status == "completed"
    if completed and await current_billing_hold(session) is not None:
        return  # delivered once after the hold is resolved
    claimed = await session.scalar(
        text("""UPDATE ln_runs SET outcome_returned_at = now()
            WHERE id = :id AND outcome_returned_at IS NULL RETURNING id"""),
        {"id": helper.id},
    )
    parent = (
        await session.execute(
            text("SELECT thread_id, user_id, agent_id FROM ln_runs WHERE id = :id"),
            {"id": helper.parent_run_id},
        )
    ).one_or_none()
    if claimed is None or parent is None or not await agent_is_active(session, parent.agent_id):
        return
    if helper.error_code == "billing_hold":
        await _settle_card(
            session, parent.thread_id, helper.id, "failed", error=prompt_text.HELPER_HOLD_STOPPED
        )
        return
    name = await _settle_card(
        session, parent.thread_id, helper.id, "completed" if completed else "failed"
    )
    result = helper.result or ("" if completed else str(helper.error_code or "failed"))
    started = await create_run(
        session,
        thread_id=parent.thread_id,
        agent_id=parent.agent_id,
        user_id=parent.user_id,
        trigger="helper_result",
        prompt=prompt_text.result_prompt(name or "", completed, result[:HELPER_RESULT_LIMIT]),
        source_message_id=None,
        client_nonce=f"helper-result:{helper.id}",
        parent_run_id=helper.id,
    )
    await session.execute(
        text("SELECT pg_notify(:channel, :id)"), {"channel": RUN_READY_CHANNEL, "id": started.id}
    )


async def return_agent_message_outcome(session: AsyncSession, run: Any) -> None:
    """Return a request's final reply to the requester once, as a `result`."""
    source = await received_block(session, run.id)
    if source is None or source.get("intent") not in ASKS:
        # Nothing to return; claimed so the pending pass stops looking at it.
        await session.execute(
            text("UPDATE ln_runs SET outcome_returned_at = now() WHERE id = :id"),
            {"id": run.id},
        )
        return
    completed = run.status == "completed"
    if completed and await current_billing_hold(session) is not None:
        return  # delivered once after the hold is resolved
    claimed = await session.scalar(
        text("""UPDATE ln_runs SET outcome_returned_at = now()
            WHERE id = :id AND outcome_returned_at IS NULL RETURNING id"""),
        {"id": run.id},
    )
    requester = str(source.get("from_agent_id") or "")
    if (
        claimed is None
        or run.error_code == "billing_hold"
        or not await agent_is_active(session, requester)
    ):
        return
    if completed:
        body = run.result or prompt_text.PEER_REPLY_WITHOUT_SENTINEL
    else:
        body = f"{prompt_text.AGENT_REQUEST_FAILED} {run.error_code or 'failed'}"
    name = await session.scalar(
        text("SELECT name FROM ln_agents WHERE id = :id"), {"id": run.agent_id}
    )
    await deliver(
        session,
        sender_id=run.agent_id,
        sender_name=str(name),
        sender_thread=run.thread_id,
        target_id=requester,
        target_thread=str(source["from_thread_id"]),
        user_id=run.user_id,
        text_body=body[:AGENT_MESSAGE_MAX_LENGTH],
        intent="result",
        hop=next_hop(int(source.get("hop") or 0)),
        answers_own_request=True,
        nonce=f"auto-outcome:{run.id}",
    )
