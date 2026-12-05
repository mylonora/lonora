"""Prove v2 run creation, queued superseding and the post-commit wake on PostgreSQL."""

import asyncio
from datetime import UTC, datetime
from typing import Any

from alembic.config import Config
from alembic.script import ScriptDirectory
from check_streaming import test_settings
from check_tenancy_migration import OWNER, SPACE, seed
from lonora_agent.runs.service import (
    RUN_READY_CHANNEL,
    RunModelPin,
    RunRecord,
    RunTrigger,
    create_run,
    insert_terminal_history_run,
    start_after_commit,
    supersede_queued,
)
from lonora_core.user_error import LonoraError
from lonora_db.client import Database
from lonora_db.schema import AgentRow, MessageRow, RoutineRow, ThreadRow
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

THREAD = "run-creation-thread"
AGENT = "legacy-agent"
OTHER = "other-agent"
ROUTINE = "creation-routine"
WAKE = datetime(2030, 1, 1, 0, 0, tzinfo=UTC)


async def populate(db: Database) -> None:
    await seed(db)
    async with db.sessions.begin() as session:
        session.add(AgentRow(id=OTHER, owner_id=OWNER, name="Another agent"))
        session.add_all(
            [
                ThreadRow(id=THREAD, owner_id=OWNER, next_seq=4),
                ThreadRow(id="another-thread", owner_id=OWNER, agent_id=AGENT),
            ]
        )
        await session.flush()
        session.add_all(
            [
                MessageRow(
                    id=f"source-{seq}", thread_id=THREAD, seq=seq, role="user", content="A turn"
                )
                for seq in range(1, 4)
            ]
        )
        session.add(
            MessageRow(
                id="out-of-thread",
                thread_id="another-thread",
                seq=1,
                role="user",
                content="Other chat",
            )
        )
        session.add(
            RoutineRow(
                id=ROUTINE,
                owner_id=OWNER,
                agent_id=AGENT,
                thread_id=THREAD,
                prompt="Routine",
                run_at=WAKE,
                next_run_at=WAKE,
            )
        )
    scripts = ScriptDirectory.from_config(Config("packages/db/alembic.ini"))
    tenancy = scripts.get_revision("0203_users_spaces")
    assert tenancy is not None
    async with db.engine.begin() as conn:
        await conn.run_sync(tenancy.module.backfill)


async def enqueue(
    session: AsyncSession,
    nonce: str,
    *,
    agent: str = AGENT,
    user: str = OWNER,
    trigger: RunTrigger = "user",
    source: str | None = None,
    pin: RunModelPin | None = None,
) -> RunRecord:
    return await create_run(
        session,
        thread_id=THREAD,
        agent_id=agent,
        user_id=user,
        trigger=trigger,
        prompt="Fixture",
        source_message_id=source,
        client_nonce=nonce,
        model_pin=pin,
    )


async def check_superseding(db: Database) -> RunRecord:
    pin = RunModelPin(offering_id="fixture-offering", config_version=2, thinking_level="low")
    async with db.sessions.begin() as session:
        old = await enqueue(session, "send:a", source="source-1")
        reaction = await enqueue(session, "reaction:a", trigger="reaction")
        await enqueue(session, "user:without-source")
        await enqueue(session, "watch:1", trigger="routine")
        await enqueue(session, "other-agent", agent=OTHER, source="source-1")
        newest = await enqueue(session, "send:b", source="source-2", pin=pin)
        assert newest.space_id == SPACE and newest.model_pin == pin
        assert set(
            await supersede_queued(session, thread_id=THREAD, agent_id=AGENT, new_run_id=newest.id)
        ) == {old.id, reaction.id}
        assert (await enqueue(session, "send:b", source="source-2")).id == newest.id
        assert not await supersede_queued(
            session, thread_id=THREAD, agent_id=AGENT, new_run_id=newest.id
        )
        later = await enqueue(session, "send:c", source="source-3")
        assert not await supersede_queued(
            session, thread_id=THREAD, agent_id=AGENT, new_run_id=newest.id
        )
        statuses = {
            row.id: row.status
            for row in (await session.execute(text("SELECT id, status FROM ln_runs")))
        }
        assert {k for k, v in statuses.items() if v == "cancelled"} == {old.id, reaction.id}
        assert statuses[later.id] == "queued"
        events = (
            await session.execute(
                text("""SELECT run_id, seq, kind, payload, space_id
            FROM ln_events WHERE thread_id = :thread ORDER BY seq"""),
                {"thread": THREAD},
            )
        ).all()
        assert [(event.seq, event.kind, event.payload, event.space_id) for event in events] == [
            (1, "run.cancelled", {"reason": "superseded"}, SPACE),
            (2, "run.cancelled", {"reason": "superseded"}, SPACE),
        ]
        assert {event.run_id for event in events} == {old.id, reaction.id}
    return newest


