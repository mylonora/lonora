"""Create and supersede v2 runs while the caller owns the thread transaction."""

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Literal

from lonora_bus.event_store import append_event
from lonora_contracts.domain import Contract, new_id
from lonora_contracts.runs import RunStatus
from lonora_core.run_state import assert_transition
from lonora_core.user_error import LonoraError
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import RowMapping
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

log = logging.getLogger(__name__)
RUN_READY_CHANNEL = "runs_ready"
RunTrigger = Literal[
    "user",
    "follow_up",
    "resume",
    "call_end",
    "created",
    "reaction",
    "routine",
    "webhook",
    "tickets",
    "agent_message",
    "helper",
    "helper_result",
    "broker_event",
]
# Runs whose outcome is returned to the run or agent that waits on it (08 §§11-12).
RETURNING_TRIGGERS = frozenset({"helper", "agent_message"})
LocalRunStart = Callable[[str, datetime | None], Awaitable[bool]]


class RunModelPin(Contract):
    offering_id: str
    config_version: int
    thinking_level: str | None = None


class RunRecord(Contract):
    id: str
    space_id: str
    thread_id: str
    agent_id: str
    user_id: str
    trigger: RunTrigger
    prompt: str
    status: RunStatus
    source_message_id: str | None
    client_nonce: str
    routine_id: str | None
    parent_run_id: str | None
    wake_at: datetime | None
    model_pin: RunModelPin | None
    started_at: datetime | None
    finished_at: datetime | None
    error_code: str | None


RUN_FIELDS = (
    "id, space_id, thread_id, agent_id, user_id, trigger, prompt, status, "
    "source_message_id, client_nonce, routine_id, parent_run_id, wake_at, model_pin, "
    "started_at, finished_at, error_code"
)
_INSERT_RUN = text(f"""INSERT INTO ln_runs (
    id, space_id, thread_id, agent_id, user_id, trigger, prompt, status, source_message_id,
    client_nonce, routine_id, parent_run_id, wake_at, model_pin, error_code, finished_at,
    input_seq, lease_fence, execution_state, model_metadata, created_at, updated_at
) VALUES (
    :id, :space_id, :thread_id, :agent_id, :user_id, :trigger, :prompt, :status, :source_message_id,
    :client_nonce, :routine_id, :parent_run_id, :wake_at, :model_pin, :error_code,
    CASE WHEN CAST(:status AS varchar) = 'cancelled' THEN statement_timestamp() END,
    :input_seq, 0, '{{}}', '{{}}', statement_timestamp(), statement_timestamp()
)
ON CONFLICT (thread_id, client_nonce) DO NOTHING
RETURNING {RUN_FIELDS}""").bindparams(bindparam("model_pin", type_=JSONB(none_as_null=True)))


async def _locked_thread(
    session: AsyncSession, *, thread_id: str, agent_id: str, user_id: str
) -> tuple[str, int]:
    if not session.in_transaction():
        raise RuntimeError("Run writes require an open transaction")
    row = (
        await session.execute(
            text("""SELECT t.space_id, t.next_seq FROM ln_threads t
                JOIN ln_agents a ON a.id = :agent AND a.space_id = t.space_id
                JOIN ln_space_members member ON member.space_id = t.space_id
                                             AND member.user_id = :user_id
                WHERE t.id = :thread AND (t.agent_id IS NULL OR t.agent_id = a.id)
                  AND a.archived_at IS NULL
                FOR UPDATE OF t"""),
            dict(thread=thread_id, agent=agent_id, user_id=user_id),
        )
    ).one_or_none()
    if row is None:
        raise LonoraError("thread_not_found", 404)
    return row.space_id, row.next_seq


async def _insert_run(
    session: AsyncSession,
    *,
    thread_id: str,
    agent_id: str,
    user_id: str,
    trigger: RunTrigger,
    prompt: str,
    source_message_id: str | None,
    client_nonce: str,
    routine_id: str | None,
    parent_run_id: str | None,
    wake_at: datetime | None,
    model_pin: RunModelPin | None,
    error_code: Literal["billing_hold"] | None = None,
) -> RowMapping | None:
    space_id, next_seq = await _locked_thread(
        session, thread_id=thread_id, agent_id=agent_id, user_id=user_id
    )
    input_seq = next_seq - 1
    if source_message_id is not None:
        source_seq = await session.scalar(
            text("SELECT seq FROM ln_messages WHERE id = :message AND thread_id = :thread"),
            dict(message=source_message_id, thread=thread_id),
        )
        if source_seq is None:
            raise LonoraError("message_not_found", 404)
        input_seq = source_seq
    if parent_run_id is not None and not await session.scalar(
        text("SELECT id FROM ln_runs WHERE id = :id AND space_id = :space"),
        dict(id=parent_run_id, space=space_id),
    ):
        raise LonoraError("parent_run_not_found", 404)
    if routine_id is not None and not await session.scalar(
        text(
            "SELECT id FROM ln_routines WHERE id = :id AND space_id = :space AND agent_id = :agent"
        ),
        dict(id=routine_id, space=space_id, agent=agent_id),
    ):
        raise LonoraError("routine_not_found", 404)
    params = dict(
        id=new_id(),
        space_id=space_id,
        thread_id=thread_id,
        agent_id=agent_id,
        user_id=user_id,
        trigger=trigger,
        prompt=prompt,
        status="cancelled" if error_code else "queued",
        source_message_id=source_message_id,
        client_nonce=client_nonce,
        routine_id=routine_id,
        parent_run_id=parent_run_id,
        wake_at=wake_at,
        input_seq=input_seq,
        error_code=error_code,
        model_pin=model_pin.model_dump(mode="json") if model_pin else None,
    )
    return (await session.execute(_INSERT_RUN, params)).mappings().one_or_none()


