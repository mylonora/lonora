# Derived from Rakazo (Apache-2.0): packages/adapters/src/runs/assembly/run-routines.ts
"""Wake a due routine once across workers: a compare-and-swap on `next_wake_at`, a nonce
per occurrence and the run's unique `(thread_id, client_nonce)` (08 §3.6)."""

import asyncio
import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from lonora_bus.event_store import append_event
from lonora_db.client import Database
from sqlalchemy import text
from sqlalchemy.engine import Row
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.billing.hold import current_billing_hold
from ..prompts import autonomy_prompt as messages
from ..runs.messages import create_message
from ..runs.service import create_run, start_after_commit
from .hold import skip_occurrence_for_hold, suppress_watch_fire_for_hold
from .routines import ROUTINE_FIELDS, timing_of
from .schedule import next_wake
from .watches import WATCH_DEFAULT_MINUTES, WatchTick, tick_watch

log = logging.getLogger(__name__)
WakeOutcome = Literal["fired", "skipped", "deferred", "ended", "stale"]
ROUTINE_LOOKAHEAD = timedelta(seconds=60)
ARM_INTERVAL = 5.0
PRISTINE = """r.status = 'queued' AND r.lease_owner IS NULL
    AND NOT EXISTS (SELECT 1 FROM ln_attempts a WHERE a.run_id = r.id)
    AND NOT EXISTS (SELECT 1 FROM ln_steering s WHERE s.run_id = r.id)
    AND NOT EXISTS (SELECT 1 FROM ln_external_effects e WHERE e.run_id = r.id)"""


def routine_timer_nonce(routine_id: str, scheduled_for: datetime) -> str:
    return f"routine-timer:{routine_id}:{scheduled_for.astimezone(UTC).isoformat()}"


async def routine_thread_id(session: AsyncSession, routine: Row[Any]) -> str | None:
    """The routine's own chat thread, or the agent's chat thread."""
    return await session.scalar(
        text("""SELECT id FROM ln_threads
            WHERE agent_id = :agent AND (id = :thread OR (CAST(:thread AS varchar) IS NULL
                AND kind = 'chat'))
            ORDER BY created_at LIMIT 1"""),
        {"agent": routine.agent_id, "thread": routine.thread_id},
    )


async def end_routine(session: AsyncSession, routine: Row[Any]) -> None:
    """Post the ended notice once and delete the routine (`endRoutinePastItsEnd`)."""
    thread_id = await routine_thread_id(session, routine)
    if thread_id is not None:
        await create_message(
            session,
            thread_id=thread_id,
            agent_id=routine.agent_id,
            role="system",
            blocks=[{"kind": "text", "text": messages.ROUTINE_ENDED.format(name=routine.title)}],
            client_nonce=f"routine-ended:{routine.id}",
            automated=True,
        )
    await session.execute(text("DELETE FROM ln_routines WHERE id = :id"), {"id": routine.id})


async def coalesced(session: AsyncSession, routine_id: str, nonce: str) -> bool:
    """Keep one untouched queued tick and cancel the others (`findPendingRoutineTick`)."""
    pending = (
        await session.execute(
            text(f"""SELECT r.id, r.thread_id, r.agent_id, r.status, r.client_nonce,
                    ({PRISTINE}) AS pristine
                FROM ln_runs r WHERE r.routine_id = :routine
                  AND r.status IN ('queued', 'leased', 'running', 'waiting_takeover')
                ORDER BY r.created_at FOR UPDATE OF r"""),
            {"routine": routine_id},
        )
    ).all()
    if any(run.client_nonce == nonce for run in pending):
        return True
    kept = next((run for run in pending if run.pristine), None)
    for run in pending:
        if run.status != "queued" or run is kept:
            continue
        await session.execute(
            text("""UPDATE ln_runs SET status = 'cancelled', error_code = 'routine_coalesced',
                    lease_fence = lease_fence + 1, wake_at = NULL, finished_at = now(),
                    updated_at = now() WHERE id = :id AND status = 'queued'"""),
            {"id": run.id},
        )
        await append_event(
            session,
            thread_id=run.thread_id,
            agent_id=run.agent_id,
            run_id=run.id,
            kind="run.cancelled",
            payload={"reason": "routine_coalesced"},
        )
    return bool(pending)


