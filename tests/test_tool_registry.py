"""A run's toolset in two tiers: listed tools, find_tool/use_tool and connector catalogs."""

import json
from typing import Any

import pytest
from lonora_agent.runtime.port import AgentRunModel, AgentRunRequest
from lonora_agent.runtime.tool_wrapper import ToolHost
from lonora_agent.tools.builtin.trading import trading_tools
from lonora_agent.tools.names import TOOL_NAME_RE, sanitize_tool_name
from lonora_agent.tools.registry import (
    DIRECT_TOOL_LIMIT,
    NAME_INDEX_MAX_BYTES,
    TRADING_CORE_TOOLS,
    RunToolset,
    assemble_toolset,
    catalog_tools,
)
from lonora_contracts.agent_runtime import ConnectorTool


def tool(name: str, connector: str = "builtin", description: str = "Does a thing") -> ConnectorTool:
    return ConnectorTool(
        name=name,
        label=name,
        description=description,
        connector=connector,
        category="tests",
        consequential=False,
        mutates_money=False,
        execution_mode="parallel",
        parameters={"type": "object", "properties": {"n": {"type": "integer"}}},
    )


def host(toolset: RunToolset) -> ToolHost:
    request = AgentRunRequest(
        space_id="space",
        agent_id="agent",
        thread_id="thread",
        run_id="run",
        prompt="Hello",
        instructions="Example",
        model=AgentRunModel("test", "fake", "fake"),
        tools=list(toolset.listed),
        search_tools=toolset.search,
        unavailable_tools=dict(toolset.unavailable),
        tool_catalogs=dict(toolset.catalogs),
    )
    return ToolHost(request, lambda _event: None)


async def call(target: ToolHost, toolset: RunToolset, name: str, **args: object) -> Any:
    listed = next(item for item in toolset.listed if item.name == name)
    resolved = target.resolve(listed, args)

    async def update(_: object) -> None:
        return None

    outcome = await target.dispatch(resolved, "call", update)
    return json.loads(outcome.result.content[0].text)  # type: ignore[union-attr]


def test_sanitize_long_name_64_with_hash_unique() -> None:
    first, second = "x" * 70 + ".one", "x" * 70 + ".two"
    assert sanitize_tool_name("market_quote") == "market_quote"
    names = {sanitize_tool_name(first), sanitize_tool_name(second)}
    assert len(names) == 2
    assert all(len(name) <= 64 and TOOL_NAME_RE.fullmatch(name) for name in names)
    assert sanitize_tool_name("!!!").startswith("tool_")


def test_core_tools_full_schema_others_deferred() -> None:
    builtin = [tool("remember"), tool("render_plot")]
    without = assemble_toolset(builtin + trading_tools())
    listed = {item.name for item in without.listed}
    assert {"remember", "find_tool", "use_tool", "read_tool_result"} <= listed
    assert "render_plot" not in listed and "trade_execute" not in listed
    with_account = assemble_toolset(builtin + trading_tools(), trading_accounts=True)
    listed = {item.name for item in with_account.listed}
    assert TRADING_CORE_TOOLS <= listed
    assert "chart_open" not in listed
    assert {item.name for item in with_account.deferred} >= {"chart_open", "render_plot"}
    finder = next(item for item in with_account.listed if item.name == "find_tool")
    assert "trading_charts: " in finder.description
    assert len(finder.description.split("Tools you can load:")[1]) <= NAME_INDEX_MAX_BYTES + 1
    # Nothing deferred and nothing routed: no meta tools.
    plain = assemble_toolset([tool("remember")])
    assert [item.name for item in plain.listed] == ["remember"]