async def check_scope_and_replay(db: Database) -> None:
    for source, user, agent, error_code in (
        ("out-of-thread", OWNER, AGENT, "message_not_found"),
        (None, "nonmember", AGENT, "thread_not_found"),
        ("source-2", OWNER, OTHER, "run_nonce_conflict"),
    ):
        async with db.sessions.begin() as session:
            try:
                await enqueue(session, "send:b", source=source, user=user, agent=agent)
            except LonoraError as error:
                assert error.code == error_code
            else:
                raise AssertionError(f"Expected {error_code}")

    async def retry() -> str:
        async with db.sessions.begin() as session:
            return (await enqueue(session, "racing-request", source="source-1")).id

    assert len(set(await asyncio.gather(retry(), retry()))) == 1


async def check_wakes_and_history(db: Database, run: RunRecord) -> None:
    notifications: asyncio.Queue[str] = asyncio.Queue()
    started: list[str] = []

    def notified(_driver: Any, _pid: int, _channel: str, payload: str) -> None:
        notifications.put_nowait(payload)

    async def run_here(run_id: str, wake_at: datetime | None) -> bool:
        assert wake_at is None
        async with db.engine.connect() as conn:
            assert await conn.scalar(text("SELECT id FROM ln_runs WHERE id = :id"), {"id": run_id})
        started.append(run_id)
        return True

    async with db.sessions() as session, db.engine.connect() as listener:
        driver = (await listener.get_raw_connection()).driver_connection
        assert driver is not None
        await driver.add_listener(RUN_READY_CHANNEL, notified)
        try:
            await start_after_commit(session, run.id, start_local=run_here)
            assert started == [run.id] and notifications.empty()
            await start_after_commit(session, run.id)
            assert await asyncio.wait_for(notifications.get(), 3) == run.id

            async def record_skipped() -> RunRecord | None:
                return await insert_terminal_history_run(
                    session,
                    thread_id=THREAD,
                    agent_id=AGENT,
                    user_id=OWNER,
                    routine_id=ROUTINE,
                    client_nonce="hold:episode",
                    wake_at=WAKE,
                )

            async with session.begin():
                history = await record_skipped()
                assert history is not None
                assert history.status == "cancelled" and history.error_code == "billing_hold"
                assert history.started_at is None and history.finished_at is not None
                assert history.wake_at == WAKE and history.prompt == ""
                assert await record_skipped() is None
                assert await session.scalar(text("SELECT count(*) FROM ln_attempts")) == 0
                assert await session.scalar(text("SELECT count(*) FROM ln_events")) == 2
            await start_after_commit(session, history.id, start_local=run_here)
            assert started == [run.id] and notifications.empty()

            await session.begin()
            rolled_back = await enqueue(session, "rolled-back")
            try:
                await start_after_commit(session, rolled_back.id, start_local=run_here)
            except RuntimeError as err:
                assert str(err) == "Commit the run before waking an executor"
            else:
                raise AssertionError("An uncommitted run was started")
            await session.rollback()
            await start_after_commit(session, rolled_back.id, start_local=run_here)
            assert started == [run.id] and notifications.empty()
        finally:
            await driver.remove_listener(RUN_READY_CHANNEL, notified)


async def main() -> None:
    db = Database.connect(test_settings().database_url)
    try:
        await populate(db)
        queued = await check_superseding(db)
        await check_scope_and_replay(db)
        await check_wakes_and_history(db, queued)
        print("PASS v2 run creation, superseding, scoped replay, history and committed wakes")
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
