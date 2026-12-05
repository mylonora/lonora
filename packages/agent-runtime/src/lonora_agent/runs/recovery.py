"""Dispatch committed runs immediately and recover durable work after restarts."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime
from pathlib import Path
from typing import Literal

from lonora_bus.signals import PostgresSignals
from lonora_contracts.domain import utcnow
from lonora_db.client import Database
from sqlalchemy import text

from .claim import DB_ERRORS
from .service import RUN_READY_CHANNEL
from .stuck import StuckWorkPolicy, process_stuck_runs

log = logging.getLogger(__name__)
LANE_SCAN_S = 5
RECONCILE_S = 30
RECONCILER_LOCK = 1524053113
RUN_MEMORY_RESERVE = 4 * 10 * 1024 * 1024
RunLane = Literal["interactive", "background"]
RunExecutor = Callable[[str], Awaitable[None]]


def has_run_memory() -> bool:
    budgets: list[int] = []
    try:
        for entry in Path("/proc/meminfo").read_text().splitlines():
            if entry.startswith("MemAvailable:"):
                budgets.append(int(entry.split()[1]) * 1024)
                break
    except (OSError, ValueError):
        pass
    root = Path("/sys/fs/cgroup")
    try:
        limit = (root / "memory.max").read_text().strip()
        if limit != "max":
            current = int((root / "memory.current").read_text())
            stats = dict(line.split() for line in (root / "memory.stat").read_text().splitlines())
            budgets.append(int(limit) - current + int(stats.get("inactive_file", "0")))
    except (OSError, ValueError):
        pass
    return not budgets or min(budgets) >= RUN_MEMORY_RESERVE


async def due_runs(db: Database, lane: RunLane) -> tuple[str, ...]:
    async with db.sessions.begin() as session:
        due = await session.scalars(
            text("""SELECT r.id FROM ln_runs r
                WHERE r.client_nonce IS NOT NULL AND r.space_id IS NOT NULL
                  AND ((r.status = 'queued' AND (r.wake_at IS NULL OR r.wake_at <= now()))
                       OR (r.status IN ('leased','running') AND r.lease_expires_at <= now())
                       OR (r.status IN ('waiting_input','waiting_takeover') AND r.wake_at <= now()))
                  AND (r.trigger IN ('user','follow_up','resume','call_end','created')) = :interactive
                  AND NOT EXISTS (SELECT 1 FROM ln_computer_execution_leases c
                      WHERE c.agent_id = r.agent_id AND c.expires_at > now() AND c.run_id <> r.id)
                ORDER BY COALESCE(r.wake_at, r.created_at), r.id LIMIT 100"""),
            {"interactive": lane == "interactive"},
        )
        return tuple(due)


class RunStarter:
    def __init__(
        self, db: Database, executor: RunExecutor, *, can_admit: Callable[[], bool] = has_run_memory
    ) -> None:
        self._db = db
        self._execute = executor
        self._can_admit = can_admit
        self._accepting = True
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._due_again: set[str] = set()
        self._timers: dict[str, asyncio.TimerHandle] = {}

    async def start(
        self, run_id: str, wake_at: datetime | None = None, *, keep_existing: bool = False
    ) -> bool:
        """Record the wake, then accept the work or let the caller notify another executor."""
        if not self._accepting:
            return False
        try:
            async with self._db.sessions.begin() as session:
                current = (
                    await session.execute(
                        text("""UPDATE ln_runs SET wake_at = CASE WHEN :keep AND wake_at IS NOT NULL
                                    THEN wake_at ELSE COALESCE(CAST(:at AS timestamptz), now()) END
                                WHERE id = :id AND (status = 'queued'
                                  OR (status IN ('waiting_input','waiting_takeover') AND CAST(:at AS timestamptz) IS NOT NULL))
                                RETURNING wake_at"""),
                        {"id": run_id, "at": wake_at, "keep": keep_existing},
                    )
                ).one_or_none()
        except DB_ERRORS as error:
            log.warning(
                "run_wake_write_failed run_id=%s error_type=%s", run_id, type(error).__name__
            )
            return False
        if current is None:
            return False
        wake_at = current.wake_at
        delay = (wake_at - utcnow()).total_seconds() if wake_at is not None else 0
        if delay <= 0:
            return self.take(run_id, remind=True)
        timer = self._timers.pop(run_id, None)
        if timer is not None:
            timer.cancel()
        self._timers[run_id] = asyncio.get_running_loop().call_later(delay, self.take, run_id)
        return True

    def take(self, run_id: str, *, remind: bool = False) -> bool:
        timer = self._timers.pop(run_id, None)
        if timer is not None:
            timer.cancel()
        if run_id in self._tasks:
            if remind:
                self._due_again.add(run_id)
            return True
        if not self._accepting or not self._can_admit():
            return False
        self._tasks[run_id] = asyncio.create_task(self._run(run_id))
        return True

    async def _run(self, run_id: str) -> None:
        try:
            await self._execute(run_id)
        except Exception as error:  # noqa: BLE001 - a durable run can be picked up again
            log.error("run_dispatch_failed run_id=%s error_type=%s", run_id, type(error).__name__)
        finally:
            self._tasks.pop(run_id, None)
            if run_id in self._due_again:
                self._due_again.discard(run_id)
                self.take(run_id)

    async def close(self, *, drain_seconds: float = 300) -> None:
        self._accepting = False
        for timer in self._timers.values():
            timer.cancel()
        self._timers.clear()
        self._due_again.clear()
        if self._tasks:
            _, pending = await asyncio.wait(tuple(self._tasks.values()), timeout=drain_seconds)
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)


async def _start_due(db: Database, starter: RunStarter) -> None:
    for lane in ("interactive", "background"):
        for run_id in await due_runs(db, lane):
            starter.take(run_id)


async def _sleep_until_stopped(stop: asyncio.Event, seconds: float) -> None:
    try:
        await asyncio.wait_for(stop.wait(), timeout=seconds)
    except TimeoutError:
        pass


async def watch_ready_runs(
    db: Database, signals: PostgresSignals, starter: RunStarter, stop: asyncio.Event
) -> None:
    while not stop.is_set():
        try:
            await _start_due(db, starter)
            async with signals.subscribe(RUN_READY_CHANNEL) as notices:
                loop = asyncio.get_running_loop()
                sweep_at = loop.time() + LANE_SCAN_S
                while not stop.is_set():
                    try:
                        run_id = await asyncio.wait_for(
                            notices.get(), max(0, sweep_at - loop.time())
                        )
                    except TimeoutError:
                        await _start_due(db, starter)
                        sweep_at = loop.time() + LANE_SCAN_S
                        continue
                    if run_id is None:
                        break
                    starter.take(run_id)
                    if loop.time() >= sweep_at:
                        await _start_due(db, starter)
                        sweep_at = loop.time() + LANE_SCAN_S
        except DB_ERRORS as error:
            log.warning("run_ready_listener_failed error_type=%s", type(error).__name__)
        await _sleep_until_stopped(stop, LANE_SCAN_S)


async def reconcile_runs(
    db: Database,
    starter: RunStarter,
    stop: asyncio.Event,
    *,
    policy: StuckWorkPolicy = StuckWorkPolicy(),
) -> None:
    while not stop.is_set():
        try:
            async with db.engine.connect() as conn:
                leader = await conn.execution_options(isolation_level="AUTOCOMMIT")
                locked = await leader.scalar(
                    text("SELECT pg_try_advisory_lock(:key, 1)"), {"key": RECONCILER_LOCK}
                )
                if locked:
                    try:
                        while not stop.is_set():
                            async with db.sessions.begin() as session:
                                await process_stuck_runs(session, policy)
                                delayed = await session.scalar(
                                    text("""SELECT count(*) FROM ln_runs
                                    WHERE client_nonce IS NOT NULL AND status = 'queued'
                                      AND trigger IN ('user','follow_up','resume','call_end','created')
                                      AND COALESCE(wake_at, created_at) <= now() - interval '30 seconds'""")
                                )
                                if delayed:
                                    log.warning("run.queue_delayed count=%s", delayed)
                            await _start_due(db, starter)
                            await _sleep_until_stopped(stop, RECONCILE_S)
                    finally:
                        await leader.execute(
                            text("SELECT pg_advisory_unlock(:key, 1)"), {"key": RECONCILER_LOCK}
                        )
        except DB_ERRORS as error:
            log.warning("run_recovery_failed error_type=%s", type(error).__name__)
        await _sleep_until_stopped(stop, RECONCILE_S)
