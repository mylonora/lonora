# Derived from Rakazo (Apache-2.0): packages/adapters/src/secrets/bot-secret-request.ts
"""An agent's secrets (09 §4.4): saved values it uses by name and never reads.

`request_secret` is answered by the person through the ask route; `generate_secret`,
`list_secrets`, `secret_request` and `forget_secret` run here. Broker and provider
credentials stay with the trading door and the model gateway: no agent tool lists,
sends or exports them.
"""

import base64
import re
import secrets as random
import string
import uuid
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any, cast
from urllib.parse import urlsplit

import httpx
from lonora_contracts.agent_runtime import ConnectorTool
from lonora_contracts.agent_secrets import WORKSPACE_SECRET_NAME
from lonora_core.user_error import LonoraError
from lonora_db.client import Database
from lonora_security.egress import broker_host_denied
from lonora_security.network import validate_public_url
from lonora_security.secrets import SecretBox, SecretScan, SecretUnreadable
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from ..engine.tools import AgentToolResult, ToolArgs
from ..prompts import secrets_prompt as words
from .run import ToolRun, tool_error, tool_result

AGENT_KINDS = ("api_key", "command_variable")
# Readable only by the trading door and the model gateway (09 §4.4 hard rule).
TRUSTED_READERS = {"broker": frozenset({"trading"}), "provider": frozenset({"models"})}
RESERVED_NAMES = frozenset({"HOME", "USER", "LOGNAME", "SHELL", "PATH", "PWD"})
NAME = re.compile(WORKSPACE_SECRET_NAME)
VALUE_LIMIT = 16_000
RESPONSE_LIMIT = 1_000_000
REQUEST_SECONDS = 30
PAGING_HEADERS = ("link", "x-next-page", "x-total-count", "x-page", "x-per-page")

Handler = Callable[[ToolRun, ToolArgs], Awaitable[AgentToolResult]]


class SecretKindForbidden(Exception):
    """A broker or provider secret asked for by anything but its own reader."""


def open_for(box: SecretBox, kind: str, caller: str, record_id: str, sealed: str) -> str:
    readers = TRUSTED_READERS.get(kind)
    if readers is not None and caller not in readers:
        raise SecretKindForbidden(kind)
    return box.open(record_id, sealed).decode()


def valid_name(name: str) -> bool:
    return bool(NAME.match(name)) and name not in RESERVED_NAMES and not name.startswith("LONORA_")


@dataclass(frozen=True)
class AgentSecret:
    id: str
    name: str
    kind: str
    origin: str | None
    auth: dict[str, Any] | None
    space: bool
    sealed: str


async def agent_secrets(session: AsyncSession, space_id: str, agent_id: str) -> list[AgentSecret]:
    """The agent's own and its space's API credentials and command variables; an agent's
    secret hides a space secret of the same name."""
    rows = (
        await session.execute(
            text("""SELECT id, name, kind, origin, auth, agent_id IS NULL AS space, ciphertext
                FROM ln_secrets WHERE space_id = :space AND kind IN ('api_key', 'command_variable')
                AND (agent_id = :agent OR agent_id IS NULL)
                ORDER BY agent_id IS NULL, name"""),
            {"space": space_id, "agent": agent_id},
        )
    ).all()
    seen: dict[str, AgentSecret] = {}
    for row in rows:
        seen.setdefault(
            row.name,
            AgentSecret(
                row.id, row.name, row.kind, row.origin, row.auth, row.space, row.ciphertext
            ),
        )
    return sorted(seen.values(), key=lambda secret: secret.name)


async def secret_values(
    db: Database, box: SecretBox, space_id: str, agent_id: str
) -> dict[str, str]:
    """Every value a run of this agent may use, by name, for redaction (P-9)."""
    async with db.sessions() as session:
        stored = await agent_secrets(session, space_id, agent_id)
    values: dict[str, str] = {}
    for secret in stored:
        try:
            values[secret.name] = open_for(box, secret.kind, "agent", secret.id, secret.sealed)
        except SecretUnreadable:
            continue
    return values


async def save_secret(
    session: AsyncSession,
    box: SecretBox,
    *,
    space_id: str,
    agent_id: str,
    kind: str,
    name: str,
    value: str,
    origin: str | None = None,
    auth: dict[str, Any] | None = None,
) -> str:
    """Save or replace the agent's secret; the value is sealed to the row's own id."""
    if kind not in AGENT_KINDS:
        raise SecretKindForbidden(kind)
    if not valid_name(name):
        raise LonoraError("secret_name_invalid", 422)
    if not 0 < len(value) <= VALUE_LIMIT:
        raise LonoraError("secret_value_invalid", 422)
    existing = await session.scalar(
        text("""SELECT id FROM ln_secrets WHERE space_id = :space AND agent_id = :agent
            AND kind = :kind AND name = :name FOR UPDATE"""),
        {"space": space_id, "agent": agent_id, "kind": kind, "name": name},
    )
    record_id = existing or str(uuid.uuid4())
    statement = (
        text("""UPDATE ln_secrets SET ciphertext = :sealed, origin = :origin, auth = :auth,
                cipher_version = 2, updated_at = now() WHERE id = :id""")
        if existing
        else text("""INSERT INTO ln_secrets (id, owner_id, space_id, agent_id, kind, name, origin,
                auth, ciphertext, cipher_version, updated_at)
            SELECT :id, owner_id, space_id, id, :kind, :name, :origin, :auth, :sealed, 2, now()
            FROM ln_agents WHERE id = :agent AND space_id = :space""")
    ).bindparams(bindparam("auth", type_=JSONB))
    await session.execute(
        statement,
        {
            "id": record_id,
            "space": space_id,
            "agent": agent_id,
            "kind": kind,
            "name": name,
            "origin": origin,
            "auth": auth,
            "sealed": box.seal(record_id, value.encode()),
        },
    )
    return record_id


