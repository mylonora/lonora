"""A workspace program's MCP transport for one leased Run.

The tool loop receives each request as a ToolCall and supplies the checkpointed result.
The HTTP handler holds no execution context and cannot call a tool or the broker directly.
"""

import asyncio
import json
import secrets
import socket
from collections.abc import AsyncGenerator, Awaitable, Callable, Generator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from hmac import compare_digest
from pathlib import Path
from time import monotonic
from typing import Any, cast

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from lonora_adapter_kit.types import ToolCall, ToolDefinition
from lonora_contracts.domain import new_id
from lonora_tools.base import ToolScope
from lonora_tools.registry import ToolRegistry, returns_external_content

SOCKET_DIR = Path("/app/.runtime/cli")
PROTOCOLS = frozenset({"2025-11-25", "2025-06-18", "2025-03-26"})
MAX_REQUEST = 2 * 1024 * 1024
REPLY_TOOL = "reply_to_owner"


@dataclass
class Invocation:
    call: ToolCall
    result: asyncio.Future[list[dict[str, str]]]


def rpc_error(identity: object, code: int, message: str) -> JSONResponse:
    return JSONResponse(
        {"jsonrpc": "2.0", "id": identity, "error": {"code": code, "message": message}}
    )


def rpc_result(identity: int | str, content: list[dict[str, str]], *, failed: bool) -> JSONResponse:
    return JSONResponse(
        {
            "jsonrpc": "2.0",
            "id": identity,
            "result": {"content": content, "isError": failed},
        }
    )


def describe_tools(
    registry: ToolRegistry, definitions: list[ToolDefinition]
) -> list[dict[str, Any]]:
    return [
        {
            "name": item.name,
            "description": item.description,
            "inputSchema": item.parameters,
            "annotations": {"readOnlyHint": registry.tools[item.name].read_only},
            "_meta": {"lonora/returnsUntrustedContent": returns_external_content(item.name)},
        }
        for item in definitions
    ] + [
        {
            "name": REPLY_TOOL,
            "description": "Finish this turn with your reply in Lonora's conversation.",
            "inputSchema": {
                "type": "object",
                "properties": {"text": {"type": "string", "minLength": 1}},
                "required": ["text"],
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": False},
        }
    ]


async def dispatch_rpc(
    request: Request,
    describe: Callable[[], list[dict[str, Any]]],
    invoke: Callable[[int | str, dict[str, Any]], Awaitable[Response]],
) -> Response:
    payload = bytearray()
    async for part in request.stream():
        if len(payload) + len(part) > MAX_REQUEST:
            return Response(status_code=413)
        payload.extend(part)
    try:
        message = json.loads(payload)
    except (ValueError, RecursionError):
        return rpc_error(None, -32700, "Invalid JSON")
    if not isinstance(message, dict):
        return rpc_error(None, -32600, "Invalid request")
    message = cast(dict[str, Any], message)
    if message.get("jsonrpc") != "2.0":
        return rpc_error(None, -32600, "Invalid request")
    identity, method = message.get("id"), message.get("method")
    if "id" not in message and isinstance(method, str) and method.startswith("notifications/"):
        return Response(status_code=202)
    if (
        not isinstance(identity, int | str)
        or isinstance(identity, bool)
        or not isinstance(method, str)
    ):
        return rpc_error(None, -32600, "Invalid request")
    params = message.get("params", {})
    if not isinstance(params, dict):
        return rpc_error(identity, -32602, "Invalid params")
    params = cast(dict[str, Any], params)
    if method == "tools/call":
        return await invoke(identity, params)
    if method == "initialize":
        version = params.get("protocolVersion")
        result: dict[str, Any] = {
            "protocolVersion": version
            if isinstance(version, str) and version in PROTOCOLS
            else "2025-06-18",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "Lonora", "version": "0.2.0"},
        }
    elif method == "tools/list":
        result = {"tools": describe()}
    elif method == "ping":
        result = {}
    else:
        return rpc_error(identity, -32601, "Method not found")
    return JSONResponse({"jsonrpc": "2.0", "id": identity, "result": result})


