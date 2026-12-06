# Derived from Rakazo (Apache-2.0): packages/runtime/src/mcp/mcp-connector.ts
"""An agent's MCP servers as one run's tools (09 §2.4). Discovery happens once per run; every
call re-reads the assignment, allowlist, enabled flag and revision before it goes out."""

import asyncio
import hashlib
import json
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from typing import Any, cast

import httpx
from lonora_contracts.agent_messages import TextContent
from lonora_contracts.agent_runtime import ConnectorTool
from lonora_core.user_error import LonoraError
from lonora_db.client import Database
from lonora_security.network import validate_public_url
from lonora_security.secrets import SecretBox, SecretScan

from ...approvals.checker import redact_review_args
from ...engine.tools import AgentToolResult
from ...pages.mcp_app import mcp_app_domains
from ...prompts import mcp_prompt as text
from ...runtime.port import CardSummary, ClaimedEffect, ToolArgs
from . import servers
from .oauth import McpOAuthBroker, oauth_material_secrets
from .permissions import consequential, financial_tool, mcp_tool_allowed, mcp_tool_name
from .transport import DISCOVERY_TIMEOUT, CheckUrl, McpSession

CONNECTOR = "mcp"
SESSION_IDLE = 600.0
BACKOFF = (30.0, 300.0)
RESULT_MAX = 1_000_000
APP_ARGUMENTS_MAX = 64_000
APP_RESULT_MAX = 256_000

# Posts an MCP app's view with the run's reply: (call id, the app's HTML, its `app` block).
PostApp = Callable[[str, str, dict[str, Any]], Awaitable[None]]


@dataclass
class _Backoff:
    failures: int = 0
    retry_at: float = 0.0
    error: str = ""


# One process's view of failing servers and open sessions; both are only an optimization.
_BACKOFF: dict[str, _Backoff] = {}
_SESSIONS: dict[tuple[str, int, str], tuple[McpSession, float]] = {}


def reset_state() -> None:
    _BACKOFF.clear()
    _SESSIONS.clear()


@dataclass(frozen=True)
class McpBinding:
    server_id: str
    name: str
    remote: str
    revision: int
    item: dict[str, Any] = field(hash=False, compare=False)


def _tools_sha256(items: list[dict[str, Any]]) -> str:
    shape = sorted(
        ([item["name"], item.get("inputSchema"), item.get("annotations")] for item in items),
        key=lambda entry: str(entry[0]),
    )
    return hashlib.sha256(json.dumps(shape, sort_keys=True).encode()).hexdigest()


def _error(message: str, **detail: Any) -> AgentToolResult:
    body = {"error": message, **detail}
    return AgentToolResult([TextContent(text=json.dumps(body, ensure_ascii=False))], is_error=True)


def _stand_in(server: servers.McpServer, error: str) -> ConnectorTool:
    return ConnectorTool(
        name=mcp_tool_name(server.slug, "unavailable"),
        label=f"{server.name} unavailable",
        description=text.UNAVAILABLE.format(name=server.name, error=error),
        parameters={"type": "object", "properties": {}},
        execution_mode="parallel",
        connector=CONNECTOR,
        category="integrations",
        consequential=False,
        mutates_money=False,
    )


def _definition(server: servers.McpServer, item: dict[str, Any]) -> ConnectorTool:
    gated = consequential(item)
    title = item.get("title")
    return ConnectorTool(
        name=mcp_tool_name(server.slug, item["name"]),
        label=f"{server.name}: {title if isinstance(title, str) and title else item['name']}",
        description=str(item.get("description") or item["name"]),
        parameters=cast(dict[str, Any], item["inputSchema"]),
        execution_mode="sequential" if gated else "parallel",
        connector=CONNECTOR,
        category="integrations",
        consequential=gated,
        mutates_money=False,
    )


