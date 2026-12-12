# Derived from Rakazo (Apache-2.0): packages/adapters/src/tools/builtin-tool-bridge.ts
"""A run's toolset in two tiers (09 §1.4): core tools are sent with full schemas, the rest
are found with `find_tool` and called with `use_tool`; a connector with more than 20 tools is
wrapped as a searchable catalog. The toolset is assembled once per run and then frozen."""

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from lonora_contracts.agent_runtime import ConnectorTool

from ..prompts import tools_prompt as text
from .names import sanitize_tool_name

DIRECT_TOOL_LIMIT = 20
TOOL_SEARCH_LIMIT = 10
FIND_NAMES_LIMIT = 5
NAME_INDEX_MAX_NAMES = 200
NAME_INDEX_MAX_BYTES = 2048
DESCRIPTION_LIMIT = 500
LOADED_DESCRIPTION_LIMIT = 20_000
LOADED_SCHEMA_MAX_BYTES = 100_000
# Connectors Lonora ships; their tools are partitioned by name, never wrapped as a catalog.
BUILTIN_CONNECTORS = frozenset({"builtin", "trading"})
# A connector whose catalog goes by another name: MCP tools are one "connectors" catalog.
CATALOG_PREFIXES = {"mcp": "connectors"}

# Sent with full schemas: 09's core list, the memory and history tools (06) and the work,
# schedule and agent tools the run instructions name directly (04, 08).
CORE_BUILTIN_TOOLS = frozenset(
    {
        "shell", "read_file", "write_file", "list_files", "attach_file", "computer_observe",
        "computer_act", "web_search", "web_fetch", "browser_navigate", "browser_snapshot",
        "browser_act", "connect_app", "ask_user", "message_user", "message_react", "request_takeover",
        "request_secret", "run_subagent", "message_agent", "skill_read", "update_agent",
        "schedule_create", "schedule_list", "schedule_update", "schedule_cancel",
        "create_child_routine", "remember", "delete_shared_memory", "search_history",
        "read_history", "scratchpad_list", "scratchpad_add", "scratchpad_update",
        "scratchpad_complete", "scratchpad_remove", "board_tickets", "ticket_get",
        "ticket_create", "ticket_update", "ticket_comment", "list_agents", "create_agent",
        "archive_agent", "create_group", "update_group", "handoff_to_agent", "post_to_group",
        "call_user", "end_call",
    }
)  # fmt: skip
# Orders and the five most used reads, sent whole once the space has a trading account (10).
TRADING_CORE_TOOLS = frozenset(
    {
        "trade_execute", "trade_close_positions", "list_accounts", "account_read",
        "market_quote", "market_candles", "market_snapshot",
    }
)  # fmt: skip
META_TOOLS = frozenset({"find_tool", "use_tool", "read_tool_result"})
_WORD = re.compile(r"[a-z0-9]+")


def _object(properties: dict[str, Any], *required: str) -> dict[str, Any]:
    schema: dict[str, Any] = {
        "type": "object",
        "properties": properties,
        "additionalProperties": False,
    }
    if required:
        schema["required"] = list(required)
    return schema


def _builtin(name: str, description: str, parameters: dict[str, Any], sequential: bool):
    return ConnectorTool(
        name=name,
        label=name.replace("_", " ").capitalize(),
        description=description,
        parameters=parameters,
        execution_mode="sequential" if sequential else "parallel",
        connector="builtin",
        category="tools",
        consequential=False,
        mutates_money=False,
    )


def find_tool_definition(index: str) -> ConnectorTool:
    description = text.FIND_TOOL + (f"\n\n{text.FIND_TOOL_INDEX}\n{index}" if index else "")
    return _builtin(
        "find_tool",
        description,
        _object(
            {
                "names": {
                    "type": "array",
                    "items": {"type": "string"},
                    "maxItems": FIND_NAMES_LIMIT,
                    "description": text.FIND_TOOL_NAMES,
                },
                "query": {"type": "string", "description": text.FIND_TOOL_QUERY},
                "source": {
                    "type": "string",
                    "enum": ["builtin", "connectors"],
                    "description": text.FIND_TOOL_SOURCE,
                },
            }
        ),
        False,
    )


USE_TOOL = _builtin(
    "use_tool",
    text.USE_TOOL,
    _object(
        {
            "name": {"type": "string", "description": text.USE_TOOL_NAME},
            "arguments": {"type": "object", "description": text.USE_TOOL_ARGUMENTS},
        },
        "name",
        "arguments",
    ),
    True,
)
READ_TOOL_RESULT = _builtin(
    "read_tool_result",
    text.READ_TOOL_RESULT,
    _object(
        {
            "id": {"type": "string", "description": text.READ_TOOL_RESULT_ID},
            "offset": {
                "type": "integer",
                "minimum": 0,
                "description": text.READ_TOOL_RESULT_OFFSET,
            },
        },
        "id",
    ),
    False,
)


def catalog_tools(prefix: str, connector: str, label: str) -> list[ConnectorTool]:
    """The three tools that stand for one connector's lazy catalog (09 §1.4)."""
    if prefix.startswith("mcp_"):
        raise ValueError("catalog_prefix_reserved")

    def tool(suffix: str, description: str, parameters: dict[str, Any]) -> ConnectorTool:
        return ConnectorTool(
            name=f"{prefix}_{suffix}",
            label=f"{label} {suffix.replace('_', ' ')}",
            description=description,
            parameters=parameters,
            execution_mode="sequential" if suffix == "execute_tool" else "parallel",
            connector=connector,
            category="catalog",
            consequential=False,
            mutates_money=False,
        )

    return [
        tool(
            "search_tools",
            text.catalog_search(label),
            _object({"query": {"type": "string", "description": text.CATALOG_QUERY}}, "query"),
        ),
        tool(
            "load_tool",
            text.catalog_load(label),
            _object({"id": {"type": "string", "description": text.CATALOG_ID}}, "id"),
        ),
        tool(
            "execute_tool",
            text.catalog_execute(label),
            _object(
                {
                    "id": {"type": "string", "description": text.CATALOG_ID},
                    "arguments": {"type": "object", "description": text.CATALOG_ARGUMENTS},
                },
                "id",
                "arguments",
            ),
        ),
    ]


