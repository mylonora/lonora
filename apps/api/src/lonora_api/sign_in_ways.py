"""Signing in with Google and Telegram, and the owner's ways to sign in (VISION Amendment 8).

The installation checks every sign-in itself: a Google ID token against Google's keys, the
client id the operator configured (``LONORA_GOOGLE_CLIENT_ID``) and the Google subject recorded
for the owner; Telegram's Mini App data against Telegram's own Ed25519 key and the sign-in bot's
public id (``LONORA_TELEGRAM_LOGIN_BOT_ID``), never its token. Each proof carries a one-time
commitment (the token's ``nonce``, the Mini App's ``start_param``): the SHA-256 of a secret only
the app holds and sends here alone, so a proof seen on its way (the operator's site sees it to
find the installation) cannot sign anyone in. A sign-in opens the same owner session as the
password and nothing more.

On Lonora Cloud a change of the owner's ways or password is made on the website account in the
same action (``/api/installation`` with the installation's key); refused there, it is not made.
"""

import base64
import hashlib
import json
import os
import secrets
import time
from typing import Any, cast
from urllib.parse import parse_qsl, urljoin

import httpx
import jwt
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from lonora_core.user_error import LonoraError
from lonora_db.schema import OwnerIdentityRow, OwnerRow
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

GOOGLE_KEYS = "https://www.googleapis.com/oauth2/v3/certs"
GOOGLE_ISSUERS = ("accounts.google.com", "https://accounts.google.com")
# Telegram's key for Mini App data (core.telegram.org/bots/webapps, production).
TELEGRAM_KEY = "e7bf03a2fa4602af4580703d88dda5bb59f32ed8b02a56c187fe7d34caed242d"
FRESH_SECONDS = 600
NO_PASSWORD = "none"
PROVIDERS = ("google", "telegram")
_keys: dict[str, Any] = {"at": 0.0, "keys": []}


def commitment(secret: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()).rstrip(b"=").decode()


def _refused() -> LonoraError:
    return LonoraError("unauthorized", 401)


async def google_keys() -> list[dict[str, Any]]:
    if time.time() - float(_keys["at"]) > 3600 or not _keys["keys"]:
        async with httpx.AsyncClient(timeout=10) as client:
            answer = await client.get(GOOGLE_KEYS)
        if answer.status_code != 200:
            raise LonoraError("sign_in_unavailable", 503)
        _keys["at"], _keys["keys"] = time.time(), answer.json().get("keys", [])
    return cast(list[dict[str, Any]], _keys["keys"])


async def google_subject(id_token: str, secret: str) -> str:
    client_id = os.environ.get("LONORA_GOOGLE_CLIENT_ID", "").strip()
    if not client_id:
        raise LonoraError("sign_in_unavailable", 409)
    try:
        kid = jwt.get_unverified_header(id_token).get("kid")
        key = next((k for k in await google_keys() if k.get("kid") == kid), None)
        if key is None:
            raise _refused()
        claims = jwt.decode(
            id_token,
            jwt.PyJWK(key).key,
            algorithms=["RS256"],
            audience=client_id,
            issuer=GOOGLE_ISSUERS,
            options={"require": ["exp", "sub", "aud", "iss"]},
        )
    except jwt.PyJWTError:
        raise _refused() from None
    if not secret or claims.get("nonce") != commitment(secret):
        raise _refused()
    return str(claims["sub"])


def telegram_subject(init_data: str, secret: str) -> str:
    bot_id = os.environ.get("LONORA_TELEGRAM_LOGIN_BOT_ID", "").strip()
    if not bot_id.isdigit():
        raise LonoraError("sign_in_unavailable", 409)
    fields = dict(parse_qsl(init_data, keep_blank_values=True))
    signature = fields.get("signature", "")
    check = "\n".join(
        sorted(f"{k}={v}" for k, v in fields.items() if k not in {"hash", "signature"})
    )
    try:
        raw = base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4))
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(TELEGRAM_KEY)).verify(
            raw, f"{bot_id}:WebAppData\n{check}".encode()
        )
        user = json.loads(fields.get("user", "{}"))
        fresh = time.time() - int(fields.get("auth_date", "0")) < FRESH_SECONDS
    except (InvalidSignature, ValueError, TypeError):
        raise _refused() from None
    if not fresh or not secret or fields.get("start_param") != commitment(secret):
        raise _refused()
    if not isinstance(user, dict) or not isinstance(cast(dict[str, Any], user).get("id"), int):
        raise _refused()
    return str(cast(dict[str, Any], user)["id"])


async def proven_subject(provider: str, proof: dict[str, Any]) -> str:
    secret = str(proof.get("secret") or "")
    if provider == "google":
        return await google_subject(str(proof.get("id_token") or ""), secret)
    if provider == "telegram":
        return telegram_subject(str(proof.get("init_data") or ""), secret)
    raise LonoraError("invalid_request", 422)


async def identities(session: AsyncSession, owner_id: str) -> dict[str, str]:
    rows = await session.scalars(
        select(OwnerIdentityRow).where(OwnerIdentityRow.owner_id == owner_id)
    )
    return {row.provider: row.subject for row in rows}


async def owner_by_identity(session: AsyncSession, provider: str, subject: str) -> OwnerRow | None:
    row = await session.scalar(
        select(OwnerIdentityRow).where(
            OwnerIdentityRow.provider == provider, OwnerIdentityRow.subject == subject
        )
    )
    return await session.get(OwnerRow, row.owner_id) if row else None


def ways(owner: OwnerRow, known: dict[str, str]) -> dict[str, Any]:
    return {
        "password": owner.password_hash != NO_PASSWORD,
        "google": "google" in known,
        "telegram": "telegram" in known,
        "google_available": bool(os.environ.get("LONORA_GOOGLE_CLIENT_ID", "").strip()),
        "telegram_available": bool(os.environ.get("LONORA_TELEGRAM_LOGIN_BOT_ID", "").strip()),
    }


def site_hash(password: str) -> str:
    """The password as the website stores it (cloud/site/functions/_lib/core.js hashPassword)."""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 100_000).hex()
    return f"pbkdf2-sha256$100000${salt}${digest}"


async def tell_site(change: dict[str, Any]) -> None:
    """The same change on the owner's website account, when this is a Lonora Cloud installation.
    Raises when the website refuses or cannot be reached: then nothing is changed here."""
    url = os.environ.get("LONORA_BROKER_PROVISIONER_URL", "").strip()
    key = os.environ.get("LONORA_BROKER_PROVISIONER_KEY", "").strip()
    if not url or not key:
        return
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            answer = await client.post(
                urljoin(url, "installation"),
                json=change,
                headers={"authorization": "Bearer " + key},
            )
    except httpx.HTTPError:
        raise LonoraError("cloud_account_unavailable", 503) from None
    if answer.status_code == 409:
        raise LonoraError("sign_in_way_taken", 409)
    if answer.status_code != 200:
        raise LonoraError("cloud_account_unavailable", 503)