async def _watch_tick(db: Database, routine_id: str, scheduled_for: datetime) -> WatchTick | None:
    """Check a due generic watch before the claim, so no row lock is held while it reads
    its source; the claim's compare-and-swap still decides which Worker records it."""
    async with db.sessions() as session:
        routine = (
            await session.execute(
                text("""SELECT title, watch, watch_state FROM ln_routines
                    WHERE id = :id AND active AND kind = 'watch' AND next_wake_at = :due
                      AND next_wake_at <= now()"""),
                {"id": routine_id, "due": scheduled_for},
            )
        ).one_or_none()
    if routine is None or routine.watch.get("kind") == "market":
        return None
    return await tick_watch(routine.title or "", routine.watch, routine.watch_state)


async def _record_watch_check(
    session: AsyncSession, routine: Row[Any], thread_id: str, tick: WatchTick, nxt: datetime
) -> None:
    await session.execute(
        text("""UPDATE ln_routines SET watch_state = CAST(:state AS jsonb),
                next_wake_at = :next, next_run_at = coalesce(:next, next_run_at),
                active = active AND NOT :paused, last_run_at = last_run_at
            WHERE id = :id"""),
        {
            "id": routine.id,
            "state": json.dumps(tick.state),
            "next": None if tick.paused else nxt,
            "paused": tick.paused,
        },
    )
    if tick.message is not None:
        role, line = tick.message
        await create_message(
            session,
            thread_id=thread_id,
            agent_id=routine.agent_id,
            role=role,
            blocks=[{"kind": "text", "text": line}],
            client_nonce=f"watch-check:{routine.id}:{tick.state['checked_at']}",
            automated=True,
        )


