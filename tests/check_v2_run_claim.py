"""Exercise fenced v2 execution and recovery with a disposable PostgreSQL server."""

import asyncio

from check_streaming import test_settings
from check_v2_run_creation import AGENT, OWNER, ROUTINE, THREAD, enqueue, populate
from lonora_agent.runs.claim import (
    MAX_LOST_ATTEMPTS,
    cancel_run_locked,
    claim_run,
    hold_run,
    lock_run_thread,
    renew_run_lease,
    require_active_lease,
)
from lonora_agent.runs.recovery import RunStarter, due_runs, watch_ready_runs
from lonora_agent.runs.service import create_run
from lonora_agent.runs.stuck import StuckWorkPolicy, process_stuck_runs
from lonora_bus.signals import PostgresSignals
from lonora_contracts.agent_errors import RunHistoryWriteError
from lonora_db.client import Database
from sqlalchemy import text


async def check_claim(db: Database, signals: PostgresSignals) -> None:
    async with db.sessions.begin() as session:
        run = await enqueue(session, "claim-lease", source="source-1")
    attempts = await asyncio.gather(
        claim_run(db, run.id, "worker-a"), claim_run(db, run.id, "worker-b")
    )
    observed = [claim for claim in attempts if claim is not None]
    assert len(observed) == 1
    initial = observed[0]
    assert initial.lease.fence == initial.attempt_number == 1
    assert await renew_run_lease(db, initial.lease) is not None
    async with db.sessions.begin() as session:
        await session.execute(
            text("""INSERT INTO ln_external_effects
            (id, key, run_id, space_id, tool, connector, args_hash, state, claimed_fence, request)
            VALUES ('effect-a', 'effect-a', :run, :space, 'fixture', 'trading', 'hash', 'executing', 1, '{}'),
                   ('effect-b', 'effect-b', :run, :space, 'fixture', 'trading', 'hash', 'completed', 1, '{}')"""),
            dict(run=run.id, space=run.space_id),
        )
        await session.execute(
            text(
                "UPDATE ln_runs SET lease_expires_at = now() - interval '1 second' WHERE id = :id"
            ),
            {"id": run.id},
        )
    replacement = await claim_run(db, run.id, "worker-c")
    assert replacement is not None and replacement.lease.fence == replacement.attempt_number == 2
    async with db.sessions.begin() as session:
        try:
            await require_active_lease(session, initial.lease)
        except RunHistoryWriteError:
            pass
        else:
            raise AssertionError("An expired worker can still write")
        previous = await session.scalar(
            text("SELECT outcome FROM ln_attempts WHERE id = :id"), {"id": initial.attempt_id}
        )
        assert previous == "lost"
        states = (
            await session.execute(text("SELECT id, state FROM ln_external_effects ORDER BY id"))
        ).all()
        assert states == [("effect-a", "uncertain"), ("effect-b", "completed")]
    async with hold_run(db, signals, replacement) as stop:
        async with db.sessions.begin() as session:
            assert await lock_run_thread(session, run.id) == run.thread_id
            assert await cancel_run_locked(session, run=replacement.run, reason="owner_stop")
        await asyncio.wait_for(stop.wait(), 4)
    assert await renew_run_lease(db, replacement.lease) is None


async def check_crash_loop(db: Database) -> None:
    async with db.sessions.begin() as session:
        run = await enqueue(session, "crash-loop", source="source-2")
        await session.execute(
            text("""INSERT INTO ln_attempts
            (id, run_id, number, lease_owner, fence, started_at, ended_at, outcome)
            SELECT 'crash-' || n, :run, n, 'old-worker', n, now(), now(), 'lost'
               FROM generate_series(1, :limit) AS n"""),
            dict(run=run.id, limit=MAX_LOST_ATTEMPTS),
        )
        await session.execute(
            text("UPDATE ln_runs SET lease_fence = :fence WHERE id = :id"),
            dict(id=run.id, fence=MAX_LOST_ATTEMPTS),
        )
    assert await claim_run(db, run.id, "worker-c") is None
    async with db.sessions.begin() as session:
        ending = (
            await session.execute(
                text("SELECT status, error_code FROM ln_runs WHERE id = :id"), {"id": run.id}
            )
        ).one()
        assert ending == ("failed", "crash_loop")
        assert (
            await session.scalar(
                text("SELECT count(*) FROM ln_events WHERE run_id = :id AND kind = 'run.failed'"),
                {"id": run.id},
            )
            == 1
        )


