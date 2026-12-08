"""Persist asks and resume only the exact pending tool call."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from lonora_bus.event_store import append_event
from lonora_contracts.agent_errors import RunHistoryWriteError, sanitize_sensitive_text
from lonora_contracts.agent_runtime import AskEvent, TakeoverEvent, ToolEvent
from lonora_core.run_state import assert_transition
from lonora_core.user_error import LonoraError
from lonora_security.envelope import RecordCipher, SealedRecord
from lonora_security.secrets import SecretBox
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from ..approvals import effects
from ..approvals.cards import APPROVAL_ACTIONS, card_expires, unattended_expire_after_ms
from ..approvals.rules import Rule, effective_target, save_rule, tool_allows_standing_approval
from ..models.billing.hold import current_billing_hold
from ..notifications import push
from ..notifications.billing_notice import post_billing_notice
from ..prompts.runtime_prompt import APPROVAL_EXPIRED_RESULT
from ..tools.secrets import save_secret
from .checkpoints import load_checkpoint, save_checkpoint
from .claim import Claim, load_run, lock_run_thread, require_active_lease
from .jobs import enqueue_job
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
        if event.approval_effect_id:
            block["approval_effect_id"] = event.approval_effect_id
        if event.trade_order is not None:
            block["trade_order"] = event.trade_order.model_dump(mode="json", exclude_none=True)
        if event.secret is not None:
            block["input"] = "secret"
            block["credential"] = event.secret.model_dump(exclude_none=True)
        elif event.actions:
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
    if isinstance(event, AskEvent) and event.approval_effect_id:
        await effects.show_card(session, event.approval_effect_id, message_id)
        if card_expires(run.trigger):
            await enqueue_job(
                session,
                f"approval_expire:{event.approval_effect_id}",
                "approval_expire",
                {"run_id": run.id, "message_id": message_id, "effect_id": event.approval_effect_id},
                run_at=datetime.now(UTC) + timedelta(milliseconds=unattended_expire_after_ms()),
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
    if isinstance(event, TakeoverEvent):
        await push.notify_run(
            session, run, "takeover", body=event.reason, delivery_id=f"takeover:{message_id}"
        )
    else:
        secret = event.secret is not None
        await push.notify_run(
            session,
            run,
            "help",
            key="help.secret" if secret else "help.approval" if event.approval_effect_id else None,
            body=push.SECRET_BODY if secret else event.text,
            delivery_id=f"help:{message_id}",
        )
    return await create_pending_steering_run(session, run)


async def _waiting_ask(
    session: AsyncSession, *, thread_id: str, run_id: str, message_id: str
) -> tuple[RunRecord, list[dict[str, Any]]]:
    if await lock_run_thread(session, run_id) != thread_id:
        raise LonoraError("run_not_found", 404)
    run = await load_run(session, run_id)
    if run is None:
        raise LonoraError("run_not_found", 404)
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
    return run, list(message.blocks)


async def _requeue_with_block(
    session: AsyncSession,
    run: RunRecord,
    message_id: str,
    blocks: list[dict[str, Any]],
    block: dict[str, Any],
    sealed: SealedRecord | None = None,
) -> None:
    assert_transition(run.status, "queued")
    requeue = text("""UPDATE ln_runs SET status = 'queued', wake_at = now(), updated_at = now(),
                        runtime_checkpoint = COALESCE(:sealed, runtime_checkpoint)
                      WHERE id = :id AND status = :previous RETURNING id""").bindparams(
        bindparam("sealed", type_=JSONB),
    )
    changed = await session.scalar(requeue, dict(id=run.id, previous=run.status, sealed=sealed))
    if changed is None:
        raise LonoraError("run_not_waiting", 409)
    blocks = [block, *blocks[1:]]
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


async def _decide_card(
    session: AsyncSession,
    run: RunRecord,
    message_id: str,
    blocks: list[dict[str, Any]],
    answer: str,
    *,
    expired: bool = False,
) -> None:
    """Port of commitAnswerRunInput for approval cards; the paused call re-enters on resume."""
    block = dict(blocks[0])
    if block.get("status") != "pending":
        raise LonoraError("card_already_answered", 409)
    offered = {action["id"] for action in block.get("actions", [])}
    if answer not in APPROVAL_ACTIONS or answer not in offered:
        raise LonoraError("action_not_offered", 422)
    effect = (
        await session.execute(
            text("""SELECT state, tool FROM ln_external_effects
                    WHERE id = :id AND run_id = :run FOR UPDATE"""),
            dict(id=block["approval_effect_id"], run=run.id),
        )
    ).one_or_none()
    if run.status != "waiting_input" or effect is None or effect.state != "intended":
        raise LonoraError("effect_not_pending", 409)
    remembered = False
    if answer == "deny":
        result = None
        if expired:
            result = {
                "content": [{"type": "text", "text": APPROVAL_EXPIRED_RESULT}],
                "is_error": True,
            }
        await effects.deny(session, block["approval_effect_id"], result=result)
    else:
        await effects.approve(session, block["approval_effect_id"])
        if answer == "always" and tool_allows_standing_approval(effect.tool):
            target = await effective_target(session, user_id=run.user_id, space_id=run.space_id)
            rule = Rule("always_allow", "tool", effect.tool)
            await save_rule(session, target, rule, created_by=run.user_id)
            remembered = True
    block.update(status="answered", answer=answer, remembered=remembered)
    if expired:
        block["expired"] = True
    await _requeue_with_block(session, run, message_id, blocks, block)


async def expire_approval_card(
    session: AsyncSession, *, run_id: str, message_id: str, effect_id: str
) -> str | None:
    """An unattended card nobody answered in time is denied; returns the run to wake."""
    thread_id = await session.scalar(
        text("SELECT thread_id FROM ln_runs WHERE id = :id"), {"id": run_id}
    )
    if thread_id is None:
        return None
    try:
        run, blocks = await _waiting_ask(
            session, thread_id=thread_id, run_id=run_id, message_id=message_id
        )
        if blocks[0].get("approval_effect_id") != effect_id:
            return None
        await _decide_card(session, run, message_id, blocks, "deny", expired=True)
    except LonoraError:
        return None
    return run.id


async def _answerable(
    session: AsyncSession, *, thread_id: str, run_id: str, message_id: str, user_id: str
) -> tuple[RunRecord, list[dict[str, Any]]]:
    run, blocks = await _waiting_ask(
        session, thread_id=thread_id, run_id=run_id, message_id=message_id
    )
    if run.user_id != user_id or not await session.scalar(
        text("SELECT 1 FROM ln_space_members WHERE space_id = :space AND user_id = :user_id"),
        dict(space=run.space_id, user_id=user_id),
    ):
        raise LonoraError("run_answer_forbidden", 403)
    return run, blocks


async def refused_on_hold(
    session: AsyncSession,
    *,
    thread_id: str,
    run_id: str,
    message_id: str,
    user_id: str,
    answer: str,
) -> bool:
    """During a billing hold only Deny on an approval card resumes a run; a refused Allow
    gets one notice per run and hold (07 §4.11.3). The caller commits, then answers 409."""
    hold = await current_billing_hold(session)
    if hold is None:
        return False
    run, blocks = await _answerable(
        session, thread_id=thread_id, run_id=run_id, message_id=message_id, user_id=user_id
    )
    if blocks[0].get("kind") == "ask" and blocks[0].get("approval_effect_id"):
        if answer == "deny":
            return False
        await post_billing_notice(
            session,
            thread_id=run.thread_id,
            agent_id=run.agent_id,
            reason=hold.reason,
            stopped="approval",
            run_id=run.id,
            hold_since=hold.since,
        )
    return True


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
    run, blocks = await _answerable(
        session, thread_id=thread_id, run_id=run_id, message_id=message_id, user_id=user_id
    )
    block = dict(blocks[0])
    if block.get("kind") == "ask" and block.get("approval_effect_id"):
        await _decide_card(session, run, message_id, blocks, answer)
        return run.id
    if (
        block.get("kind") != "ask"
        or block.get("status") != "pending"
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
    block.update(status="answered", answer=answer_text)
    await _requeue_with_block(session, run, message_id, blocks, block, sealed)
    return run.id


async def answer_secret(
    session: AsyncSession,
    *,
    thread_id: str,
    run_id: str,
    message_id: str,
    user_id: str,
    value: str,
    cipher: RecordCipher,
    box: SecretBox,
) -> str:
    """Store the value a person typed into a `request_secret` ask and resume the run with
    only the secret's name (09 §4.4); the value never enters the run or its messages."""
    run, blocks = await _answerable(
        session, thread_id=thread_id, run_id=run_id, message_id=message_id, user_id=user_id
    )
    block = dict(blocks[0])
    ask = block.get("credential")
    if block.get("status") != "pending" or block.get("input") != "secret" or not ask:
        raise LonoraError("ask_not_answerable", 409)
    saved = await load_checkpoint(session, run.id, cipher)
    if saved is None or saved.checkpoint.pending_tool_call_id is None:
        raise LonoraError("run_answer_checkpoint_missing", 409)
    origin = ask.get("origin")
    await save_secret(
        session,
        box,
        space_id=run.space_id,
        agent_id=run.agent_id,
        kind="api_key" if origin else "command_variable",
        name=ask["name"],
        value=value,
        origin=origin,
        auth=ask.get("header") or ({"kind": "bearer"} if origin else None),
    )
    reply = json.dumps({"saved": ask["name"]})
    sealed = cipher.seal(
        saved.model_copy(update={"answer": reply}).model_dump_json().encode(), run.id
    )
    block.update(status="answered", answer="saved")
    await _requeue_with_block(session, run, message_id, blocks, block, sealed)
    return run.id
