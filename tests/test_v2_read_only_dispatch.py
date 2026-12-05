"""The v2 dev runtime can read through its registered tools without effects."""

import pytest
from lonora_agent.engine.tools import AgentToolResult, ToolArgs, ToolUpdate
from lonora_agent.runs.tool_execution import bind_tool_execution
from lonora_agent.runtime.port import ToolRoute
from lonora_contracts.agent_messages import TextContent
from lonora_contracts.agent_runtime import ConnectorTool
from test_pi_tool_runtime import request, tool


@pytest.mark.asyncio
async def test_v2_dispatch_checks_the_registry_and_rejects_effects() -> None:
    checked = 0
    dispatched: list[tuple[str, ToolArgs, str]] = []
    inspect = tool("read_quote").model_copy(
        update={
            "parameters": {
                "type": "object",
                "properties": {"symbol": {"type": "string"}},
                "required": ["symbol"],
            },
        }
    )
    send = tool("send").model_copy(update={"consequential": True})
    order = tool("order").model_copy(update={"mutates_money": True})
    history = tool("read_history", connector="history")

    async def preflight() -> None:
        nonlocal checked
        checked += 1

    async def dispatch(
        name: str, args: ToolArgs, call_id: str, _route: ToolRoute, _update: ToolUpdate
    ) -> AgentToolResult:
        dispatched.append((name, args, call_id))
        return AgentToolResult([TextContent(text="The read completed")])

    async def search(_query: str) -> list[ConnectorTool]:
        return [history]

    async def update(_progress: object) -> None:
        pass

    configured = request().model_copy(
        update={
            "tools": [inspect, send, order],
            "execute_tool": dispatch,
            "search_tools": search,
        }
    )
    scoped = bind_tool_execution(configured, before_dispatch=preflight)
    execute = scoped.execute_tool
    assert execute is not None and scoped.search_tools is not None
    for name, args, connector in (
        ("send", {}, "fixture"),
        ("order", {}, "fixture"),
        ("read_quote", {}, "fixture"),
        ("read_quote", {"symbol": "TEST"}, "another-connector"),
        ("read_history", {}, "history"),
    ):
        result = await execute(name, args, "denied", ToolRoute(connector), update)
        assert isinstance(result, AgentToolResult) and result.is_error
    assert checked == 0 and not dispatched
    result = await execute(
        "read_quote", {"symbol": "TEST"}, "quote-id", ToolRoute("fixture"), update
    )
    assert isinstance(result, AgentToolResult) and not result.is_error
    await scoped.search_tools("history")
    result = await execute("read_history", {}, "history-id", ToolRoute("history", True), update)
    assert isinstance(result, AgentToolResult) and not result.is_error
    assert checked == 2
    assert dispatched == [
        ("read_quote", {"symbol": "TEST"}, "quote-id"),
        ("read_history", {}, "history-id"),
    ]
