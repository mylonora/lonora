# Derived from Rakazo (Apache-2.0): packages/db/src/billing/model-credits.ts
"""One prepaid balance in integer micros of USD. Each model call reserves its largest cost and
settles at its price; purchases and staff adjustments come from the site once each by source
(07 §4.9.1). The account row lock orders every change."""

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from typing import Any
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..billing.hold import HoldReason, set_hold
from ..billing.subscription import read_subscription, subscription_active
from ..config import config_at
from ..errors import ModelUnpriced
from ..pricing import PricedCall

MICROS = Decimal(1_000_000)
MAXIMUM_RESERVATION_USD = Decimal(10_000)
FIRST_RECONCILE = timedelta(minutes=5)


def ceil_micros(usd: Decimal) -> int:
    return int((usd * MICROS).to_integral_value(ROUND_CEILING))


def round_micros(usd: Decimal) -> int:
    return int((usd * MICROS).to_integral_value(ROUND_HALF_UP))


@dataclass(frozen=True)
class CallAttribution:
    call_id: str
    space_id: str
    user_id: str | None
    agent_id: str | None
    run_id: str | None
    operation_kind: str
    provider: str
    model: str
    offering_id: str | None = None
    parent_run_id: str | None = None
    thread_id: str | None = None

    def key(self) -> tuple[str | None, ...]:
        return (self.space_id, self.user_id, self.agent_id, self.run_id, self.operation_kind)


@dataclass(frozen=True)
class Refused:
    reason: HoldReason


class LedgerAttributionMismatch(Exception):
    """A call id came back under another space, user, agent, run or operation."""


async def lock_account(session: AsyncSession) -> Any:
    return (
        await session.execute(
            text(
                """SELECT balance_micros, held_micros, hold_reason, config_version
                FROM ln_credit_accounts WHERE id = 'customer' FOR UPDATE"""
            )
        )
    ).one()


async def _call_entry(session: AsyncSession, call_id: str) -> Any:
    return (
        await session.execute(
            text(
                """SELECT id, amount_micros, pending, pricing_version, offering_id, usage,
                    space_id, user_id, agent_id, run_id, operation_kind
                FROM ln_credit_entries WHERE call_id = :call FOR UPDATE"""
            ),
            {"call": call_id},
        )
    ).one_or_none()


def check_attribution(entry: Any, call: CallAttribution) -> None:
    owner = (entry.space_id, entry.user_id, entry.agent_id, entry.run_id, entry.operation_kind)
    if owner != call.key():
        raise LedgerAttributionMismatch(call.call_id)


async def _hold_at_minimum(session: AsyncSession, minimum_micros: int) -> None:
    balance = await session.scalar(
        text("SELECT balance_micros FROM ln_credit_accounts WHERE id = 'customer'")
    )
    if balance is not None and balance <= minimum_micros:
        await set_hold(session, "balance")


async def reserve(
    session: AsyncSession,
    max_cost_usd: Decimal | None,
    call: CallAttribution,
    *,
    pricing_version: int,
    minimum_balance_micros: int,
) -> str | Refused:
    """The call's entry id, or why it was refused. A refusal returns, so the hold it set
    commits with the caller's transaction; the caller raises BillingHold afterwards."""
    if max_cost_usd is None or not 0 < max_cost_usd <= MAXIMUM_RESERVATION_USD:
        raise ModelUnpriced
    amount = ceil_micros(max_cost_usd)
    account = await lock_account(session)
    existing = await _call_entry(session, call.call_id)
    if existing is not None:
        check_attribution(existing, call)
        return existing.id
    if account.hold_reason is not None:
        return Refused(account.hold_reason)
    if not subscription_active(await read_subscription(session), datetime.now(UTC)):
        await set_hold(session, "subscription")
        return Refused("subscription")
    if account.balance_micros < amount:
        await set_hold(session, "balance")
        return Refused("balance")
    await session.execute(
        text(
            """UPDATE ln_credit_accounts SET balance_micros = balance_micros - :amount,
                held_micros = held_micros + :amount, updated_at = now()
            WHERE id = 'customer'"""
        ),
        {"amount": amount},
    )
    entry_id = str(uuid4())
    await session.execute(
        text(
            """INSERT INTO ln_credit_entries
            (id, source, amount_micros, pending, call_id, space_id, user_id, agent_id, run_id,
             operation_kind, offering_id, provider, model, pricing_version,
             reconciliation_state, next_reconcile_at)
            VALUES (:id, :source, :amount, true, :call, :space, :user, :agent, :run, :kind,
                    :offering, :provider, :model, :version, 'pending', :next)"""
        ),
        {
            "id": entry_id,
            "source": f"call:{call.call_id}",
            "amount": -amount,
            "call": call.call_id,
            "space": call.space_id,
            "user": call.user_id,
            "agent": call.agent_id,
            "run": call.run_id,
            "kind": call.operation_kind,
            "offering": call.offering_id,
            "provider": call.provider,
            "model": call.model,
            "version": pricing_version,
            "next": datetime.now(UTC) + FIRST_RECONCILE,
        },
    )
    if account.balance_micros - amount <= minimum_balance_micros:
        await set_hold(session, "balance")  # this call proceeds; the next one is refused
    return entry_id


