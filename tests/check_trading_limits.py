"""The owner's trading limits at the door (10 §7.5, T-L1–T-L8).

Scripted broker only; no live orders. Run on a fresh disposable *_test database.
"""

import asyncio
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, cast
from uuid import uuid4

from alembic.config import Config
from alembic.script import ScriptDirectory
from check_trading import ScriptedBroker, ScriptedManager, database
from lonora_adapters.brokers.base import BrokerManager
from lonora_agent.tools.builtin.trading import trading_tools
from lonora_agent.tools.builtin.trading.errors import limit_message
from lonora_agent.tools.builtin.trading.orders import order_card
from lonora_contracts.account import AccountState, Order, Position
from lonora_contracts.domain import new_id, utcnow
from lonora_contracts.runs import Lease
from lonora_contracts.trading import ApprovalFacts, TradeRequest, TradingLimits
from lonora_core.user_error import LonoraError
from lonora_db.broker_sessions import BrokerSessionRepository
from lonora_db.schema import (
    AgentRow,
    ClosedTradeRow,
    OwnerRow,
    RunRow,
    ThreadRow,
    TradingJournalRow,
)
from lonora_tools.context import ToolContext
from lonora_trading.execution import ExecutionService
from lonora_trading.limits import agent_limits, limits_space, save_limits
from lonora_trading.manual_activity import material_state
from sqlalchemy import text


class LimitBroker(ScriptedBroker):
    def __init__(self) -> None:
        super().__init__()
        self.pending: list[Order] = []
        self.equity = Decimal(1000)

    async def orders(self) -> list[Order]:
        return self.pending

    async def account(self) -> AccountState:
        state = await super().account()
        return state.model_copy(update={"equity": self.equity})