def app_resource_uri(item: dict[str, Any]) -> str | None:
    """The `ui://` view a tool declares (MCP Apps `_meta.ui.resourceUri`, or the older
    `_meta["ui/resourceUri"]`)."""
    meta = item.get("_meta")
    if not isinstance(meta, dict):
        return None
    meta = cast(dict[str, Any], meta)
    ui = meta.get("ui")
    uri = cast(dict[str, Any], ui).get("resourceUri") if isinstance(ui, dict) else None
    uri = uri if uri is not None else meta.get("ui/resourceUri")
    return uri if isinstance(uri, str) and uri.startswith("ui://") and len(uri) <= 2048 else None


def app_block(
    server: str,
    tool: str,
    arguments: dict[str, Any],
    result: dict[str, Any],
    ui: dict[str, Any],
) -> dict[str, Any] | None:
    """The `app` block of one call (09 §9.4.9); None when its arguments or result are too large
    to hand to the view."""
    shown = {key: result[key] for key in ("content", "structuredContent") if key in result}
    if (
        len(json.dumps(arguments, ensure_ascii=False)) > APP_ARGUMENTS_MAX
        or len(json.dumps(shown, ensure_ascii=False)) > APP_RESULT_MAX
    ):
        return None
    csp = ui.get("csp")
    domains = mcp_app_domains(cast(dict[str, Any], csp) if isinstance(csp, dict) else None)
    block: dict[str, Any] = {
        "kind": "app",
        "server": server[:200],
        "tool": tool[:200],
        "tool_arguments": arguments,
        "tool_result": shown,
        "csp": {
            "connect_domains": domains["connectDomains"],
            "resource_domains": domains["resourceDomains"],
        },
    }
    if isinstance(ui.get("prefersBorder"), bool):
        block["prefers_border"] = ui["prefersBorder"]
    return block


def _result_text(result: dict[str, Any]) -> str:
    """Structured content alone when present (text that repeats it is dropped)."""
    structured = result.get("structuredContent")
    if isinstance(structured, dict):
        return json.dumps(structured, ensure_ascii=False)
    parts: list[str] = []
    for value in cast(list[Any], result.get("content") or []):
        if not isinstance(value, dict):
            continue
        item = cast(dict[str, Any], value)
        if item.get("type") == "text" and isinstance(item.get("text"), str):
            parts.append(item["text"])
        else:
            parts.append(f"[{item.get('type', 'content')} omitted]")
    return "\n".join(parts)


@dataclass
class McpRunTools:
    """One run's MCP tools and their bindings, frozen at discovery."""

    connector: "McpConnector"
    space_id: str
    agent_id: str
    tools: list[ConnectorTool] = field(default_factory=list[ConnectorTool])
    bindings: dict[str, McpBinding] = field(default_factory=dict[str, McpBinding])
    stand_ins: dict[str, str] = field(default_factory=dict[str, str])
    unavailable: dict[str, str] = field(default_factory=dict[str, str])
    post_app: PostApp | None = None

    async def summarize(
        self, definition: ConnectorTool, args: ToolArgs, effect_key: str
    ) -> CardSummary | None:
        """The approval card pins the server revision the person saw (09 §2.4)."""
        binding = self.bindings.get(definition.name)
        if definition.connector != CONNECTOR or binding is None:
            return None
        detail = json.dumps(
            redact_review_args(dict(args)), ensure_ascii=False, indent=2, sort_keys=True
        )
        return CardSummary(
            title=f"Allow {definition.label}?",
            lines=(detail,),
            facts={"server_id": binding.server_id, "revision": binding.revision},
        )

    async def execute(
        self, name: str, args: ToolArgs, effect: ClaimedEffect | None, *, call_id: str = ""
    ) -> AgentToolResult:
        if name in self.stand_ins:
            return _error(self.stand_ins[name])
        binding = self.bindings.get(name)
        if binding is None:
            return _error(text.SERVER_NOT_ASSIGNED)
        async with self.connector.db.sessions.begin() as session:
            server = await servers.agent_server(
                session, self.space_id, self.agent_id, binding.server_id
            )
        if server is None:
            return _error(text.SERVER_NOT_ASSIGNED)
        if not mcp_tool_allowed(server.allow_all_tools, server.allowed_tools, binding.remote):
            return _error(text.TOOL_NOT_ALLOWED)
        if not server.enabled:
            return _error(text.SERVER_DISABLED)
        approved = None if effect is None or effect.card_facts is None else effect.card_facts
        if server.revision != binding.revision or (
            approved is not None and approved.get("revision") != server.revision
        ):
            return _error(text.SERVER_CHANGED, code="mcp_server_changed")
        if financial_tool(binding.item):
            return _error(text.TOOL_FINANCIAL, code="mcp_tool_financial_forbidden")
        uri = app_resource_uri(binding.item) if self.post_app is not None else None
        post = self.post_app

        async def view(html: str, block: dict[str, Any]) -> None:
            if post is not None:
                await post(call_id, html, block)

        return await self.connector.call(
            server, binding.remote, dict(args), app=None if uri is None else (uri, view)
        )


