"""Built-in connector `trading`: thin v2 tools over lonora_trading, lonora_market and charts.

The handlers are the domain adapters in lonora_tools; this module owns the v2 catalog, its
flags and the model-facing descriptions (10 §2).
"""

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, cast

from lonora_contracts.agent_messages import TextContent
from lonora_contracts.agent_runtime import ConnectorTool
from lonora_core.user_error import LonoraError, ToolRefusal
from lonora_db.broker_sessions import BrokerSessionRepository
from lonora_tools import (
    account,
    broker_connect,
    chart,
    chart_indicator,
    chart_snapshot,
    chart_state,
    feeds,
    market,
    market_analysis,
    position_sizing,
    relationships,
    trade,
)
from lonora_tools.market import candles_file
from pydantic import BaseModel, ValidationError

from ....engine.tools import AgentToolResult, ToolArgs, ToolUpdate
from ....runtime.port import CardSummary, Reconciled, ToolRoute
from . import orders
from .turn_data import unresolved_operations_note

CONNECTOR = "trading"

# name -> (category, consequential, mutates_money), in catalog order (10 §2.1).
CATALOG: dict[str, tuple[str, bool, bool]] = {
    "list_accounts": ("trading_data", False, False),
    "account_read": ("trading_data", False, False),
    "account_activity": ("trading_data", False, False),
    "account_history": ("trading_data", False, False),
    "broker_connect": ("trading_accounts", True, False),
    # deploy starts a MetaApi account and may enable code on the user's terminal (10#6).
    "broker_manage": ("trading_accounts", True, True),
    "market_symbols": ("trading_data", False, False),
    "market_instrument": ("trading_data", False, False),
    "market_instruments": ("trading_data", False, False),
    "market_quote": ("trading_data", False, False),
    "market_candles": ("trading_data", False, False),
    "market_structure": ("trading_data", False, False),
    "market_snapshot": ("trading_data", False, False),
    "market_sessions": ("trading_data", False, False),
    "economic_calendar_read": ("trading_data", False, False),
    "news_feed_read": ("trading_data", False, False),
    "market_position_size": ("trading_data", False, False),
    "market_relationship_record": ("trading_data", False, False),
    "market_relationship_read": ("trading_data", False, False),
    "chart_open": ("trading_charts", False, False),
    "chart_indicator": ("trading_charts", False, False),
    "chart_snapshot": ("trading_charts", False, False),
    "chart_list": ("trading_charts", False, False),
    "chart_inspect": ("trading_charts", False, False),
    "chart_set_symbol": ("trading_charts", False, False),
    "chart_set_timeframe": ("trading_charts", False, False),
    "chart_add_indicator": ("trading_charts", False, False),
    "chart_remove_indicator": ("trading_charts", False, False),
    "chart_read_indicator": ("trading_charts", False, False),
    "chart_annotate": ("trading_charts", False, False),
    "trade_record_history": ("trading_data", False, False),
    "trade_record_read": ("trading_data", False, False),
    "trade_execute": ("trading_orders", True, True),
    "trade_close_positions": ("trading_orders", True, True),
}