async def checks() -> None:
    db = database()
    broker = LimitBroker()
    manager = cast(BrokerManager, ScriptedManager(broker))
    service = ExecutionService(db, manager)
    async with db.sessions() as session, session.begin():
        owner = OwnerRow(email="limits@example.test", password_hash="not-a-fixture-login")
        session.add(owner)
        await session.flush()
        account = await BrokerSessionRepository().create(
            session,
            owner.id,
            {"provider": "simulation", "account_id": "limits-fixture", "enabled": True},
        )
        agent = AgentRow(owner_id=owner.id, name="Limits")
        session.add(agent)
        await session.flush()
        thread = ThreadRow(owner_id=owner.id, agent_id=agent.id)
        session.add(thread)
        await session.flush()
        run = RunRow(
            thread_id=thread.id,
            agent_id=agent.id,
            status="running",
            lease_owner="limits",
            lease_fence=1,
            lease_expires_at=utcnow() + timedelta(minutes=5),
        )
        session.add(run)
        await session.flush()
        owner_id, account_id = owner.id, account.id
        agent_id, thread_id = agent.id, thread.id
        lease = Lease(run_id=run.id, owner="limits", fence=1)
    tenancy = ScriptDirectory.from_config(Config("packages/db/alembic.ini")).get_revision(
        "0203_users_spaces"
    )
    assert tenancy is not None
    async with db.engine.begin() as connection:
        await connection.run_sync(tenancy.module.backfill)
    broker.account_id = account_id

    async def limit(**values: object) -> None:
        async with db.sessions() as session, session.begin():
            space = await limits_space(session, owner_id, account_id)
            await save_limits(
                session, space, account_id, owner_id, TradingLimits.model_validate(values)
            )

    def buy(volume: str = "0.1", action: str = "buy") -> TradeRequest:
        return TradeRequest(
            account_id=account_id,
            operation_id="limits-" + uuid4().hex,
            action=action,  # type: ignore[arg-type]
            symbol="FIXTURE",
            volume=Decimal(volume),
            price=Decimal("90") if action == "buy_limit" else None,
        )

    async def agent_send(request: TradeRequest, **kwargs: object):
        return await service.execute(
            owner_id,
            request,
            lease,
            approval=ApprovalFacts(source="rule"),
            effect_key="effect-" + request.operation_id,
            **kwargs,  # type: ignore[arg-type]
        )

    # T-L6: with no limit the order goes; a limit saved afterwards binds the next send.
    assert (await agent_send(buy("0.5"))).status == "confirmed"
    await limit(max_lots_per_order="0.3")

    # T-L1 / T-L8: an always-allow rule still hits the limit; nothing is sent, the row
    # ends failed with the not-sent code and keeps the evidence.
    sent = broker.sent
    request = buy("0.5")
    result = await agent_send(request)
    assert (result.status, result.code) == ("failed", "trading_limit_order_lots"), result
    assert broker.sent == sent
    async with db.sessions() as session:
        row = await session.get(TradingJournalRow, request.operation_id)
    assert row is not None and row.status == "failed"
    assert row.result["details"]["send_state"] == "not_sent"
    block = row.result["details"]["limit_block"]
    assert block == {"code": "trading_limit_order_lots", "max": "0.3", "volume": "0.5"}, block
    assert limit_message(result.model_dump(mode="json")) == (
        "Nothing was sent. The user's limit for this account is 0.3 lots per order; this "
        "order was 0.5. Only the user can change this limit, in the app."
    )

    # The card says which limits still apply.
    none = cast(Any, None)
    context = ToolContext(
        db, owner_id, agent_id, thread_id, lease, manager, service, none, none, Path("/tmp")
    )
    order = {"account_id": account_id, "symbol": "FIXTURE", "action": "buy", "volume": "0.5"}
    card = await order_card(context.for_call("effect-card"), order)
    assert "Limits still apply when you allow this: 0.3 lots per order" in card.lines, card

    # T-L5: the owner's own order above the limit is not limited.
    assert (await service.execute(owner_id, buy("0.5"))).status == "confirmed"

    # T-L2: closing a position on a symbol the limit does not allow still works.
    await limit(max_lots_per_order=None, allowed_symbols=["EURUSD"])
    refused = await agent_send(buy())
    assert refused.code == "trading_limit_symbol", refused
    assert "only these symbols: EURUSD." in (limit_message(refused.model_dump(mode="json")) or "")
    position = Position(
        id="limits-position",
        symbol="FIXTURE",
        side="buy",
        volume=Decimal("0.1"),
        open_price=Decimal("100"),
    )
    broker.scripted_positions = [position]
    close = TradeRequest(
        account_id=account_id,
        operation_id="limits-close-" + uuid4().hex,
        action="close_position",
        symbol="FIXTURE",
        position_id=position.id,
    )
    closed = await agent_send(close, expected_target=material_state(position))
    assert closed.status == "confirmed", closed

    # T-L3: open lots count positions and pending orders.
    broker.pending = [
        Order(
            id="pending",
            symbol="FIXTURE",
            side="buy_limit",
            volume=Decimal("0.5"),
            price=Decimal(90),
        )
    ]
    await limit(allowed_symbols=None, max_open_lots="0.6")
    refused = await agent_send(buy("0.1", "buy_limit"))
    assert refused.code == "trading_limit_open_lots", refused
    assert "this order would make 0.7." in (limit_message(refused.model_dump(mode="json")) or "")

    # T-L4: today's loss counts realized trades and the floating P&L.
    broker.pending, broker.scripted_positions = [], []
    async with db.sessions() as session, session.begin():
        session.add(
            ClosedTradeRow(
                id=new_id(),
                owner_id=owner_id,
                account_id=account_id,
                position_id="closed-today",
                closing_deal_id="deal",
                symbol="FIXTURE",
                side="buy",
                currency="USD",
                realized_pnl=Decimal(-30),
                closed_at=utcnow(),
                deals=[],
            )
        )
    broker.equity = Decimal(980)
    await limit(max_open_lots=None, max_daily_loss="60")
    assert (await agent_send(buy())).status == "confirmed"
    await limit(max_daily_loss="50")
    refused = await agent_send(buy())
    assert refused.code == "trading_limit_daily_loss", refused
    assert "Today's loss on this account (50 USD)" in (
        limit_message(refused.model_dump(mode="json")) or ""
    )
    async with db.sessions() as session:
        shown = await agent_limits(session, owner_id, account_id, await broker.account())
    assert shown is not None and shown["daily_loss_used"] == "50", shown

    # T-L7: no agent tool writes limits.
    assert not [tool.name for tool in trading_tools() if "limit" in tool.name]

    # A member of the space cannot change its limits.
    async with db.sessions() as session, session.begin():
        await session.execute(
            text("""INSERT INTO ln_users (id, email, name, created_at)
                VALUES ('member', 'member@example.test', 'Member', now())""")
        )
        await session.execute(
            text("""INSERT INTO ln_space_members (space_id, user_id, role)
                SELECT space_id, 'member', 'member' FROM ln_broker_sessions WHERE id = :id"""),
            {"id": account_id},
        )
    async with db.sessions() as session:
        try:
            await limits_space(session, "member", account_id)
            raise AssertionError("A member reached the limits")
        except LonoraError as error:
            assert (error.code, error.status) == ("space_owner_required", 403)
    print("PASS trading limits: T-L1 to T-L8, member refused")


if __name__ == "__main__":
    asyncio.run(checks())
