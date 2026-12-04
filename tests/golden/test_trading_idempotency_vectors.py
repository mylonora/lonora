import json
from pathlib import Path
from typing import Any, get_args

import pytest
from lonora_contracts.trading import AuthorityAction, TradeRequest
from lonora_session.idempotency import broker_operation_tag, request_hash, stable_id
from lonora_trading.idempotency import operation_id, trade_fingerprint

pytestmark = pytest.mark.financial
VECTORS = json.loads(Path(__file__).with_name("trading_idempotency_vectors.json").read_text())


@pytest.mark.parametrize("vector", VECTORS["stable_id"])
def test_stable_id(vector: dict[str, Any]) -> None:
    assert stable_id(*vector["input"]) == vector["expected"]


@pytest.mark.parametrize("vector", VECTORS["request_hash"])
def test_request_hash(vector: dict[str, Any]) -> None:
    assert request_hash(vector["input"]) == vector["expected"]


@pytest.mark.parametrize("vector", VECTORS["trade_fingerprint"], ids=lambda v: v["name"])
def test_trade_fingerprint(vector: dict[str, Any]) -> None:
    assert trade_fingerprint(TradeRequest.model_validate(vector["input"])) == vector["expected"]


@pytest.mark.parametrize("vector", VECTORS["operation_id"])
def test_operation_id(vector: dict[str, Any]) -> None:
    assert operation_id(*vector["input"]) == vector["expected"]


@pytest.mark.parametrize("vector", VECTORS["broker_operation_tag"])
def test_broker_operation_tag(vector: dict[str, Any]) -> None:
    assert broker_operation_tag(vector["input"]) == vector["expected"]


@pytest.mark.parametrize("row", VECTORS["journal"], ids=lambda r: r["status"])
def test_unresolved_journal_replay(row: dict[str, Any]) -> None:
    request = TradeRequest.model_validate(row["request"])
    assert request.operation_id == row["operation_id"]
    assert trade_fingerprint(request) == row["request_hash"]
    assert broker_operation_tag(request.operation_id) == row["broker_tag"]


def test_vector_coverage() -> None:
    assert len(VECTORS["stable_id"]) == len(VECTORS["broker_operation_tag"]) == 5
    assert {v["input"]["action"] for v in VECTORS["trade_fingerprint"]} == set(
        get_args(AuthorityAction)
    )
    assert {r["status"] for r in VECTORS["journal"]} == {"reserved", "submitted", "ambiguous"}
    assert sum(len(v) for key, v in VECTORS.items() if key != "source_revision") >= 40
