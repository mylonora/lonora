# Derived from Rakazo (Apache-2.0): packages/adapters/src/models/credits/model-credit-observer.ts
"""Every model call made for the customer is charged: one reservation per HTTP attempt before
it is sent, settled when it ends (07 §4.9.2, §4.14)."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Any, Literal
from uuid import uuid4

from lonora_contracts.agent_messages import Usage
from lonora_contracts.model_stream import AgentRunModel, ModelInfo
from lonora_db.client import Database
from sqlalchemy.ext.asyncio import AsyncSession

from ...runtime.stream.observed import ModelCall
from ..config import BillingConfig, Offering, config_at, load_current_config
from ..errors import BillingHold, ModelNotConfigured, ModelUnpriced
from ..pricing import PricedCall, charge_rates, maximum_model_call_cost, price_call, voice_charge
from ..usage import REJECTED, normalize_usage
from .ledger import CallAttribution, Refused, reserve, settle
from .records import insert_usage_record, record_usage


async def pricing_target(
    session: AsyncSession, config: BillingConfig, model: ModelInfo
) -> tuple[BillingConfig, Offering]:
    """The current version's offering; the run model's own version when staff changed the
    offering's model since the run resolved it (07 §4.7 "Pinned version")."""
    if not isinstance(model, AgentRunModel) or model.offering_id is None:
        raise ModelUnpriced
    current = config.offering(model.offering_id)
    if current is None or not current.enabled:
        raise ModelUnpriced
    called = (model.provider, model.id, model.api, model.base_url)
    if (current.provider, current.model_id, current.wire_api, current.base_url) == called:
        return config, current
    pinned = (
        None if model.config_version is None else await config_at(session, model.config_version)
    )
    offering = None if pinned is None else pinned.offering(model.offering_id)
    if pinned is None or offering is None:
        raise ModelUnpriced
    return pinned, offering


@dataclass
class _Reservation:
    call: CallAttribution
    config: BillingConfig
    offering: Offering
    request_id: str | None = None


@dataclass
class CreditMeter:
    """The observer of one run's model calls (runtime/stream/observed.py). With metered off
    (development only) calls are recorded and never charged."""

    db: Database
    space_id: str
    user_id: str | None
    agent_id: str | None
    parent_run_id: str | None = None
    thread_id: str | None = None
    metered: bool = True
    _open: dict[str, _Reservation] = field(default_factory=dict[str, _Reservation])

    def _attribution(self, call: ModelCall, offering: Offering) -> CallAttribution:
        return CallAttribution(
            call_id=call.id,
            space_id=self.space_id,
            user_id=self.user_id,
            agent_id=self.agent_id,
            run_id=call.run_id,
            operation_kind=call.kind,
            provider=offering.provider,
            model=offering.model_id,
            offering_id=offering.id,
            parent_run_id=self.parent_run_id,
            thread_id=self.thread_id,
        )

    async def before_call(self, call: ModelCall) -> None:
        async with self.db.sessions.begin() as session:
            current = await load_current_config(session)
            if current is None:
                raise ModelNotConfigured
            config, offering = await pricing_target(session, current, call.model)
            attribution = self._attribution(call, offering)
            outcome: str | Refused = ""
            if self.metered:
                retention = (
                    call.cache_retention if call.cache_retention in ("short", "long") else "none"
                )
                maximum = maximum_model_call_cost(
                    charge_rates(config, offering),
                    call.input_tokens_estimate,
                    call.max_output_tokens,
                    retention,
                )
                outcome = await reserve(
                    session,
                    maximum,
                    attribution,
                    pricing_version=config.version,
                    minimum_balance_micros=current.minimum_balance_micros,
                )
        if isinstance(outcome, Refused):
            raise BillingHold(outcome.reason)  # after the commit, so the hold it set stays
        self._open[call.id] = _Reservation(attribution, config, offering)

    async def request_id(self, call: ModelCall, provider_request_id: str) -> None:
        if (reservation := self._open.get(call.id)) is not None:
            reservation.request_id = provider_request_id[:200]

    async def after_call(self, call: ModelCall, usage: Usage | None, *, stopped: bool) -> None:
        reservation = self._open.pop(call.id, None)
        if reservation is None:
            return
        # No frame at all: the provider served nothing, so the attempt costs nothing.
        normalized = REJECTED if usage is None else normalize_usage(usage, call.model.api)
        priced = price_call(reservation.config, reservation.offering, normalized)
        counted = {
            "input_tokens": 0 if usage is None else usage.input,
            "output_tokens": 0 if usage is None else usage.output,
            "if_stopped": stopped,
        }
        snapshot: dict[str, Any] = {"buckets": normalized.as_json(), "counted": counted}
        async with self.db.sessions.begin() as session:
            if not self.metered:
                await insert_usage_record(
                    session,
                    reservation.call,
                    normalized,
                    priced,
                    billing="dev-unmetered",
                    request_id=reservation.request_id,
                )
                return
            await record_usage(
                session,
                reservation.call,
                normalized,
                priced,
                snapshot=snapshot,
                request_id=reservation.request_id,
            )


@asynccontextmanager
async def meter_voice_call(
    db: Database,
    kind: Literal["stt", "tts"],
    units: float,
    *,
    space_id: str,
    user_id: str | None,
    metered: bool = True,
) -> AsyncGenerator[None]:
    """Reserve the known price of one speech call; a failed call settles at zero."""
    call_id = str(uuid4())
    async with db.sessions.begin() as session:
        config = await load_current_config(session)
        if config is None:
            raise ModelNotConfigured
        voice = config.voice
        if voice is None:
            raise ValueError("voice_not_configured")
        charge, cost = voice_charge(config, kind, units)
        call = CallAttribution(
            call_id=call_id,
            space_id=space_id,
            user_id=user_id,
            agent_id=None,
            run_id=None,
            operation_kind="voice",
            provider="voice",
            model=voice.stt_model_id if kind == "stt" else voice.tts_model_id,
        )
        outcome: str | Refused = ""
        if metered:
            outcome = await reserve(
                session,
                charge,
                call,
                pricing_version=config.version,
                minimum_balance_micros=config.minimum_balance_micros,
            )
    if isinstance(outcome, Refused):
        raise BillingHold(outcome.reason)
    margin = config.margin_bps if voice.margin_bps is None else voice.margin_bps
    priced = PricedCall(
        charge_usd=charge,
        provider_cost_usd=cost,
        pricing_version=config.version,
        pricing_snapshot={
            "config_version": config.version,
            "kind": kind,
            "units": units,
            "cost_rate": str(
                voice.stt_cost_per_minute_usd
                if kind == "stt"
                else voice.tts_cost_per_million_chars_usd
            ),
            "margin_bps": margin,
        },
    )
    try:
        yield
    except BaseException:
        priced = replace(
            priced,
            charge_usd=Decimal(0),
            provider_cost_usd=Decimal(0),
            cost_source="provider-rejection",
        )
        raise
    finally:
        async with db.sessions.begin() as session:
            written = await insert_usage_record(
                session, call, None, priced, billing="credits" if metered else "dev-unmetered"
            )
            if written and metered:
                await settle(session, call_id, priced)