async def create_run(
    session: AsyncSession,
    *,
    thread_id: str,
    agent_id: str,
    user_id: str,
    trigger: RunTrigger,
    prompt: str,
    source_message_id: str | None,
    client_nonce: str,
    routine_id: str | None = None,
    parent_run_id: str | None = None,
    wake_at: datetime | None = None,
    model_pin: RunModelPin | None = None,
) -> RunRecord:
    """Insert a queued run or return the original run on retry of the same request."""
    row = await _insert_run(
        session,
        thread_id=thread_id,
        agent_id=agent_id,
        user_id=user_id,
        trigger=trigger,
        prompt=prompt,
        source_message_id=source_message_id,
        client_nonce=client_nonce,
        routine_id=routine_id,
        parent_run_id=parent_run_id,
        wake_at=wake_at,
        model_pin=model_pin,
    )
    if row is None:
        row = (
            (
                await session.execute(
                    text(f"""SELECT {RUN_FIELDS} FROM ln_runs
                    WHERE thread_id = :thread AND client_nonce = :nonce"""),
                    dict(thread=thread_id, nonce=client_nonce),
                )
            )
            .mappings()
            .one()
        )
        original = (
            row["agent_id"],
            row["user_id"],
            row["trigger"],
            row["source_message_id"],
            row["routine_id"],
            row["parent_run_id"],
        )
        if original != (agent_id, user_id, trigger, source_message_id, routine_id, parent_run_id):
            raise LonoraError("run_nonce_conflict", 409)
    return RunRecord.model_validate(dict(row))


async def insert_terminal_history_run(
    session: AsyncSession,
    *,
    thread_id: str,
    agent_id: str,
    user_id: str,
    routine_id: str,
    client_nonce: str,
    wake_at: datetime,
    error_code: Literal["billing_hold"] = "billing_hold",
) -> RunRecord | None:
    """Record a skipped routine once without a lease, attempt or notification."""
    if error_code != "billing_hold":
        raise ValueError("Terminal history requires a billing hold")
    row = await _insert_run(
        session,
        thread_id=thread_id,
        agent_id=agent_id,
        user_id=user_id,
        trigger="routine",
        prompt="",
        source_message_id=None,
        client_nonce=client_nonce,
        routine_id=routine_id,
        parent_run_id=None,
        wake_at=wake_at,
        model_pin=None,
        error_code=error_code,
    )
    return RunRecord.model_validate(dict(row)) if row is not None else None


async def supersede_queued(
    session: AsyncSession, *, thread_id: str, agent_id: str, new_run_id: str
) -> tuple[str, ...]:
    """Replace earlier queued conversation work for the same agent in the same thread."""
    if not session.in_transaction():
        raise RuntimeError("Run writes require an open transaction")
    assert_transition("queued", "cancelled")
    cancelled = await session.scalars(
        text("""WITH replacement AS (
                SELECT r.id, r.created_at, source.seq FROM ln_runs r
                JOIN ln_threads t ON t.id = r.thread_id AND t.space_id = r.space_id
                JOIN ln_messages source ON source.id = r.source_message_id
                WHERE r.id = :new_run AND r.thread_id = :thread AND r.agent_id = :agent
                  AND r.status = 'queued' AND r.trigger = 'user'
                FOR UPDATE OF t
            )
            UPDATE ln_runs r SET status = 'cancelled', error_code = 'superseded',
                lease_fence = r.lease_fence + 1, lease_owner = NULL, lease_expires_at = NULL,
                wake_at = NULL, finished_at = statement_timestamp(), updated_at = statement_timestamp()
            FROM replacement new
            WHERE r.thread_id = :thread AND r.agent_id = :agent AND r.status = 'queued'
                AND r.id <> new.id
                AND ((r.trigger = 'reaction' AND r.created_at < new.created_at)
                     OR (r.trigger = 'user' AND EXISTS (
                          SELECT 1 FROM ln_messages source
                          WHERE source.id = r.source_message_id AND source.thread_id = :thread
                            AND source.seq < new.seq)))
            RETURNING r.id"""),
        dict(thread=thread_id, agent=agent_id, new_run=new_run_id),
    )
    run_ids = tuple(sorted(cancelled))
    for run_id in run_ids:
        await append_event(
            session,
            thread_id=thread_id,
            agent_id=agent_id,
            run_id=run_id,
            kind="run.cancelled",
            payload={"reason": "superseded"},
        )
    return run_ids


async def start_after_commit(
    session: AsyncSession, run_id: str, *, start_local: LocalRunStart | None = None
) -> None:
    """Start committed work in the caller's process, or signal the Worker to pick it up."""
    if session.in_transaction():
        raise RuntimeError("Commit the run before waking an executor")
    try:
        async with session.begin():
            queued = (
                await session.execute(
                    text("SELECT wake_at FROM ln_runs WHERE id = :id AND status = 'queued'"),
                    {"id": run_id},
                )
            ).one_or_none()
        if queued is None:
            return
        if start_local is not None:
            try:
                if await start_local(run_id, queued.wake_at):
                    return
            except Exception:  # noqa: BLE001 - a committed run can be handed to the Worker
                log.warning("run_local_start_failed run_id=%s", run_id)
        async with session.begin():
            await session.execute(
                text("""SELECT pg_notify(:channel, id) FROM ln_runs
                    WHERE id = :id AND status = 'queued'"""),
                {"id": run_id, "channel": RUN_READY_CHANNEL},
            )
    except SQLAlchemyError:
        log.warning("run_ready_signal_failed run_id=%s", run_id)
