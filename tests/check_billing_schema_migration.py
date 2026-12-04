"""Verify the installation ledger's initial state and its guard on a disposable database."""

import asyncio

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from check_streaming import test_settings
from lonora_db.client import Database
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

REVISION = "0210_billing"
PREVIOUS = "0209_autonomy"


async def main() -> None:
    config = Config("packages/db/alembic.ini")
    migration = ScriptDirectory.from_config(config).get_revision(REVISION)
    assert migration is not None
    db = Database.connect(test_settings().database_url)
    try:
        await asyncio.to_thread(command.downgrade, config, PREVIOUS)
        await asyncio.to_thread(command.upgrade, config, REVISION)
        async with db.engine.begin() as conn:
            await conn.run_sync(migration.module.backfill)
            assert (
                await conn.execute(
                    text("SELECT id, balance_micros, held_micros FROM ln_credit_accounts")
                )
            ).all() == [("customer", 0, 0)]
            assert (
                await conn.execute(
                    text("SELECT id, status, current_period_end FROM ln_subscription")
                )
            ).all() == [("customer", "unknown", None)]
            assert (
                await conn.execute(text("SELECT count(*) FROM ln_billing_config"))
            ).scalar_one() == 0
            assert (
                await conn.execute(text("SELECT count(*) FROM ln_credit_entries"))
            ).scalar_one() == 0

            await conn.execute(
                text(
                    """INSERT INTO ln_credit_entries (id, source, amount_micros, pending, call_id)
                    VALUES ('call', 'call:fixture', -100, true, 'fixture'),
                           ('purchase', 'purchase:fixture', 100, false, NULL)"""
                )
            )
            # One reservation may settle. Its record and the payment credit stay final.
            await conn.execute(
                text(
                    "UPDATE ln_credit_entries SET pending=false, amount_micros=-60 WHERE id='call'"
                )
            )
            for statement in (
                "UPDATE ln_credit_entries SET amount_micros=-30 WHERE id='call'",
                "UPDATE ln_credit_entries SET amount_micros=200 WHERE id='purchase'",
                "DELETE FROM ln_credit_entries WHERE id='call'",
            ):
                with pytest.raises(DBAPIError, match=r"is final|never deleted"):
                    async with conn.begin_nested():
                        await conn.execute(text(statement))
        await db.close()
        await asyncio.to_thread(command.downgrade, config, PREVIOUS)
        await asyncio.to_thread(command.upgrade, config, "head")
        async with db.engine.connect() as conn:
            assert (
                await conn.execute(text("SELECT count(*) FROM ln_credit_entries"))
            ).scalar_one() == 0
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
