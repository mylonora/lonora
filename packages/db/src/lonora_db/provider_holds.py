"""Limit resets observed through one owner account and one model."""

from datetime import datetime
from hashlib import sha256

from lonora_contracts.domain import utcnow
from lonora_contracts.model_catalog import ProviderAccount
from lonora_contracts.model_routing import ModelAvailabilityHold, ModelSelection
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from .attention import raise_system_attention
from .provider_accounts import provider_account
from .transactions import SettingsRepository


def hold_key(owner_id: str, selection: ModelSelection) -> str:
    identity = ":".join((owner_id, selection.provider, selection.account_id or "", selection.model))
    return "provider-hold:" + sha256(identity.encode()).hexdigest()


async def model_hold(
    session: AsyncSession,
    owner_id: str,
    selection: ModelSelection,
    account: ProviderAccount,
    *,
    now: datetime | None = None,
) -> ModelAvailabilityHold | None:
    saved = await SettingsRepository().get(session, hold_key(owner_id, selection))
    try:
        value = ModelAvailabilityHold.model_validate(saved)
    except ValidationError:
        return None
    if value.account_revision != account.connection_revision or value.until <= (now or utcnow()):
        return None
    return value


async def record_model_hold(
    session: AsyncSession,
    owner_id: str,
    selection: ModelSelection,
    value: ModelAvailabilityHold,
    *,
    agent_id: str | None = None,
) -> bool:
    if selection.account_id is None:
        return False
    account = await provider_account(session, owner_id, selection.account_id, lock=True)
    if (
        account.provider != selection.provider
        or account.connection_revision != value.account_revision
    ):
        return False
    current = await model_hold(session, owner_id, selection, account)
    if current is not None and current.until >= value.until:
        return False
    await SettingsRepository().put(
        session, hold_key(owner_id, selection), value.model_dump(mode="json")
    )
    if current is None:
        window = value.reset_at or value.until
        await raise_system_attention(
            session,
            owner_id,
            "provider_usage_limited",
            f"{account.id}:{account.connection_revision}:{int(window.timestamp()) // 60}",
            {
                "provider": account.provider,
                "account": account.name,
                "model": selection.model,
                "reason": value.reason,
                "reset_at": value.reset_at.isoformat() if value.reset_at else None,
            },
            agent_id=agent_id,
        )
    return True