# Facts about brokers, contracts and results only: no modes, rules, cards or strategies.
DESCRIPTIONS: dict[str, str] = {
    "account_read": (
        "Read real balance, equity, margin, positions and orders of one account (account_id "
        "from list_accounts). limits are the user's own limits on orders for this account "
        "and today's loss counted against them, null when the user set none; only the user "
        "can change them. unresolved_operations are orders whose outcome is unknown and is "
        "being reconciled with the broker: never send them again."
    ),
    "account_activity": (
        "Inspect bounded durable broker changes on any connected account, including manual "
        "positions and orders and which agent opened or manages each ticket."
    ),
    "account_history": (
        "Read bounded broker deal history of one account over an explicit time-zone-aware range "
        "of at most 90 days. include_performance adds results from broker-confirmed closes on "
        "this account, per group_by (default the label of the opening order) and account "
        "currency: the count; wins, losses and flat by the sign of the net P&L of the priced "
        "trades; the net realized P&L; and r in units of each trade's initial risk (n trades "
        "with an R, mean (the expectancy), sum, mean_win, mean_loss; unknown counts the others "
        "by reason). unpriced counts closes whose P&L the broker deals do not give; a null net "
        "means none is known. since sets the window of those results; scope team combines every "
        "agent's closes. Measured facts to weigh, not rules."
    ),
    "broker_connect": (
        "Connect a MetaTrader account through MetaApi. Get from the user in chat the account number "
        "(login) and the broker server name exactly as the user's MT5 app shows it now, then "
        "call with them; give platform mt4 or mt5 only when the server name does not say. The "
        "password and, the first time, the MetaApi API token are entered by the user in the "
        "app; you never see them. The account is then provisioned and deployed, and you are "
        "woken with what MetaApi and the broker answered. A saved login on another server of "
        "the same broker is moved to this one."
    ),
    "broker_manage": (
        "Change one broker connection: disconnect (an account Lonora created at MetaApi is "
        "removed there too; its open positions and orders stay at the broker, unmanaged), "
        "enable, deploy (start an account MetaApi reports not running), disable (its positions "
        "are then not read or managed), rotate_password or replace_token (the user enters the "
        "new value in the app; you never see it). account_id is the connection_id from "
        "list_accounts. disable, disconnect and rotate_password are refused while an operation "
        "on the account has no confirmed outcome."
    ),
    "market_symbols": (
        "List the account's exact symbol names without loading specifications for every "
        "instrument. Market reads resolve a name or code themselves; use this to browse the "
        "catalogue."
    ),
    "market_candles": (
        "Read historical broker candles of one symbol and timeframe on an account. With save_to "
        "the bars are written as CSV (time, close_time, open, high, low, close, volume, closed) "
        "to that path on your computer and only the path and a summary are returned."
    ),
    "market_relationship_record": (
        "Measure and persist cross-market evidence from time-aligned closed broker bars. "
        "Specify two exact symbols and a bounded window; recent and baseline windows do not "
        "overlap. Correlation is not causation; unavailable evidence stays unavailable."
    ),
    "chart_snapshot": (
        "Save a durable chart image with immutable source and revision provenance. The default "
        "renderer=semantic draws on the server; renderer=visual with chart_id captures the "
        "browser-rendered chart (candles, indicators and saved drawings) with an "
        "applied-revision receipt, when configured. Visual capture supports locale=en|ar and "
        "does not accept SVG or explicit market fields. Read the returned artifact to inspect "
        "its pixels before claiming visual verification. A saved or delivered image does not "
        "prove the user saw it. Semantic snapshots also accept account_id, symbol and "
        "timeframe for candle-only images and format=svg for vector downloads."
    ),
    "chart_annotate": (
        "Append one drawing or atomically add, update or delete a batch of typed drawings using "
        "the inspected chart version. Types: price, horizontal_line, trend_line, note, "
        "price_zone, ray, channel, fibonacci, arrow, scenario. Geometry uses time and price "
        "anchors. Only this agent's own layer can be changed. The response confirms the applied "
        "configuration only; use chart_inspect for the current scene, which may still be "
        "initializing."
    ),
    "trade_execute": (
        "Open (buy, sell, buy_limit, sell_limit, buy_stop, sell_stop), close, modify or cancel one "
        "order or position on a connected trading account. Sizes must fit the contract's minimum, "
        "maximum and step (market_instrument). The broker result is final only when it says "
        "confirmed; report only broker ids you received. If the result is uncertain, do not send "
        "the order again: read it with trade_record_read or account_read, it is reconciled "
        "automatically. Repeating the same request in the same run returns the same operation; "
        "pass a new key only when you intend a second, separate order. Optional reason and label "
        "are stored with the record."
    ),
    "trade_close_positions": (
        "Close the account's currently open positions, or only those of one exact symbol. Each "
        "ticket gets its own durable result; a failed or uncertain close never holds back the "
        "others, and repeating the call never adds positions opened later. Do not resend an "
        "uncertain ticket; read it first."
    ),
    "trade_record_history": (
        "Find recorded executions and failures by account and symbol. Use trade_record_read for "
        "the evidence of one record. Never rebuild a past decision from current prices."
    ),
    "trade_record_read": (
        "Read one recorded trade request with its exact outcome and its planned and final "
        "preflight evidence. Never resubmit a trade from this record."
    ),
}
TOLERANCE_DESCRIPTION = (
    "Optional ± price distance from the quote when approval was asked; outside it nothing is sent."
)
# Fields the v2 schema hides: the journal derives the operation id, and theses are memory (10#3).
HIDDEN_FIELDS: dict[str, frozenset[str]] = {
    "trade_execute": frozenset({"operation_id", "thesis_id"}),
}
# These answer without an account: the list itself, and the way to add one.
ACCOUNT_FREE = frozenset({"list_accounts", "broker_connect"})
NO_TRADING_ACCOUNT = {
    "error": "no_trading_account",
    "message": "This space has no connected trading account. The user can connect one in the app.",
}


