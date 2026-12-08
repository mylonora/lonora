import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pytest
from lonora_agent.runtime.port import ToolRoute
from lonora_agent.tools.builtin.trading import (
    CATALOG,
    CONNECTOR,
    NO_TRADING_ACCOUNT,
    TradingDispatch,
    trading_tools,
)
from lonora_agent.tools.builtin.trading.turn_data import unresolved_operations_note
from lonora_contracts.domain import utcnow
from lonora_contracts.runs import Lease
from lonora_db.client import Database
from lonora_db.schema import BrokerSessionRow, TradingJournalRow
from lonora_tools.context import ToolContext
from lonora_tools.market import candles_file
from lonora_trading.journal import unresolved_operations
from test_task_runtime import task_db as task_db

Fixture = tuple[Database, str, str, str]

KEPT = [
    "list_accounts", "account_read", "account_activity", "account_history", "broker_connect",
    "broker_manage", "market_symbols", "market_instrument", "market_instruments", "market_quote",
    "market_candles", "market_structure", "market_snapshot", "market_sessions",
    "economic_calendar_read", "news_feed_read", "market_position_size",
    "market_relationship_record", "market_relationship_read", "chart_open", "chart_indicator",
    "chart_snapshot", "chart_list", "chart_inspect", "chart_set_symbol", "chart_set_timeframe",
    "chart_add_indicator", "chart_remove_indicator", "chart_read_indicator", "chart_annotate",
    "trade_record_history", "trade_record_read", "trade_execute", "trade_close_positions",
]  # fmt: skip
DELETED = re.compile(
    r"trade_approval_withdraw|trading_mode_ask|positions_manage_all|market_decision_|"
    r"market_opportunity_|market_candles_to_workspace|market_performance_read|"
    r"news_feed_subscribe|watch_|telegram_channel_"
)
# System concepts a trading description never mentions (10 §2.4).
BANNED = re.compile(
    r"\bmodes?\b|\bgrants?\b|\bmandates?\b|\bcards?\b|full/ask|owner says|"
    r"ticket ownership|\bsigned\b|\bpermission\b|\bspecialist\b",
    re.IGNORECASE,
)


def test_catalog_is_the_kept_list() -> None:
    tools = trading_tools()
    assert [tool.name for tool in tools] == KEPT == list(CATALOG)
    assert all(tool.connector == CONNECTOR for tool in tools)
    assert not [tool.name for tool in tools if DELETED.match(tool.name)]
    orders = {tool.name for tool in tools if tool.mutates_money}
    # broker_manage deploy starts an account and may enable code on the terminal (10#6).
    assert orders == {"trade_execute", "trade_close_positions", "broker_manage"}
    execute = next(tool for tool in tools if tool.name == "trade_execute")
    assert not {"operation_id", "thesis_id"} & set(execute.parameters["properties"])
    assert set(execute.parameters["required"]) <= set(execute.parameters["properties"])


def test_consequential_tools_run_sequentially() -> None:
    for tool in trading_tools():
        expected = "sequential" if tool.consequential or tool.mutates_money else "parallel"
        assert tool.execution_mode == expected, tool.name
    assert {tool.name for tool in trading_tools() if tool.consequential} == {
        "broker_connect", "broker_manage", "trade_execute", "trade_close_positions",
    }  # fmt: skip


def test_descriptions_state_facts_only() -> None:
    for tool in trading_tools():
        assert tool.description, tool.name
        assert not BANNED.search(tool.description), (tool.name, BANNED.search(tool.description))
        for prop in tool.parameters.get("properties", {}).values():
            assert not BANNED.search(str(prop.get("description", ""))), tool.name


@pytest.mark.asyncio
async def test_a_space_without_an_account_gets_the_no_account_answer(task_db: Fixture) -> None:
    db, owner, agent, thread = task_db
    lease = Lease(run_id="run", owner="worker", fence=1)
    none = cast(Any, None)
    context = ToolContext(db, owner, agent, thread, lease, none, none, none, none, Path("/tmp"))
    dispatch = TradingDispatch(context.for_call)

    async def call(name: str, args: dict[str, Any], connector: str = CONNECTOR) -> Any:
        result = await dispatch(name, args, "call-1", ToolRoute(connector), _no_update)
        return result.is_error, json.loads(result.content[0].text)  # type: ignore[union-attr]

    listed = await call("list_accounts", {})
    assert not listed[0] and listed[1]["accounts"] == []
    assert await call("market_quote", {"account_id": "a", "symbol": "EURUSD"}) == (
        True,
        NO_TRADING_ACCOUNT,
    )
    # A change runs only under a claimed effect, which the ledger gives after the gate.
    assert (await call("trade_execute", {}))[1]["error"] == "unknown_tool"
    assert (await call("list_accounts", {}, "other"))[1]["error"] == "unknown_tool"


async def _no_update(_: Any) -> None:
    return None


@pytest.mark.asyncio
async def test_unresolved_operations_are_told_until_settled(task_db: Fixture) -> None:
    """10 §5.2: the run is told of unknown outcomes, with the data account_read returns."""
    db, owner, _agent, _thread = task_db
    async with db.sessions.begin() as session:
        assert await unresolved_operations_note(session, owner) is None
        session.add(
            BrokerSessionRow(
                id="acct",
                owner_id=owner,
                payload={"provider": "metaapi", "enabled": True},
                state={"broker_identity": {"login": "1001", "server": "Demo-Live"}},
            )
        )
        for operation_id, status in (("op-unknown", "ambiguous"), ("op-done", "confirmed")):
            session.add(
                TradingJournalRow(
                    operation_id=operation_id,
                    owner_id=owner,
                    account_id="acct",
                    request_hash="h",
                    request={"symbol": "XAUUSD", "action": "buy", "volume": "0.1"},
                    status=status,
                    result={},
                    submitted_at=utcnow(),
                )
            )
    async with db.sessions() as session:
        note = await unresolved_operations_note(session, owner)
        listed = await unresolved_operations(session, owner, "acct")
    assert note == (
        "[Automated note from Lonora] 1 trading operation(s) have an unknown outcome and are "
        "being reconciled: 1001 (Demo-Live), buy, 0.1, XAUUSD, op-unknown. Do not send them "
        "again. They block new orders on the same account and symbol until settled."
    )
    assert [item["operation_id"] for item in listed] == ["op-unknown"]


def test_saved_candles_are_csv_and_a_summary() -> None:
    opened = datetime(2026, 1, 5, 10, tzinfo=UTC)
    bars = [
        {
            "symbol": "XAUUSD",
            "timeframe": "1h",
            "time": (opened + timedelta(hours=hour)).isoformat(),
            "open": "1",
            "high": "2",
            "low": "0.5",
            "close": "1.5",
            "volume": "10",
        }
        for hour in range(2)
    ]
    data, summary = candles_file({"candles": bars, "symbol_stated": "gold"})
    lines = data.decode().splitlines()
    assert lines[0] == "time,close_time,open,high,low,close,volume,closed"
    assert lines[1].startswith("2026-01-05T10:00:00+00:00,") and lines[1].endswith(",1")
    assert summary["rows"] == 2 and summary["closed_rows"] == 2
    assert summary["symbol_stated"] == "gold" and "candles" not in summary
