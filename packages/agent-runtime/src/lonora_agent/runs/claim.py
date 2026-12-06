"""Atomically claim runs, fence writes and observe revocation during a turn."""

import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from lonora_bus.event_store import append_event
from lonora_bus.signals import SIGNAL_ERRORS, PostgresSignals
from lonora_contracts.agent_errors import RunHistoryWriteError
from lonora_contracts.domain import new_id, utcnow
from lonora_contracts.runs import Lease, RunStatus
from lonora_core.run_state import ACTIVE, assert_transition
from lonora_db.client import Database
from sqlalchemy import text
from sqlalchemy.engine import Row
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from ..approvals.effects import deny_intended
from ..prompts.routine_prompt import due_routine_handover_prompt
from .messages import create_message
from .service import RETURNING_TRIGGERS, RUN_FIELDS, RunRecord

log = logging.getLogger(__name__)
LEASE_SECONDS = 300
HEARTBEAT_SECONDS = 60
MAX_LOST_ATTEMPTS = 5
CHAT_WAIT_SECONDS = 300
DB_ERRORS = (SQLAlchemyError, *SIGNAL_ERRORS)


@dataclass(frozen=True)
class Claim:
    run: RunRecord
    lease: Lease
    attempt_id: str
    attempt_number: int
    expires_at: datetime
    previous_status: RunStatus


async def mark_executing_effects_uncertain(
    session: AsyncSession, *, run_id: str, before_fence: int
) -> None:
    await session.execute(
        text("""UPDATE ln_external_effects SET state = 'uncertain', updated_at = now()
                WHERE run_id = :run AND state = 'executing'
                  AND (claimed_fence IS NULL OR claimed_fence < :fence)"""),
        dict(run=run_id, fence=before_fence),
    )


async def _close_open_attempt(
    session: AsyncSession, run_id: str, *, error: str, outcome: str = "lost"
) -> None:
    await session.execute(
        text("""UPDATE ln_attempts SET ended_at = now(), outcome = :outcome, error = :error
                WHERE run_id = :id AND outcome IS NULL"""),
        dict(id=run_id, outcome=outcome, error=error),
    )


async def cancel_run_locked(
    session: AsyncSession,
    *,
    run: RunRecord,
    reason: str,
    updated_at: datetime | None = None,
    error_message: str | None = None,
) -> bool:
    assert_transition(run.status, "cancelled")
    fence = await session.scalar(
        text("""UPDATE ln_runs SET status = 'cancelled', error_code = :reason, error_message = :message,
                lease_fence = lease_fence + 1, lease_owner = NULL, lease_expires_at = NULL,
                wake_at = NULL, finished_at = now(), updated_at = now(),
                pending_tool_call_id = NULL, runtime_checkpoint = NULL
                WHERE id = :id AND status = :status
                  AND (CAST(:observed_at AS timestamptz) IS NULL OR updated_at = :observed_at)
                RETURNING lease_fence"""),
        dict(
            id=run.id,
            status=run.status,
            reason=reason,
            observed_at=updated_at,
            message=error_message,
        ),
    )
    if fence is None:
        return False
    await _close_open_attempt(session, run.id, error=reason, outcome="failed")
    await mark_executing_effects_uncertain(session, run_id=run.id, before_fence=fence)
    await deny_intended(session, run.id)
    await session.execute(
        text("DELETE FROM ln_events WHERE run_id = :id AND transient"), {"id": run.id}
    )
    leased = await session.scalars(
        text("DELETE FROM ln_computer_execution_leases WHERE run_id = :id RETURNING computer_id"),
        {"id": run.id},
    )
    for computer_id in list(leased):
        # The jobs module imports this one.
        from .jobs import enqueue_job

        # What the run left running on its computer stops with it (09 §6.4 cancel-run-work).
        await enqueue_job(
            session,
            f"computer_cancel_run_work:{run.id}:{computer_id}",
            "computer_cancel_run_work",
            {"computer_id": computer_id, "run_id": run.id},
        )
    await session.execute(
        text("""UPDATE ln_steering SET run_id = NULL, claimed_at = NULL, claimed_attempt = NULL
                WHERE run_id = :id AND NOT consumed"""),
        {"id": run.id},
    )
    if run.trigger in RETURNING_TRIGGERS:
        # Outcome returns create runs through modules that import this one.
        from ..agents.outcomes import return_run_outcome

        await return_run_outcome(session, run.id)
    await append_event(
        session,
        thread_id=run.thread_id,
        kind="run.cancelled",
        payload={"reason": reason},
        agent_id=run.agent_id,
        run_id=run.id,
    )
    return True