async def wake_routine(db: Database, routine_id: str, scheduled_for: datetime) -> WakeOutcome:
    tick = await _watch_tick(db, routine_id, scheduled_for)
    now = datetime.now(UTC)
    async with db.sessions() as session:
        async with session.begin():
            # Lock order is thread, then routine, as a finishing run takes them (no deadlock).
            owner = (
                await session.execute(
                    text("SELECT agent_id, thread_id FROM ln_routines WHERE id = :id"),
                    {"id": routine_id},
                )
            ).one_or_none()
            if owner is not None and (locked := await routine_thread_id(session, owner)):
                await session.execute(
                    text("SELECT 1 FROM ln_threads WHERE id = :id FOR NO KEY UPDATE"),
                    {"id": locked},
                )
            routine = (
                await session.execute(
                    text(f"""SELECT {ROUTINE_FIELDS}, space_id, created_by_user_id
                        FROM ln_routines WHERE id = :id FOR UPDATE"""),
                    {"id": routine_id},
                )
            ).one_or_none()
            if routine is None or not routine.active or routine.next_wake_at != scheduled_for:
                return "stale"
            if await session.scalar(
                text("""SELECT EXISTS (SELECT 1 FROM ln_space_settings
                    WHERE space_id = :space AND key = 'paused' AND value = 'true'::jsonb)"""),
                {"space": routine.space_id},
            ):
                return "stale"
            if scheduled_for > now:
                return "deferred"
            if routine.ends_at is not None and routine.ends_at < scheduled_for:
                await end_routine(session, routine)
                return "ended"
            if await session.scalar(
                text("SELECT archived_at IS NOT NULL FROM ln_agents WHERE id = :id"),
                {"id": routine.agent_id},
            ):
                await session.execute(
                    text("""UPDATE ln_routines SET active = false, resume_on_restore = true
                        WHERE id = :id"""),
                    {"id": routine_id},
                )
                return "skipped"
            thread_id = await routine_thread_id(session, routine)
            if thread_id is None:
                return "stale"
            prompt = routine.prompt
            hold = await current_billing_hold(session)
            if routine.kind == "watch":
                if tick is None:
                    return "stale"
                # The next check counts from now: missed checks are never replayed.
                nxt = max(now, scheduled_for) + timedelta(
                    minutes=int(routine.watch.get("everyMinutes", WATCH_DEFAULT_MINUTES))
                )
                if not tick.run:
                    await _record_watch_check(session, routine, thread_id, tick, nxt)
                    return "skipped"
                if hold is not None:
                    await suppress_watch_fire_for_hold(
                        session, routine, thread_id, scheduled_for, nxt, hold
                    )
                    return "skipped"
                prompt += tick.note
            elif hold is not None:
                await skip_occurrence_for_hold(session, routine, thread_id, scheduled_for, hold)
                return "skipped"
            else:
                nxt = next_wake(
                    timing_of(routine),
                    after=max(scheduled_for, now),
                    anchor=scheduled_for,
                    ends_at=routine.ends_at,
                )
            nonce = routine_timer_nonce(routine_id, scheduled_for)
            await session.execute(
                text("""UPDATE ln_routines SET last_run_at = now(), next_wake_at = :next,
                        next_run_at = coalesce(:next, next_run_at),
                        active = (CAST(:next AS timestamptz) IS NOT NULL OR webhook_enabled),
                        wake_nonce = :nonce,
                        watch_state = coalesce(CAST(:state AS jsonb), watch_state)
                    WHERE id = :id"""),
                {
                    "id": routine_id,
                    "next": nxt,
                    "nonce": nonce,
                    "state": json.dumps(tick.state) if tick is not None else None,
                },
            )
            if await coalesced(session, routine_id, nonce):
                return "skipped"
            run = await create_run(
                session,
                thread_id=thread_id,
                agent_id=routine.agent_id,
                user_id=routine.created_by_user_id,
                trigger="routine",
                prompt=prompt,
                source_message_id=None,
                client_nonce=nonce,
                routine_id=routine_id,
                wake_at=scheduled_for,
            )
            await append_event(
                session,
                thread_id=thread_id,
                agent_id=routine.agent_id,
                run_id=run.id,
                kind="routine.fired",
                payload={"routine_id": routine_id},
            )
        await start_after_commit(session, run.id)
    return "fired"


class RoutineTimers:
    """One per Worker process: arms an asyncio timer per due occurrence. Each wake is
    idempotent, so several Workers arming the same occurrence fire it once."""

    def __init__(self, db: Database) -> None:
        self.db = db
        self.armed: dict[tuple[str, datetime], asyncio.Task[None]] = {}

    async def arm_due(self) -> None:
        async with self.db.sessions() as session:
            due = (
                await session.execute(
                    text("""SELECT id, next_wake_at FROM ln_routines
                        WHERE active AND space_id IS NOT NULL
                          AND (kind = 'prompt' OR watch ->> 'kind' <> 'market')
                          AND next_wake_at <= now() + make_interval(secs => :ahead)"""),
                    {"ahead": ROUTINE_LOOKAHEAD.total_seconds()},
                )
            ).all()
        for routine_id, wake in due:
            key = (routine_id, wake)
            if key not in self.armed:
                self.armed[key] = asyncio.create_task(self._fire(routine_id, wake))

    async def _fire(self, routine_id: str, wake: datetime) -> None:
        try:
            await asyncio.sleep(max(0.0, (wake - datetime.now(UTC)).total_seconds()))
            await wake_routine(self.db, routine_id, wake)
        except Exception:  # noqa: BLE001 - the next arm pass retries a failed wake
            log.exception("routine_wake_failed routine_id=%s", routine_id)
        finally:
            self.armed.pop((routine_id, wake), None)

    async def serve(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            try:
                await self.arm_due()
            except Exception:  # noqa: BLE001 - one failed pass never stops the timers
                log.exception("routine_arm_failed")
            try:
                await asyncio.wait_for(stop.wait(), ARM_INTERVAL)
            except TimeoutError:
                pass
        for task in self.armed.values():
            task.cancel()
        await asyncio.gather(*self.armed.values(), return_exceptions=True)
