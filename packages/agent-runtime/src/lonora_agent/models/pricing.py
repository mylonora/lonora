# Derived from Rakazo (Apache-2.0): packages/adapters/src/runtime/pi/usage/pi-usage.ts
"""Charge = provider cost × (1 + margin), per token class; unpriced is refused (07 §4.7)."""

import math
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from .config import BillingConfig, CacheRetention, CostRates, Offering
from .usage import NormalizedUsage

MILLION = Decimal(1_000_000)
BPS = Decimal(10_000)


@dataclass(frozen=True)
class Rates:
    """USD per 1M tokens, exact (never rounded)."""

    input: Decimal
    output: Decimal
    cache_read: Decimal
    cache_write: Decimal

    def as_json(self) -> dict[str, str]:
        return {k: str(v) for k, v in self.__dict__.items()}


@dataclass(frozen=True)
class PricedCall:
    charge_usd: Decimal
    provider_cost_usd: Decimal
    pricing_version: int
    pricing_snapshot: dict[str, Any]
    cost_source: str = "deployment-tariff"


def cost_rates(cost: CostRates) -> Rates:
    return Rates(cost.input, cost.output, cost.cache_read, cost.cache_write)


def charge_rates(config: BillingConfig, offering: Offering) -> Rates:
    factor = (BPS + config.effective_margin_bps(offering)) / BPS
    cost = offering.cost
    return Rates(
        cost.input * factor,
        cost.output * factor,
        cost.cache_read * factor,
        cost.cache_write * factor,
    )


def maximum_model_call_cost(
    rates: Rates,
    input_estimate: int,
    max_output_tokens: int | None,
    cache_write_retention: CacheRetention,
) -> Decimal | None:
    if max_output_tokens is None and rates.output > 0:
        return None
    write_rate = rates.cache_write * (2 if cache_write_retention == "long" else 1)
    input_rate = max(rates.input, rates.cache_read, write_rate)
    cost = (input_estimate * input_rate + (max_output_tokens or 0) * rates.output) / MILLION
    return cost if cost > 0 else None


def price_usage(rates: Rates, usage: NormalizedUsage) -> Decimal | None:
    """None when usage is unknown; a missing bucket counts as 0. Reasoning is part of output."""
    if not usage.known():
        return None
    return (
        (usage.input_tokens or 0) * rates.input
        + (usage.cache_read_tokens or 0) * rates.cache_read
        + (usage.cache_write_tokens or 0) * rates.cache_write
        + (usage.cache_write_1h_tokens or 0) * rates.cache_write * 2
        + (usage.output_tokens or 0) * rates.output
    ) / MILLION


def price_call(
    config: BillingConfig, offering: Offering, usage: NormalizedUsage
) -> PricedCall | None:
    rates = charge_rates(config, offering)
    charge = price_usage(rates, usage)
    if charge is None:
        return None
    if usage.usage_source == "provider-rejection":
        charge = Decimal(0)
    return PricedCall(
        charge_usd=charge,
        provider_cost_usd=price_usage(cost_rates(offering.cost), usage) or Decimal(0),
        pricing_version=config.version,
        pricing_snapshot={
            "config_version": config.version,
            "offering_id": offering.id,
            "cost": cost_rates(offering.cost).as_json(),
            "margin_bps": config.effective_margin_bps(offering),
            "charge": rates.as_json(),
        },
        cost_source="provider-rejection"
        if usage.usage_source == "provider-rejection"
        else "deployment-tariff",
    )


def voice_charge(config: BillingConfig, kind: str, units: float) -> tuple[Decimal, Decimal]:
    """(charge, provider cost) of one STT call (seconds) or TTS call (characters) (07 §4.14)."""
    voice = config.voice
    if voice is None:
        raise ValueError("voice_not_configured")
    margin = config.margin_bps if voice.margin_bps is None else voice.margin_bps
    if kind == "stt":
        cost = Decimal(math.ceil(units)) / 60 * voice.stt_cost_per_minute_usd
    else:
        cost = Decimal(units) / MILLION * voice.tts_cost_per_million_chars_usd
    return cost * (BPS + margin) / BPS, cost
