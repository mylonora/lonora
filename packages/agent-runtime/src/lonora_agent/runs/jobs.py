"""Run keyed Worker jobs and record one-time markers without a separate job table.

Jobs and markers live in ``ln_effect_receipts``: a pending job is a ``job:<key>`` row
deleted when its handler succeeds, so a second enqueue of a pending key is a no-op; a
marker is any other key, kept forever, so work keyed by it happens once.
"""

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from lonora_bus.signals import PostgresSignals
from lonora_contracts.domain import new_id
from lonora_db.client import Database
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .claim import DB_ERRORS

log = logging.getLogger(__name__)
JOB_PREFIX = "job:"
JOBS_READY_CHANNEL = "jobs_ready"
JOB_SCAN_S = 5
JOB_LOCK_S = 900
JOB_CONCURRENCY = 4
MAX_JOB_ATTEMPTS = 25
JobHandler = Callable[[Mapping[str, Any]], Awaitable[None]]


@dataclass(frozen=True)
class PeriodicJob:
    name: str
    seconds: float
    run: Callable[[], Awaitable[None]]


async def enqueue_job(
    session: AsyncSession,
    key: str,
    kind: str,
    payload: Mapping[str, Any] | None = None,
    *,
    run_at: datetime | None = None,
) -> bool:
    """Record a job in the caller's transaction; a pending job with the same key wins."""
    job = {"kind": kind, "payload": dict(payload or {}), "state": "queued", "attempts": 0}
    inserted = await session.scalar(
        text("""INSERT INTO ln_effect_receipts (key, result, created_at)
            SELECT :key, CAST(jsonb_set(CAST(:job AS jsonb), '{run_at}',
                to_jsonb(extract(epoch FROM COALESCE(CAST(:run_at AS timestamptz), now())))) AS json),
                now()
            ON CONFLICT (key) DO NOTHING RETURNING key"""),
        dict(key=JOB_PREFIX + key, job=json.dumps(job), run_at=run_at),
    )
    if inserted is not None:
        # Content-free: the payload stays in the row, the Worker only learns to look.
        await session.execute(
            text("SELECT pg_notify(:channel, '')"), {"channel": JOBS_READY_CHANNEL}
        )
    return inserted is not None


async def record_marker(session: AsyncSession, key: str, result: Mapping[str, Any]) -> bool:
    """Write a marker once; False means the keyed work already happened."""
    if key.startswith(JOB_PREFIX):
        raise ValueError("Markers cannot use the job prefix")
    return (
        await session.scalar(
            text("""INSERT INTO ln_effect_receipts (key, result, created_at)
                VALUES (:key, CAST(:result AS json), now())
                ON CONFLICT (key) DO NOTHING RETURNING key"""),
            dict(key=key, result=json.dumps(dict(result))),
        )
        is not None
    )


async def claim_sweep(db: Database, name: str, owner: str, seconds: float) -> bool:
    """One Worker runs a sweep at a time: take its lease when it is free, expired or already
    ours. A Worker that dies holding it frees it when the lease runs out."""
    async with db.sessions.begin() as session:
        taken = await session.scalar(
            text("""INSERT INTO ln_effect_receipts (key, result, created_at)
                VALUES (:key, CAST(:lease AS json), now())
                ON CONFLICT (key) DO UPDATE SET result = EXCLUDED.result
                WHERE CAST(ln_effect_receipts.result->>'until' AS double precision)
                        < extract(epoch FROM now())
                   OR ln_effect_receipts.result->>'owner' = :owner
                RETURNING key"""),
            dict(
                key=f"sweep:{name}",
                owner=owner,
                lease=json.dumps({"owner": owner, "until": time.time() + seconds}),
            ),
        )
    return taken is not None


async def run_periodic(job: PeriodicJob, stop: asyncio.Event) -> None:
    """Run now, then every ``job.seconds`` until stopped; a failure waits for the next turn."""
    while not stop.is_set():
        try:
            await job.run()
        except Exception as error:  # noqa: BLE001 - the next interval tries again
            log.error("periodic_job_failed name=%s error_type=%s", job.name, type(error).__name__)
        try:
            await asyncio.wait_for(stop.wait(), job.seconds)
        except TimeoutError:
            pass


_PENDING = """key LIKE 'job:%' AND result->>'state' IN ('queued', 'running')"""


