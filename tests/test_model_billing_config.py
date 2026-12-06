"""Billing config validation, pricing, usage and descriptors (07 §6 C2, P1–P4, U1–U3)."""

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from lonora_agent.models.catalog import build_run_model
from lonora_agent.models.config import (
    BillingConfigError,
    billing_config_error,
    validate_billing_config,
)
from lonora_agent.models.pricing import (
    charge_rates,
    maximum_model_call_cost,
    price_call,
    price_usage,
)
from lonora_agent.models.thinking import clamp_thinking_level
from lonora_agent.models.usage import NormalizedUsage, normalize_usage
from lonora_contracts.agent_messages import Usage

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures/billing_config"
SECRET = "sk-ant-recognisable-SECRET-0123456789"


def fixture(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / name).read_text())


def config(**offering: Any) -> Any:
    raw = fixture("valid_minimal.json")
    raw["offerings"][0].update({"model_id": "claude-haiku-4-5", **offering})
    return validate_billing_config(raw, version=3)


@pytest.mark.parametrize("name", sorted(p.name for p in FIXTURES.glob("*.json")))
def test_shared_fixtures_match_the_site(name: str) -> None:
    data = fixture(name)
    if name.startswith("valid_"):
        assert billing_config_error(data) is None
        return
    assert billing_config_error(data["config"]) == data["path"]
    with pytest.raises(BillingConfigError) as refused:
        validate_billing_config(data["config"], version=1)
    assert SECRET not in str(refused.value) and SECRET not in repr(refused.value.args)


def test_schema_is_the_sites() -> None:
    ours = ROOT / "packages/agent-runtime/src/lonora_agent/models/billing-config.schema.json"
    site = ROOT / "cloud/site/functions/_lib/billing-config.schema.json"
    assert json.loads(ours.read_text()) == json.loads(site.read_text())


def test_a_model_outside_the_catalog_needs_every_descriptor_field() -> None:
    raw = fixture("valid_minimal.json")
    with pytest.raises(BillingConfigError) as refused:
        validate_billing_config(raw, version=1)
    assert refused.value.path == "offerings.0.overrides"
    raw["offerings"][0]["overrides"] = fixture("valid_full.json")["offerings"][1]["overrides"]
    assert validate_billing_config(raw, version=1).version == 1
    with pytest.raises(BillingConfigError) as refused:
        config(
            provider="openai",
            model_id="gpt-4.1",
            wire_api="openai-completions",
            cache_retention="long",
        )
    assert refused.value.path == "offerings.0.cache_retention"


def test_margin_math() -> None:
    priced = config()
    rates = charge_rates(priced, priced.offerings[0])
    assert (rates.input, rates.output, rates.cache_read, rates.cache_write) == (
        Decimal("3.9"),
        Decimal("19.5"),
        Decimal("0.39"),
        Decimal("4.875"),
    )
    call = price_call(priced, priced.offerings[0], NormalizedUsage(1000, 500))
    assert call is not None
    assert call.charge_usd == Decimal("0.01365") and call.provider_cost_usd == Decimal("0.0105")
    assert call.pricing_version == 3
    at_cost = config(margin_bps=0)
    exact = price_call(at_cost, at_cost.offerings[0], NormalizedUsage(1000, 500))
    assert exact is not None and exact.charge_usd == exact.provider_cost_usd


def test_maximum_call_cost() -> None:
    priced = config()
    rates = charge_rates(priced, priced.offerings[0])
    assert maximum_model_call_cost(rates, 1_000_000, 0, "long") == Decimal("9.75")
    assert maximum_model_call_cost(rates, 1_000_000, 0, "short") == Decimal("4.875")
    assert maximum_model_call_cost(rates, 1000, None, "short") is None


def test_price_usage_buckets() -> None:
    rates = charge_rates(config(), config().offerings[0])
    with_reasoning = NormalizedUsage(0, 1000, reasoning_tokens=800)
    assert price_usage(rates, with_reasoning) == Decimal("0.0195")
    assert price_usage(rates, NormalizedUsage(output_tokens=1000)) == Decimal("0.0195")
    assert price_usage(rates, NormalizedUsage()) is None


def test_usage_frames() -> None:
    absent = normalize_usage(Usage(raw={"input_tokens": 5}), "anthropic-messages")
    zero = normalize_usage(
        Usage(raw={"input_tokens": 5, "cache_creation_input_tokens": 0}), "anthropic-messages"
    )
    assert absent.cache_write_tokens is None and zero.cache_write_tokens == 0
    openai = normalize_usage(
        Usage(
            raw={
                "prompt_tokens": 1000,
                "completion_tokens": 10,
                "prompt_tokens_details": {"cached_tokens": 600},
            }
        ),
        "openai-completions",
    )
    assert (openai.input_tokens, openai.cache_read_tokens) == (400, 600)
    rejected = normalize_usage(None, "anthropic-messages", rejected=True)
    priced = config()
    call = price_call(priced, priced.offerings[0], rejected)
    assert call is not None
    assert (call.charge_usd, call.cost_source) == (Decimal(0), "provider-rejection")


def test_thinking_is_clamped_to_the_model() -> None:
    assert clamp_thinking_level(False, ("off",), "high") == "off"
    assert clamp_thinking_level(True, ("off", "low", "high"), "medium") == "low"
    assert clamp_thinking_level(True, ("off", "low", "high"), "off") == "low"
    assert clamp_thinking_level(True, ("off", "low", "high"), "max") == "high"
    model = build_run_model(config(), config().offerings[0])
    assert (model.max_tokens, model.thinking_level, model.config_version) == (32768, "medium", 3)
