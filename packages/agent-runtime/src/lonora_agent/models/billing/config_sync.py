"""Pull billing state from Lonora Cloud and report the balance back (07 §4.10.2).

One sync posts ``billing_sync`` to the site at most ten times, one feed page each. Each page is
applied in one transaction with its cursor: a new config version, the verified top-ups and staff
adjustments (once each by source), and the subscription. A failed or malformed answer changes
nothing; the installation keeps its last known state and tries again at the next interval.
"""

import asyncio
import json
import logging
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal, cast
from urllib.parse import urljoin, urlsplit

import httpx
from lonora_bus.v2_events import publish_change
from lonora_db.client import Database
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import BillingConfigError, load_current_config, validate_billing_config
from ..credits.ledger import apply_adjustment, apply_purchase, lock_account
from .hold import evaluate_hold, owner_ids

log = logging.getLogger(__name__)
SITE_URL, SITE_KEY = "LONORA_BROKER_PROVISIONER_URL", "LONORA_BROKER_PROVISIONER_KEY"
MAX_PAGES = 10
LOCK_WAIT_S = 10
SyncTrigger = Literal["interval", "start", "on_demand"]
SitePost = Callable[[dict[str, Any]], Awaitable[dict[str, Any] | None]]

_ID = r"^[0-9a-f]{32}$"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SiteSubscription(_Strict):
    status: Literal["active", "expired", "cancelled"]
    current_period_end: datetime | None


class SitePurchase(_Strict):
    id: str = Field(pattern=_ID)
    kind: Literal["balance"]
    credit_micros: int = Field(gt=0)
    verified_at: datetime


class SiteAdjustment(_Strict):
    id: str = Field(pattern=_ID)
    micros: int
    reason: str
    created_by: str
    created_at: datetime


class SiteWallet(_Strict):
    wallet: str
    network: str


class SyncResponse(_Strict):
    ok: Literal[True]
    subscription: SiteSubscription
    config: dict[str, Any] | None
    purchases: list[SitePurchase]
    adjustments: list[SiteAdjustment]
    cursor: str | None
    more: bool
    payment: SiteWallet | None
    payments: list[dict[str, Any]] = Field(max_length=20)

    def feed(self) -> list[SitePurchase | SiteAdjustment]:
        """Top-ups and adjustments merged in the site's order, by time then id."""
        items: list[SitePurchase | SiteAdjustment] = [*self.purchases, *self.adjustments]
        return sorted(
            items,
            key=lambda i: (i.verified_at if isinstance(i, SitePurchase) else i.created_at, i.id),
        )


@dataclass(frozen=True)
class SyncResult:
    ok: bool
    applied: bool = False


async def site_answer(body: dict[str, Any]) -> tuple[int, dict[str, Any]] | None:
    """POST an installation operation to the site: its status and JSON object, or None when
    the site cannot be reached or answers something else."""
    url, key = os.environ.get(SITE_URL), os.environ.get(SITE_KEY)
    if not url or not key or urlsplit(url).scheme != "https":
        return None
    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
            response = await client.post(
                urljoin(url, "installation"), headers={"Authorization": "Bearer " + key}, json=body
            )
        answer = response.json()
    except (httpx.HTTPError, ValueError) as error:
        log.warning("billing_site_failed error_type=%s", type(error).__name__)
        return None
    if not isinstance(answer, dict):
        return None
    return response.status_code, cast(dict[str, Any], answer)


async def post_site(body: dict[str, Any]) -> dict[str, Any] | None:
    answer = await site_answer(body)
    if answer is None or answer[0] != 200:
        log.warning("billing_site_failed status=%s", None if answer is None else answer[0])
        return None
    return answer[1]


async def billing_sync(
    db: Database, *, trigger: SyncTrigger, holds: bool = False, post: SitePost = post_site
) -> SyncResult:
    """Run one sync unless another is running; a second caller waits up to 10 s for it.
    ``holds`` evaluates the billing hold in the last page's transaction (v2 only)."""
    async with db.engine.connect() as lock:
        for _ in range(LOCK_WAIT_S * 4):
            got = await lock.scalar(text("SELECT pg_try_advisory_lock(hashtext('billing_sync'))"))
            await lock.commit()  # the lock belongs to the connection, not the transaction
            if got:
                break
            await asyncio.sleep(0.25)
        else:
            return SyncResult(ok=False)
        try:
            return await _sync(db, post, holds)
        except Exception:
            log.exception("billing_sync_failed trigger=%s", trigger)
            return SyncResult(ok=False)
        finally:
            await lock.execute(text("SELECT pg_advisory_unlock(hashtext('billing_sync'))"))
            await lock.commit()


