"""A program reaches the run's exposed tools through the real workspace Unix socket."""

import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from lonora_agent.workspace_mcp import workspace_mcp
from lonora_tools.base import Tool
from lonora_tools.memory import Empty
from lonora_tools.registry import ToolRegistry


async def rpc(
    client: httpx.AsyncClient, method: str, identity: int, **params: object
) -> httpx.Response:
    return await client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": identity, "method": method, "params": params},
    )


@pytest.mark.asyncio
async def test_workspace_mcp_is_bound_to_the_run_and_replays_its_checkpoint(
    tmp_path: Path,
) -> None:
    handler = AsyncMock(side_effect=AssertionError("transport must not execute a tool"))
    registry = ToolRegistry(
        [
            Tool("web_search", "Search public pages.", Empty, handler, read_only=True),
            Tool("trade_execute", "Place an order.", Empty, handler, financial=True),
        ]
    )
    async with workspace_mcp(registry, "observe_only", 10, directory=tmp_path) as mcp:
        mcp.expose(registry.definitions())
        socket = mcp.socket
        assert socket is not None
        async with httpx.AsyncClient(
            transport=httpx.AsyncHTTPTransport(uds=str(socket)),
            base_url="http://lonora",
            headers={"Authorization": f"Bearer {mcp.token}"},
        ) as client:
            init = await rpc(client, "initialize", 1, protocolVersion="2025-11-25")
            assert init.json()["result"]["protocolVersion"] == "2025-11-25"
            refused = await client.post("/mcp", headers={"Authorization": "Bearer other"})
            assert refused.status_code == 401
            origin = await client.post("/mcp", headers={"Origin": "https://third-party.test"})
            assert origin.status_code == 403
            tools = (await rpc(client, "tools/list", 2)).json()["result"]["tools"]
            described = {tool["name"]: tool for tool in tools}
            assert (
                described["web_search"]["inputSchema"]
                == registry.tools["web_search"].definition().parameters
            )
            assert described["web_search"]["annotations"] == {"readOnlyHint": True}
            assert described["web_search"]["_meta"]["lonora/returnsUntrustedContent"]
            assert "trade_execute" not in described
            attempt = await rpc(client, "tools/call", 3, name="trade_execute")
            assert attempt.json()["error"]["code"] == -32602

            request = asyncio.create_task(rpc(client, "tools/call", 4, name="web_search"))
            received = await asyncio.wait_for(mcp.next_call(), 2)
            assert received.name == "web_search"
            assert received.arguments == {}
            assert not request.done()
            content = {"ok": True, "_provenance": "third_party", "items": ["Untrusted page."]}
            picture = {"type": "image", "mimeType": "image/png", "data": "cGl4ZWxz"}
            mcp.settle(received.id, json.dumps(content), [picture])
            completed = await request
            assert json.loads(completed.json()["result"]["content"][0]["text"]) == content
            assert completed.json()["result"]["content"][1] == picture
            replay = await rpc(client, "tools/call", 4, name="web_search")
            assert replay.json() == completed.json()
            conflict = await rpc(client, "tools/call", 4, name="web_search", arguments={"q": "new"})
            assert conflict.json()["error"]["code"] == -32600
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(mcp.next_call(), 0.05)
    assert not socket.exists()
    handler.assert_not_called()


@pytest.mark.asyncio
async def test_tool_token_cannot_survive_its_run(tmp_path: Path) -> None:
    registry = ToolRegistry([])
    async with workspace_mcp(registry, "full", 0, directory=tmp_path) as mcp:
        assert mcp.socket is not None
        async with httpx.AsyncClient(
            transport=httpx.AsyncHTTPTransport(uds=str(mcp.socket)),
            base_url="http://lonora",
            headers={"Authorization": f"Bearer {mcp.token}"},
        ) as client:
            assert (await rpc(client, "ping", 1)).status_code == 401