class JobRunner:
    def __init__(
        self,
        db: Database,
        signals: PostgresSignals,
        handlers: Mapping[str, JobHandler],
        *,
        worker_id: str,
        periodic: Sequence[PeriodicJob] = (),
        concurrency: int = JOB_CONCURRENCY,
    ) -> None:
        self._db = db
        self._signals = signals
        self._handlers = dict(handlers)
        self._worker_id = worker_id
        self._periodic = tuple(periodic)
        self._concurrency = concurrency
        self._tasks: set[asyncio.Task[None]] = set()

    async def serve(self, stop: asyncio.Event) -> None:
        loops = [asyncio.create_task(run_periodic(job, stop)) for job in self._periodic]
        try:
            await self._listen(stop)
        finally:
            for task in loops:
                task.cancel()
            await asyncio.gather(*loops, return_exceptions=True)
            # A job cut off here keeps its lock and runs again once the lock expires.
            if self._tasks:
                _, pending = await asyncio.wait(tuple(self._tasks), timeout=30)
                for task in pending:
                    task.cancel()
                await asyncio.gather(*pending, return_exceptions=True)

    async def run_due(self) -> int:
        """Start every due job this process has room for; returns how many started."""
        free = self._concurrency - len(self._tasks)
        if free <= 0:
            return 0
        claimed = await self._claim(free)
        for key, token, job in claimed:
            task = asyncio.create_task(self._run(key, token, job))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)
        return len(claimed)

    async def _listen(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            try:
                async with self._signals.subscribe(JOBS_READY_CHANNEL) as notices:
                    await self.run_due()
                    while not stop.is_set():
                        try:
                            if await asyncio.wait_for(notices.get(), JOB_SCAN_S) is None:
                                break
                        except TimeoutError:
                            pass
                        await self.run_due()
            except DB_ERRORS as error:
                log.warning("job_listener_failed error_type=%s", type(error).__name__)
            try:
                await asyncio.wait_for(stop.wait(), JOB_SCAN_S)
            except TimeoutError:
                pass

    async def _claim(self, limit: int) -> list[tuple[str, str, dict[str, Any]]]:
        claimed: list[tuple[str, str, dict[str, Any]]] = []
        async with self._db.sessions.begin() as session:
            now = float(await session.scalar(text("SELECT extract(epoch FROM now())")) or 0)
            rows = (
                await session.execute(
                    text(f"""SELECT key, result FROM ln_effect_receipts WHERE {_PENDING}
                        AND CAST(result->>(CASE result->>'state' WHEN 'queued' THEN 'run_at'
                            ELSE 'locked_until' END) AS double precision) <= :now
                        ORDER BY CAST(result->>'run_at' AS double precision), key
                        FOR UPDATE SKIP LOCKED LIMIT :limit"""),
                    dict(now=now, limit=limit),
                )
            ).all()
            for row in rows:
                job = dict(row.result)
                token = new_id()
                job.update(
                    state="running",
                    attempts=int(job.get("attempts", 0)) + 1,
                    owner=self._worker_id,
                    token=token,
                    locked_until=now + JOB_LOCK_S,
                )
                await session.execute(
                    text(
                        "UPDATE ln_effect_receipts SET result = CAST(:job AS json) WHERE key = :key"
                    ),
                    dict(key=row.key, job=json.dumps(job)),
                )
                claimed.append((row.key, token, job))
        return claimed

    async def _run(self, key: str, token: str, job: dict[str, Any]) -> None:
        handler = self._handlers.get(str(job.get("kind")))
        error: str | None = None
        if handler is None:
            # Another release may know this kind; back off rather than drop it.
            error = "unknown_job_kind"
        else:
            try:
                async with asyncio.timeout(JOB_LOCK_S - 60):
                    await handler(job.get("payload") or {})
            except Exception as failure:  # noqa: BLE001 - recorded on the job and retried
                error = type(failure).__name__
        try:
            await self._settle(key, token, job, error)
        except DB_ERRORS as failure:
            # The lock expires and the job runs again: handlers are idempotent.
            log.warning("job_settle_failed key=%s error_type=%s", key, type(failure).__name__)

    async def _settle(self, key: str, token: str, job: dict[str, Any], error: str | None) -> None:
        async with self._db.sessions.begin() as session:
            if error is None:
                await session.execute(
                    text("""DELETE FROM ln_effect_receipts
                        WHERE key = :key AND result->>'token' = :token"""),
                    dict(key=key, token=token),
                )
                return
            attempts = int(job["attempts"])
            failed = attempts >= MAX_JOB_ATTEMPTS
            now = float(await session.scalar(text("SELECT extract(epoch FROM now())")) or 0)
            job.update(
                state="failed" if failed else "queued",
                error=error,
                run_at=now + min(2**attempts, 3600),
                owner=None,
                token=None,
                locked_until=None,
            )
            await session.execute(
                text("""UPDATE ln_effect_receipts SET result = CAST(:job AS json)
                    WHERE key = :key AND result->>'token' = :token"""),
                dict(key=key, token=token, job=json.dumps(job)),
            )
        (log.error if failed else log.warning)(
            "job_failed key=%s kind=%s attempts=%s error_type=%s",
            key,
            job.get("kind"),
            attempts,
            error,
        )