async def lock_run_thread(session: AsyncSession, run_id: str) -> str | None:
    return await session.scalar(
        text("""SELECT t.id FROM ln_threads t JOIN ln_runs r ON r.thread_id = t.id
                WHERE r.id = :id AND r.space_id = t.space_id FOR NO KEY UPDATE OF t"""),
        {"id": run_id},
    )


async def load_run(session: AsyncSession, run_id: str) -> RunRecord | None:
    row = (
        (
            await session.execute(
                text(f"""SELECT {RUN_FIELDS} FROM ln_runs WHERE id = :id
                AND client_nonce IS NOT NULL AND space_id IS NOT NULL AND user_id IS NOT NULL"""),
                {"id": run_id},
            )
        )
        .mappings()
        .one_or_none()
    )
    return RunRecord.model_validate(dict(row)) if row is not None else None


async def _can_start(session: AsyncSession, run: RunRecord) -> bool:
    return bool(
        await session.scalar(
            text("""SELECT EXISTS (SELECT 1 FROM ln_agents a
                JOIN ln_space_members m ON m.space_id = a.space_id AND m.user_id = :user_id
                WHERE a.id = :agent AND a.space_id = :space AND a.archived_at IS NULL
                  AND NOT EXISTS (SELECT 1 FROM ln_space_settings s
                      WHERE s.space_id = :space AND s.key = 'paused' AND s.value = 'true'::jsonb))"""),
            dict(agent=run.agent_id, user_id=run.user_id, space=run.space_id),
        )
    )


async def _waits_for_chat(session: AsyncSession, run: RunRecord) -> bool:
    # Alongside routines start on time, concurrently with chat work (08 §3.7).
    if run.trigger in ("agent_message", "helper_result"):
        return True
    return run.trigger == "routine" and bool(
        await session.scalar(
            text("SELECT in_chat FROM ln_routines WHERE id = :id"), {"id": run.routine_id}
        )
    )


async def _busy_chat_run(session: AsyncSession, run: RunRecord) -> Row[Any] | None:
    return (
        await session.execute(
            text("""SELECT id, user_id FROM ln_runs
                WHERE thread_id = :thread AND agent_id = :agent AND id <> :id
                  AND trigger IN ('user', 'follow_up', 'resume', 'call_end')
                  AND status IN ('queued', 'leased', 'running', 'waiting_takeover')
                ORDER BY created_at DESC LIMIT 1"""),
            dict(thread=run.thread_id, agent=run.agent_id, id=run.id),
        )
    ).one_or_none()


async def _hand_over_routine(session: AsyncSession, run: RunRecord, busy: Row[Any]) -> bool:
    """An in-chat routine that waited out the chat goes to the working run as steering
    (08 §3.7). Returns False while it should keep waiting."""
    routine = (
        await session.execute(
            text("""SELECT r.title, (now() - run.created_at) >= make_interval(secs => :wait) AS due
                FROM ln_routines r JOIN ln_runs run ON run.id = :run WHERE r.id = :id"""),
            dict(id=run.routine_id, run=run.id, wait=CHAT_WAIT_SECONDS),
        )
    ).one_or_none()
    if routine is None or not routine.due:
        return False
    message_id = await create_message(
        session,
        thread_id=run.thread_id,
        agent_id=run.agent_id,
        role="system",
        blocks=[{"kind": "text", "text": due_routine_handover_prompt(routine.title, run.prompt)}],
        client_nonce=f"routine-handover:{run.id}",
        automated=True,
    )
    await session.execute(
        text("""INSERT INTO ln_steering (id, space_id, run_id, agent_id, user_id, message_id,
                origin_trigger, consumed)
            VALUES (:id, :space, :busy, :agent, :user_id, :message, 'routine', false)
            ON CONFLICT (message_id, agent_id) DO NOTHING"""),
        dict(
            id=new_id(),
            space=run.space_id,
            busy=busy.id,
            agent=run.agent_id,
            user_id=busy.user_id,
            message=message_id,
        ),
    )
    await cancel_run_locked(session, run=run, reason="handed_over")
    return True


