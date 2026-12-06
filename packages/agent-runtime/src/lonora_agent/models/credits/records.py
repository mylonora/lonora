# Derived from Rakazo (Apache-2.0): packages/db/src/billing/usage.ts
"""One usage record per HTTP attempt, written with the settlement of its hold (07 §4.8)."""

import json
from dataclasses import asdict
from typing import Any, Literal
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..pricing import PricedCall
from ..usage import NormalizedUsage
from .ledger import CallAttribution, check_attribution, lock_account, settle

Billing = Literal["credits", "dev-unmetered"]

_BUCKETS = (
    "input_tokens",
    "output_tokens",
    "cache_read_tokens",
    "cache_write_tokens",
    "cache_write_1h_tokens",
    "reasoning_tokens",
    "total_tokens",
)


def _priced_fields(priced: PricedCall | None) -> dict[str, Any]:
    return {
        "cost": None if priced is None else priced.charge_usd,
        "provider_cost": None if priced is None else priced.provider_cost_usd,
        "version": None if priced is None else priced.pricing_version,
        "snapshot": None if priced is None else json.dumps(priced.pricing_snapshot),
        "cost_source": None if priced is None else priced.cost_source,
    }


async def insert_usage_record(
    session: AsyncSession,
    call: CallAttribution,
    usage: NormalizedUsage | None,
    priced: PricedCall | None,
    *,
    billing: Billing = "credits",
    request_id: str | None = None,
) -> bool:
    """Insert the call's record; returns False when one already exists."""
    buckets = asdict(usage) if usage is not None else {}
    inserted = await session.scalar(
        text(
            f"""INSERT INTO ln_usage_records
            (id, call_id, space_id, user_id, agent_id, run_id, parent_run_id, thread_id,
             offering_id, provider, model, operation_kind, billing, {", ".join(_BUCKETS)},
             cost_usd, provider_cost_usd, cost_source, pricing_version, pricing_snapshot,
             usage_source, provider_request_id)
            VALUES (:id, :call, :space, :user, :agent, :run, :parent, :thread, :offering,
                    :provider, :model, :kind, :billing, {", ".join(":" + b for b in _BUCKETS)},
                    :cost, :provider_cost, :cost_source, :version, CAST(:snapshot AS jsonb),
                    :usage_source, :request)
            ON CONFLICT (call_id) DO NOTHING RETURNING 1"""
        ),
        {
            "id": str(uuid4()),
            "call": call.call_id,
            "space": call.space_id,
            "user": call.user_id,
            "agent": call.agent_id,
            "run": call.run_id,
            "parent": call.parent_run_id,
            "thread": call.thread_id,
            "offering": call.offering_id,
            "provider": call.provider,
            "model": call.model,
            "kind": call.operation_kind,
            "billing": billing,
            **{bucket: buckets.get(bucket) for bucket in _BUCKETS},
            "usage_source": None if usage is None else usage.usage_source,
            "request": request_id,
            **_priced_fields(priced),
        },
    )
    return inserted is not None


async def price_usage_record(session: AsyncSession, call_id: str, priced: PricedCall) -> None:
    """Price a record that was written before its usage could be priced."""
    await session.execute(
        text(
            """UPDATE ln_usage_records SET cost_usd = :cost, provider_cost_usd = :provider_cost,
                cost_source = :cost_source, pricing_version = :version,
                pricing_snapshot = CAST(:snapshot AS jsonb)
            WHERE call_id = :call AND cost_usd IS NULL"""
        ),
        {"call": call_id, **_priced_fields(priced)},
    )


async def record_usage(
    session: AsyncSession,
    call: CallAttribution,
    usage: NormalizedUsage,
    priced: PricedCall | None,
    *,
    snapshot: dict[str, Any],
    request_id: str | None = None,
) -> bool:
    """Write the record and settle the call's hold in the caller's transaction. A duplicate
    for the same call does nothing; returns whether this call wrote it."""
    await lock_account(session)
    if not await insert_usage_record(session, call, usage, priced, request_id=request_id):
        return False
    entry = (
        await session.execute(
            text(
                """SELECT space_id, user_id, agent_id, run_id, operation_kind
                FROM ln_credit_entries WHERE call_id = :call FOR UPDATE"""
            ),
            {"call": call.call_id},
        )
    ).one_or_none()
    if entry is not None:
        check_attribution(entry, call)
    await settle(session, call.call_id, priced, snapshot=snapshot)
    return True
