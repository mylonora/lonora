# Derived from Rakazo (Apache-2.0): packages/runtime/src/mcp/mcp-oauth.ts
"""Signing in to an MCP server for the person (09 §2.4): metadata discovery, dynamic client
registration and PKCE (S256). The model never sees the URL's state or code or any token."""

import hashlib
import json
import secrets
import time
from base64 import urlsafe_b64encode
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, cast
from urllib.parse import urlencode, urlsplit

import httpx
from lonora_core.user_error import LonoraError
from lonora_db.client import Database
from lonora_security.network import validate_public_url
from lonora_security.secrets import SecretBox, SecretUnreadable
from sqlalchemy import text

from . import servers
from .transport import CheckUrl, check_endpoint

# The API route the provider sends the person back to (apps/api routes/mcp_servers.py).
CALLBACK_PATH = "/api/mcp/oauth/callback"
SESSION_MINUTES = 10
HTTP_TIMEOUT = 20.0
REFRESH_MARGIN = 60
RESPONSE_MAX = 1_000_000


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    challenge = urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=")
    return verifier, challenge.decode()


def oauth_material_secrets(material: dict[str, Any] | None) -> dict[str, str]:
    """Every credential in the material, by a name for the redaction marker."""
    if not material:
        return {}
    client = cast(dict[str, Any], material.get("client") or {})
    found = {
        "MCP_ACCESS_TOKEN": material.get("access_token"),
        "MCP_REFRESH_TOKEN": material.get("refresh_token"),
        "MCP_CLIENT_SECRET": client.get("secret"),
    }
    return {name: value for name, value in found.items() if isinstance(value, str) and value}


def _state_id(state: str) -> str:
    return hashlib.sha256(state.encode()).hexdigest()


@dataclass(frozen=True)
class OAuthBegin:
    url: str
    expires_at: datetime