async def claim_run(db: Database, run_id: str, worker_id: str) -> Claim | None:
    async with db.sessions.begin() as session:
        if await lock_run_thread(session, run_id) is None:
            return None
        run = await load_run(session, run_id)
        if run is None or run.status not in ACTIVE:
            return None
        if not await _can_start(session, run):
            await cancel_run_locked(session, run=run, reason="run_access_revoked")
            return None
        busy = (
            await _busy_chat_run(session, run)
            if run.status == "queued" and await _waits_for_chat(session, run)
            else None
        )
        if busy is not None:
            if run.trigger == "routine" and await _hand_over_routine(session, run, busy):
                return None
            await session.execute(
                text("""UPDATE ln_runs SET wake_at = now() + make_interval(secs => :delay)
                        WHERE id = :id AND status = 'queued' AND (wake_at IS NULL OR wake_at <= now())"""),
                dict(id=run_id, delay=CHAT_WAIT_SECONDS),
            )
            return None
        acquired = (
            await session.execute(
                text("""UPDATE ln_runs SET status = 'leased', lease_owner = :worker,
                    lease_fence = lease_fence + 1, lease_expires_at = now() + make_interval(secs => :ttl),
                    error_code = NULL, error_message = NULL, wake_at = NULL, updated_at = now()
                    WHERE id = :id AND status = :observed AND (wake_at IS NULL OR wake_at <= now())
                      AND (status = 'queued'
                        OR (status IN ('waiting_input', 'waiting_takeover') AND wake_at <= now())
                        OR (status IN ('leased', 'running') AND lease_expires_at <= now()))
                    RETURNING lease_fence, lease_expires_at"""),
                dict(id=run_id, observed=run.status, worker=worker_id, ttl=LEASE_SECONDS),
            )
        ).one_or_none()
        if acquired is None:
            return None
        # An expired leased run is reclaimed by bumping its fence within the leased state.
        if run.status != "leased":
            assert_transition(run.status, "leased")
        lease = Lease(run_id=run_id, owner=worker_id, fence=acquired.lease_fence)
        await mark_executing_effects_uncertain(session, run_id=run_id, before_fence=lease.fence)
        await _close_open_attempt(session, run_id, error="lease_expired")
        recent = (
            await session.execute(
                text("""SELECT number, outcome FROM ln_attempts WHERE run_id = :run
                        ORDER BY number DESC LIMIT :limit"""),
                dict(run=run_id, limit=MAX_LOST_ATTEMPTS),
            )
        ).all()
        number = recent[0].number + 1 if recent else 1
        attempt_id = new_id()
        await session.execute(
            text("""INSERT INTO ln_attempts (id, run_id, number, lease_owner, fence, started_at)
                    VALUES (:id, :run, :number, :owner, :fence, now())"""),
            dict(id=attempt_id, run=run_id, number=number, owner=worker_id, fence=lease.fence),
        )
        assert_transition("leased", "running")
        current = (
            (
                await session.execute(
                    text(f"""UPDATE ln_runs SET status = 'running', started_at = COALESCE(started_at, now())
                        WHERE id = :id AND status = 'leased' AND lease_owner = :owner AND lease_fence = :fence
                        RETURNING {RUN_FIELDS}"""),
                    dict(id=run_id, owner=worker_id, fence=lease.fence),
                )
            )
            .mappings()
            .one()
        )
        if len(recent) == MAX_LOST_ATTEMPTS and all(row.outcome == "lost" for row in recent):
            assert_transition("running", "failed")
            await session.execute(
                text("""UPDATE ln_runs SET status = 'failed', error_code = 'crash_loop',
                    finished_at = now(), lease_owner = NULL, lease_expires_at = NULL
                    WHERE id = :id AND lease_owner = :owner AND lease_fence = :fence"""),
                dict(id=run_id, owner=worker_id, fence=lease.fence),
            )
            await _close_open_attempt(session, run_id, error="crash_loop", outcome="failed")
            await append_event(
                session,
                thread_id=run.thread_id,
                kind="run.failed",
                run_id=run_id,
                agent_id=run.agent_id,
                payload={"error_code": "crash_loop", "retryable": False},
            )
            log.error("run_crash_loop run_id=%s", run_id)
            return None
        return Claim(
            RunRecord.model_validate(dict(current)),
            lease,
            attempt_id,
            number,
            acquired.lease_expires_at,
            run.status,
        )


