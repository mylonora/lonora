"""Preserve populated v1 records across every v2 schema expansion on disposable PostgreSQL."""

import asyncio
from typing import Any

from alembic import command
from alembic.config import Config
from check_streaming import test_settings
from check_tenancy_migration import OPERATION, OWNER, SPACE, seed
from lonora_contracts.domain import utcnow
from lonora_db.client import Database
from lonora_db.schema import BoardRow, PushDeviceRow, SecretRow, TicketRow, TradingJournalRow
from lonora_trading.idempotency import trade_fingerprint
from sqlalchemy import text

LEGACY = "0202_owner_identities"
EXPANDED = "0212_push"
TABLE_KEYS = {
    "ln_owners": "id",
    "ln_agents": "id",
    "ln_owner_identities": "provider",
    "ln_sessions": "token_hash",
    "ln_push_devices": "id",
    "ln_boards": "id",
    "ln_tickets": "id",
    "ln_secrets": "id",
    "ln_trading_journal": "operation_id",
}


async def populate(db: Database) -> None:
    await seed(db)
    async with db.sessions() as session, session.begin():
        session.add_all(
            [
                BoardRow(id="board-a", owner_id=OWNER, payload={"name": "First board"}),
                BoardRow(id="board-b", owner_id=OWNER, payload={"name": "Another board"}),
                TicketRow(id="ticket", owner_id=OWNER, payload={"title": "Keep this ticket"}),
                SecretRow(
                    owner_id=OWNER, scope="workspace", name="SAMPLE", ciphertext="sealed-test-v1"
                ),
                PushDeviceRow(
                    owner_id=OWNER,
                    device_id="fixture-device",
                    session_hash="legacy-session",
                    platform="android",
                    token_hash="fixture-token",
                    token_ciphertext="sealed-fixture-token",
                ),
            ]
        )
        for status in ("reserved", "submitted"):
            request = OPERATION.model_copy(update={"operation_id": status})
            session.add(
                TradingJournalRow(
                    owner_id=OWNER,
                    account_id=request.account_id,
                    operation_id=request.operation_id,
                    request_hash=trade_fingerprint(request),
                    request=request.model_dump(mode="json"),
                    status=status,
                    submitted_at=utcnow() if status == "submitted" else None,
                )
            )


async def snapshot(db: Database) -> dict[str, list[Any]]:
    async with db.engine.connect() as conn:
        return {
            table: list(
                await conn.scalars(text(f"SELECT to_jsonb(t) FROM {table} AS t ORDER BY {key}"))
            )
            for table, key in TABLE_KEYS.items()
        }


async def verify_expanded(db: Database, legacy: dict[str, list[Any]]) -> None:
    expanded = await snapshot(db)
    for table, old_rows in legacy.items():
        new_rows = expanded[table]
        assert len(new_rows) == len(old_rows), table
        for old, new in zip(old_rows, new_rows, strict=True):
            assert all(new[field] == value for field, value in old.items()), table
    assert {row["status"] for row in expanded["ln_trading_journal"]} == {
        "reserved",
        "submitted",
        "ambiguous",
    }
    assert {row["space_id"] for row in expanded["ln_trading_journal"]} == {SPACE}
    async with db.engine.connect() as conn:
        assert (await conn.execute(text("SELECT agent_id, state FROM ln_computers"))).all() == [
            ("legacy-agent", "stopped")
        ]
        assert (
            await conn.execute(text("SELECT agent_id, revision FROM ln_agent_homes"))
        ).all() == [("legacy-agent", "empty")]
        assert (await conn.execute(text("SELECT kind, cipher_version FROM ln_secrets"))).one() == (
            "command_variable",
            1,
        )
        assert (
            await conn.execute(text("SELECT provider, platform, user_id FROM ln_push_devices"))
        ).one() == ("expo", "android", OWNER)
        assert (
            await conn.execute(
                text("SELECT space_id, user_id, finish, help, takeover FROM ln_notification_prefs")
            )
        ).one() == (SPACE, OWNER, True, True, True)


async def main() -> None:
    config = Config("packages/db/alembic.ini")
    db = Database.connect(test_settings().database_url)
    try:
        await asyncio.to_thread(command.downgrade, config, LEGACY)
        await populate(db)
        original = await snapshot(db)
        await db.close()
        for _ in range(2):
            await asyncio.to_thread(command.upgrade, config, EXPANDED)
            await verify_expanded(db, original)
            await db.close()
            # Run every downgrade separately to exercise each intermediate revision.
            for _ in range(10):
                await asyncio.to_thread(command.downgrade, config, "-1")
            assert await snapshot(db) == original
            await db.close()
        await asyncio.to_thread(command.upgrade, config, "head")
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
