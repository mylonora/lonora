"""The effect key is byte-stable and matches Rakazo's stableJsonValue (05 §8.5)."""

import hashlib
import math

import pytest
from lonora_agent.approvals.effects import OccurrenceCounter, effect_key, stable_json


def test_stable_json_sorts_keys_and_matches_javascript_numbers() -> None:
    assert stable_json({"b": [1.0, 2.5, None], "a": {"y": True, "x": "é"}}) == (
        '{"a":{"x":"é","y":true},"b":[1,2.5,null]}'
    )
    for bad in (math.nan, math.inf, {1: "x"}, {"x": object()}):
        with pytest.raises(TypeError):
            stable_json(bad)


def test_effect_key_ignores_order_and_counts_repeats() -> None:
    digest = hashlib.sha256(b'{"lots":1,"symbol":"EURUSD"}').hexdigest()
    assert effect_key("run", "trade_execute", {"symbol": "EURUSD", "lots": 1.0}) == (
        f"run:trade_execute:{digest}"
    )
    assert effect_key("run", "trade_execute", {"lots": 1, "symbol": "EURUSD"}, 2).endswith(
        f"{digest}:2"
    )
    counter = OccurrenceCounter()
    assert [counter.next("t", {"a": 1}), counter.next("t", {"a": 1.0}), counter.next("t", {})] == [
        0,
        1,
        0,
    ]