class WorkspaceMcp:
    def __init__(self, registry: ToolRegistry, scope: ToolScope, timeout: float):
        self.registry = registry
        self.scope: ToolScope = scope
        self.token = secrets.token_urlsafe(32)
        self.expires = monotonic() + timeout
        self.socket: Path | None = None
        self._closed = False
        self._calls: asyncio.Queue[ToolCall] = asyncio.Queue()
        self._rpc: dict[int | str, Invocation] = {}
        self._waiting: dict[str, asyncio.Future[list[dict[str, str]]]] = {}
        self._definitions: dict[str, ToolDefinition] = {}

    def expose(self, tools: list[ToolDefinition]) -> None:
        allowed = self.registry.names(self.scope)
        self._definitions = {tool.name: tool for tool in tools if tool.name in allowed}

    async def next_call(self) -> ToolCall:
        return await self._calls.get()

    def settle(
        self, call_id: str, content: str, images: list[dict[str, str]] | None = None
    ) -> None:
        result = self._waiting.pop(call_id, None)
        if result is not None and not result.done():
            result.set_result([{"type": "text", "text": content}, *(images or [])])

    def close(self) -> None:
        self._closed = True
        for call_id in list(self._waiting):
            self.settle(call_id, '{"ok":false,"code":"run_ended"}')

    def describe(self) -> list[dict[str, Any]]:
        return describe_tools(self.registry, list(self._definitions.values()))

    async def _invoke(self, identity: int | str, params: dict[str, Any]) -> Response:
        if self._closed or monotonic() >= self.expires:
            return Response(status_code=401, headers={"WWW-Authenticate": "Bearer"})
        name, arguments = params.get("name"), params.get("arguments", {})
        if not isinstance(name, str) or not isinstance(arguments, dict):
            return rpc_error(identity, -32602, "Invalid tool call")
        arguments = cast(dict[str, Any], arguments)
        if name == REPLY_TOOL and (
            set(arguments) != {"text"}
            or not isinstance(arguments["text"], str)
            or not arguments["text"].strip()
        ):
            return rpc_error(identity, -32602, "A reply requires text")
        invocation = self._rpc.get(identity)
        if invocation is not None:
            if invocation.call.name != name or invocation.call.arguments != arguments:
                return rpc_error(identity, -32600, "Request ID already in use")
        else:
            if name != REPLY_TOOL and name not in self._definitions:
                return rpc_error(identity, -32602, "Tool unavailable in this run")
            call = ToolCall(id=new_id(), name=name, arguments=arguments)
            invocation = Invocation(call, asyncio.get_running_loop().create_future())
            self._rpc[identity] = invocation
            self._waiting[call.id] = invocation.result
            self._calls.put_nowait(call)
        content = await asyncio.shield(invocation.result)
        result = cast(dict[str, Any], json.loads(content[0]["text"]))
        return rpc_result(identity, content, failed=result.get("ok") is False)

    async def handle(self, request: Request) -> Response:
        if request.headers.get("origin") is not None:
            return Response(status_code=403)
        if (
            self._closed
            or monotonic() >= self.expires
            or not compare_digest(
                request.headers.get("authorization", "").encode(),
                ("Bearer " + self.token).encode(),
            )
        ):
            return Response(status_code=401, headers={"WWW-Authenticate": "Bearer"})
        return await dispatch_rpc(request, self.describe, self._invoke)


class _SocketServer(uvicorn.Server):
    @contextmanager
    def capture_signals(self) -> Generator[None, None, None]:
        yield


@asynccontextmanager
async def workspace_mcp(
    registry: ToolRegistry,
    scope: ToolScope,
    lifetime: float,
    *,
    directory: Path = SOCKET_DIR,
) -> AsyncGenerator[WorkspaceMcp, None]:
    """Bind only inside the installation's CLI socket volume."""
    bridge = WorkspaceMcp(registry, scope, lifetime)
    await asyncio.to_thread(directory.mkdir, parents=True, exist_ok=True)
    path = directory / f"mcp-{secrets.token_hex(8)}.sock"
    bridge.socket = path
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_api_route("/mcp", bridge.handle, methods=["POST"], response_model=None)
    config = uvicorn.Config(
        app,
        access_log=False,
        lifespan="off",
        log_level="critical",
        limit_concurrency=64,
        timeout_graceful_shutdown=5,
    )
    server = _SocketServer(config)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
        listener.bind(str(path))
        try:
            path.chmod(0o666)
            listener.listen(32)
            listener.setblocking(False)
            serving = asyncio.create_task(server.serve(sockets=[listener]))
            try:
                yield bridge
            finally:
                bridge.close()
                server.should_exit = True
                await serving
        finally:
            path.unlink(missing_ok=True)
