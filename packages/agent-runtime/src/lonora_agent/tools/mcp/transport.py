"""A remote MCP server spoken to over streamable HTTP (09 §2.4): JSON-RPC requests on one
pooled session, answered as JSON or as server-sent events. Ported from Lonora's adapter."""

import asyncio
import json
from collections.abc import Awaitable, Callable, Mapping
from typing import Any, cast
from urllib.parse import urlsplit

import httpx
from lonora_adapters.mcp.policy import schema_sha256
from lonora_core.user_error import LonoraError
from lonora_security.egress import broker_host_denied
from lonora_security.network import validate_public_url

PROTOCOL_VERSION = "2025-06-18"
DISCOVERY_TIMEOUT = 20.0
TOOL_TIMEOUT = 360.0
RAW_MAX = 16_000_000
MAX_DISCOVERED_TOOLS = 200
APP_RESOURCE_TIMEOUT = 10.0
APP_RESOURCE_MAX = 2_000_000
APP_MIME_TYPE = "text/html;profile=mcp-app"
# The MCP Apps extension: servers offer an app's view only to a host that declares it.
UI_EXTENSION = "io.modelcontextprotocol/ui"

CheckUrl = Callable[[str], Awaitable[str]]


def check_endpoint(endpoint: str) -> str:
    """HTTPS only, and never a broker or trading venue (P-7)."""
    parts = urlsplit(endpoint)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise LonoraError("mcp_https_required", 422)
    if broker_host_denied(parts.hostname):
        raise LonoraError("mcp_endpoint_denied", 403)
    return endpoint


def _decode(raw: bytes) -> dict[str, Any]:
    try:
        result = json.loads(raw)
    except (ValueError, UnicodeError, RecursionError):
        raise LonoraError("mcp_response_invalid", 502) from None
    if not isinstance(result, dict):
        raise LonoraError("mcp_response_invalid", 502)
    return cast(dict[str, Any], result)


def _sse_answer(raw: bytes, request_id: Any) -> dict[str, Any] | None:
    try:
        contents = raw.decode("utf-8")
    except UnicodeError:
        raise LonoraError("mcp_response_invalid", 502) from None
    data = [line[5:].lstrip() for line in contents.splitlines() if line.startswith("data:")]
    if data:
        result = _decode("\n".join(data).encode())
        if result.get("id") == request_id:
            return result
    return None


