import asyncio
from decimal import Decimal
from typing import Any

from lonora_agent.approvals.cards import (
    UNATTENDED_EXPIRE_DEFAULT_MS,
    approval_ask,
    unattended_expire_after_ms,
)
from lonora_agent.approvals.checker import AutoReviewRequest, Verdict, VerdictDecision
from lonora_agent.approvals.gate import AskApproval, RunApproval, gate_tool_call
from lonora_agent.approvals.rules import Rule, RunTaint
from lonora_agent.approvals.sites import SiteTrust, named_sites
from lonora_agent.autonomy.tools import schedule_create
from lonora_agent.engine.tools import AgentToolResult
from lonora_agent.runtime.port import CardSummary
from lonora_agent.tools.web_tools import WEB_FETCH
from lonora_contracts.agent_runtime import ConnectorTool
from lonora_contracts.blocks import TradeOrderFacts, validate_blocks

SEND = ConnectorTool(
    name="send_note",
    label="Send note",
    connector="fixture",
    category="tests",
    execution_mode="sequential",
    parameters={"type": "object"},
    description="Send a note",
    consequential=True,
    mutates_money=False,
)


class Checker:
    def __init__(self, decision: VerdictDecision) -> None:
        self.decision: VerdictDecision = decision
        self.seen: list[AutoReviewRequest] = []

    async def review(self, request: AutoReviewRequest) -> Verdict:
        self.seen.append(request)
        return Verdict(self.decision, "Sends outside the task.", "fixture")


def gate(approval: RunApproval, args: dict[str, object] | None = None) -> object:
    return asyncio.run(gate_tool_call(approval, SEND, args or {"to": "dana"}))


def test_expiry_setting_falls_back_outside_its_range() -> None:
    assert unattended_expire_after_ms("120000") == 120_000
    for raw in ("", "abc", "59999", str(31 * 24 * 3600 * 1000)):
        assert unattended_expire_after_ms(raw) == UNATTENDED_EXPIRE_DEFAULT_MS


def test_once_only_cards_offer_no_standing_approval() -> None:
    card = approval_ask("call", "effect", SEND, {"to": "dana", "token": "x"}, AskApproval(True))
    assert [action.id for action in card.actions] == ["allow", "deny"]
    assert card.approval_effect_id == "effect" and '"x"' not in (card.detail or "")


def test_a_trade_card_carries_the_order_and_only_the_agents_words_as_detail() -> None:
    order = TradeOrderFacts(
        account_label="1234 (Server)",
        symbol="XAUUSD",
        side="buy",
        volume=Decimal("0.10"),
        order_type="limit",
        entry=Decimal("2300"),
        stop_loss=Decimal("2290"),
        simulation=True,
    )
    title = 'Allow trade: buy limit 0.1 XAUUSD on account "1234 (Server)"?'
    ask = approval_ask(
        "call",
        "effect",
        SEND,
        {},
        AskApproval(False),
        CardSummary(title, ("Breakout",), None, order),
    )
    assert (ask.text, ask.detail, ask.trade_order) == (title, "Breakout", order)
    shown = order.model_dump(mode="json", exclude_none=True)
    assert shown == {
        "account_label": "1234 (Server)",
        "symbol": "XAUUSD",
        "side": "buy",
        "volume": "0.10",
        "order_type": "limit",
        "entry": "2300",
        "stop_loss": "2290",
        "simulation": True,
    }
    # The ask block the run pause writes from it is a valid message block.
    block = {"kind": "ask", "status": "pending", "text": ask.text, "detail": ask.detail}
    validate_blocks([block | {"approval_effect_id": "effect", "trade_order": shown}], system=False)
    unexplained = CardSummary(title, (), None, order)
    assert approval_ask("call", "effect", SEND, {}, AskApproval(False), unexplained).detail is None


