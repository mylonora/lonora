"""Signing in with Google and Telegram on an installation (VISION Amendment 8, plan 2.4).

The installation checks each proof itself, with test keys made here in place of Google's and
Telegram's: the recorded identity, the audience, the expiry and the one-time commitment decide;
nothing the operator's site sees or holds opens a session; the last way to sign in stays; a new
password and each added or removed way reach the website account in the same action.
"""

import base64
import hashlib
import json
import os
import time
from collections.abc import Generator
from contextlib import contextmanager
from typing import Any
from unittest.mock import patch
from urllib.parse import urlencode
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ed25519, rsa
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

CLIENT = "123-web.apps.googleusercontent.com"
PASSWORD = os.environ.get("LONORA_UI_TEST_PASSWORD", "ci-only-owner-password")
BOT_ID = "777000111"
GOOGLE = rsa.generate_private_key(public_exponent=65537, key_size=2048)
TELEGRAM = ed25519.Ed25519PrivateKey.generate()
TELEGRAM_HEX = TELEGRAM.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()


def commitment(secret: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()).rstrip(b"=").decode()


def id_token(secret: str, **claims: Any) -> str:
    now = int(time.time())
    body = {
        "iss": "https://accounts.google.com",
        "aud": CLIENT,
        "sub": "g-1001",
        "iat": now,
        "exp": now + 3600,
        "nonce": commitment(secret),
        **claims,
    }
    return jwt.encode(body, GOOGLE, algorithm="RS256", headers={"kid": "test-key"})


def init_data(secret: str, user_id: int = 4242, age: int = 0, key: Any = TELEGRAM) -> str:
    fields = {
        "auth_date": str(int(time.time()) - age),
        "start_param": commitment(secret),
        "user": json.dumps({"id": user_id, "first_name": "Sara"}),
    }
    check = "\n".join(sorted(f"{k}={v}" for k, v in fields.items()))
    signature = base64.urlsafe_b64encode(key.sign(f"{BOT_ID}:WebAppData\n{check}".encode()))
    return urlencode({**fields, "signature": signature.rstrip(b"=").decode(), "hash": "x"})


@contextmanager
def providers(site: list[dict[str, Any]] | None = None) -> Generator[None]:
    from jwt.algorithms import RSAAlgorithm
    from lonora_api import sign_in_ways

    jwk = json.loads(RSAAlgorithm.to_jwk(GOOGLE.public_key()))

    async def keys() -> list[dict[str, Any]]:
        return [{**jwk, "kid": "test-key", "alg": "RS256"}]

    async def tell(change: dict[str, Any]) -> None:
        if site is not None:
            site.append(change)

    with (
        patch.dict(
            os.environ,
            {"LONORA_GOOGLE_CLIENT_ID": CLIENT, "LONORA_TELEGRAM_LOGIN_BOT_ID": BOT_ID},
        ),
        patch.object(sign_in_ways, "google_keys", keys),
        patch.object(sign_in_ways, "TELEGRAM_KEY", TELEGRAM_HEX),
        patch.object(sign_in_ways, "tell_site", tell),
    ):
        yield


async def apply_ways(fixture: Any, ways: dict[str, str], password_hash: str | None = None) -> str:
    """Gives the shared test owner these identities (and password hash); returns the hash before."""
    from lonora_db.owner import get_owner
    from lonora_db.schema import OwnerIdentityRow
    from sqlalchemy import delete

    async with fixture.runtime.db.sessions() as session, session.begin():
        owner: Any = await get_owner(session)
        await session.execute(delete(OwnerIdentityRow).where(OwnerIdentityRow.owner_id == owner.id))
        for provider, subject in ways.items():
            session.add(OwnerIdentityRow(owner_id=owner.id, provider=provider, subject=subject))
        before = owner.password_hash
        if password_hash is not None:
            owner.password_hash = password_hash
        return before


async def session_works(fixture: Any, token: str) -> bool:
    """Whether a bearer token alone (no cookie of the test's own sign-in) is an owner session."""
    import httpx

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=fixture.app), base_url=fixture.client.base_url
    ) as bare:
        answer = await bare.get("/api/auth/session", headers={"authorization": "Bearer " + token})
    return answer.status_code == 200


@pytest.mark.asyncio
async def test_google_and_telegram_open_an_owner_session_for_the_recorded_identity_only() -> None:
    from check_streaming import Fixture

    fixture = await Fixture().open()
    try:
        with providers():
            before = await apply_ways(fixture, {"google": "g-1001", "telegram": "4242"})
            secret = uuid4().hex
            signed = await fixture.client.post(
                "/api/auth/mobile/google", json={"id_token": id_token(secret), "secret": secret}
            )
            assert signed.status_code == 200, signed.text
            assert await session_works(fixture, signed.json()["token"])
            signed = await fixture.client.post(
                "/api/auth/mobile/telegram", json={"init_data": init_data(secret), "secret": secret}
            )
            assert signed.status_code == 200, signed.text
            assert await session_works(fixture, signed.json()["token"])

            refused = [
                ("google", {"id_token": id_token(secret, sub="g-other"), "secret": secret}),
                (
                    "google",
                    {
                        "id_token": id_token(secret, aud="other.apps.googleusercontent.com"),
                        "secret": secret,
                    },
                ),
                (
                    "google",
                    {"id_token": id_token(secret, exp=int(time.time()) - 5), "secret": secret},
                ),
                ("google", {"id_token": id_token(secret)[:-4] + "AAAA", "secret": secret}),
                ("telegram", {"init_data": init_data(secret, user_id=99), "secret": secret}),
                ("telegram", {"init_data": init_data(secret, age=3600), "secret": secret}),
                (
                    "telegram",
                    {
                        "init_data": init_data(secret, key=ed25519.Ed25519PrivateKey.generate()),
                        "secret": secret,
                    },
                ),
                # What the operator's site sees on the way: the proof without the app's secret.
                ("google", {"id_token": id_token(secret), "secret": "guessed"}),
                ("telegram", {"init_data": init_data(secret), "secret": ""}),
            ]
            for provider, proof in refused:
                answer = await fixture.client.post(f"/api/auth/mobile/{provider}", json=proof)
                assert answer.status_code == 401, (provider, answer.text)
            await apply_ways(fixture, {}, before)
    finally:
        await fixture.close()