@pytest.mark.asyncio
async def test_find_tool_names_max_5_and_query_top_10_and_unavailable() -> None:
    toolset = assemble_toolset(trading_tools(), unavailable={"schedule_create": "off here"})
    target = host(toolset)
    found = await call(target, toolset, "find_tool", query="buy")
    assert found["tools"] and found["tools"][0]["name"].startswith("trade_execute_")
    broad = await call(target, toolset, "find_tool", query="chart market account trade")
    assert len(broad["tools"]) == 10
    # At most five names are read: the sixth is ignored.
    names = ["chart_open", "chart_list", "market_quote", "schedule_create", "nothing", "x"]
    by_name = await call(target, toolset, "find_tool", names=names)
    assert len(by_name["tools"]) == 3
    assert by_name["unavailable"] == {"schedule_create": "off here"}
    assert by_name["unknown"] == ["nothing"]
    only_connectors = await call(target, toolset, "find_tool", query="buy", source="connectors")
    assert only_connectors["tools"] == []
    # A found tool is then callable through use_tool with its own schema.
    name: str = found["tools"][0]["name"]
    resolved = target.resolve(
        next(item for item in toolset.listed if item.name == "use_tool"),
        {"name": name, "arguments": {"account_id": "a", "symbol": "X", "action": "buy"}},
    )
    assert resolved.tool.name == "trade_execute" and resolved.via_use_tool
    with pytest.raises(ValueError):
        target.resolve(
            next(item for item in toolset.listed if item.name == "use_tool"),
            {"name": "chart_snapshot_00000000", "arguments": {}},
        )


@pytest.mark.asyncio
async def test_connector_over_20_tools_wrapped_prefix_not_mcp_() -> None:
    members = [tool(f"tool_{n}", "acme", f"Acme thing number {n}") for n in range(25)]
    small = [tool("ping", "small")]
    toolset = assemble_toolset([*members, *small, tool("remember")])
    listed = {item.name for item in toolset.listed}
    assert {"acme_search_tools", "acme_load_tool", "acme_execute_tool", "ping"} <= listed
    assert not any(name.startswith("tool_") for name in listed)
    assert "find_tool" not in listed and "read_tool_result" in listed
    assert toolset.catalogs == {"acme": "acme"}
    assert len(members) > DIRECT_TOOL_LIMIT
    with pytest.raises(ValueError, match="catalog_prefix_reserved"):
        catalog_tools("mcp_x", "mcp", "MCP")
    target = host(toolset)
    results = await call(target, toolset, "acme_search_tools", query="number 7")
    assert results[0]["id"] == "tool_7" and len(results) <= 10
    loaded = await call(target, toolset, "acme_load_tool", id="tool_9")
    assert loaded["parameters"]["properties"] == {"n": {"type": "integer"}}
    execute = next(item for item in toolset.listed if item.name == "acme_execute_tool")
    resolved = target.resolve(execute, {"id": "tool_9", "arguments": {"n": 2}})
    assert (resolved.tool.connector, resolved.tool.name, resolved.args) == (
        "acme",
        "tool_9",
        {"n": 2},
    )
    assert resolved.via_use_tool
    with pytest.raises(ValueError, match="Search or load"):
        target.resolve(execute, {"id": "tool_8", "arguments": {}})


def test_catalog_execute_name_conflict_refused() -> None:
    # Unique names leave only the catalog's own and the meta tools to collide with.
    members = [tool(f"tool_{n}", "acme") for n in range(20)] + [tool("read_tool_result", "acme")]
    toolset = assemble_toolset(members)
    target = host(toolset)
    target._found["x"] = members[-1]  # pyright: ignore[reportPrivateUsage]
    execute = next(item for item in toolset.listed if item.name == "acme_execute_tool")
    with pytest.raises(ValueError, match="catalog_name_conflict"):
        target.resolve(execute, {"id": "read_tool_result", "arguments": {}})


def test_collisions_renamed_by_connector() -> None:
    toolset = assemble_toolset([tool("ping", "one"), tool("ping", "two"), tool("ping", "three")])
    names = [item.name for item in toolset.listed if item.name != "read_tool_result"]
    assert names[0] == "ping" and len(set(names)) == 3
    assert names[1].startswith("two_ping_") and names[2].startswith("three_ping_")