def _parameters(properties: dict[str, Any], *required: str) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": properties,
        **({"required": list(required)} if required else {}),
    }


def _tool(
    name: str, label: str, description: str, parameters: dict[str, Any], *, consequential: bool
):
    return ConnectorTool(
        name=name,
        label=label,
        connector="builtin",
        category="secrets",
        execution_mode="sequential" if name == "request_secret" else "parallel",
        consequential=consequential,
        mutates_money=False,
        description=description,
        parameters=parameters,
    )


_NAME = {"type": "string", "minLength": 1, "maxLength": 64}
REQUEST_SECRET = _tool(
    "request_secret",
    "Request secret",
    words.REQUEST_SECRET,
    _parameters(
        {
            "name": {**_NAME, "description": words.REQUEST_SECRET_NAME},
            "purpose": {
                "type": "string",
                "minLength": 1,
                "maxLength": 500,
                "description": words.REQUEST_SECRET_PURPOSE,
            },
            "origin": {
                "type": "string",
                "maxLength": 300,
                "description": words.REQUEST_SECRET_ORIGIN,
            },
            "header": {
                "type": "object",
                "additionalProperties": False,
                "description": words.REQUEST_SECRET_HEADER,
                "properties": {
                    "kind": {
                        "type": "string",
                        "enum": ["bearer", "header", "basic"],
                        "description": words.REQUEST_SECRET_HEADER_KIND,
                    },
                    "name": {
                        "type": "string",
                        "maxLength": 100,
                        "description": words.REQUEST_SECRET_HEADER_NAME,
                    },
                },
                "required": ["kind"],
            },
            "one_time_code": {"type": "boolean", "description": words.REQUEST_SECRET_ONE_TIME_CODE},
        },
        "name",
        "purpose",
    ),
    consequential=False,
)
GENERATE_SECRET = _tool(
    "generate_secret",
    "Generate secret",
    words.GENERATE_SECRET,
    _parameters(
        {
            "name": {**_NAME, "description": words.REQUEST_SECRET_NAME},
            "length": {
                "type": "integer",
                "minimum": 16,
                "maximum": 128,
                "description": words.GENERATE_SECRET_LENGTH,
            },
            "alphabet": {
                "type": "string",
                "minLength": 10,
                "maxLength": 200,
                "description": words.GENERATE_SECRET_ALPHABET,
            },
        },
        "name",
    ),
    consequential=False,
)
LIST_SECRETS = _tool(
    "list_secrets", "List secrets", words.LIST_SECRETS, _parameters({}), consequential=False
)
SECRET_REQUEST = _tool(
    "secret_request",
    "Request with secret",
    words.SECRET_REQUEST,
    _parameters(
        {
            "name": {**_NAME, "description": words.SECRET_REQUEST_NAME},
            "url": {"type": "string", "maxLength": 4000, "description": words.SECRET_REQUEST_URL},
            "method": {
                "type": "string",
                "enum": ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"],
                "description": words.SECRET_REQUEST_METHOD,
            },
            "headers": {
                "type": "object",
                "additionalProperties": {"type": "string", "maxLength": 2000},
                "description": words.SECRET_REQUEST_HEADERS,
            },
            "body": {
                "type": "string",
                "maxLength": 200_000,
                "description": words.SECRET_REQUEST_BODY,
            },
        },
        "name",
        "url",
        "method",
    ),
    consequential=True,
)
FORGET_SECRET = _tool(
    "forget_secret",
    "Forget secret",
    words.FORGET_SECRET,
    _parameters({"name": {**_NAME, "description": words.FORGET_SECRET_NAME}}, "name"),
    consequential=True,
)


def https_origin(value: str) -> str | None:
    parts = urlsplit(value.strip())
    if (
        parts.scheme != "https"
        or not parts.hostname
        or parts.username
        or parts.password
        or parts.path not in ("", "/")
        or parts.query
        or parts.fragment
    ):
        return None
    port = "" if parts.port in (None, 443) else f":{parts.port}"
    return f"https://{parts.hostname.lower()}{port}"


def _auth_header(auth: Mapping[str, Any] | None, value: str) -> tuple[str, str]:
    kind = (auth or {}).get("kind", "bearer")
    if kind == "header" and (auth or {}).get("name"):
        return str(cast(Mapping[str, Any], auth)["name"]), value
    if kind == "basic":
        return "Authorization", "Basic " + base64.b64encode(value.encode()).decode()
    return "Authorization", f"Bearer {value}"