async def require_active_lease(session: AsyncSession, lease: Lease) -> None:
    held = await session.scalar(
        text("""SELECT id FROM ln_runs WHERE id = :id AND status = 'running'
                AND lease_owner = :owner AND lease_fence = :fence
                AND lease_expires_at > now() FOR UPDATE"""),
        dict(id=lease.run_id, owner=lease.owner, fence=lease.fence),
    )
    if held is None:
        raise RunHistoryWriteError("run_lease_lost")


async def renew_run_lease(db: Database, lease: Lease) -> datetime | None:
    async with db.sessions.begin() as session:
        deadline = await session.scalar(
            text("""UPDATE ln_runs SET lease_expires_at = now() + make_interval(secs => :ttl)
                WHERE id = :id AND status = 'running' AND lease_owner = :owner
                  AND lease_fence = :fence AND lease_expires_at > now()
                RETURNING lease_expires_at"""),
            dict(id=lease.run_id, owner=lease.owner, fence=lease.fence, ttl=LEASE_SECONDS),
        )
        if deadline is not None:
            await session.execute(
                text("""UPDATE ln_computer_execution_leases SET expires_at = :deadline
                        WHERE run_id = :id AND fence = :fence AND expires_at > now()"""),
                dict(deadline=deadline, id=lease.run_id, fence=lease.fence),
            )
        return deadline


async def _watch_lease(
    db: Database, signals: PostgresSignals, lease: Lease, stop: asyncio.Event
) -> None:
    while not stop.is_set():
        try:
            async with signals.subscribe(f"run_lease:{lease.run_id}") as notifications:
                while not stop.is_set():
                    async with db.sessions.begin() as session:
                        await require_active_lease(session, lease)
                    if await notifications.get() is None:
                        break
        except RunHistoryWriteError:
            stop.set()
            return
        except DB_ERRORS:
            try:
                async with db.sessions.begin() as session:
                    await require_active_lease(session, lease)
            except RunHistoryWriteError:
                stop.set()
                return
            except DB_ERRORS:
                pass
        await asyncio.sleep(1)


async def _heartbeat(db: Database, claim: Claim, stop: asyncio.Event) -> None:
    deadline = claim.expires_at
    delay = HEARTBEAT_SECONDS
    while not stop.is_set():
        remaining = (deadline - utcnow()).total_seconds()
        if remaining <= 0:
            stop.set()
            return
        await asyncio.sleep(min(delay, remaining))
        try:
            updated = await renew_run_lease(db, claim.lease)
        except DB_ERRORS:
            delay = 1
            continue
        if updated is None:
            stop.set()
            return
        deadline, delay = updated, HEARTBEAT_SECONDS


@asynccontextmanager
async def hold_run(
    db: Database, signals: PostgresSignals, claim: Claim
) -> AsyncGenerator[asyncio.Event]:
    stop = asyncio.Event()
    tasks = (
        asyncio.create_task(_watch_lease(db, signals, claim.lease, stop)),
        asyncio.create_task(_heartbeat(db, claim, stop)),
    )
    try:
        yield stop
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