def test_gate_decisions() -> None:
    taint = RunTaint()
    denied = gate(RunApproval("ask", [Rule("deny", "tool", "send_note")], "user", taint))
    assert isinstance(denied, AgentToolResult) and denied.is_error
    assert gate(RunApproval("ask", [], "user", taint)) == AskApproval(False)
    assert gate(RunApproval("never", [], "user", taint)) == "mode"
    steered = gate(RunApproval("never", [], "user", RunTaint(marked=True)))
    assert isinstance(steered, AgentToolResult)
    allowed = [Rule("always_allow", "tool", "send_note")]
    assert gate(RunApproval("ask", allowed, "user", taint)) == "rule"
    passing = Checker("pass")
    assert gate(RunApproval("auto", [], "user", taint, checker=passing)) == "checker"
    assert passing.seen[0].args == {"to": "dana"}
    asking = Checker("ask")
    decision = gate(RunApproval("auto", [], "user", taint, checker=asking))
    assert decision == AskApproval(False, "Sends outside the task.")


def test_instruction_writes_are_held_for_the_user() -> None:
    from lonora_agent.agents.tool_definitions import UPDATE_AGENT

    taint = RunTaint()

    def decide(mode: str, args: dict[str, object]) -> object:
        approval = RunApproval(mode, [], "user", taint)  # type: ignore[arg-type]
        return asyncio.run(gate_tool_call(approval, UPDATE_AGENT, args))

    assert decide("ask", {"instructions": "Answer in Arabic."}) == AskApproval(False)
    assert decide("ask", {}) == "mode"
    assert decide("ask", {"name": "Atlas"}) == "mode"
    assert decide("ask", {"instructions": "x", "instructions_offset": 8000}) == "mode"
    assert decide("never", {"instructions": "Answer in Arabic."}) == "mode"


def test_command_and_http_watches_always_ask_and_broker_events_gate_like_webhooks() -> None:
    create = schedule_create(False)
    taint = RunTaint()
    allowed = [Rule("always_allow", "tool", "schedule_create")]
    http: dict[str, Any] = {
        "name": "w",
        "prompt": "p",
        "watch": {"kind": "http", "url": "https://x.test"},
    }
    market: dict[str, Any] = {"name": "w", "prompt": "p", "watch": {"kind": "market"}}
    checker = Checker("pass")
    auto = RunApproval("auto", allowed, "user", taint, checker=checker)
    assert asyncio.run(gate_tool_call(auto, create, http)) == AskApproval(True)
    assert asyncio.run(gate_tool_call(auto, create, market)) == "rule"
    assert not checker.seen
    event = RunApproval("ask", [], "broker_event", taint)
    assert asyncio.run(gate_tool_call(event, create, market)) == AskApproval(False)
    assert asyncio.run(gate_tool_call(RunApproval("ask", [], "user", taint), create, market)) == (
        "mode"
    )


def test_a_fetch_to_a_site_the_run_was_not_given_asks() -> None:
    def fetch(url: str, sites: SiteTrust = SiteTrust(), mode: str = "ask") -> object:
        approval = RunApproval(mode, [], "user", RunTaint(), sites=sites)  # type: ignore[arg-type]
        return asyncio.run(gate_tool_call(approval, WEB_FETCH, {"url": url}))

    page = "https://news.example.org/a#top"
    assert fetch(page) == AskApproval(False)
    assert fetch(page, SiteTrust(named=named_sites("read example.org today"))) == "mode"
    found = SiteTrust(urls=frozenset({"https://news.example.org/a"}))
    assert fetch(page, found) == "mode", "a search result's exact address is trusted"
    assert fetch("https://news.example.org/b", found) == AskApproval(False)
    assert fetch(page, SiteTrust(hosts=frozenset({"news.example.org"}))) == "mode"
    assert fetch(page, mode="never") == "mode"


def test_card_numbers_are_plain_decimals() -> None:
    from lonora_agent.tools.builtin.trading.orders import _price  # pyright: ignore[reportPrivateUsage]

    assert [_price(2000), _price(Decimal("10.0")), _price("1.2500")] == ["2000", "10", "1.25"]
