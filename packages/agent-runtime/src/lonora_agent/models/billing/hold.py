"""Whether the installation is on a billing hold, and setting one (07 §4.11.1)."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

HoldReason = Literal["balance", "subscription"]


@dataclass(frozen=True)
class HoldState:
    reason: HoldReason
    since: datetime


async def set_hold(session: AsyncSession, reason: HoldReason) -> bool:
    """Set or switch the hold on the locked account row; subscription outranks balance.
    Returns whether the hold changed."""
    changed = await session.scalar(
        text(
            """UPDATE ln_credit_accounts
            SET hold_reason = :reason, hold_since = COALESCE(hold_since, now()),
                updated_at = now()
            WHERE id = 'customer' AND hold_reason IS DISTINCT FROM :reason
              AND NOT (hold_reason IS NOT DISTINCT FROM 'subscription' AND :reason = 'balance')
            RETURNING 1"""
        ),
        {"reason": reason},
    )
    return changed is not None


async def current_billing_hold(session: AsyncSession) -> HoldState | None:
    """Read in the caller's transaction; never cached."""
    row = (
        await session.execute(
            text("SELECT hold_reason, hold_since FROM ln_credit_accounts WHERE id = 'customer'")
        )
    ).one_or_none()
    if row is None or row.hold_reason is None:
        return None
    return HoldState(row.hold_reason, row.hold_since)


async def billing_hold_reason(session: AsyncSession) -> HoldReason | None:
    hold = await current_billing_hold(session)
    return None if hold is None else hold.reason