class McpOAuthBroker:
    def __init__(
        self,
        db: Database,
        box: SecretBox,
        redirect_uri: str,
        *,
        client: httpx.AsyncClient | None = None,
        check_url: CheckUrl = validate_public_url,
    ):
        self.db, self.box, self.redirect_uri = db, box, redirect_uri
        self.client = client or httpx.AsyncClient(follow_redirects=False, timeout=HTTP_TIMEOUT)
        self.check_url = check_url

    async def _json(self, method: str, url: str, **kwargs: Any) -> dict[str, Any]:
        check_endpoint(url)
        await self.check_url(url)
        try:
            response = await self.client.request(method, url, **kwargs)
        except httpx.HTTPError:
            raise LonoraError("mcp_oauth_failed", 502) from None
        if response.is_error or len(response.content) > RESPONSE_MAX:
            raise LonoraError("mcp_oauth_failed", 502)
        try:
            body = response.json()
        except ValueError:
            raise LonoraError("mcp_oauth_failed", 502) from None
        if not isinstance(body, dict):
            raise LonoraError("mcp_oauth_failed", 502)
        return cast(dict[str, Any], body)

    async def _metadata(self, endpoint: str) -> dict[str, Any]:
        parts = urlsplit(endpoint)
        origin = f"https://{parts.netloc}"
        issuer = origin
        try:
            resource = await self._json("GET", f"{origin}/.well-known/oauth-protected-resource")
            servers_list = resource.get("authorization_servers")
            if isinstance(servers_list, list) and servers_list:
                issuer = str(cast(list[Any], servers_list)[0]).rstrip("/")
        except LonoraError:
            pass
        issuer_parts = urlsplit(issuer)
        metadata = await self._json(
            "GET",
            f"https://{issuer_parts.netloc}/.well-known/oauth-authorization-server"
            + issuer_parts.path.rstrip("/"),
        )
        for key in ("authorization_endpoint", "token_endpoint"):
            if not isinstance(metadata.get(key), str):
                raise LonoraError("mcp_oauth_failed", 502)
            check_endpoint(metadata[key])
        return metadata

    async def _register(self, metadata: dict[str, Any]) -> dict[str, Any]:
        endpoint = metadata.get("registration_endpoint")
        if not isinstance(endpoint, str):
            raise LonoraError("mcp_oauth_registration_unsupported", 502)
        body = await self._json(
            "POST",
            endpoint,
            json={
                "client_name": "Lonora",
                "redirect_uris": [self.redirect_uri],
                "grant_types": ["authorization_code", "refresh_token"],
                "response_types": ["code"],
                "token_endpoint_auth_method": "none",
            },
        )
        if not isinstance(body.get("client_id"), str):
            raise LonoraError("mcp_oauth_failed", 502)
        secret = body.get("client_secret")
        return {"id": body["client_id"], "secret": secret if isinstance(secret, str) else None}

    async def begin(self, server_id: str, *, user_id: str, agent_id: str | None) -> OAuthBegin:
        """The URL the person opens to sign in; its pending state is sealed in a session row."""
        async with self.db.sessions.begin() as session:
            server = (
                await session.execute(
                    text("SELECT space_id, endpoint FROM ln_mcp_servers WHERE id = :id"),
                    {"id": server_id},
                )
            ).one_or_none()
        if server is None or not server.endpoint:
            raise LonoraError("mcp_server_not_found", 404)
        metadata = await self._metadata(server.endpoint)
        client = await self._register(metadata)
        verifier, challenge = pkce_pair()
        state = secrets.token_urlsafe(32)
        session_id = _state_id(state)
        expires = datetime.now(UTC) + timedelta(minutes=SESSION_MINUTES)
        pending = {
            "verifier": verifier,
            "client": client,
            "token_endpoint": metadata["token_endpoint"],
            "resource": server.endpoint,
        }
        async with self.db.sessions.begin() as session:
            await session.execute(
                text("""INSERT INTO ln_mcp_oauth_sessions (id, server_id, space_id, user_id,
                        agent_id, endpoint, redirect_uri, oauth_ciphertext, expires_at)
                    VALUES (:id, :server, :space, :user, :agent, :endpoint, :redirect,
                        :sealed, :expires)"""),
                {
                    "id": session_id,
                    "server": server_id,
                    "space": server.space_id,
                    "user": user_id,
                    "agent": agent_id,
                    "endpoint": server.endpoint,
                    "redirect": self.redirect_uri,
                    "sealed": self.box.seal(session_id, _dumps(pending)),
                    "expires": expires,
                },
            )
        query = {
            "response_type": "code",
            "client_id": client["id"],
            "redirect_uri": self.redirect_uri,
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "resource": server.endpoint,
        }
        return OAuthBegin(f"{metadata['authorization_endpoint']}?{urlencode(query)}", expires)

    async def complete(self, state: str, code: str) -> str:
        """Exchange the code once; the session row is consumed whatever happens next."""
        session_id = _state_id(state)
        async with self.db.sessions.begin() as session:
            row = (
                await session.execute(
                    text("""DELETE FROM ln_mcp_oauth_sessions WHERE id = :id
                        RETURNING server_id, space_id, agent_id, redirect_uri, oauth_ciphertext,
                            expires_at"""),
                    {"id": session_id},
                )
            ).one_or_none()
        if row is None or row.expires_at <= datetime.now(UTC):
            raise LonoraError("mcp_oauth_session_expired", 410)
        try:
            pending = _loads(self.box.open(session_id, row.oauth_ciphertext))
        except SecretUnreadable:
            raise LonoraError("mcp_oauth_session_expired", 410) from None
        client = cast(dict[str, Any], pending["client"])
        tokens = await self._token(
            pending["token_endpoint"],
            client,
            {
                "grant_type": "authorization_code",
                "code": code,
                "code_verifier": pending["verifier"],
                "redirect_uri": row.redirect_uri,
                "resource": pending["resource"],
            },
        )
        async with self.db.sessions.begin() as session:
            stored = await servers.oauth_material(session, self.box, row.server_id)
            owner = row.agent_id or await session.scalar(
                text("SELECT id FROM ln_agents WHERE space_id = :space ORDER BY created_at"),
                {"space": row.space_id},
            )
            await servers.save_server_secret(
                session,
                self.box,
                server_id=row.server_id,
                space_id=row.space_id,
                owner_agent_id=str(owner),
                kind=servers.OAUTH_KIND,
                value={
                    **tokens,
                    "client": client,
                    "token_endpoint": pending["token_endpoint"],
                    "resource": pending["resource"],
                    "generation": int((stored or {}).get("generation", 0)) + 1,
                },
            )
            await servers.bump_revision(session, row.server_id)
        return str(row.server_id)

    async def _token(
        self, endpoint: str, client: dict[str, Any], form: dict[str, str]
    ) -> dict[str, Any]:
        form = {**form, "client_id": client["id"]}
        if client.get("secret"):
            form["client_secret"] = client["secret"]
        body = await self._json("POST", endpoint, data=form)
        access = body.get("access_token")
        if not isinstance(access, str) or not access:
            raise LonoraError("mcp_oauth_failed", 502)
        lifetime = body.get("expires_in")
        refresh = body.get("refresh_token")
        return {
            "access_token": access,
            "refresh_token": refresh if isinstance(refresh, str) else form.get("refresh_token"),
            "expires_at": time.time() + lifetime if isinstance(lifetime, int | float) else None,
        }

    async def access_token(self, server_id: str) -> tuple[str | None, dict[str, Any] | None]:
        """A usable access token, refreshed when near expiry. A refresh is written only if no
        other process refreshed first (compare-and-swap on the generation)."""
        for _ in range(2):
            async with self.db.sessions.begin() as session:
                material = await servers.oauth_material(session, self.box, server_id)
            if material is None:
                return None, None
            expires = material.get("expires_at")
            if not isinstance(expires, int | float) or expires > time.time() + REFRESH_MARGIN:
                return str(material["access_token"]), material
            if not material.get("refresh_token"):
                raise LonoraError("mcp_auth_required", 401)
            client = cast(dict[str, Any], material["client"])
            tokens = await self._token(
                material["token_endpoint"],
                client,
                {"grant_type": "refresh_token", "refresh_token": material["refresh_token"]},
            )
            generation = int(material.get("generation", 0))
            updated = {**material, **tokens, "generation": generation + 1}
            async with self.db.sessions.begin() as session:
                space, owner = (
                    await session.execute(
                        text("""SELECT s.space_id, (SELECT id FROM ln_agents
                                WHERE space_id = s.space_id ORDER BY created_at LIMIT 1)
                            FROM ln_mcp_servers s WHERE s.id = :id"""),
                        {"id": server_id},
                    )
                ).one()
                if await servers.save_server_secret(
                    session,
                    self.box,
                    server_id=server_id,
                    space_id=space,
                    owner_agent_id=owner,
                    kind=servers.OAUTH_KIND,
                    value=updated,
                    generation=generation,
                ):
                    return str(updated["access_token"]), updated
        raise LonoraError("mcp_auth_required", 401)


def _dumps(value: dict[str, Any]) -> bytes:
    return json.dumps(value).encode()


def _loads(raw: bytes) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(raw))
