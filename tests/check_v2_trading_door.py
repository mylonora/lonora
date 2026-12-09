"""The door on the v2 path (10 §3.4–3.7): origin, gate-decided sends, drift and stale target.

Scripted broker only; no live orders. Run on a fresh disposable *_test database.
"""

import asyncio
import json
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, cast
from uuid import uuid4

from check_trading import ScriptedBroker, ScriptedManager, database
from lonora_adapters.brokers.base import BrokerManager
from lonora_agent.runtime.port import ClaimedEffect, ToolRoute
from lonora_agent.tools.builtin.trading import CONNECTOR, TradingDispatch, trading_tools
from lonora_contracts.account import Position
from lonora_contracts.domain import utcnow
from lonora_contracts.runs import Lease
from lonora_contracts.trading import ApprovalFacts, TradeAnnotation, TradeRequest, target_key
from lonora_core.user_error import LonoraError
from lonora_db.broker_sessions import BrokerSessionRepository
from lonora_db.schema import AgentRow, OwnerRow, RunRow, ThreadRow, TradingJournalRow
from lonora_tools.context import ToolContext
from lonora_trading.execution import ExecutionService
from lonora_trading.manual_activity import material_state


async def checks() -> None:
    db = database()
    broker = ScriptedBroker()
    manager = cast(BrokerManager, ScriptedManager(broker))
    service = ExecutionService(db, manager)
    async with db.sessions() as session, session.begin():
        owner = OwnerRow(email="v2-door@example.test", password_hash="not-a-fixture-login")
        session.add(owner)
        await session.flush()
        account = await BrokerSessionRepository().create(
            session,
            owner.id,
            {"provider": "simulation", "account_id": "v2-door-fixture", "enabled": True},
        )
        # No trading permission, mode or grant: on v2 the gate alone decided.
        agent = AgentRow(owner_id=owner.id, name="Door")
        session.add(agent)
        await session.flush()
        thread = ThreadRow(owner_id=owner.id, agent_id=agent.id)
        session.add(thread)
        await session.flush()
        run = RunRow(
            thread_id=thread.id,
            agent_id=agent.id,
            status="running",
            lease_owner="v2-door",
            lease_fence=1,
            lease_expires_at=utcnow() + timedelta(minutes=5),
        )
        session.add(run)
        await session.flush()
        owner_id, account_id, agent_id, thread_id = owner.id, account.id, agent.id, thread.id
        lease = Lease(run_id=run.id, owner="v2-door", fence=1)
    broker.account_id = account_id

    def buy(symbol: str = "FIXTURE") -> TradeRequest:
        return TradeRequest(
            account_id=account_id,
            operation_id="v2-door-" + uuid4().hex,
            action="buy",
            symbol=symbol,
            volume=Decimal("0.1"),
        )

    async def journal(operation_id: str) -> TradingJournalRow | None:
        async with db.sessions() as session:
            return await session.get(TradingJournalRow, operation_id)

    # T-D15: an origin that contradicts the lease is refused before the journal.
    for lease_given, origin in ((None, "agent"), (lease, "owner_manual")):
        request = buy()
        try:
            await service.execute(owner_id, request, lease_given, origin=origin)  # type: ignore[arg-type]
            raise AssertionError("A contradictory origin reached the door")
        except LonoraError as error:
            assert error.code == "execution_origin_invalid"
        assert await journal(request.operation_id) is None

    # A gate-decided agent send needs no v1 permission and records how it was allowed.
    sent = broker.sent
    request = buy()
    result = await service.execute(
        owner_id,
        request,
        lease,
        approval=ApprovalFacts(source="rule"),
        effect_key="effect-1",
        origin="agent",
    )
    assert result.status == "confirmed" and broker.sent == sent + 1, result
    execution = (await journal(request.operation_id)).result["details"]["execution"]  # type: ignore[union-attr]
    assert execution["origin"] == "agent" and execution["run_id"] == lease.run_id
    assert (execution["effect_key"], execution["approval_source"]) == ("effect-1", "rule")

    # The owner's own order defaults to owner_manual without a lease.
    request = buy()
    result = await service.execute(owner_id, request)
    owner_row = await journal(request.operation_id)
    assert owner_row is not None and result.status == "confirmed"
    assert owner_row.result["details"]["execution"]["origin"] == "owner_manual"

    # A person approved at a quote the market has left: nothing is sent.
    sent = broker.sent
    request = buy()
    result = await service.execute(
        owner_id,
        request,
        lease,
        approval=ApprovalFacts(source="person", reference_quote={"bid": "90", "ask": "90.01"}),
        annotation=TradeAnnotation(tolerance=Decimal("1")),
        effect_key="effect-2",
    )
    assert (result.status, result.code) == ("failed", "approval_price_drifted"), result
    assert broker.sent == sent
    # Inside the tolerance it is sent.
    within = await service.execute(
        owner_id,
        buy(),
        lease,
        approval=ApprovalFacts(source="person", reference_quote={"bid": "99.5", "ask": "99.51"}),
        annotation=TradeAnnotation(tolerance=Decimal("1")),
        effect_key="effect-3",
    )
    assert within.status == "confirmed", within

    # Stale target: the ticket changed since the person approved it.
    position = Position(
        id="v2-door-position",
        symbol="FIXTURE",
        side="buy",
        volume=Decimal("0.1"),
        open_price=Decimal("10"),
    )
    broker.scripted_positions = [position]
    close = TradeRequest(
        account_id=account_id,
        operation_id="v2-door-close-" + uuid4().hex,
        action="close_position",
        symbol="FIXTURE",
        position_id=position.id,
    )
    approved = material_state(position.model_copy(update={"volume": Decimal("0.2")}))
    sent = broker.sent
    result = await service.execute(
        owner_id,
        close,
        lease,
        expected_target=material_state(position),
        approval=ApprovalFacts(source="person", approved_targets={target_key(close): approved}),
        effect_key="effect-4",
    )
    assert (result.status, result.code) == ("failed", "broker_state_changed"), result
    assert broker.sent == sent

    # The connector's own path: a claimed effect sends; the card captured the quote.
    none = cast(Any, None)
    context = ToolContext(
        db, owner_id, agent_id, thread_id, lease, manager, service, none, none, Path("/tmp")
    )
    dispatch = TradingDispatch(context.for_call)
    definition = next(tool for tool in trading_tools() if tool.name == "trade_execute")
    args = {"account_id": account_id, "symbol": "fixture", "action": "buy", "volume": "0.1"}
    card = await dispatch.summarize(definition, args, "effect-5")
    assert card is not None and card.title.startswith("Allow trade: buy 0.1 FIXTURE"), card
    assert card.facts == {"reference_quote": {"bid": "100", "ask": "100.01"}}, card
    # A new order's facts head the card; its lines are then only the agent's own words.
    assert card.order is not None and card.lines == (), card
    assert (card.order.symbol, card.order.side, card.order.order_type) == (
        "FIXTURE",
        "buy",
        "market",
    )
    assert (card.order.volume, card.order.simulation) == (Decimal("0.1"), True), card
    explained = await dispatch.summarize(definition, {**args, "reason": "Breakout"}, "effect-5")
    assert explained is not None and explained.lines == ("Breakout",), explained
    route = ToolRoute(CONNECTOR, effect=ClaimedEffect("effect-5", "person", card.facts))

    async def no_update(_: Any) -> None:
        return None

    answer = await dispatch("trade_execute", args, "call-5", route, no_update)
    body = json.loads(answer.content[0].text)  # type: ignore[union-attr]
    assert body["status"] == "confirmed", body
    # Too small for the contract: refused with the contract's limits, nothing sent.
    sent = broker.sent
    small = await dispatch("trade_execute", {**args, "volume": "0.05"}, "call-6", route, no_update)
    body = json.loads(small.content[0].text)  # type: ignore[union-attr]
    assert small.is_error and body["error"] == "volume_out_of_range", body
    assert "Nothing was sent." in body["hint"] and broker.sent == sent
    print("PASS v2 trading door")


if __name__ == "__main__":
    asyncio.run(checks())