def secret_handlers(
    box: SecretBox,
    *,
    client: Callable[[], httpx.AsyncClient] | None = None,
    check_url: Callable[[str], Awaitable[object]] = validate_public_url,
) -> dict[str, Handler]:
    """The handlers of the secret tools run here; `request_secret` pauses in the tool host."""
    make_client = client or (
        lambda: httpx.AsyncClient(follow_redirects=False, timeout=REQUEST_SECONDS)
    )

    async def find(run: ToolRun, name: str) -> AgentSecret | None:
        async with run.db.sessions() as session:
            stored = await agent_secrets(session, run.space_id, run.agent_id)
        return next((secret for secret in stored if secret.name == name), None)

    async def list_secrets(run: ToolRun, args: ToolArgs) -> AgentToolResult:
        async with run.db.sessions() as session:
            stored = await agent_secrets(session, run.space_id, run.agent_id)
        return tool_result(
            {
                "secrets": [
                    {
                        "name": secret.name,
                        "kind": "api credential"
                        if secret.kind == "api_key"
                        else "command variable",
                        **({"origin": secret.origin} if secret.origin else {}),
                        "scope": "space" if secret.space else "agent",
                    }
                    for secret in stored
                ]
            }
        )

    async def generate_secret(run: ToolRun, args: ToolArgs) -> AgentToolResult:
        name = str(args["name"])
        if not valid_name(name):
            return tool_error(words.REQUEST_SECRET_BAD_NAME)
        alphabet = str(args.get("alphabet") or string.ascii_letters + string.digits)
        value = "".join(random.choice(alphabet) for _ in range(int(args.get("length", 32))))
        async with run.db.sessions.begin() as session:
            await save_secret(
                session,
                box,
                space_id=run.space_id,
                agent_id=run.agent_id,
                kind="command_variable",
                name=name,
                value=value,
            )
        return tool_result({"saved": name})

    async def forget_secret(run: ToolRun, args: ToolArgs) -> AgentToolResult:
        name = str(args["name"])
        secret = await find(run, name)
        if secret is None:
            return tool_error(words.SECRET_UNKNOWN)
        async with run.db.sessions.begin() as session:
            await session.execute(text("DELETE FROM ln_secrets WHERE id = :id"), {"id": secret.id})
        return tool_result({"result": words.SECRET_FORGOTTEN.format(name=name)})

    async def secret_request(run: ToolRun, args: ToolArgs) -> AgentToolResult:
        secret = await find(run, str(args["name"]))
        if secret is None:
            return tool_error(words.SECRET_UNKNOWN)
        if secret.kind != "api_key" or not secret.origin:
            return tool_error(words.SECRET_NOT_API_KEY)
        url = str(args["url"])
        parts = urlsplit(url)
        if parts.username or parts.password or parts.fragment or not parts.hostname:
            return tool_error(words.SECRET_URL_REFUSED)
        if broker_host_denied(parts.hostname):
            return tool_error(words.SECRET_HOST_DENIED)
        if https_origin(f"{parts.scheme}://{parts.netloc}") != secret.origin:
            return tool_error(words.SECRET_ORIGIN_MISMATCH.format(origin=secret.origin))
        try:
            value = open_for(box, secret.kind, "agent", secret.id, secret.sealed)
        except SecretUnreadable:
            return tool_error(words.SECRET_UNREADABLE)
        scan = SecretScan({secret.name: value})
        try:
            await check_url(url)
        except LonoraError as error:
            return tool_error(words.SECRET_REQUEST_FAILED.format(error=error.code))
        header, header_value = _auth_header(secret.auth, value)
        headers = {
            key: item
            for key, item in cast(Mapping[str, str], args.get("headers") or {}).items()
            if key.lower() != header.lower()
        }
        headers[header] = header_value
        try:
            async with make_client() as http:
                async with http.stream(
                    str(args["method"]), url, headers=headers, content=args.get("body")
                ) as response:
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        body += chunk
                        if len(body) > RESPONSE_LIMIT:
                            del body[RESPONSE_LIMIT:]
                            break
        except httpx.HTTPError as error:
            return tool_error(
                words.SECRET_REQUEST_FAILED.format(error=scan.text(type(error).__name__))
            )
        result: dict[str, Any] = {"status": response.status_code}
        if response.is_redirect:
            result["location"] = scan.text(response.headers.get("location", ""))
        paging = {
            key: scan.text(response.headers[key])
            for key in PAGING_HEADERS
            if key in response.headers
        }
        if paging:
            result["headers"] = paging
        if response.links:
            result["links"] = scan.data(
                {rel: link.get("url", "") for rel, link in response.links.items()}
            )
        result["body"] = scan.text(bytes(body).decode(errors="replace"))
        if len(body) >= RESPONSE_LIMIT:
            result["truncated"] = True
        return tool_result(result, is_error=response.status_code >= 400)

    return {
        "list_secrets": list_secrets,
        "generate_secret": generate_secret,
        "forget_secret": forget_secret,
        "secret_request": secret_request,
    }