async def check_stuck_work(db: Database) -> None:
    async with db.sessions.begin() as session:
        waiting = await enqueue(session, "wait-for-notice", source="source-1")
        expired = await enqueue(session, "expired-run", source="source-2")
        future = await enqueue(session, "future-run", trigger="routine")
        await session.execute(
            text(
                "UPDATE ln_runs SET updated_at = now() - make_interval(secs => :age) WHERE id = :id"
            ),
            [dict(id=waiting.id, age=90), dict(id=expired.id, age=180)],
        )
        await session.execute(
            text(
                "UPDATE ln_runs SET updated_at = now() - interval '1 day', wake_at = now() + interval '1 day' WHERE id = :id"
            ),
            {"id": future.id},
        )
    policy = StuckWorkPolicy(notify_after=60, expire_after=120)
    for _ in range(2):
        async with db.sessions.begin() as session:
            await process_stuck_runs(session, policy)
    assert waiting.id in await due_runs(db, "interactive")
    assert expired.id not in await due_runs(db, "interactive")
    assert future.id not in await due_runs(db, "background")
    async with db.sessions.begin() as session:
        assert (
            await session.scalar(
                text("""SELECT count(*) FROM ln_events
            WHERE run_id = :id AND kind = 'thread.meta' AND payload->>'notice' = 'stuck'"""),
                {"id": waiting.id},
            )
            == 1
        )
        assert (
            await session.scalar(
                text("SELECT status FROM ln_runs WHERE id = :id"), {"id": expired.id}
            )
            == "cancelled"
        )
        assert (
            await session.scalar(
                text("SELECT count(*) FROM ln_messages WHERE client_nonce = :nonce"),
                {"nonce": f"stuck-expired:{expired.id}"},
            )
            == 1
        )


async def check_listener_dispatch(db: Database, signals: PostgresSignals) -> None:
    arrived = asyncio.Event()
    shutdown = asyncio.Event()
    run = None

    async def execute(run_id: str) -> None:
        if run is not None and run_id == run.id:
            arrived.set()

    starter = RunStarter(db, execute, can_admit=lambda: True)
    watcher = asyncio.create_task(watch_ready_runs(db, signals, starter, shutdown))
    try:
        async with signals.subscribe("runs_ready"):
            async with db.sessions.begin() as session:
                run = await enqueue(session, "listener-target", agent=AGENT)
            async with db.sessions.begin() as session:
                await session.execute(text("SELECT pg_notify('runs_ready', :run)"), {"run": run.id})
        await asyncio.wait_for(arrived.wait(), 6)
        assert await starter.start(run.id, keep_existing=True)
        async with db.sessions.begin() as session:
            scheduled = await session.scalar(
                text("SELECT wake_at FROM ln_runs WHERE id = :run"), {"run": run.id}
            )
            assert scheduled is not None
    finally:
        shutdown.set()
        watcher.cancel()
        await asyncio.gather(watcher, return_exceptions=True)
        await starter.close(drain_seconds=2)


async def check_chat_waiting(db: Database) -> None:
    async with db.sessions.begin() as session:
        await enqueue(session, "chat-busy", source="source-3")

        async def routine_run(nonce: str) -> str:
            run = await create_run(
                session,
                thread_id=THREAD,
                agent_id=AGENT,
                user_id=OWNER,
                trigger="routine",
                prompt="Routine",
                source_message_id=None,
                client_nonce=nonce,
                routine_id=ROUTINE,
            )
            return run.id

        alongside = await routine_run("routine-timer:alongside")
        message = (await enqueue(session, "agent-message", trigger="agent_message")).id
    # An alongside routine starts on time while the chat is busy (08 §3.7).
    assert await claim_run(db, alongside, "worker-alongside") is not None
    async with db.sessions.begin() as session:
        await session.execute(
            text("UPDATE ln_routines SET in_chat = true WHERE id = :id"), {"id": ROUTINE}
        )
        in_chat = await routine_run("routine-timer:in-chat")
    for waiting in (in_chat, message):
        assert await claim_run(db, waiting, "worker-chat") is None
        async with db.sessions.begin() as session:
            assert await session.scalar(
                text("""SELECT status = 'queued' AND wake_at > now() + interval '4 minutes'
                        FROM ln_runs WHERE id = :id"""),
                {"id": waiting},
            )


async def main() -> None:
    db = Database.connect(test_settings().database_url)
    signals = PostgresSignals(db.engine.url)
    try:
        await populate(db)
        await check_claim(db, signals)
        await check_crash_loop(db)
        await check_stuck_work(db)
        await check_listener_dispatch(db, signals)
        await check_chat_waiting(db)
        print(
            "PASS v2 CAS claims, fenced leases, uncertain effects, crash cap, stuck work, wake recovery and chat waiting"
        )
    finally:
        await signals.close()
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
