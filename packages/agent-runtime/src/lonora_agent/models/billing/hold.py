"""The installation's billing hold: setting, switching and clearing it (07 §4.11.1).

While a hold is set no new billable AI activity starts; nothing is deleted. ``subscription``
outranks ``balance``. Only a sync clears a hold, and only with the subscription active and the
balance above the minimum; the periodic check and a refused reservation only set or switch it.
"""

import os
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from lonora_bus.v2_events import publish_change
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ...notifications import push
from ...notifications.billing_notice import PERSON_TRIGGERS, post_billing_notice
from ...runs.jobs import enqueue_job, record_marker
from ..config import load_current_config
from .subscription import read_subscription, subscription_active

HoldReason = Literal["balance", "subscription"]


@dataclass(frozen=True)
class HoldState:
    reason: HoldReason
    since: datetime


def dev_unmetered() -> bool:
    return os.environ.get("LONORA_BILLING") == "dev-unmetered"


async def owner_ids(session: AsyncSession) -> list[str]:
    return list(
        await session.scalars(
            text("SELECT DISTINCT user_id FROM ln_space_members WHERE role = 'owner'")
        )
    )


async def notify_owner(session: AsyncSession, key: str, hold: HoldState) -> None:
    """Record the owner notification once per transition and tell open apps to re-read billing.
    The push goes with the first record of the transition (11 §8)."""
    since = hold.since.isoformat()
    owners = await owner_ids(session)
    if await record_marker(
        session,
        f"billing:{key}:{since}",
        {"kind": "billing", "key": key, "hold_reason": hold.reason},
    ):
        await push.notify_owner(session, owners, key=key, hold_reason=hold.reason, since=since)
    await publish_change(session, owners, "billing")


async def cancel_queued_runs(session: AsyncSession, hold: HoldState) -> None:
    """Cancel every run not yet started; a person's run gets a notice in its thread."""
    rows = (
        await session.execute(
            text("""UPDATE ln_runs SET status = 'cancelled', error_code = 'billing_hold',
                    wake_at = NULL, finished_at = now(), updated_at = now()
                WHERE status = 'queued' RETURNING id, trigger, thread_id, agent_id""")
        )
    ).all()
    for row in rows:
        if row.trigger in PERSON_TRIGGERS:
            await post_billing_notice(
                session,
                thread_id=row.thread_id,
                agent_id=row.agent_id,
                reason=hold.reason,
                stopped="run",
                run_id=row.id,
                hold_since=hold.since,
            )


async def set_hold(session: AsyncSession, reason: HoldReason) -> bool:
    """Set or switch the hold on the locked account row. Returns whether it changed."""
    current = await _read_hold(session)
    if current is not None and (current.reason == reason or current.reason == "subscription"):
        return False
    since = await session.scalar(
        text("""UPDATE ln_credit_accounts SET hold_reason = :reason,
                hold_since = COALESCE(hold_since, now()), updated_at = now()
            WHERE id = 'customer' RETURNING hold_since"""),
        {"reason": reason},
    )
    hold = HoldState(reason, since)
    if current is None:
        await cancel_queued_runs(session, hold)
    await notify_owner(session, f"billing.hold.{reason}", hold)
    return True


async def evaluate_hold(session: AsyncSession, *, after_sync: bool, applied: bool = False) -> None:
    """Set, switch or (after a sync) clear the hold from the current state. The caller holds
    the account row lock. Holds are evaluated only under the v2 engine."""
    config = await load_current_config(session)
    account = (
        await session.execute(
            text("""SELECT balance_micros, hold_reason, hold_since, last_sync_at
                FROM ln_credit_accounts WHERE id = 'customer'""")
        )
    ).one()
    if dev_unmetered() or config is None or account.last_sync_at is None:
        return  # no state yet (07 §4.2.5)
    subscribed = subscription_active(await read_subscription(session), datetime.now(UTC))
    if not subscribed:
        await set_hold(session, "subscription")
    elif account.balance_micros <= config.minimum_balance_micros:
        if account.hold_reason == "subscription":
            # Renewed, but the balance is still too low.
            await session.execute(
                text("""UPDATE ln_credit_accounts SET hold_reason = 'balance', updated_at = now()
                    WHERE id = 'customer'""")
            )
            await notify_owner(
                session, "billing.hold.balance", HoldState("balance", account.hold_since)
            )
        else:
            await set_hold(session, "balance")
    elif (
        account.hold_reason is not None
        and after_sync
        and (account.hold_reason == "subscription" or applied)
    ):
        since: datetime = account.hold_since
        await session.execute(
            text("""UPDATE ln_credit_accounts SET hold_reason = NULL, hold_since = NULL,
                updated_at = now() WHERE id = 'customer'""")
        )
        await enqueue_job(
            session,
            f"resume_after_hold:{since.isoformat()}",
            "resume_after_hold",
            {"hold_since": since.isoformat()},
        )
        await publish_change(session, await owner_ids(session), "billing")


async def _read_hold(session: AsyncSession) -> HoldState | None:
    row = (
        await session.execute(
            text("""SELECT hold_reason, hold_since FROM ln_credit_accounts
                WHERE id = 'customer' AND last_sync_at IS NOT NULL""")
        )
    ).one_or_none()
    if row is None or row.hold_reason is None:
        return None
    return HoldState(row.hold_reason, row.hold_since)


async def current_billing_hold(session: AsyncSession) -> HoldState | None:
    """Read in the caller's transaction; never cached. None in development's unmetered mode
    and before the first sync (07 §4.2.5)."""
    return None if dev_unmetered() else await _read_hold(session)


async def billing_hold_reason(session: AsyncSession) -> HoldReason | None:
    hold = await current_billing_hold(session)
    return None if hold is None else hold.reason