@pytest.mark.asyncio
async def test_nothing_the_site_holds_signs_in() -> None:
    from check_streaming import Fixture

    fixture = await Fixture().open()
    key = "sara." + uuid4().hex
    try:
        with providers(), patch.dict(os.environ, {"LONORA_BROKER_PROVISIONER_KEY": key}):
            # The installation's key for the operator's services is no session.
            assert not await session_works(fixture, key)
            # The owner's identities alone (what the site hands over at activation) are no proof.
            for provider, proof in [
                ("google", {"secret": uuid4().hex}),
                ("telegram", {"init_data": "user=%7B%22id%22%3A4242%7D", "secret": "x"}),
            ]:
                answer = await fixture.client.post(f"/api/auth/mobile/{provider}", json=proof)
                assert answer.status_code == 401
    finally:
        await fixture.close()


@pytest.mark.asyncio
async def test_ways_are_added_and_removed_with_the_website_account_and_the_last_one_stays() -> None:
    from check_streaming import Fixture

    fixture = await Fixture().open()
    site: list[dict[str, Any]] = []
    try:
        with providers(site):
            before = await apply_ways(fixture, {})
            secret = uuid4().hex
            added: Any = await fixture.request(
                "POST", "/auth/ways/google", {"id_token": id_token(secret), "secret": secret}
            )
            assert added["google"] is True and added["password"] is True
            assert site == [{"op": "identity", "provider": "google", "subject": "g-1001"}]
            await fixture.request(
                "POST", "/auth/ways/telegram", {"init_data": init_data(secret), "secret": secret}
            )
            removed: Any = await fixture.request("DELETE", "/auth/ways/telegram")
            assert removed["telegram"] is False
            assert site[-1] == {"op": "identity", "provider": "telegram", "subject": None}
            # An owner without a password keeps their last way.
            await apply_ways(fixture, {"google": "g-1001"}, "none")
            last = await fixture.client.delete("/api/auth/ways/google")
            assert last.status_code == 409 and last.json()["code"] == "sign_in_last_way"
            ways: Any = await fixture.request("GET", "/auth/ways")
            assert ways == {
                "password": False,
                "google": True,
                "telegram": False,
                "google_available": True,
                "telegram_available": True,
            }
            await apply_ways(fixture, {}, before)
    finally:
        await fixture.close()


@pytest.mark.asyncio
async def test_a_new_password_is_set_here_and_on_the_website_account_at_once() -> None:
    from check_streaming import Fixture
    from lonora_auth.account_security import verify_password
    from lonora_db.owner import get_owner

    fixture = await Fixture().open()
    site: list[dict[str, Any]] = []
    async with fixture.runtime.db.sessions() as session:
        owner: Any = await get_owner(session)
        email, before = owner.email, owner.password_hash
    try:
        with providers(site):
            wrong = await fixture.client.post(
                "/api/auth/password",
                json={"current": "not-the-password", "new": "a brand new password"},
            )
            assert wrong.status_code == 401 and site == []
            changed = await fixture.client.post(
                "/api/auth/password",
                json={"current": PASSWORD, "new": "a brand new password"},
            )
            assert changed.status_code == 200, changed.text
            assert site[0]["op"] == "password"
            # The website gets its own hash of the new password, never the password itself.
            assert "a brand new password" not in json.dumps(site)
            assert verify_password("a brand new password", site[0]["hash"])
            login = await fixture.client.post(
                "/api/auth/mobile/login", json={"email": email, "password": "a brand new password"}
            )
            assert login.status_code == 200
    finally:
        async with fixture.runtime.db.sessions() as session, session.begin():
            owner = await get_owner(session)
            owner.password_hash = before
        await fixture.close()


@pytest.mark.asyncio
async def test_the_owner_import_takes_the_identities_and_no_password() -> None:
    from check_streaming import Fixture
    from lonora_auth.owner_policy import import_owner
    from lonora_core.user_error import LonoraError

    fixture = await Fixture().open()  # the shared database already has its owner
    try:
        async with fixture.runtime.db.sessions() as session:
            with pytest.raises(LonoraError) as nothing:
                await import_owner(session, "new@example.com", "none")
            assert nothing.value.code == "invalid_request"
            with pytest.raises(LonoraError) as unknown:
                await import_owner(session, "new@example.com", "none", {"github": "x"})
            assert unknown.value.code == "invalid_request"
            with pytest.raises(LonoraError) as taken:
                await import_owner(session, "new@example.com", "none", {"google": "g-1"})
            assert taken.value.code == "owner_already_initialized"
    finally:
        await fixture.close()
