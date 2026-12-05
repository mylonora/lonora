"""Generate the P-2 fixture once, using the unchanged v1 identity implementation."""

import json
from typing import Any

from lonora_contracts.trading import TradeRequest
from lonora_session.idempotency import broker_operation_tag, request_hash, stable_id
from lonora_trading.idempotency import operation_id, trade_fingerprint

BASE = "daee88175241ae10913f83d3a55612e4241145ee"


def generate() -> dict[str, Any]:
    trade = {
        "account_id": "paper-fixture",
        "operation_id": "fixture-operation",
        "symbol": "EURUSD.m",
    }
    trades = {
        "buy-scaled": {"action": "buy", "volume": "0.10"},
        "buy-short": {"action": "buy", "volume": "0.1"},
        "sell": {"action": "sell", "volume": "2.0", "stop_loss": "1.12500"},
        "buy-limit": {"action": "buy_limit", "volume": "1", "price": "1.06500"},
        "sell-limit": {"action": "sell_limit", "volume": "1", "price": "1.2050"},
        "buy-stop": {"action": "buy_stop", "volume": "2", "price": "1.20001"},
        "sell-stop": {"action": "sell_stop", "volume": "2", "price": "1.08800"},
        "close": {"action": "close_position", "position_id": "2718"},
        "close-partial": {"action": "close_position", "position_id": "2718", "volume": "0.20"},
        "modify-position": {
            "action": "modify_position",
            "position_id": "2718",
            "stop_loss": "1.09500",
            "clear_take_profit": False,
        },
        "clear-stop": {"action": "modify_position", "position_id": "2718", "clear_stop_loss": True},
        "clear-take": {"action": "modify_order", "order_id": "314", "clear_take_profit": True},
        "modify-order": {"action": "modify_order", "order_id": "314", "price": "1.0990"},
        "cancel": {"action": "cancel_order", "order_id": "314"},
        "thesis-null": {"action": "buy", "volume": "0.10", "thesis_id": None},
        "thesis-empty": {"action": "buy", "volume": "0.10", "thesis_id": ""},
        "thesis-set": {"action": "buy", "volume": "0.10", "thesis_id": "thesis-fixture"},
        "unicode": {"action": "sell", "volume": "0.10", "symbol": "ذهب.m"},
    }
    sent = {"action": "buy_limit", "volume": "0.10", "price": "1.08000", "symbol": "EURUSD.m"}
    scopes = [("owner-A", "0"), ("agent-2", ""), ("x:y", "z"), ("space", "طلب-١"), ("☃", "é")]
    payloads: list[dict[str, Any]] = [
        {},
        sent,
        dict(reversed(list(sent.items()))),
        {"q": [1, {"€": ["0.10", "عربي", None]}], "flag": True},
        {"flag": True, "q": [1, {"€": ["0.10", "عربي", None]}]},
        {"decimal": "1.00", "c": [False, {}, []]},
        {"decimal": "1.0", "c": [False, {}, []]},
    ]
    calls = [
        ("run-1", "agent-1", sent, None),
        ("run-2", "agent-1", sent, None),
        ("run-1", "agent-1", dict(reversed(list(sent.items()))), None),
        ("run-1", "agent-1", sent, ""),
        ("run-1", "agent-1", sent, "entry-١"),
        ("run-2", "agent-1", sent, "entry-١"),
        ("run-1", "agent-2", sent, "entry-١"),
        ("run-1", "agent-1", {**sent, "volume": "0.1"}, None),
    ]
    fingerprints: list[dict[str, Any]] = []
    for name, fields in trades.items():
        raw = {**trade, **fields}
        fingerprints.append(
            {
                "name": name,
                "input": raw,
                "expected": trade_fingerprint(TradeRequest.model_validate(raw)),
            }
        )
    journal: list[dict[str, Any]] = []
    for status, name in (
        ("reserved", "buy-limit"),
        ("submitted", "clear-stop"),
        ("ambiguous", "thesis-set"),
    ):
        raw = {**trade, **trades[name], "operation_id": stable_id("journal-fixture", status)}
        request = TradeRequest.model_validate(raw)
        journal.append(
            {
                "status": status,
                "operation_id": request.operation_id,
                "request": request.model_dump(mode="json"),
                "request_hash": trade_fingerprint(request),
                "broker_tag": broker_operation_tag(request.operation_id),
            }
        )
    return {
        "source_revision": BASE,
        "stable_id": [{"input": v, "expected": stable_id(*v)} for v in scopes],
        "request_hash": [{"input": v, "expected": request_hash(v)} for v in payloads],
        "trade_fingerprint": fingerprints,
        "operation_id": [{"input": v, "expected": operation_id(*v)} for v in calls],
        "broker_operation_tag": [
            {"input": v, "expected": broker_operation_tag(v)}
            for v in [stable_id(*pair) for pair in scopes]
        ],
        "journal": journal,
    }


if __name__ == "__main__":
    print(json.dumps(generate(), ensure_ascii=False, indent=2))
