"""Round-trip 0204 and check v1 run and event backfills on disposable PostgreSQL."""

import asyncio
from types import ModuleType
from typing import Any

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from check_streaming import test_settings
from check_tenancy_migration import OWNER, seed
from lonora_db.client import Database
from lonora_db.schema import EventRow, MessageRow, RunRow, SteeringRow, ThreadRow
from sqlalchemy import text

REVISION = "0204_run_orchestration"
PREVIOUS = "0203_users_spaces"
THREAD = "legacy-thread"
RUN = "legacy-run"
MESSAGE = "legacy-message"


async def seed_runs(db: Database) -> None:
    await seed(db)
    async with db.sessions() as session, session.begin():
        session.add(ThreadRow(id=THREAD, owner_id=OWNER, agent_id="legacy-agent"))
        await session.flush()
        session.add(MessageRow(id=MESSAGE, thread_id=THREAD, seq=1, role="user", content="Legacy"))
        session.add_all(
            [
                RunRow(
                    id=RUN,
                    thread_id=THREAD,
                    agent_id="legacy-agent",
                    input_seq=1,
                    execution_state={
                        "environment": {"retry": {"not_before": "2026-12-05T00:00:00+00:00"}}
                    },
                ),
                RunRow(id="other-run", thread_id=THREAD, agent_id="legacy-agent"),
            ]
        )
        await session.flush()
        session.add_all(
            [
                SteeringRow(id="first", run_id=RUN, message_id=MESSAGE, consumed=True),
                SteeringRow(id="duplicate", run_id="other-run", message_id=MESSAGE, consumed=False),
                EventRow(owner_id=OWNER, thread_id=THREAD, kind="first"),
                EventRow(owner_id=OWNER, kind="global"),
                EventRow(owner_id=OWNER, thread_id=THREAD, kind="second"),
            ]
        )


async def check_backfill(db: Database, tenancy: ModuleType, migration: ModuleType) -> None:
    async with db.engine.begin() as conn:
        assert (
            await conn.execute(
                text(
                    """SELECT source_message_id, wake_at::text, runtime_checkpoint, error_code
                    FROM ln_runs WHERE id = :id"""
                ),
                {"id": RUN},
            )
        ).one() == (MESSAGE, "2026-12-05 00:00:00+00", None, None)
        assert (
            await conn.execute(text("SELECT kind, seq, transient FROM ln_events ORDER BY cursor"))
        ).all() == [("first", 1, False), ("global", None, False), ("second", 2, False)]
        # Old launches keep using the old columns and can add events until the drain.
        await conn.execute(
            text(
                """INSERT INTO ln_events (owner_id, thread_id, kind, payload, created_at)
                   VALUES (:owner, :thread, 'late', '{}', now())"""
            ),
            {"owner": OWNER, "thread": THREAD},
        )
        # Runs made by v1 after the tenancy migration can acquire a user at drain time.
        await conn.run_sync(tenancy.backfill)
        for _ in range(2):
            await conn.run_sync(migration.backfill)
        assert (
            await conn.execute(text("SELECT seq FROM ln_events WHERE kind='late'"))
        ).scalar_one() == 3
        assert (await conn.execute(text("SELECT next_event_seq FROM ln_threads"))).scalar_one() == 4
        assert (
            await conn.execute(text("SELECT id, agent_id, user_id FROM ln_steering ORDER BY id"))
        ).all() == [("duplicate", None, None), ("first", "legacy-agent", OWNER)]


async def check_signal(db: Database) -> None:
    notifications: asyncio.Queue[str] = asyncio.Queue()
    topic = f"run_lease:{RUN}"

    def received(_connection: Any, _pid: int, _topic: str, message: str) -> None:
        notifications.put_nowait(message)

    async with db.engine.connect() as con:
        driver = (await con.get_raw_connection()).driver_connection
        assert driver is not None
        await driver.add_listener(topic, received)
        try:
            async with db.engine.begin() as writer:
                await writer.execute(
                    text("UPDATE ln_runs SET prompt = 'new prompt' WHERE id = :id"), {"id": RUN}
                )
                await writer.execute(
                    text("UPDATE ln_runs SET status = 'running' WHERE id = :id"), {"id": RUN}
                )
            assert await asyncio.wait_for(notifications.get(), 5) == "running"
            assert notifications.empty()
        finally:
            await driver.remove_listener(topic, received)


async def main() -> None:
    config = Config("packages/db/alembic.ini")
    scripts = ScriptDirectory.from_config(config)
    tenancy = scripts.get_revision(PREVIOUS)
    migration = scripts.get_revision(REVISION)
    assert tenancy is not None and migration is not None
    db = Database.connect(test_settings().database_url)
    try:
        await asyncio.to_thread(command.downgrade, config, PREVIOUS)
        await seed_runs(db)
        await db.close()
        await asyncio.to_thread(command.upgrade, config, REVISION)
        await check_backfill(db, tenancy.module, migration.module)
        await check_signal(db)
        await db.close()
        await asyncio.to_thread(command.downgrade, config, PREVIOUS)
        async with db.engine.connect() as conn:
            assert (await conn.execute(text("SELECT count(*) FROM ln_events"))).scalar_one() == 4
            assert (
                await conn.execute(text("SELECT to_regclass('ln_attempts')"))
            ).scalar_one() is None
        await db.close()
        await asyncio.to_thread(command.upgrade, config, "head")
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
