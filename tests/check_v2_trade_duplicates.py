"""Duplicate prevention on the v2 trading path (10 §8.5, T-U1–T-U6).

Scripted broker only; no live orders. Run on a fresh disposable *_test database.
"""

import asyncio
import contextlib
import json
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

from check_streaming import test_settings
from check_tenancy_migration import OWNER
from check_trading import ScriptedBroker, ScriptedManager
from check_v2_run_creation import AGENT, THREAD, enqueue, populate
from lonora_adapters.brokers.base import BrokerManager
from lonora_agent.approvals.effects import ApprovalSource
from lonora_agent.engine.tools import AgentToolResult, ToolArgs
from lonora_agent.runs.claim import claim_run
from lonora_agent.runs.tool_execution import EffectLedger, execute_tool
from lonora_agent.runtime.port import ClaimedEffect, ToolOutcome, ToolRoute
from lonora_agent.tools.builtin.trading import CONNECTOR, TradingDispatch, trading_tools
from lonora_contracts.account import Position
from lonora_contracts.agent_runtime import ConnectorTool
from lonora_db.broker_sessions import BrokerSessionRepository
from lonora_db.client import Database
from lonora_tools.context import ToolContext
from lonora_trading.execution import ExecutionService
from sqlalchemy import text

ROUTE = ToolRoute(CONNECTOR)


async def rule(_tool: ConnectorTool, _args: ToolArgs) -> ApprovalSource:
    return "rule"


async def nothing() -> None:
    return None


async def ignore(_value: object) -> None:
    return None


def body(outcome: AgentToolResult | ToolOutcome) -> dict[str, Any]:
    result = outcome.result if isinstance(outcome, ToolOutcome) else outcome
    return json.loads(result.content[0].text)  # type: ignore[union-attr]


async def checks(db: Database) -> None:
    await populate(db)
    broker = ScriptedBroker()
    manager = cast(BrokerManager, ScriptedManager(broker))
    service = ExecutionService(db, manager)
    async with db.sessions() as session, session.begin():
        account = await BrokerSessionRepository().create(
            session, OWNER, {"provider": "simulation", "account_id": "dup-fixture", "enabled": True}
        )
        account_id = account.id
        run = await enqueue(session, "trade-duplicates")
    broker.account_id = account_id
    claim = await claim_run(db, run.id, "worker-duplicates")
    assert claim is not None
    none = cast(Any, None)
    context = ToolContext(
        db, OWNER, AGENT, THREAD, claim.lease, manager, service, none, none, Path("/tmp")
    )
    dispatch = TradingDispatch(context.for_call)
    tools = {tool.name: tool for tool in trading_tools()}

    def ledger() -> EffectLedger:
        # A fresh ledger is a fresh attempt: its occurrence counts start again.
        return EffectLedger(db, claim.lease, run.space_id, reconcile=dispatch.reconcile)

    async def call(name: str, args: dict[str, Any], current: EffectLedger) -> dict[str, Any]:
        return body(
            await execute_tool(
                tools[name],
                args,
                "call",
                ROUTE,
                ignore,
                dispatch=dispatch,
                before_dispatch=nothing,
                authorize=rule,
                ledger=current,
            )
        )

    order = {"account_id": account_id, "symbol": "FIXTURE", "action": "buy", "volume": "0.1"}

    # T-U1: the same call replayed by a later attempt sends once.
    first = await call("trade_execute", order, ledger())
    assert first["status"] == "confirmed" and broker.sent == 1, first
    assert await call("trade_execute", order, ledger()) == first and broker.sent == 1

    # T-U3: the same order with another reason is another effect but one operation.
    again = await call("trade_execute", {**order, "reason": "Another reason"}, ledger())
    assert again["operation_id"] == first["operation_id"] and broker.sent == 1, again

    # T-U4: a new key is a new operation.
    keyed = {**order, "key": "entry-1"}
    one = await call("trade_execute", keyed, ledger())
    two = await call("trade_execute", {**order, "key": "entry-2"}, ledger())
    assert one["operation_id"] != two["operation_id"] and broker.sent == 3, (one, two)

    # T-U6: the same key with other arguments is refused, nothing sent.
    tampered = await call("trade_execute", {**keyed, "volume": "0.2"}, ledger())
    assert tampered["code"] == "idempotency_conflict" and broker.sent == 3, tampered

    # T-U2: the attempt dies after the send; the next attempt reconciles, never resends.
    broker.mode = "cancel"
    lost = {**order, "key": "lost-response"}
    attempt = asyncio.create_task(call("trade_execute", lost, ledger()))
    await broker.waiting.wait()
    attempt.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await attempt
    broker.mode = "confirmed"
    assert broker.sent == 4
    async with db.sessions() as session:
        state, notes = (
            await session.execute(
                text("""SELECT state, annotations FROM ln_external_effects
                    WHERE run_id = :run AND request->'args'->>'key' = 'lost-response'"""),
                {"run": run.id},
            )
        ).one()
    assert state == "uncertain" and len(notes["operation_ids"]) == 1, (state, notes)
    settled = await call("trade_execute", lost, ledger())
    assert settled["status"] == "confirmed" and broker.sent == 4, settled
    assert settled["operation_id"] == notes["operation_ids"][0]
    assert broker.reconciled >= 1

    # T-U5: the close set is frozen when first read; a position opened later is not closed.
    p1 = Position(
        id="dup-p1", symbol="FIXTURE", side="buy", volume=Decimal("0.1"), open_price=Decimal(100)
    )
    p2 = p1.model_copy(update={"id": "dup-p2"})
    broker.scripted_positions = [p1]
    close = {"account_id": account_id}
    effect_key = "close-effect"
    card = await dispatch.summarize(tools["trade_close_positions"], close, effect_key)
    assert card is not None and "1 position" in card.title, card
    broker.scripted_positions = [p1, p2]
    closed = await dispatch(
        "trade_close_positions",
        close,
        "close-call",
        ToolRoute(CONNECTOR, effect=ClaimedEffect(effect_key, "person", card.facts)),
        ignore,
    )
    results = json.loads(closed.content[0].text)["results"]  # type: ignore[union-attr]
    assert [r["status"] for r in results] == ["confirmed"] and broker.sent == 5, results
    print("PASS v2 trade duplicates: T-U1 to T-U6")


async def main() -> None:
    db = Database.connect(test_settings().database_url)
    try:
        await checks(db)
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
