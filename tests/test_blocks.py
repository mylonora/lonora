"""Message blocks (11 §3.8): every kind validates and serializes, unknown kinds survive a lenient
read, and only a system message may carry a receipt or a billing notice."""

from typing import Any

import pytest
from lonora_contracts.blocks import (
    MAX_CHART_ROWS,
    SystemKindNotAllowed,
    blocks_plain_text,
    parse_blocks_lenient,
    validate_blocks,
)
from pydantic import ValidationError

RECEIPT = {
    "kind": "trade_receipt",
    "operation_id": "op-1",
    "account_label": "Demo",
    "symbol": "XAUUSD",
    "action": "buy",
    "volume": "0.10",
    "price": "2400.5",
    "stop_loss": None,
    "take_profit": None,
    "broker_ticket": "77",
    "executed_at": "2026-12-06T10:00:00Z",
}
NOTICE = {"kind": "billing_notice", "reason": "balance", "stopped": "run", "run_id": "r1"}
BLOCKS: list[dict[str, Any]] = [
    {"kind": "text", "text": "Hi"},
    {"kind": "card", "lines": [{"k": "Balance", "v": "100"}]},
    {
        "kind": "ask",
        "text": "Open it?",
        "detail": None,
        "approval_effect_id": "e1",
        "actions": [{"id": "allow", "label": "Allow once"}],
        "trade_order": {
            "account_label": "Demo",
            "symbol": "XAUUSD",
            "side": "buy",
            "volume": "0.1",
            "order_type": "market",
        },
        "status": "pending",
    },
    {"kind": "choice", "text": "Pick", "actions": []},
    {"kind": "app_connect", "app": "gmail"},
    {"kind": "computer", "state": "running"},
    {"kind": "voice_call", "title": "Call", "farewell": "Bye"},
    {
        "kind": "call_request",
        "call_id": "c1",
        "reason": "News",
        "opening": "Hello",
        "status": "ringing",
        "expires_at": "2026-12-06T10:00:00Z",
    },
    {"kind": "meta", "text": "Stopped"},
    {"kind": "feedback_receipt"},
    {"kind": "routine_event", "action": "created"},
    {"kind": "delivery"},
    {"kind": "progress"},
    {"kind": "steps", "steps": []},
    {"kind": "subagent", "name": "H", "run_id": "r2", "status": "failed", "error": "x"},
    {"kind": "skill_draft"},
    {"kind": "chart", "name": "Equity", "spec": {"marks": []}, "data": [{"x": 1}]},
    {"kind": "mcp_approval"},
    {"kind": "image", "artifact_id": "a1", "name": "chart.png", "mime_type": "image/png"},
    {"kind": "file", "artifact_id": "a2", "name": "report.csv", "mime_type": "text/csv"},
    {
        "kind": "app",
        "artifact_id": "a3",
        "server": "Maps",
        "tool": "show",
        "tool_arguments": {},
        "tool_result": {},
        "csp": {"connect_domains": ["https://example.com"]},
    },
    {"kind": "tool_question"},
    {"kind": "page", "page_id": "p1", "version": 2, "title": "Dashboard"},
    {"kind": "handoff", "to_agent_id": "a", "to_name": "Scout", "text": "Over to you"},
    {"kind": "channel_message"},
    {
        "kind": "agent_message_sent",
        "to_agent_id": "a",
        "to_name": "S",
        "intent": "ask",
        "text": "?",
    },
    {
        "kind": "agent_message_received",
        "from_agent_id": "a",
        "from_name": "S",
        "intent": "reply",
        "hop": 1,
        "text": "!",
    },
    RECEIPT,
    NOTICE,
]


def test_blocks_union_roundtrip() -> None:
    validate_blocks(BLOCKS, system=True)
    kinds = [block["kind"] for block in parse_blocks_lenient([*BLOCKS, {"kind": "future"}, 3])]
    assert kinds[-1] == "future" and len(kinds) == len(BLOCKS) + 1
    with pytest.raises(ValidationError):
        validate_blocks([{"kind": "future"}], system=True)
    with pytest.raises(ValidationError):
        validate_blocks([{"kind": "text", "text": "x", "rich_content": {}}], system=False)
    with pytest.raises(ValidationError):
        validate_blocks(
            [{"kind": "chart", "name": "c", "spec": {}, "data": [{}] * (MAX_CHART_ROWS + 1)}],
            system=False,
        )
    plain = blocks_plain_text(BLOCKS)
    for expected in ("Hi", "Balance: 100", "Dashboard", "Maps", "buy 0.10 XAUUSD @ 2400.5 (Demo)"):
        assert expected in plain, expected
    assert "Stopped: your balance is too low." in plain


def test_system_kinds_not_writable() -> None:
    for block in (RECEIPT, NOTICE):
        with pytest.raises(SystemKindNotAllowed):
            validate_blocks([{"kind": "text", "text": "Done"}, block], system=False)
        validate_blocks([block], system=True)