async def _sync(db: Database, post: SitePost, holds: bool) -> SyncResult:
    applied = False
    for _page in range(MAX_PAGES):
        async with db.sessions() as session:
            account = (
                await session.execute(
                    text("""SELECT purchases_cursor, config_version, balance_micros, held_micros,
                        hold_reason FROM ln_credit_accounts WHERE id = 'customer'""")
                )
            ).one()
        body = {
            "op": "billing_sync",
            "purchases_after": account.purchases_cursor,
            "config_version": account.config_version or 0,
            "report": {
                "balance_micros": account.balance_micros,
                "held_micros": account.held_micros,
                "hold_reason": account.hold_reason,
            },
        }
        raw = await post(body)
        try:
            answer = None if raw is None else SyncResponse.model_validate(raw)
        except ValidationError as error:
            log.warning("billing_sync_refused errors=%s", error.error_count())
            answer = None
        if answer is None:
            return SyncResult(ok=False, applied=applied)
        async with db.sessions.begin() as session:
            applied |= await _apply(session, answer, holds)
            if holds and not answer.more:
                await evaluate_hold(session, after_sync=True, applied=applied)
        if not answer.more:
            break
    async with db.sessions() as session:
        await load_current_config(session)
    return SyncResult(ok=True, applied=applied)


async def _apply(session: AsyncSession, answer: SyncResponse, holds: bool) -> bool:
    account = await lock_account(session)
    applied = False
    if answer.config is not None:
        applied = await _store_config(session, dict(answer.config), account.config_version or 0)
    config = await load_current_config(session)
    minimum = None if config is None or not holds else config.minimum_balance_micros
    before = (
        await session.execute(
            text("SELECT status, recent_payments FROM ln_subscription WHERE id = 'customer'")
        )
    ).one_or_none()
    for item in answer.feed():
        if isinstance(item, SitePurchase):
            applied |= await apply_purchase(session, item.id, item.credit_micros, item.verified_at)
        else:
            applied |= await apply_adjustment(
                session,
                item.id,
                item.micros,
                reason=item.reason,
                actor=item.created_by,
                created_at=item.created_at,
                minimum_balance_micros=minimum,
            )
    await session.execute(
        text("""UPDATE ln_subscription SET status = :status, current_period_end = :end,
            synced_at = now(), wallet = :wallet, recent_payments = CAST(:payments AS jsonb)
            WHERE id = 'customer'"""),
        {
            "status": answer.subscription.status,
            "end": answer.subscription.current_period_end,
            "wallet": None if answer.payment is None else answer.payment.wallet,
            "payments": json.dumps(answer.payments),
        },
    )
    await session.execute(
        text("""UPDATE ln_credit_accounts SET purchases_cursor = :cursor, last_sync_at = now(),
            updated_at = now() WHERE id = 'customer'"""),
        {"cursor": answer.cursor},
    )
    previous = None if before is None else before.recent_payments
    if isinstance(previous, str):
        previous = json.loads(previous)
    if (
        applied
        or before is None
        or (before.status, previous)
        != (
            answer.subscription.status,
            answer.payments,
        )
    ):
        await publish_change(session, await owner_ids(session), "billing")
    return applied


async def _store_config(session: AsyncSession, raw: dict[str, Any], known: int) -> bool:
    version = raw.pop("version", None)
    if not isinstance(version, int) or version <= known:
        return False
    try:
        validate_billing_config(raw, version)
    except BillingConfigError as error:
        # The installation keeps its last valid config (07 §4.2.5).
        log.error("billing_config_invalid version=%s path=%s", version, error.path)
        return False
    await session.execute(
        text("""INSERT INTO ln_billing_config (version, config) VALUES (:v, CAST(:c AS jsonb))
            ON CONFLICT (version) DO NOTHING"""),
        {"v": version, "c": json.dumps(raw)},
    )
    await session.execute(
        text("""UPDATE ln_credit_accounts SET config_version = :v, updated_at = now()
            WHERE id = 'customer'"""),
        {"v": version},
    )
    await session.execute(text("SELECT pg_notify('billing_config', :v)"), {"v": str(version)})
    return True


async def load_dev_config(db: Database, path: str) -> None:
    """Development only (``LONORA_BILLING=dev-unmetered``): store a config read from a file."""
    raw = json.loads(await asyncio.to_thread(Path(path).read_text))
    version = int(raw.pop("version", 1))
    validate_billing_config(raw, version)
    async with db.sessions.begin() as session:
        await session.execute(
            text("""INSERT INTO ln_billing_config (version, config) VALUES (:v, CAST(:c AS jsonb))
                ON CONFLICT (version) DO UPDATE SET config = excluded.config"""),
            {"v": version, "c": json.dumps(raw)},
        )
        await session.execute(
            text("UPDATE ln_credit_accounts SET config_version = :v WHERE id = 'customer'"),
            {"v": version},
        )
