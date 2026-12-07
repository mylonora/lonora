# Derived from Rakazo (Apache-2.0): packages/adapters/src/models/credits/model-credit-reconciler.ts
"""Settle holds whose usage could not be priced when the call ended (07 §4.9.3). Worker job
`credit_reconcile`, every 60 s; always priced at the entry's pinned config version."""

import logging
from dataclasses import fields, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from lonora_db.client import Database
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import config_at
from ..pricing import PricedCall, price_call
from ..usage import NormalizedUsage
from .ledger import MICROS, CallAttribution, lock_account, settle
from .records import insert_usage_record, price_usage_record

log = logging.getLogger(__name__)

BATCH = 5
ESTIMATE_AFTER = 5
REVIEW_AFTER = 6
MAXIMUM_BACKOFF = timedelta(hours=1)
_ENTRY_COLUMNS = """id, call_id, pricing_version, offering_id, usage, reconciliation_attempts,
    space_id, user_id, agent_id, run_id, operation_kind, provider, model, amount_micros"""
_BUCKETS = {f.name for f in fields(NormalizedUsage)} - {"usage_source"}


def _usage(buckets: dict[str, Any] | None, source: str = "provider") -> NormalizedUsage | None:
    if not buckets:
        return None
    usage = NormalizedUsage(**{k: v for k, v in buckets.items() if k in _BUCKETS})
    return replace(usage, usage_source=source) if usage.known() else None  # type: ignore[arg-type]


async def _recorded(session: AsyncSession, call_id: str) -> NormalizedUsage | None:
    row = (
        (
            await session.execute(
                text(
                    f"""SELECT {", ".join(sorted(_BUCKETS))} FROM ln_usage_records
                    WHERE call_id = :call"""
                ),
                {"call": call_id},
            )
        )
        .mappings()
        .one_or_none()
    )
    return None if row is None else _usage(dict(row))


_Priced = tuple[PricedCall, NormalizedUsage | None]


async def _price(session: AsyncSession, entry: Any) -> _Priced | None:
    config = await config_at(session, entry.pricing_version)
    offering = None if config is None else config.offering(entry.offering_id)
    if config is None or offering is None:
        return None
    snapshot: dict[str, Any] = entry.usage or {}
    usage = await _recorded(session, entry.call_id) or _usage(snapshot.get("buckets"))
    if usage is not None and (priced := price_call(config, offering, usage)) is not None:
        return priced, usage
    counted = snapshot.get("counted")
    if counted is None or entry.reconciliation_attempts + 1 < ESTIMATE_AFTER:
        return None
    estimate = NormalizedUsage(
        input_tokens=counted.get("input_tokens", 0),
        output_tokens=counted.get("output_tokens", 0),
        usage_source="counted",
    )
    priced = price_call(config, offering, estimate)
    if priced is None:
        return None
    return replace(priced, cost_source="reconciled-estimate"), estimate


def _attribution(entry: Any) -> CallAttribution:
    return CallAttribution(
        call_id=entry.call_id,
        space_id=entry.space_id,
        user_id=entry.user_id,
        agent_id=entry.agent_id,
        run_id=entry.run_id,
        operation_kind=entry.operation_kind,
        provider=entry.provider,
        model=entry.model,
        offering_id=entry.offering_id,
    )


async def _settle_with_record(
    session: AsyncSession,
    entry: Any,
    priced: PricedCall,
    usage: NormalizedUsage | None,
    *,
    actor: str | None = None,
    reason: str | None = None,
) -> None:
    await settle(session, entry.call_id, priced, actor=actor, reason=reason)
    if not await insert_usage_record(session, _attribution(entry), usage, priced):
        await price_usage_record(session, entry.call_id, priced)


async def reconcile_tick(db: Database) -> int:
    """Settle or back off up to five due holds; returns how many settled."""
    settled = 0
    async with db.sessions.begin() as session:
        await lock_account(session)
        entries = (
            await session.execute(
                text(
                    f"""SELECT {_ENTRY_COLUMNS} FROM ln_credit_entries
                    WHERE pending AND reconciliation_state = 'pending'
                      AND next_reconcile_at <= now()
                    ORDER BY next_reconcile_at LIMIT :batch FOR UPDATE SKIP LOCKED"""
                ),
                {"batch": BATCH},
            )
        ).all()
        for entry in entries:
            found = await _price(session, entry)
            if found is not None:
                await _settle_with_record(session, entry, *found)
                settled += 1
                continue
            attempts = entry.reconciliation_attempts + 1
            review = attempts >= REVIEW_AFTER
            if review:
                log.warning("Model credit hold requires review entry_id=%s", entry.id)
            await session.execute(
                text(
                    """UPDATE ln_credit_entries SET reconciliation_attempts = :attempts,
                        reconciliation_state = :state, next_reconcile_at = :next,
                        updated_at = now()
                    WHERE id = :id"""
                ),
                {
                    "id": entry.id,
                    "attempts": attempts,
                    "state": "needs_review" if review else "pending",
                    "next": None
                    if review
                    else datetime.now(UTC)
                    + min(MAXIMUM_BACKOFF, timedelta(seconds=30 * 2**attempts)),
                },
            )
    return settled


async def settle_for_review(
    session: AsyncSession, entry_id: str, charge_usd: Decimal, *, reason: str, actor: str
) -> None:
    """Staff settle a hold the reconciler gave up on, at no more than was reserved."""
    await lock_account(session)
    entry = (
        await session.execute(
            text(
                f"""SELECT {_ENTRY_COLUMNS} FROM ln_credit_entries
                WHERE id = :id AND pending AND reconciliation_state = 'needs_review' FOR UPDATE"""
            ),
            {"id": entry_id},
        )
    ).one_or_none()
    if entry is None:
        raise LookupError("no hold awaiting review with this id")
    if not Decimal(0) <= charge_usd <= Decimal(-entry.amount_micros) / MICROS:
        raise ValueError("the charge must be between 0 and the reserved amount")
    config = await config_at(session, entry.pricing_version)
    offering = None if config is None else config.offering(entry.offering_id)
    margin = 0 if config is None or offering is None else config.effective_margin_bps(offering)
    priced = PricedCall(
        charge_usd=charge_usd,
        provider_cost_usd=charge_usd * 10_000 / (10_000 + margin),
        pricing_version=entry.pricing_version,
        pricing_snapshot={"config_version": entry.pricing_version, "settled_by": "staff"},
        cost_source="reconciled-estimate",
    )
    await _settle_with_record(session, entry, priced, None, actor=actor, reason=reason)
