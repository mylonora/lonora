"""The owner's own Telegram account (VISION Amendment 6), linked in fixed screens of the app.

Sign-in is three steps (phone number, login code, two-step password); none of them, and nothing
of the session, is ever stored outside the encrypted store, logged, or given to a conversation.
A half-finished sign-in is held in this process for ``PENDING`` and then forgotten. Once linked,
the owner chooses the broadcast channels agents may read and watch; unlinking signs the session
out at Telegram and deletes it. Owner session only, as every integration route.
"""

import time
from dataclasses import dataclass
from typing import Any

from fastapi import APIRouter, Depends, Request
from lonora_adapters.channels.telegram_account import TelegramAccount, configured
from lonora_auth.identity import OwnerIdentity
from lonora_contracts.domain import Contract
from lonora_core.user_error import LonoraError
from lonora_db.integrations import IntegrationRepository
from lonora_db.schema import IntegrationRow
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..middleware.auth import require_owner, runtime

router = APIRouter(prefix="/telegram-account")
PENDING = 300
SESSION_SECRET = "telegram_account_session"


@dataclass
class _Pending:
    session: str
    phone: str
    code_hash: str
    needs_password: bool
    expires: float


# One sign-in in progress per owner, in this process only.
_pending: dict[str, _Pending] = {}


class PhoneInput(Contract):
    phone: str = Field(pattern=r"^\+?\d{6,16}$")


class CodeInput(Contract):
    code: str = Field(pattern=r"^\d{3,8}$")


class PasswordInput(Contract):
    password: str = Field(min_length=1, max_length=256)


class ChannelsInput(Contract):
    ids: list[str] = Field(max_length=200)


def _available() -> None:
    if configured() is None:
        raise LonoraError("telegram_account_unavailable", 409)


def _waiting(owner_id: str) -> _Pending:
    pending = _pending.get(owner_id)
    if pending is None or pending.expires < time.monotonic():
        _pending.pop(owner_id, None)
        raise LonoraError("telegram_sign_in_expired", 409)
    return pending


async def _row(session: AsyncSession, owner_id: str) -> IntegrationRow | None:
    return await session.scalar(
        select(IntegrationRow).where(
            IntegrationRow.owner_id == owner_id,
            IntegrationRow.payload["type"].as_string() == "telegram_account",
        )
    )


async def _linked_session(request: Request, owner_id: str) -> tuple[IntegrationRow, str]:
    async with runtime(request).db.sessions() as session:
        row = await _row(session, owner_id)
    if row is None or not row.payload.get("secret_id"):
        raise LonoraError("telegram_account_not_linked", 409)
    value = await runtime(request).services(owner_id).secrets.read(str(row.payload["secret_id"]))
    return row, value


async def _link(request: Request, owner_id: str, value: str) -> None:
    _pending.pop(owner_id, None)
    rt = runtime(request)
    secret_id = await rt.services(owner_id).secrets.write(SESSION_SECRET, value, "integration")
    repository = IntegrationRepository()
    async with rt.db.sessions() as session, session.begin():
        row = await _row(session, owner_id)
        payload = {
            "type": "telegram_account",
            "name": "Telegram",
            "enabled": True,
            "secret_id": secret_id,
        }
        if row is None:
            await repository.create(session, owner_id, payload)
        else:
            await repository.update(
                session, owner_id, row.id, {**row.payload, **payload}, row.version
            )


@router.get("")
async def status(request: Request, owner: OwnerIdentity = Depends(require_owner)) -> dict[str, Any]:
    async with runtime(request).db.sessions() as session:
        row = await _row(session, owner.id)
    pending = _pending.get(owner.id)
    waiting = pending is not None and pending.expires >= time.monotonic()
    return {
        "available": configured() is not None,
        "linked": row is not None,
        "channels": row.payload.get("channels", []) if row else [],
        "signing_in": ("password" if pending.needs_password else "code")
        if pending and waiting
        else None,
    }


@router.post("/start")
async def start(
    request: Request, body: PhoneInput, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, str]:
    _available()
    async with TelegramAccount() as telegram:
        code_hash = await telegram.start(body.phone)
        _pending[owner.id] = _Pending(
            telegram.session(), body.phone, code_hash, False, time.monotonic() + PENDING
        )
    return {"next": "code"}


@router.post("/code")
async def code(
    request: Request, body: CodeInput, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    pending = _waiting(owner.id)
    async with TelegramAccount(pending.session) as telegram:
        done = await telegram.code(pending.phone, body.code, pending.code_hash)
        value = telegram.session()
    if not done:
        pending.session, pending.needs_password = value, True
        return {"next": "password"}
    await _link(request, owner.id, value)
    return {"linked": True}


@router.post("/password")
async def password(
    request: Request, body: PasswordInput, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    pending = _waiting(owner.id)
    if not pending.needs_password:
        raise LonoraError("telegram_sign_in_expired", 409)
    async with TelegramAccount(pending.session) as telegram:
        await telegram.password(body.password)
        value = telegram.session()
    await _link(request, owner.id, value)
    return {"linked": True}


@router.get("/channels")
async def channels(
    request: Request, owner: OwnerIdentity = Depends(require_owner)
) -> list[dict[str, Any]]:
    row, value = await _linked_session(request, owner.id)
    chosen = {str(c["id"]) for c in row.payload.get("channels", [])}
    async with TelegramAccount(value) as telegram:
        found = await telegram.channels()
    return [
        {"id": c.id, "title": c.title, "username": c.username, "chosen": c.id in chosen}
        for c in found
    ]


@router.put("/channels")
async def choose(
    request: Request, body: ChannelsInput, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    row, value = await _linked_session(request, owner.id)
    async with TelegramAccount(value) as telegram:
        followed = {c.id: c.title for c in await telegram.channels()}
    picked = [{"id": i, "title": followed[i]} for i in dict.fromkeys(body.ids) if i in followed]
    rt = runtime(request)
    async with rt.db.sessions() as session, session.begin():
        await IntegrationRepository().update(
            session, owner.id, row.id, {**row.payload, "channels": picked}, row.version
        )
    return {"channels": picked}


@router.delete("")
async def unlink(
    request: Request, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, bool]:
    _pending.pop(owner.id, None)
    rt = runtime(request)
    async with rt.db.sessions() as session:
        row = await _row(session, owner.id)
    if row is None:
        return {"unlinked": False}
    secret_id = row.payload.get("secret_id")
    if secret_id:
        try:
            async with TelegramAccount(
                await rt.services(owner.id).secrets.read(str(secret_id))
            ) as telegram:
                await telegram.sign_out()
        except LonoraError:
            pass  # An ended or unreachable session is deleted all the same.
    async with rt.db.sessions() as session, session.begin():
        await IntegrationRepository().delete(session, owner.id, row.id)
    if secret_id:
        await rt.services(owner.id).secrets.delete(str(secret_id))
    return {"unlinked": True}
