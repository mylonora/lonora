"""Persist asks and resume only the exact pending tool call."""

from typing import Any, Literal

from lonora_bus.event_store import append_event
from lonora_contracts.agent_errors import RunHistoryWriteError, sanitize_sensitive_text
from lonora_contracts.agent_runtime import AskEvent, TakeoverEvent, ToolEvent
from lonora_core.run_state import assert_transition
from lonora_core.user_error import LonoraError
from lonora_security.envelope import RecordCipher
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from .checkpoints import load_checkpoint, save_checkpoint
from .claim import Claim, load_run, lock_run_thread, require_active_lease
from .messages import create_message
from .service import RunRecord
from .steering import create_pending_steering_run, release_steering

TAKEOVER_SECONDS = 30 * 60


async def pause_run(
    session: AsyncSession,
    *,
    claim: Claim,
    cipher: RecordCipher,
    event: AskEvent | TakeoverEvent,
    tool_history: list[ToolEvent],
) -> RunRecord | None:
    run = claim.run
    await lock_run_thread(session, run.id)
    await require_active_lease(session, claim.lease)
    saved = await load_checkpoint(session, run.id, cipher)
    if (
        saved is None
        or saved.execution_id != event.execution_id
        or saved.checkpoint.pending_tool_call_id is None
    ):
        raise RunHistoryWriteError("Pausing a run requires its exact pending tool call")
    await save_checkpoint(
        session, claim=claim, cipher=cipher, saved=saved.model_copy(update={"tools": tool_history})
    )
    target: Literal["waiting_input", "waiting_takeover"] = (
        "waiting_input" if isinstance(event, AskEvent) else "waiting_takeover"
    )
    assert_transition("running", target)
    block: dict[str, Any] = {
        "kind": "ask",
        "status": "pending",
        "text": event.text if isinstance(event, AskEvent) else event.reason,
    }
    if isinstance(event, AskEvent):
        block["detail"] = event.detail
        if event.actions:
            block["actions"] = [action.model_dump() for action in event.actions]
        else:
            block["input"] = "text"
    else:
        block["purpose"] = "takeover"
    message_id = await create_message(
        session,
        thread_id=run.thread_id,
        agent_id=run.agent_id,
        role="agent",
        blocks=[block],
        client_nonce=f"ask:{run.id}:{claim.attempt_number}",
        run_id=run.id,
    )
    updated = await session.scalar(
        text("""UPDATE ln_runs SET status = :status, updated_at = now(),
                    wake_at = CASE WHEN CAST(:status AS varchar) = 'waiting_takeover'
                                   THEN now() + make_interval(secs => :seconds) END,
                    lease_owner = NULL, lease_expires_at = NULL
                WHERE id = :id AND status = 'running' AND lease_owner = :owner AND lease_fence = :fence
                RETURNING id"""),
        dict(
            id=run.id,
            status=target,
            seconds=TAKEOVER_SECONDS,
            owner=claim.lease.owner,
            fence=claim.lease.fence,
        ),
    )
    if updated is None:
        raise RunHistoryWriteError("run_lease_lost")
    await session.execute(
        text(
            "UPDATE ln_attempts SET ended_at = now(), outcome = 'paused' WHERE id = :id AND outcome IS NULL"
        ),
        {"id": claim.attempt_id},
    )
    await session.execute(
        text("DELETE FROM ln_events WHERE run_id = :id AND transient"), {"id": run.id}
    )
    await session.execute(
        text("DELETE FROM ln_computer_execution_leases WHERE run_id = :id AND fence = :fence"),
        dict(id=run.id, fence=claim.lease.fence),
    )
    await release_steering(session, run.id)
    await append_event(
        session,
        thread_id=run.thread_id,
        agent_id=run.agent_id,
        run_id=run.id,
        kind=f"run.{target}",
        payload={"message_id": message_id},
    )
    return await create_pending_steering_run(session, run)


async def answer_run(
    session: AsyncSession,
    *,
    thread_id: str,
    run_id: str,
    message_id: str,
    user_id: str,
    answer: str,
    cipher: RecordCipher,
) -> str:
    if await lock_run_thread(session, run_id) != thread_id:
        raise LonoraError("run_not_found", 404)
    run = await load_run(session, run_id)
    if run is None:
        raise LonoraError("run_not_found", 404)
    if run.user_id != user_id or not await session.scalar(
        text("SELECT 1 FROM ln_space_members WHERE space_id = :space AND user_id = :user_id"),
        dict(space=run.space_id, user_id=user_id),
    ):
        raise LonoraError("run_answer_forbidden", 403)
    if run.status not in ("waiting_input", "waiting_takeover"):
        raise LonoraError("run_not_waiting", 409)
    message = (
        await session.execute(
            text(
                """SELECT blocks FROM ln_messages WHERE id = :message AND thread_id = :thread
                 AND run_id = :run AND seq = (SELECT max(seq) FROM ln_messages
                     WHERE run_id = :run AND thread_id = :thread AND blocks->0->>'kind' = 'ask')
                 FOR UPDATE"""
            ),
            dict(message=message_id, thread=thread_id, run=run_id),
        )
    ).one_or_none()
    if message is None or not message.blocks:
        raise LonoraError("ask_not_found", 404)
    block = dict(message.blocks[0])
    if (
        block.get("kind") != "ask"
        or block.get("status") != "pending"
        or block.get("approval_effect_id")
        or block.get("input") == "secret"
    ):
        raise LonoraError("ask_not_answerable", 409)
    choices = {action["id"]: action["label"] for action in block.get("actions", [])}
    if choices and answer not in choices:
        raise LonoraError("ask_choice_invalid", 400)
    if not answer.strip():
        raise LonoraError("ask_answer_required", 400)
    saved = await load_checkpoint(session, run.id, cipher)
    if saved is None or saved.checkpoint.pending_tool_call_id is None:
        raise LonoraError("run_answer_checkpoint_missing", 409)
    answer_text = sanitize_sensitive_text(choices.get(answer, answer))
    saved = saved.model_copy(update={"answer": answer_text})
    sealed = cipher.seal(saved.model_dump_json().encode(), run.id)
    assert_transition(run.status, "queued")
    requeue = text("""UPDATE ln_runs SET status = 'queued', wake_at = now(), updated_at = now(),
                        runtime_checkpoint = :sealed WHERE id = :id AND status = :previous RETURNING id""").bindparams(
        bindparam("sealed", type_=JSONB),
    )
    changed = await session.scalar(requeue, dict(id=run.id, previous=run.status, sealed=sealed))
    if changed is None:
        raise LonoraError("run_not_waiting", 409)
    block.update(status="answered", answer=answer_text)
    blocks = [block, *message.blocks[1:]]
    statement = text("UPDATE ln_messages SET blocks = :blocks WHERE id = :message").bindparams(
        bindparam("blocks", type_=JSONB),
    )
    await session.execute(statement, dict(blocks=blocks, message=message_id))
    await append_event(
        session,
        thread_id=run.thread_id,
        agent_id=run.agent_id,
        run_id=run.id,
        kind="thread.message.updated",
        payload={"message_id": message_id, "blocks": blocks},
    )
    return run.id