async def settle(
    session: AsyncSession,
    call_id: str,
    priced: PricedCall | None,
    *,
    snapshot: dict[str, Any] | None = None,
    actor: str | None = None,
    reason: str | None = None,
) -> bool:
    """Replace the call's hold by its price; unpriced keeps the hold for the reconciler.
    Returns whether this call settled it."""
    await lock_account(session)
    entry = await _call_entry(session, call_id)
    if entry is None or not entry.pending:
        return False
    if priced is None:
        if snapshot is not None:
            await session.execute(
                text(
                    """UPDATE ln_credit_entries SET usage = CAST(:usage AS jsonb),
                        updated_at = now() WHERE id = :id"""
                ),
                {"id": entry.id, "usage": json.dumps(snapshot)},
            )
        return False
    actual = round_micros(priced.charge_usd)
    held = -entry.amount_micros
    await session.execute(
        text(
            """UPDATE ln_credit_accounts SET held_micros = held_micros - :held,
                balance_micros = balance_micros + :held - :actual, updated_at = now()
            WHERE id = 'customer'"""
        ),
        {"held": held, "actual": actual},
    )
    await session.execute(
        text(
            """UPDATE ln_credit_entries SET amount_micros = :amount, charge_micros = :actual,
                provider_cost_micros = :cost, pending = false,
                reconciliation_state = 'complete', next_reconcile_at = NULL,
                usage = COALESCE(CAST(:usage AS jsonb), usage),
                actor = COALESCE(:actor, actor), reason = COALESCE(:reason, reason),
                updated_at = now()
            WHERE id = :id"""
        ),
        {
            "id": entry.id,
            "amount": -actual,
            "actual": actual,
            "cost": round_micros(priced.provider_cost_usd),
            "usage": None if snapshot is None else json.dumps(snapshot),
            "actor": actor,
            "reason": reason,
        },
    )
    pinned = await config_at(session, entry.pricing_version)
    if pinned is not None:
        await _hold_at_minimum(session, pinned.minimum_balance_micros)
    return True


async def _credit(
    session: AsyncSession,
    source: str,
    micros: int,
    *,
    reason: str,
    actor: str,
    at: datetime,
    minimum_balance_micros: int | None,
) -> bool:
    await lock_account(session)
    inserted = await session.scalar(
        text(
            """INSERT INTO ln_credit_entries
            (id, source, amount_micros, actor, reason, created_at)
            VALUES (:id, :source, :amount, :actor, :reason, :at)
            ON CONFLICT (source) DO NOTHING RETURNING 1"""
        ),
        {
            "id": str(uuid4()),
            "source": source,
            "amount": micros,
            "actor": actor,
            "reason": reason,
            "at": at,
        },
    )
    if inserted is None:
        return False
    await session.execute(
        text(
            """UPDATE ln_credit_accounts SET balance_micros = balance_micros + :amount,
                updated_at = now() WHERE id = 'customer'"""
        ),
        {"amount": micros},
    )
    if minimum_balance_micros is not None:
        await _hold_at_minimum(session, minimum_balance_micros)
    return True


async def apply_purchase(
    session: AsyncSession, purchase_id: str, credit_micros: int, verified_at: datetime
) -> bool:
    """Credit a verified top-up once; returns whether it applied now."""
    return await _credit(
        session,
        f"purchase:{purchase_id}",
        credit_micros,
        reason="balance top-up",
        actor="site",
        at=verified_at,
        minimum_balance_micros=None,
    )


async def apply_adjustment(
    session: AsyncSession,
    adjustment_id: str,
    micros: int,
    *,
    reason: str,
    actor: str,
    created_at: datetime,
    minimum_balance_micros: int | None,
) -> bool:
    """Apply a staff adjustment once; a negative one may leave the balance below zero."""
    return await _credit(
        session,
        f"adjust:{adjustment_id}",
        micros,
        reason=reason,
        actor=actor,
        at=created_at,
        minimum_balance_micros=minimum_balance_micros,
    )
