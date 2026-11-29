from typing import Any, Literal

from fastapi import APIRouter, Depends, Request, Response
from lonora_auth.account_security import (
    DUMMY_HASH,
    hash_password,
    kept_hash,
    normalize_email,
    verify_password,
)
from lonora_auth.identity import OwnerIdentity
from lonora_auth.sessions import issue_session, revoke
from lonora_contracts.auth import LoginRequest
from lonora_contracts.domain import Contract
from lonora_core.user_error import LonoraError
from lonora_db.owner import get_owner
from lonora_db.push_devices import remove_session_devices
from lonora_db.schema import OwnerIdentityRow, OwnerRow
from sqlalchemy import delete

from .. import sign_in_ways
from ..middleware.auth import require_owner, runtime

router = APIRouter(prefix="/auth")


async def login_session(request: Request, body: LoginRequest) -> tuple[OwnerRow, str, str]:
    rt = runtime(request)
    async with rt.db.sessions() as session, session.begin():
        owner = await get_owner(session)
        valid = verify_password(body.password, owner.password_hash if owner else DUMMY_HASH)
        if owner is None or owner.email != normalize_email(body.email) or not valid:
            raise LonoraError("unauthorized", 401)
        owner.password_hash = kept_hash(body.password, owner.password_hash)
        token, csrf = await issue_session(session, owner, rt.settings.session_seconds)
    return owner, token, csrf


@router.post("/login")
async def login(request: Request, response: Response, body: LoginRequest) -> dict[str, object]:
    rt = runtime(request)
    owner, token, csrf = await login_session(request, body)
    response.set_cookie(
        "lonora_session",
        token,
        httponly=True,
        secure=rt.settings.cookie_secure,
        samesite="strict",
        max_age=rt.settings.session_seconds,
    )
    response.set_cookie(
        "lonora_csrf",
        csrf,
        httponly=False,
        secure=rt.settings.cookie_secure,
        samesite="strict",
        max_age=rt.settings.session_seconds,
    )
    return {"owner": {"id": owner.id, "email": owner.email}, "csrf": csrf}


def mobile_session(
    request: Request, response: Response, owner: OwnerRow, token: str
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return {
        "owner": {"id": owner.id, "email": owner.email},
        "token": token,
        "expires_in": runtime(request).settings.session_seconds,
    }


@router.post("/mobile/login")
async def mobile_login(
    request: Request, response: Response, body: LoginRequest
) -> dict[str, object]:
    owner, token, _ = await login_session(request, body)
    return mobile_session(request, response, owner, token)


class WayProof(Contract):
    """A Google ID token or Telegram's Mini App data, with the secret its commitment hides."""

    id_token: str | None = None
    init_data: str | None = None
    secret: str


Provider = Literal["google", "telegram"]


@router.post("/mobile/{provider}")
async def mobile_way_login(
    request: Request, response: Response, provider: Provider, body: WayProof
) -> dict[str, object]:
    """The owner signs in with Google or Telegram (VISION Amendment 8): the same session as
    the password, opened only for the identity recorded for the owner."""
    subject = await sign_in_ways.proven_subject(provider, body.model_dump())
    rt = runtime(request)
    async with rt.db.sessions() as session, session.begin():
        owner = await sign_in_ways.owner_by_identity(session, provider, subject)
        if owner is None:
            raise LonoraError("unauthorized", 401)
        token, _ = await issue_session(session, owner, rt.settings.session_seconds)
    return mobile_session(request, response, owner, token)


@router.get("/ways")
async def sign_in_ways_list(
    request: Request, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    async with runtime(request).db.sessions() as session:
        row = await get_owner(session)
        assert row is not None
        return sign_in_ways.ways(row, await sign_in_ways.identities(session, owner.id))


@router.post("/ways/{provider}")
async def add_way(
    request: Request,
    provider: Provider,
    body: WayProof,
    owner: OwnerIdentity = Depends(require_owner),
) -> dict[str, Any]:
    """The signed-in owner adds Google or Telegram, here and on the website account at once."""
    subject = await sign_in_ways.proven_subject(provider, body.model_dump())
    rt = runtime(request)
    async with rt.db.sessions() as session, session.begin():
        row = await get_owner(session)
        assert row is not None
        await sign_in_ways.tell_site({"op": "identity", "provider": provider, "subject": subject})
        await session.execute(
            delete(OwnerIdentityRow).where(
                OwnerIdentityRow.owner_id == owner.id, OwnerIdentityRow.provider == provider
            )
        )
        session.add(OwnerIdentityRow(owner_id=owner.id, provider=provider, subject=subject))
        await session.flush()
        return sign_in_ways.ways(row, await sign_in_ways.identities(session, owner.id))


@router.delete("/ways/{provider}")
async def remove_way(
    request: Request, provider: Provider, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    """Removes Google or Telegram; the last way to sign in is never removed."""
    rt = runtime(request)
    async with rt.db.sessions() as session, session.begin():
        row = await get_owner(session)
        assert row is not None
        known = await sign_in_ways.identities(session, owner.id)
        if provider in known:
            others = [p for p in known if p != provider] + (
                ["password"] if sign_in_ways.ways(row, known)["password"] else []
            )
            if not others:
                raise LonoraError("sign_in_last_way", 409)
            await sign_in_ways.tell_site({"op": "identity", "provider": provider, "subject": None})
            await session.execute(
                delete(OwnerIdentityRow).where(
                    OwnerIdentityRow.owner_id == owner.id, OwnerIdentityRow.provider == provider
                )
            )
            known.pop(provider)
        return sign_in_ways.ways(row, known)


class PasswordChange(Contract):
    current: str | None = None
    new: str


@router.post("/password")
async def change_password(
    request: Request, body: PasswordChange, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, bool]:
    """A new password, here and on the website account at once. The current one is needed when
    the owner has one; an owner who signed up with Google or Telegram sets a first one."""
    rt = runtime(request)
    new_hash = hash_password(body.new)
    async with rt.db.sessions() as session, session.begin():
        row = await get_owner(session)
        assert row is not None
        if row.password_hash != sign_in_ways.NO_PASSWORD and not verify_password(
            body.current or "", row.password_hash
        ):
            raise LonoraError("unauthorized", 401)
        await sign_in_ways.tell_site({"op": "password", "hash": sign_in_ways.site_hash(body.new)})
        row.password_hash = new_hash
    return {"changed": True}


@router.get("/session")
async def current(owner: OwnerIdentity = Depends(require_owner)) -> dict[str, str]:
    return {"id": owner.id, "email": owner.email}


@router.post("/logout")
async def logout(
    request: Request, response: Response, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, bool]:
    async with runtime(request).db.sessions() as session, session.begin():
        await revoke(session, owner)
        # Signing out ends push to the phone this session registered (VISION 11.4).
        await remove_session_devices(session, owner.token_hash)
    response.delete_cookie("lonora_session")
    response.delete_cookie("lonora_csrf")
    return {"logged_out": True}