DOMAIN_MODULES = (
    account,
    broker_connect,
    market,
    market_analysis,
    feeds,
    position_sizing,
    relationships,
    chart,
    chart_indicator,
    chart_snapshot,
    chart_state,
    trade,
)
Handler = Any  # an async (context, arguments) -> dict domain handler
# The domain handlers read the v1 tool context's fields (db, owner_id, brokers, trading,
# lease, call_id); the run binds a factory that gives one for a call id.
HandlerContext = Callable[[str], Any]
# Writes bytes to a path on the agent's computer (09 write_file).
SaveFile = Callable[[str, bytes], Awaitable[dict[str, Any]]]
NO_COMPUTER = {
    "error": "computer_unavailable",
    "message": "This run has no computer to save the file on. Nothing was saved.",
}


@dataclass(frozen=True)
class DomainTool:
    description: str
    input_type: type[BaseModel]
    handler: Handler


def _domain_tools() -> dict[str, DomainTool]:
    found = {
        tool.name: DomainTool(tool.description, tool.input_type, tool.handler)
        for module in DOMAIN_MODULES
        for tool in module.tools()
        if tool.name in CATALOG
    }
    return {name: found[name] for name in CATALOG}


def _untitled(schema: Any) -> Any:
    """Drop pydantic's redundant titles; property names and rules stay as they are."""
    if isinstance(schema, list):
        return [_untitled(value) for value in cast(list[Any], schema)]
    if not isinstance(schema, dict):
        return schema
    result: dict[str, Any] = {}
    for key, value in cast(dict[str, Any], schema).items():
        if key in {"properties", "$defs"} and isinstance(value, dict):
            named = cast(dict[str, Any], value)
            result[key] = {name: _untitled(item) for name, item in named.items()}
        elif key != "title":
            result[key] = _untitled(value)
    return result


def _parameters(name: str, tool: DomainTool) -> dict[str, Any]:
    schema: dict[str, Any] = _untitled(tool.input_type.model_json_schema())
    properties: dict[str, Any] = schema.get("properties", {})
    for hidden in HIDDEN_FIELDS.get(name, frozenset()):
        properties.pop(hidden, None)
    if name == "trade_execute" and "tolerance" in properties:
        properties["tolerance"] = {**properties["tolerance"], "description": TOLERANCE_DESCRIPTION}
    required: list[str] = schema.get("required", [])
    if required:
        schema["required"] = [field for field in required if field in properties]
    return schema


def trading_tools() -> list[ConnectorTool]:
    """Every tool of connector `trading`, in the catalog order shown to the model."""
    domain = _domain_tools()
    return [
        ConnectorTool(
            name=name,
            label=name.replace("_", " ").capitalize(),
            connector=CONNECTOR,
            category=category,
            execution_mode="sequential" if consequential else "parallel",
            parameters=_parameters(name, domain[name]),
            description=DESCRIPTIONS.get(name, domain[name].description),
            consequential=consequential,
            mutates_money=mutates_money,
        )
        for name, (category, consequential, mutates_money) in CATALOG.items()
    ]


