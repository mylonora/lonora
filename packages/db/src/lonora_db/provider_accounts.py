"""Named accounts for the owner's model providers. Credentials are stored separately."""

from lonora_contracts.model_catalog import ProviderAccount
from lonora_core.user_error import LonoraError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .schema import SettingRow
from .transactions import SettingsRepository

ACCOUNT_PREFIX = "provider-account:"


def account_key(owner_id: str, account_id: str) -> str:
    return ACCOUNT_PREFIX + owner_id + ":" + account_id


async def provider_account(
    session: AsyncSession,
    owner_id: str,
    account_id: str,
    *,
    lock: bool = False,
) -> ProviderAccount:
    row = await session.get(
        SettingRow, account_key(owner_id, account_id), with_for_update=lock, populate_existing=lock
    )
    if row is None:
        raise LonoraError("provider_account_not_found", 404)
    return ProviderAccount.model_validate(row.payload)


async def provider_accounts(session: AsyncSession, owner_id: str) -> list[ProviderAccount]:
    prefix = ACCOUNT_PREFIX + owner_id + ":"
    rows = await session.scalars(
        select(SettingRow)
        .where(SettingRow.key.startswith(prefix, autoescape=True))
        .order_by(SettingRow.key)
    )
    return [ProviderAccount.model_validate(row.payload) for row in rows]


async def put_provider_account(
    session: AsyncSession, owner_id: str, account: ProviderAccount
) -> None:
    await SettingsRepository().put(
        session, account_key(owner_id, account.id), account.model_dump(mode="json")
    )