class McpSession:
    """One server session. Failures are never resent: a call may already have acted."""

    def __init__(
        self,
        endpoint: str,
        headers: Mapping[str, str] | None = None,
        *,
        client: httpx.AsyncClient | None = None,
        check_url: CheckUrl = validate_public_url,
    ):
        self.endpoint = check_endpoint(endpoint)
        self.headers = dict(headers or {})
        self.client = client or httpx.AsyncClient(follow_redirects=False)
        self.check_url = check_url
        self.session_id: str | None = None
        self.sequence = 0
        self.ready = False

    async def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        await self.check_url(self.endpoint)
        headers = {
            **self.headers,
            "Accept": "application/json, text/event-stream",
            # The size cap holds before any decompressor could expand a chunk.
            "Accept-Encoding": "identity",
            "MCP-Protocol-Version": PROTOCOL_VERSION,
        }
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        async with self.client.stream(
            "POST", self.endpoint, headers=headers, json=payload
        ) as response:
            if response.status_code == 401:
                raise LonoraError("mcp_auth_required", 401)
            if response.status_code >= 300:
                raise LonoraError("mcp_request_failed", 502)
            if response.headers.get("Content-Encoding", "identity").strip().lower() not in (
                "",
                "identity",
            ):
                raise LonoraError("mcp_response_encoding_unsupported", 502)
            session_id = response.headers.get("Mcp-Session-Id", self.session_id)
            if session_id is not None and (
                len(session_id) > 256 or any(not 33 <= ord(char) <= 126 for char in session_id)
            ):
                raise LonoraError("mcp_response_invalid", 502)
            self.session_id = session_id
            if "id" not in payload:
                return {}
            raw = bytearray()
            stream = "text/event-stream" in response.headers.get("Content-Type", "")
            async for chunk in response.aiter_bytes():
                raw.extend(chunk)
                if len(raw) > RAW_MAX:
                    raise LonoraError("mcp_response_too_large", 502)
                if stream:
                    pending = bytes(raw).replace(b"\r\n", b"\n")
                    while b"\n\n" in pending:
                        event, pending = pending.split(b"\n\n", 1)
                        answer = _sse_answer(event, payload["id"])
                        if answer is not None:
                            return answer
                    raw = bytearray(pending)
            if stream:
                raise LonoraError("mcp_response_missing", 502)
            return _decode(bytes(raw))

    async def _call(self, method: str, params: dict[str, Any], limit: float) -> dict[str, Any]:
        self.sequence += 1
        payload = {"jsonrpc": "2.0", "id": self.sequence, "method": method, "params": params}
        try:
            async with asyncio.timeout(limit):
                response = await self._post(payload)
        except (TimeoutError, httpx.TimeoutException):
            raise LonoraError("mcp_connection_timeout", 504) from None
        except httpx.HTTPError:
            raise LonoraError("mcp_connection_failed", 502) from None
        if (
            response.get("jsonrpc") != "2.0"
            or response.get("id") != self.sequence
            or ("result" in response) == ("error" in response)
        ):
            raise LonoraError("mcp_response_invalid", 502)
        if "error" in response:
            # A remote error message can carry credentials or instructions: never shown.
            raise LonoraError("mcp_protocol_error", 502)
        result = response["result"]
        if not isinstance(result, dict):
            raise LonoraError("mcp_response_invalid", 502)
        return cast(dict[str, Any], result)

    async def open(self) -> None:
        if self.ready:
            return
        result = await self._call(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"extensions": {UI_EXTENSION: {"mimeTypes": [APP_MIME_TYPE]}}},
                "clientInfo": {"name": "Lonora", "version": "2"},
            },
            DISCOVERY_TIMEOUT,
        )
        if not isinstance(result.get("protocolVersion"), str):
            raise LonoraError("mcp_protocol_unsupported", 502)
        try:
            async with asyncio.timeout(DISCOVERY_TIMEOUT):
                await self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})
        except (TimeoutError, httpx.HTTPError):
            raise LonoraError("mcp_connection_failed", 502) from None
        self.ready = True

    async def list_tools(self) -> list[dict[str, Any]]:
        await self.open()
        tools: list[dict[str, Any]] = []
        names: set[str] = set()
        cursors: set[str] = set()
        cursor: str | None = None
        for _ in range(10):
            result = await self._call(
                "tools/list", {"cursor": cursor} if cursor else {}, DISCOVERY_TIMEOUT
            )
            page = result.get("tools")
            if not isinstance(page, list) or len(tools) + len(cast(list[Any], page)) > (
                MAX_DISCOVERED_TOOLS
            ):
                raise LonoraError("mcp_tools_invalid", 502)
            for value in cast(list[Any], page):
                if not isinstance(value, dict):
                    raise LonoraError("mcp_tools_invalid", 502)
                item = cast(dict[str, Any], value)
                name, schema = item.get("name"), item.get("inputSchema")
                if (
                    not isinstance(name, str)
                    or not 0 < len(name) <= 128
                    or name in names
                    or not isinstance(schema, dict)
                ):
                    raise LonoraError("mcp_tools_invalid", 502)
                schema_sha256(cast(dict[str, Any], schema))
                for key, limit in (("title", 128), ("description", 4000)):
                    text = item.get(key)
                    if text is not None and (not isinstance(text, str) or len(text) > limit):
                        raise LonoraError("mcp_tools_invalid", 502)
                names.add(name)
                tools.append(item)
            following = result.get("nextCursor")
            if following is None:
                return tools
            if not isinstance(following, str) or not following or following in cursors:
                raise LonoraError("mcp_tools_invalid", 502)
            cursors.add(following)
            cursor = following
        raise LonoraError("mcp_tools_limit_exceeded", 502)

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        await self.open()
        result = await self._call(
            "tools/call", {"name": name, "arguments": arguments}, TOOL_TIMEOUT
        )
        if "isError" in result and type(result["isError"]) is not bool:
            raise LonoraError("mcp_response_invalid", 502)
        if not isinstance(result.get("content", []), list):
            raise LonoraError("mcp_response_invalid", 502)
        return result

    async def read_app(self, uri: str) -> tuple[str, dict[str, Any]]:
        """An MCP app's HTML (10 s, at most 2,000,000 bytes) and the `_meta.ui` it came with."""
        await self.open()
        result = await self._call("resources/read", {"uri": uri}, APP_RESOURCE_TIMEOUT)
        for value in cast(list[Any], result.get("contents") or []):
            if not isinstance(value, dict):
                continue
            item = cast(dict[str, Any], value)
            body = item.get("text")
            if not isinstance(body, str) or not str(item.get("mimeType", "")).startswith(
                "text/html"
            ):
                continue
            if len(body.encode()) > APP_RESOURCE_MAX:
                raise LonoraError("mcp_app_too_large", 502)
            meta = item.get("_meta")
            ui = cast(dict[str, Any], meta).get("ui") if isinstance(meta, dict) else None
            return body, cast(dict[str, Any], ui) if isinstance(ui, dict) else {}
        raise LonoraError("mcp_app_missing", 502)

    async def close(self) -> None:
        await self.client.aclose()
