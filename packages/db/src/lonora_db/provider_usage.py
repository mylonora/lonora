"""One cached subscription reading per connection, shared by every caller."""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Literal

from lonora_contracts.domain import Contract, new_id, utcnow
from lonora_contracts.model_catalog import PlanUsageWindow, ProviderAccount
from lonora_core.user_error import LonoraError
from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from .client import Database
from .provider_accounts import provider_account
from .transactions import SettingsRepository

READ_PACE = timedelta(minutes=5)
MAX_BACKOFF = timedelta(hours=1)


class SubscriptionReading(Contract):
    connection_revision: int
    state: Literal["reported", "unreported", "unavailable"] = "unreported"
    windows: list[PlanUsageWindow] = Field(default_factory=list[PlanUsageWindow])
    checked_at: datetime | None = None
    next_read: datetime | None = None
    read_id: str | None = None
    failures: int = 0

    def public(self) -> dict[str, object]:
        data = self.model_dump(mode="json", include={"state", "windows", "checked_at"})
        if self.state == "unreported" and self.checked_at is None and self.read_id is not None:
            data["state"] = "checking"
        return data


def usage_key(owner_id: str, account_id: str) -> str:
    return "provider-usage:" + owner_id + ":" + account_id


async def current_reading(
    session: AsyncSession,
    owner_id: str,
    account: ProviderAccount,
) -> SubscriptionReading:
    saved = await SettingsRepository().get(session, usage_key(owner_id, account.id), fresh=True)
    if (
        saved.get("connection_revision") != account.connection_revision
        or account.status != "connected"
    ):
        return SubscriptionReading(connection_revision=account.connection_revision)
    return SubscriptionReading.model_validate(saved)


async def subscription_allowance(
    db: Database,
    owner_id: str,
    account: ProviderAccount,
    read: Callable[[], Awaitable[list[PlanUsageWindow] | None]] | None,
    *,
    now: Callable[[], datetime] = utcnow,
) -> SubscriptionReading:
    key = usage_key(owner_id, account.id)
    settings = SettingsRepository()
    read_id = new_id()
    async with db.sessions() as session, session.begin():
        account = await provider_account(session, owner_id, account.id, lock=True)
        cached = await current_reading(session, owner_id, account)
        if (
            read is None
            or account.status != "connected"
            or (cached.next_read and cached.next_read > now())
        ):
            return cached
        claimed = cached.model_copy(update={"read_id": read_id, "next_read": now() + READ_PACE})
        await settings.put(session, key, claimed.model_dump(mode="json"))
    failed = False
    try:
        async with asyncio.timeout(90):
            windows = await read()
    except (LonoraError, OSError, TimeoutError):
        windows, failed = None, True
    async with db.sessions() as session, session.begin():
        account = await provider_account(session, owner_id, account.id, lock=True)
        current = await current_reading(session, owner_id, account)
        if current.read_id != read_id:
            return current  # The connection changed or the next reader took over.
        checked = now()
        if failed:
            count = min(current.failures + 1, 16)
            reading = current.model_copy(
                update={
                    "read_id": None,
                    "failures": count,
                    "next_read": checked + min(READ_PACE * (2**count), MAX_BACKOFF),
                    "state": current.state if current.windows else "unavailable",
                }
            )
        else:
            reading = current.model_copy(
                update={
                    "read_id": None,
                    "failures": 0,
                    "next_read": checked + READ_PACE,
                    "checked_at": checked,
                    "windows": windows or [],
                    "state": "reported" if windows else "unreported",
                }
            )
        await settings.put(session, key, reading.model_dump(mode="json"))
        return reading


async def record_usage_window(
    session: AsyncSession,
    owner_id: str,
    account_id: str,
    revision: int,
    window: PlanUsageWindow,
) -> None:
    account = await provider_account(session, owner_id, account_id, lock=True)
    if account.connection_revision != revision or account.status != "connected":
        return
    current = await current_reading(session, owner_id, account)
    windows = [
        saved
        for saved in current.windows
        if (saved.kind, saved.model) != (window.kind, window.model)
    ]
    windows.append(window)
    reading = current.model_copy(
        update={"state": "reported", "windows": windows, "checked_at": utcnow()}
    )
    await SettingsRepository().put(
        session, usage_key(owner_id, account_id), reading.model_dump(mode="json")
    )
