"""The owner's own close and close-all, and the thread-less attest (10 §3.8, §5.3; T-O, T-R7).

Scripted broker only; no live orders. Run on a fresh disposable *_test database.
"""

import asyncio
from decimal import Decimal
from typing import cast
from uuid import uuid4

from alembic.config import Config
from alembic.script import ScriptDirectory
from check_trading import ScriptedBroker, ScriptedManager, database
from lonora_adapters.brokers.base import BrokerManager
from lonora_contracts.account import Position
from lonora_contracts.trading import OperationResolution, TradeRequest, TradeResult, TradingLimits
from lonora_core.user_error import LonoraError
from lonora_db.broker_sessions import BrokerSessionRepository
from lonora_db.schema import OwnerRow, TradingJournalRow
from lonora_trading.execution import ExecutionService
from lonora_trading.limits import owned_space, save_limits
from lonora_trading.owner_close import OwnerTradingContext, close_all, close_position
from lonora_trading.owner_controls import attest_operation
from sqlalchemy import text


def position(identifier: str, symbol: str = "FIXTURE") -> Position:
    return Position(
        id=identifier, symbol=symbol, side="buy", volume=Decimal("0.1"), open_price=Decimal(100)
    )


async def checks() -> None:
    db = database()
    broker = ScriptedBroker()
    manager = cast(BrokerManager, ScriptedManager(broker))
    service = ExecutionService(db, manager)
    async with db.sessions() as session, session.begin():
        owner = OwnerRow(email="close@example.test", password_hash="not-a-fixture-login")
        session.add(owner)
        await session.flush()
        account = await BrokerSessionRepository().create(
            session,
            owner.id,
            {"provider": "simulation", "account_id": "close-fixture", "enabled": True},
        )
        owner_id, account_id = owner.id, account.id
    tenancy = ScriptDirectory.from_config(Config("packages/db/alembic.ini")).get_revision(
        "0203_users_spaces"
    )
    assert tenancy is not None
    async with db.engine.begin() as connection:
        await connection.run_sync(tenancy.module.backfill)
    async with db.sessions() as session:
        space_id = await owned_space(session, owner_id, account_id)

    sends: list[TradeRequest] = []

    async def send(order: TradeRequest) -> TradeResult:
        sends.append(order)
        return await service.execute(owner_id, order, origin="owner_manual")

    ctx = OwnerTradingContext(db, manager, owner_id, space_id, send)

    # T-O6: the owner's close is never held by the owner's limits on agents.
    async with db.sessions() as session, session.begin():
        limits = TradingLimits(allowed_symbols=["EURUSD"], max_daily_loss=Decimal("0.01"))
        await save_limits(session, space_id, account_id, owner_id, limits)

    # T-O1: one door call, owner_manual, a journal row and no effect row.
    broker.scripted_positions = [position("p1")]
    nonce = str(uuid4())
    result = await close_position(ctx, account_id, "p1", nonce)
    assert result.status == "confirmed" and broker.sent == 1, result
    assert sends[-1].action == "close_position" and sends[-1].volume is None
    async with db.sessions() as session:
        row = await session.get(TradingJournalRow, result.operation_id)
        effects = await session.scalar(text("SELECT count(*) FROM ln_external_effects"))
    assert row is not None and row.result["details"]["execution"]["origin"] == "owner_manual"
    assert effects == 0

    # T-O2: the same nonce again answers from the journal; nothing reaches the broker.
    again = await close_position(ctx, account_id, "p1", nonce)
    assert again == result and broker.sent == 1 and len(sends) == 1

    # T-O3: an uncertain close stays uncertain and is never resent by a repeat.
    broker.scripted_positions = [position("p2", "UNCERTAIN")]
    broker.mode = "unexpected"
    nonce = str(uuid4())
    unknown = await close_position(ctx, account_id, "p2", nonce)
    assert unknown.status == "ambiguous", unknown
    broker.mode = "confirmed"
    repeat = await close_position(ctx, account_id, "p2", nonce)
    assert repeat.status == "ambiguous" and broker.sent == 2, repeat

    # T-R7: the owner settles it from the trading screen; a member cannot reach it.
    async with db.sessions() as session, session.begin():
        attested = await attest_operation(
            session,
            owner_id,
            unknown.operation_id,
            OperationResolution(outcome="executed"),
            {"kind": "user", "user_id": owner_id, "via": "trading_screen"},
        )
    assert attested.status == "resolved", attested.status

    # T-O4: a position already gone is reported without a journal row.
    broker.scripted_positions = []
    gone = await close_position(ctx, account_id, "p404", str(uuid4()))
    assert (gone.status, gone.code) == ("failed", "position_not_found"), gone
    async with db.sessions() as session:
        assert await session.get(TradingJournalRow, gone.operation_id) is None
    assert broker.sent == 2

    # T-O5: close-all freezes its set at the first call and honors the symbol filter.
    broker.scripted_positions = [position("a1"), position("a2"), position("b1", "OTHER")]
    nonce = str(uuid4())
    first = await close_all(ctx, account_id, "FIXTURE", nonce)
    assert [r.status for r in first["results"]] == ["confirmed", "confirmed"], first
    broker.scripted_positions.append(position("a3"))
    repeat_set = await close_all(ctx, account_id, "FIXTURE", nonce)
    assert repeat_set == first and broker.sent == 4, repeat_set
    # One refused ticket never holds back the next.
    broker.scripted_positions = [position("c1"), position("c2")]
    service_execute = service.execute

    async def refuse_first(owner: str, order: TradeRequest, **kwargs: object) -> TradeResult:
        if order.position_id == "c1":
            raise LonoraError("broker_unavailable", 503)
        return await service_execute(owner, order, **kwargs)  # type: ignore[arg-type]

    service.execute = refuse_first  # type: ignore[method-assign]
    mixed = await close_all(ctx, account_id, None, str(uuid4()))
    service.execute = service_execute  # type: ignore[method-assign]
    assert [(r.status, r.code) for r in mixed["results"]] == [
        ("failed", "broker_unavailable"),
        ("confirmed", None),
    ], mixed
    assert mixed["results"][0].details["send_state"] == "not_sent"

    # T-O8: a member of the space and another owner's account are refused.
    async with db.sessions() as session, session.begin():
        await session.execute(
            text("""INSERT INTO ln_users (id, email, name, created_at)
                VALUES ('member', 'close-member@example.test', 'Member', now())""")
        )
        await session.execute(
            text("""INSERT INTO ln_space_members (space_id, user_id, role)
                VALUES (:space, 'member', 'member')"""),
            {"space": space_id},
        )
    async with db.sessions() as session:
        for user, code, status in (
            ("member", "space_owner_required", 403),
            ("stranger", "broker_sessions_not_found", 404),
        ):
            try:
                if user == "stranger":
                    await BrokerSessionRepository().get(session, user, account_id)
                else:
                    await owned_space(session, user, account_id)
                raise AssertionError(user + " reached the owner's close")
            except LonoraError as error:
                assert (error.code, error.status) == (code, status), error
    print("PASS owner close: T-O1 to T-O6, T-O8, T-R7")


if __name__ == "__main__":
    asyncio.run(checks())
