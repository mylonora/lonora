"""Round-trip 0203 against v1 data on an isolated PostgreSQL installation."""

import asyncio
from decimal import Decimal
from types import ModuleType

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from check_streaming import test_settings
from lonora_contracts.domain import utcnow
from lonora_contracts.trading import TradeRequest
from lonora_db.client import Database
from lonora_db.schema import AgentRow, OwnerIdentityRow, OwnerProfileRow, OwnerRow, SessionRow
from lonora_db.trading_journal import reserve_operation
from lonora_session.idempotency import stable_id
from lonora_trading.idempotency import trade_fingerprint
from sqlalchemy import select, text

REVISION = "0203_users_spaces"
OWNER = "legacy-owner"
SPACE = stable_id("space", OWNER)
OPERATION = TradeRequest(
    operation_id="legacy-position",
    account_id="simulator",
    action="buy",
    symbol="FIXTURE",
    volume=Decimal("0.10"),
)
FINGERPRINT = trade_fingerprint(OPERATION)


async def seed(db: Database) -> None:
    async with db.sessions() as session, session.begin():
        session.add(OwnerRow(id=OWNER, email="tenant@example.test", password_hash="fixture"))
        await session.flush()
        session.add_all(
            [
                OwnerProfileRow(owner_id=OWNER, name="مالك", reply_language="ar"),
                OwnerIdentityRow(
                    owner_id=OWNER, provider="google", subject="offline-google", created_at=utcnow()
                ),
                SessionRow(
                    owner_id=OWNER,
                    token_hash="legacy-session",
                    csrf_hash="fixture",
                    expires_at=utcnow(),
                ),
                AgentRow(id="legacy-agent", owner_id=OWNER, name="Existing name"),
            ]
        )
        row, created = await reserve_operation(
            session,
            OWNER,
            OPERATION.operation_id,
            OPERATION.account_id,
            FINGERPRINT,
            OPERATION.model_dump(mode="json"),
        )
        assert created
        row.status = "ambiguous"


async def check_backfill(db: Database, migration: ModuleType) -> None:
    async with db.engine.begin() as conn:
        scoped = set(
            await conn.scalars(
                text("SELECT tablename FROM pg_tables WHERE schemaname = current_schema()")
            )
        ) - {
            "ln_gateways",
            "ln_owners",
            "ln_owner_actions_model_retired",
            "ln_owner_actions_trust_retired",
            "ln_settings",
            "ln_shadow_agents_retired",
            "ln_shadow_trades_retired",
            "ln_spaces",
            "ln_space_members",
            "ln_trading_journal_shadow_retired",
            "ln_users",
            "ln_user_identities",
            "lonora_v2_alembic",
        }
        assert scoped == set(migration.SPACE_TABLES), scoped.symmetric_difference(
            migration.SPACE_TABLES
        )
        assert (
            await conn.execute(text("SELECT id, email, name, locale, timezone FROM ln_users"))
        ).one() == (OWNER, "tenant@example.test", "مالك", "ar", "UTC")
        assert (
            await conn.execute(text("SELECT id, kind, owner_user_id FROM ln_spaces"))
        ).one() == (SPACE, "personal", OWNER)
        assert (
            await conn.execute(text("SELECT space_id, user_id, role FROM ln_space_members"))
        ).one() == (SPACE, OWNER, "owner")
        assert (
            await conn.execute(text("SELECT user_id, provider, subject FROM ln_user_identities"))
        ).one() == (OWNER, "google", "offline-google")
        assert (
            await conn.execute(text("SELECT name, space_id FROM ln_agents WHERE id='legacy-agent'"))
        ).one() == ("Existing name", SPACE)
        assert (
            await conn.execute(
                text("SELECT request_hash, space_id, request FROM ln_trading_journal")
            )
        ).one() == (FINGERPRINT, SPACE, OPERATION.model_dump(mode="json"))
        assert (await conn.execute(text("SELECT user_id, space_id FROM ln_sessions"))).one() == (
            OWNER,
            SPACE,
        )
        for table in migration.SPACE_TABLES:
            assert not (
                await conn.execute(text(f"SELECT 1 FROM {table} WHERE space_id IS NULL LIMIT 1"))
            ).first(), table


async def repeat_after_v1_write(db: Database, migration: ModuleType) -> None:
    async with db.sessions() as session, session.begin():
        session.add(AgentRow(id="late-agent", owner_id=OWNER, name="Late v1 write"))
        google = await session.get(OwnerIdentityRow, (OWNER, "google"))
        assert google is not None
        await session.delete(google)
    async with db.engine.begin() as conn:
        assert (
            await conn.execute(text("SELECT space_id FROM ln_agents WHERE id='late-agent'"))
        ).scalar_one() is None
        for _ in range(2):
            await conn.run_sync(migration.backfill)
        assert (
            await conn.execute(text("SELECT id, space_id FROM ln_agents ORDER BY id"))
        ).all() == [("late-agent", SPACE), ("legacy-agent", SPACE)]
        assert (await conn.execute(text("SELECT count(*) FROM ln_users"))).scalar_one() == 1
        assert (await conn.execute(text("SELECT count(*) FROM ln_spaces"))).scalar_one() == 1
        assert (
            await conn.execute(text("SELECT count(*) FROM ln_user_identities"))
        ).scalar_one() == 0


async def check_v1(db: Database) -> None:
    async with db.sessions() as session, session.begin():
        assert (await session.scalars(select(AgentRow.name).order_by(AgentRow.id))).all() == [
            "Late v1 write",
            "Existing name",
        ]
        assert (
            await session.execute(text("SELECT request_hash FROM ln_trading_journal"))
        ).scalar_one() == (FINGERPRINT)
        assert (await session.execute(text("SELECT to_regclass('ln_spaces')"))).scalar_one() is None


async def main() -> None:
    config = Config("packages/db/alembic.ini")
    migration = ScriptDirectory.from_config(config).get_revision(REVISION)
    assert migration is not None
    db = Database.connect(test_settings().database_url)
    try:
        await asyncio.to_thread(command.downgrade, config, "0202_owner_identities")
        await seed(db)
        await db.close()
        await asyncio.to_thread(command.upgrade, config, REVISION)
        await check_backfill(db, migration.module)
        await repeat_after_v1_write(db, migration.module)
        await db.close()
        await asyncio.to_thread(command.downgrade, config, "0202_owner_identities")
        await check_v1(db)
        await db.close()
        await asyncio.to_thread(command.upgrade, config, "head")
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