def _result(body: dict[str, Any], *, is_error: bool = False) -> AgentToolResult:
    text = json.dumps(body, ensure_ascii=False, default=str)
    return AgentToolResult([TextContent(text=text)], is_error=is_error)


CHANGES = {
    "trade_execute": orders.execute_order,
    "trade_close_positions": orders.close_positions,
    "broker_manage": orders.manage_broker,
    "broker_connect": orders.connect_broker,
}


@dataclass
class TradingDispatch:
    """Run one `trading` call through its domain handler, in the Worker that holds the brokers.

    `context` gives the run's handler context for a call (its lease is the v2 attempt lease,
    fenced in ln_runs). Changes run only under the ledger's claimed effect.
    """

    context: HandlerContext
    # The run's computer, for market_candles(save_to=...); set once the computer is known.
    save: SaveFile | None = None

    def __post_init__(self) -> None:
        self._tools = _domain_tools()

    async def __call__(
        self, name: str, args: ToolArgs, execution_id: str, route: ToolRoute, update: ToolUpdate
    ) -> AgentToolResult:
        tool = self._tools.get(name)
        if tool is None or route.connector != CONNECTOR:
            return _result({"error": "unknown_tool"}, is_error=True)
        change = CHANGES.get(name)
        if change is not None and route.effect is None:
            return _result({"error": "unknown_tool"}, is_error=True)
        context = self.context(execution_id)
        if name not in ACCOUNT_FREE:
            async with context.db.sessions() as session:
                if not await BrokerSessionRepository().list(session, context.owner_id):
                    return _result(NO_TRADING_ACCOUNT, is_error=True)
        try:
            arguments = tool.input_type.model_validate(dict(args)).model_dump(mode="json")
        except ValidationError:
            return _result({"error": "tool_arguments_invalid"}, is_error=True)
        try:
            if change is not None and route.effect is not None:
                result = _result(await change(context, arguments, route.effect))
            elif name == "market_candles" and arguments.get("save_to"):
                result = await self._save_candles(context, arguments)
            else:
                result = _result(await tool.handler(context, arguments))
        except ToolRefusal as refusal:
            result = _result({"error": refusal.code, **refusal.details}, is_error=True)
        except LonoraError as error:
            result = _result({"error": error.code}, is_error=True)
        async with context.db.sessions() as session:
            note = await unresolved_operations_note(session, context.owner_id)
        if note is not None:
            result.content.append(TextContent(text=note))
        return result

    async def _save_candles(self, context: Any, arguments: dict[str, Any]) -> AgentToolResult:
        if self.save is None:
            return _result(NO_COMPUTER, is_error=True)
        body = await self._tools["market_candles"].handler(context, arguments)
        data, summary = candles_file(body)
        written = await self.save(arguments["save_to"], data)
        return _result({**summary, **written})

    async def summarize(
        self, definition: ConnectorTool, args: ToolArgs, effect_key: str
    ) -> CardSummary | None:
        """The approval card of an order, built from the resolved request (10 §2.3)."""
        if definition.connector != CONNECTOR or definition.name not in {
            "trade_execute",
            "trade_close_positions",
        }:
            return None
        tool = self._tools[definition.name]
        context = self.context(effect_key)
        try:
            arguments = tool.input_type.model_validate(dict(args)).model_dump(mode="json")
            if definition.name == "trade_execute":
                return await orders.order_card(context, arguments)
            return await orders.close_card(context, arguments, effect_key)
        except (ValidationError, LonoraError):
            return None

    async def reconcile(
        self, definition: ConnectorTool, args: ToolArgs, effect_key: str, notes: dict[str, Any]
    ) -> Reconciled | None:
        """An uncertain order or close set: its receipts, never a second send (10 §8.3)."""
        ids = notes.get("operation_ids")
        if (
            definition.connector != CONNECTOR
            or definition.name not in {"trade_execute", "trade_close_positions"}
            or not isinstance(ids, list)
            or not ids
        ):
            return None
        body, settled = await orders.reconcile(
            self.context(effect_key), definition.name, [str(i) for i in cast(list[Any], ids)]
        )
        return Reconciled(_result(body), settled)
