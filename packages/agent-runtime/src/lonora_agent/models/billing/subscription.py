"""The subscription the site last reported; its end is checked here, without a sync."""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True)
class Subscription:
    status: str
    current_period_end: datetime | None


def subscription_active(subscription: Subscription | None, at: datetime) -> bool:
    return (
        subscription is not None
        and subscription.status == "active"
        and subscription.current_period_end is not None
        and subscription.current_period_end > at
    )


async def read_subscription(session: AsyncSession) -> Subscription | None:
    row = (
        await session.execute(
            text("SELECT status, current_period_end FROM ln_subscription WHERE id = 'customer'")
        )
    ).one_or_none()
    return None if row is None else Subscription(row.status, row.current_period_end)