class McpConnector:
    def __init__(
        self,
        db: Database,
        box: SecretBox,
        *,
        oauth: McpOAuthBroker | None = None,
        client: Callable[[], httpx.AsyncClient] | None = None,
        check_url: CheckUrl = validate_public_url,
    ):
        self.db, self.box, self.oauth = db, box, oauth
        self.client = client or (lambda: httpx.AsyncClient(follow_redirects=False))
        self.check_url = check_url

    async def _credentials(self, server_id: str) -> tuple[dict[str, str], dict[str, str]]:
        """The request headers, and every credential in them by a redaction name."""
        async with self.db.sessions.begin() as session:
            headers = await servers.server_headers(session, self.box, server_id)
            material = await servers.oauth_material(session, self.box, server_id)
        if material is not None:
            token, material = (
                await self.oauth.access_token(server_id)
                if self.oauth is not None
                else (str(material.get("access_token")), material)
            )
            if token:
                headers["Authorization"] = f"Bearer {token}"
        secrets = {f"MCP_HEADER_{index}": v for index, v in enumerate(headers.values()) if v}
        return headers, {**secrets, **oauth_material_secrets(material)}

    async def _session(self, server: servers.McpServer, headers: dict[str, str]) -> McpSession:
        now = time.monotonic()
        for key, (stale, used) in list(_SESSIONS.items()):
            if now - used > SESSION_IDLE:
                del _SESSIONS[key]
                await stale.close()
        fingerprint = hashlib.sha256(json.dumps(headers, sort_keys=True).encode()).hexdigest()
        key = (server.id, server.revision, fingerprint)
        found = _SESSIONS.get(key)
        session = (
            found[0]
            if found
            else McpSession(
                server.endpoint, headers, client=self.client(), check_url=self.check_url
            )
        )
        _SESSIONS[key] = (session, now)
        return session

    async def _drop(self, session: McpSession) -> None:
        for key, (open_session, _) in list(_SESSIONS.items()):
            if open_session is session:
                del _SESSIONS[key]
        await session.close()

    async def _discover_one(
        self, server: servers.McpServer
    ) -> tuple[servers.McpServer, list[dict[str, Any]] | None, str]:
        backoff = _BACKOFF.get(server.id)
        if backoff is not None and backoff.retry_at > time.monotonic():
            return server, None, backoff.error
        session: McpSession | None = None
        try:
            headers, _ = await self._credentials(server.id)
            session = await self._session(server, headers)
            async with asyncio.timeout(DISCOVERY_TIMEOUT):
                items = await session.list_tools()
        except (LonoraError, TimeoutError) as error:
            code = error.code if isinstance(error, LonoraError) else "mcp_connection_timeout"
            message = (
                text.SIGN_IN_NEEDED
                if code == "mcp_auth_required"
                else text.SERVER_UNREACHABLE.format(code=code)
            )
            failures = (backoff.failures if backoff else 0) + 1
            delay = min(BACKOFF[0] * 2 ** (failures - 1), BACKOFF[1])
            _BACKOFF[server.id] = _Backoff(failures, time.monotonic() + delay, message)
            if session is not None:
                await self._drop(session)
            await servers.record_discovery(self.db, server.id, error=code)
            return server, None, message
        _BACKOFF.pop(server.id, None)
        revision = await servers.record_discovery(
            self.db, server.id, error=None, tools_sha256=_tools_sha256(items)
        )
        if revision is not None and revision != server.revision:
            await self._drop(session)
            server = replace(server, revision=revision)
        return server, items, ""

    async def discover(self, space_id: str, agent_id: str) -> McpRunTools:
        offer = McpRunTools(self, space_id, agent_id)
        async with self.db.sessions.begin() as session:
            assigned = await servers.agent_servers(session, space_id, agent_id)
        found = await asyncio.gather(
            *(self._discover_one(server) for server in assigned if server.enabled)
        )
        for server, items, error in found:
            if items is None:
                stand_in = _stand_in(server, error)
                offer.tools.append(stand_in)
                offer.stand_ins[stand_in.name] = stand_in.description
                continue
            for item in items:
                if not mcp_tool_allowed(server.allow_all_tools, server.allowed_tools, item["name"]):
                    continue
                name = mcp_tool_name(server.slug, item["name"])
                if financial_tool(item):
                    offer.unavailable[name] = text.TOOL_FINANCIAL
                    continue
                if cast(dict[str, Any], item["inputSchema"]).get("type") != "object":
                    offer.unavailable[name] = text.TOOL_SCHEMA_INVALID
                    continue
                offer.tools.append(_definition(server, item))
                offer.bindings[name] = McpBinding(
                    server.id, server.name, item["name"], server.revision, item
                )
        return offer

    async def call(
        self,
        server: servers.McpServer,
        remote: str,
        arguments: dict[str, Any],
        *,
        app: tuple[str, Callable[[str, dict[str, Any]], Awaitable[None]]] | None = None,
    ) -> AgentToolResult:
        try:
            headers, credentials = await self._credentials(server.id)
        except LonoraError as error:
            return _error(text.CALL_FAILED.format(code=error.code), code=error.code)
        session = await self._session(server, headers)
        try:
            result = await session.call_tool(remote, arguments)
        except LonoraError as error:
            await self._drop(session)
            return _error(text.CALL_FAILED.format(code=error.code), code=error.code)
        body = SecretScan(credentials).text(_result_text(result))
        if len(body) > RESULT_MAX:
            body = body[:RESULT_MAX] + text.RESULT_TRUNCATED.format(limit=RESULT_MAX)
        if result.get("isError"):
            return AgentToolResult([TextContent(text=f"{text.TOOL_FAILED}\n{body}")], is_error=True)
        if app is not None:
            await self._post_app(session, server, remote, arguments, result, credentials, app)
        return AgentToolResult([TextContent(text=body)])

    async def _post_app(
        self,
        session: McpSession,
        server: servers.McpServer,
        remote: str,
        arguments: dict[str, Any],
        result: dict[str, Any],
        credentials: dict[str, str],
        app: tuple[str, Callable[[str, dict[str, Any]], Awaitable[None]]],
    ) -> None:
        """Shows the tool's view with the reply; a view that cannot be read is left out."""
        uri, post = app
        try:
            html, ui = await session.read_app(uri)
        except LonoraError:
            return
        scan = SecretScan(credentials)
        try:
            shown = json.loads(scan.text(json.dumps(result, ensure_ascii=False)))
        except ValueError:
            return
        block = app_block(server.name, remote, arguments, shown, ui)
        if block is not None:
            await post(scan.text(html), block)
