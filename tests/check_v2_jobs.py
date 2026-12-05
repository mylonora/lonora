"""Run keyed Worker jobs and markers against a disposable PostgreSQL database."""

import asyncio
import inspect
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from check_streaming import test_settings
from lonora_agent.runs.jobs import JobRunner, PeriodicJob, enqueue_job, record_marker
from lonora_bus.signals import PostgresSignals
from lonora_db.client import Database
from sqlalchemy import text


async def job_state(db: Database, key: str) -> dict[str, Any] | None:
    async with db.sessions() as session:
        result = await session.scalar(
            text("SELECT result FROM ln_effect_receipts WHERE key = :key"), {"key": "job:" + key}
        )
        return dict(result) if result is not None else None


async def until(ready: Callable[[], bool | Awaitable[bool]], seconds: float = 4) -> None:
    async with asyncio.timeout(seconds):
        while True:
            done = ready()
            if await done if inspect.isawaitable(done) else done:
                return
            await asyncio.sleep(0.05)


async def check_keys_and_markers(db: Database) -> None:
    async with db.sessions.begin() as session:
        assert await enqueue_job(session, "resume_after_hold:t1", "resume", {"since": "t1"})
        # One per hold episode: the same pending key is a no-op.
        assert not await enqueue_job(session, "resume_after_hold:t1", "resume", {"since": "t2"})
        assert await record_marker(session, "resume-after-hold:t1", {"done": True})
        assert not await record_marker(session, "resume-after-hold:t1", {"done": False})
        try:
            await record_marker(session, "job:forged", {})
        except ValueError:
            pass
        else:
            raise AssertionError("A marker took the job prefix")
    state = await job_state(db, "resume_after_hold:t1")
    assert state is not None and state["payload"] == {"since": "t1"}
    assert state["state"] == "queued"


async def check_runner(db: Database, signals: PostgresSignals) -> None:
    done: list[str] = []
    calls: dict[str, int] = {}
    ticks: list[int] = []

    async def resume(payload: Mapping[str, Any]) -> None:
        done.append(str(payload["since"]))

    async def flaky(payload: Mapping[str, Any]) -> None:
        key = str(payload["name"])
        calls[key] = calls.get(key, 0) + 1
        if calls[key] == 1:
            raise RuntimeError("first attempt fails")
        done.append(key)

    async def tick() -> None:
        ticks.append(1)

    handlers = {"resume": resume, "flaky": flaky}
    stop = asyncio.Event()
    first = JobRunner(
        db,
        signals,
        handlers,
        worker_id="jobs-a",
        periodic=(PeriodicJob("tick", 0.2, tick),),
    )
    second = JobRunner(db, signals, handlers, worker_id="jobs-b")
    serving = [asyncio.create_task(first.serve(stop)), asyncio.create_task(second.serve(stop))]
    try:
        await until(lambda: "t1" in done, 10)
        assert await job_state(db, "resume_after_hold:t1") is None
        # The notification wakes a runner long before its scan interval.
        async with db.sessions.begin() as session:
            await enqueue_job(session, "flaky:once", "flaky", {"name": "once"})
            await enqueue_job(session, "unknown:kind", "from-a-newer-release")
        await until(lambda: calls.get("once") == 1)

        async def requeued() -> bool:
            return (await job_state(db, "flaky:once") or {}).get("state") == "queued"

        await until(requeued)
        failed = await job_state(db, "flaky:once")
        assert failed is not None and failed["attempts"] == 1 and failed["error"] == "RuntimeError"
        async with db.sessions.begin() as session:
            await session.execute(
                text("""UPDATE ln_effect_receipts SET result = CAST(jsonb_set(
                    CAST(result AS jsonb), '{run_at}', to_jsonb(0)) AS json) WHERE key = 'job:flaky:once'""")
            )
            await session.execute(text("SELECT pg_notify('jobs_ready', '')"))
        await until(lambda: "once" in done, 8)
        assert calls["once"] == 2 and done.count("t1") == 1
        unknown = await job_state(db, "unknown:kind")
        assert unknown is not None and unknown["state"] == "queued"
        assert unknown["error"] == "unknown_job_kind"
        await until(lambda: len(ticks) >= 2)
    finally:
        stop.set()
        await asyncio.gather(*serving)


async def check_expired_lock(db: Database, signals: PostgresSignals) -> None:
    ran: list[str] = []

    async def work(payload: Mapping[str, Any]) -> None:
        ran.append(str(payload["name"]))

    async with db.sessions.begin() as session:
        await enqueue_job(session, "crashed", "work", {"name": "crashed"})
        # A Worker that died mid-job left its lock; nobody may run it until it expires.
        await session.execute(
            text("""UPDATE ln_effect_receipts SET result = CAST(jsonb_set(jsonb_set(
                CAST(result AS jsonb), '{state}', '"running"'), '{locked_until}',
                to_jsonb(extract(epoch FROM now()) + 60)) AS json) WHERE key = 'job:crashed'""")
        )
    runner = JobRunner(db, signals, {"work": work}, worker_id="jobs-c")
    assert await runner.run_due() == 0
    async with db.sessions.begin() as session:
        await session.execute(
            text("""UPDATE ln_effect_receipts SET result = CAST(jsonb_set(CAST(result AS jsonb),
                '{locked_until}', to_jsonb(0)) AS json) WHERE key = 'job:crashed'""")
        )
    assert await runner.run_due() == 1

    async def settled() -> bool:
        return await job_state(db, "crashed") is None

    await until(settled)
    assert ran == ["crashed"]


async def main() -> None:
    db = Database.connect(test_settings().database_url)
    signals = PostgresSignals(db.engine.url)
    try:
        await check_keys_and_markers(db)
        await check_runner(db, signals)
        await check_expired_lock(db, signals)
        print("PASS keyed Worker jobs: dedupe, markers, wake, retry, unknown kinds and lock expiry")
    finally:
        await signals.close()
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