def _words(value: str) -> list[str]:
    return _WORD.findall(value.lower())


def rank_tools(tools: Iterable[ConnectorTool], query: str) -> list[ConnectorTool]:
    """Tools scored by the query's words in the name, label and description; an exact name
    first, then by score and name."""
    wanted = _words(query)
    exact = query.strip()
    scored: list[tuple[int, str, ConnectorTool]] = []
    for tool in tools:
        if tool.name == exact:
            scored.append((1_000_000, tool.name, tool))
            continue
        named = set(_words(tool.name) + _words(tool.label))
        described = set(_words(tool.description))
        score = sum(5 if word in named else 1 if word in described else 0 for word in wanted)
        if score:
            scored.append((score, tool.name, tool))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [tool for _, _, tool in scored]


def name_index(tools: Sequence[ConnectorTool]) -> str:
    """Deferred names grouped by category, within the index's name and byte caps."""
    groups: dict[str, list[str]] = {}
    for tool in tools[:NAME_INDEX_MAX_NAMES]:
        groups.setdefault(tool.category, []).append(tool.name)
    lines: list[str] = []
    size = 0
    for category in sorted(groups):
        line = f"{category}: {', '.join(sorted(groups[category]))}"
        if size + len(line.encode()) + 1 > NAME_INDEX_MAX_BYTES:
            break
        lines.append(line)
        size += len(line.encode()) + 1
    return "\n".join(lines)


def loaded_tool(tool: ConnectorTool) -> dict[str, Any]:
    """A catalog tool's full entry, within the loaded-description and schema caps."""
    parameters: dict[str, Any] = tool.parameters
    if len(json.dumps(parameters).encode()) > LOADED_SCHEMA_MAX_BYTES:
        parameters = {"type": "object", "properties": {}}
    return {
        "id": tool.name,
        "description": tool.description[:LOADED_DESCRIPTION_LIMIT],
        "parameters": parameters,
    }


def _unique(tools: Sequence[ConnectorTool]) -> list[ConnectorTool]:
    """Rename colliding names to `connector.name` (`.n` for repeats), then sanitize."""
    seen: set[str] = set()
    result: list[ConnectorTool] = []
    for tool in tools:
        name = tool.name
        if name in seen:
            base = f"{tool.connector}.{tool.name}"
            name, count = base, 1
            while sanitize_tool_name(name) in seen:
                count += 1
                name = f"{base}.{count}"
        name = sanitize_tool_name(name)
        seen.add(name)
        result.append(tool if name == tool.name else tool.model_copy(update={"name": name}))
    return result


@dataclass(frozen=True)
class RunToolset:
    listed: tuple[ConnectorTool, ...]
    deferred: tuple[ConnectorTool, ...]
    unavailable: Mapping[str, str] = field(default_factory=dict[str, str])
    # catalog prefix -> connector whose tools stand behind it
    catalogs: Mapping[str, str] = field(default_factory=dict[str, str])

    async def search(self, query: str) -> list[ConnectorTool]:
        return rank_tools(self.deferred, query)


def assemble_toolset(
    offered: Sequence[ConnectorTool],
    *,
    trading_accounts: bool = False,
    unavailable: Mapping[str, str] | None = None,
    catalog_labels: Mapping[str, str] | None = None,
) -> RunToolset:
    """Partition a run's tools: core built-ins and (with an account) the trading core are
    listed; other built-in and trading tools are deferred; a connector with more than
    DIRECT_TOOL_LIMIT tools becomes a catalog. `find_tool`, `use_tool` and
    `read_tool_result` join when anything is deferred or routed (03 §4.2)."""
    tools = _unique(offered)
    listed: list[ConnectorTool] = []
    deferred: list[ConnectorTool] = []
    catalogs: dict[str, str] = {}
    by_connector: dict[str, list[ConnectorTool]] = {}
    for tool in tools:
        by_connector.setdefault(tool.connector, []).append(tool)
    for connector, members in by_connector.items():
        if connector == "builtin":
            for tool in members:
                (listed if tool.name in CORE_BUILTIN_TOOLS else deferred).append(tool)
        elif connector == "trading":
            for tool in members:
                core = trading_accounts and tool.name in TRADING_CORE_TOOLS
                (listed if core else deferred).append(tool)
        elif len(members) > DIRECT_TOOL_LIMIT:
            prefix = CATALOG_PREFIXES.get(connector) or sanitize_tool_name(connector)[:40]
            label = (catalog_labels or {}).get(connector, connector)
            catalogs[prefix] = connector
            listed += catalog_tools(prefix, connector, label)
            deferred += members
        else:
            listed += members
    routed = any(tool.connector != "builtin" for tool in tools)
    searchable = [tool for tool in deferred if tool.connector not in catalogs.values()]
    if searchable:
        listed += [find_tool_definition(name_index(searchable)), USE_TOOL]
    if routed or deferred:
        listed.append(READ_TOOL_RESULT)
    return RunToolset(tuple(listed), tuple(deferred), dict(unavailable or {}), catalogs)
