# Derived from Rakazo (Apache-2.0): packages/adapters/src/runtime/pi/tools/pi-runtime-tools.ts
"""Map registered tools onto one attempt's dispatch, pause and result policies."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Any, cast

from lonora_contracts.agent_messages import TextContent, ToolCall
from lonora_contracts.agent_runtime import (
    AskChoice,
    AskEvent,
    ConnectorTool,
    RuntimeEvent,
    SecretAsk,
    TakeoverEvent,
)

from ..engine.tools import AgentTool, AgentToolResult, ToolArgs, ToolUpdate, validate_tool_arguments
from ..prompts import secrets_prompt, tools_prompt
from ..prompts.runtime_prompt import BAD_CHOICES, TAKEOVER_REQUESTED, WAITING_FOR_CHOICE
from ..tools.registry import (
    DESCRIPTION_LIMIT,
    FIND_NAMES_LIMIT,
    TOOL_SEARCH_LIMIT,
    loaded_tool,
)
from ..tools.secrets import https_origin, valid_name
from .port import AgentRunRequest, ToolOutcome, ToolRoute
from .tool_results import ToolResultRecovery, result_json

_SEQUENTIAL = frozenset({"ask_user", "request_secret", "request_takeover", "remember", "use_tool"})


def requires_sequential(tool: ConnectorTool) -> bool:
    return (
        tool.mutates_money
        or tool.execution_mode == "sequential"
        or (tool.connector == "builtin" and tool.name in _SEQUENTIAL)
    )


def text_result(text: str, *, is_error: bool = False, terminate: bool = False) -> AgentToolResult:
    return AgentToolResult([TextContent(text=text)], is_error=is_error, terminate=terminate)


def bound_tools(tools: Sequence[ConnectorTool]) -> dict[str, ConnectorTool]:
    ordered = sorted(
        tools,
        key=lambda tool: (
            tool.name != "read_tool_result",
            tool.name,
            tool.connector not in {"builtin", "trading"},
            tool.connector,
        ),
    )
    bound: dict[str, ConnectorTool] = {}
    for tool in ordered:
        name = tool.name
        if name in bound:
            suffix = _tool_hash(tool.connector + ":" + tool.name)
            name = f"{name[:55]}_{suffix}"
        if name in bound:
            raise ValueError("Duplicate connector tool definition")
        bound[name] = tool
    return bound


def _tool_hash(value: str) -> str:
    hash_value = 2166136261
    for byte in value.encode():
        hash_value = ((hash_value ^ byte) * 16777619) & 0xFFFF_FFFF
    return f"{hash_value:08x}"


def _deferred_name(tool: ConnectorTool) -> str:
    return f"{tool.name[:55]}_{_tool_hash(tool.connector + ':' + tool.name)}"


@dataclass(frozen=True)
class ResolvedTool:
    tool: ConnectorTool
    args: ToolArgs
    checkpoint_args: ToolArgs
    via_use_tool: bool = False


class ToolHost:
    def __init__(self, request: AgentRunRequest, emit: Callable[[RuntimeEvent], None]) -> None:
        self.request = request
        self._emit = emit
        self.results = ToolResultRecovery(request.result_secrets)
        self.paused = False
        self.terminated_reply: str | None = None
        self._found: dict[str, ConnectorTool] = {}

    def found(self) -> list[tuple[str, str]]:
        return [(tool.name, tool.connector) for tool in self._found.values()]

    async def restore(self, found: Sequence[tuple[str, str]]) -> None:
        search = self.request.search_tools
        if search is None:
            return
        for name, connector in found:
            match = next(
                (
                    tool
                    for tool in await search(name)
                    if tool.name == name and tool.connector == connector
                ),
                None,
            )
            if match is not None:
                self._found[_deferred_name(match)] = match

    def _catalog(self, tool: ConnectorTool) -> tuple[str, str] | None:
        """(prefix, action) when the tool is one of a catalog's three tools."""
        for prefix, connector in self.request.tool_catalogs.items():
            if tool.connector == connector and tool.name.startswith(prefix + "_"):
                action = tool.name[len(prefix) + 1 :]
                if action in {"search_tools", "load_tool", "execute_tool"}:
                    return prefix, action
        return None

    def _catalog_target(self, connector: str, identifier: object) -> ConnectorTool | None:
        return next(
            (
                tool
                for tool in self._found.values()
                if tool.connector == connector and tool.name == identifier
            ),
            None,
        )

    def resolve(self, tool: ConnectorTool, args: ToolArgs) -> ResolvedTool:
        catalog = self._catalog(tool)
        if catalog is not None and catalog[1] == "execute_tool":
            identifier, arguments = args.get("id"), args.get("arguments")
            if any(listed.name == identifier for listed in self.request.tools):
                raise ValueError(tools_prompt.CATALOG_NAME_CONFLICT)
            target = self._catalog_target(tool.connector, identifier)
            if target is None or not isinstance(arguments, dict):
                raise ValueError(tools_prompt.CATALOG_UNKNOWN_ID)
            return self._validated(target, cast(ToolArgs, arguments), args)
        if tool.connector != "builtin" or tool.name != "use_tool":
            return ResolvedTool(tool, args, args)
        name, arguments = args.get("name"), args.get("arguments")
        target = self._found.get(name) if isinstance(name, str) else None
        if target is None or not isinstance(arguments, dict):
            raise ValueError(tools_prompt.USE_TOOL_NOT_FOUND)
        prepared = self._validated(target, cast(ToolArgs, arguments), {}).args
        return ResolvedTool(target, prepared, {"name": name, "arguments": prepared}, True)

    def _validated(self, target: ConnectorTool, arguments: ToolArgs, raw: ToolArgs) -> ResolvedTool:
        definition = AgentTool(
            target.name, target.label, target.description, target.parameters, _validation_only
        )
        call = ToolCall(id="validation", name=target.name, arguments=arguments)
        prepared = validate_tool_arguments(definition, call)
        return ResolvedTool(target, prepared, {**raw, "arguments": prepared}, True)

    async def dispatch(
        self, resolved: ResolvedTool, execution_id: str, update: ToolUpdate
    ) -> ToolOutcome:
        tool, args = resolved.tool, resolved.args
        catalog = None if resolved.via_use_tool else self._catalog(tool)
        if catalog is not None:
            return await self._catalog_read(tool.connector, catalog[1], args)
        if tool.connector == "builtin":
            if tool.name == "ask_user":
                return self._ask(args, execution_id)
            if tool.name == "request_secret":
                return self._request_secret(args, execution_id)
            if tool.name == "request_takeover":
                reason = self.results.redact(str(args.get("reason", "")))
                self._emit(TakeoverEvent(execution_id=execution_id, reason=reason))
                return ToolOutcome(text_result(TAKEOVER_REQUESTED, terminate=True), paused=True)
            if tool.name == "read_tool_result":
                identifier = str(args.get("id", ""))
                offset = args.get("offset", 0)
                if type(offset) is not int:
                    return ToolOutcome(text_result("Invalid result offset", is_error=True))
                return ToolOutcome(text_result(self.results.read(identifier, offset)))
            if tool.name == "find_tool":
                return await self._find(args)
        return await self._delegate(
            tool, args, execution_id, update, via_use_tool=resolved.via_use_tool
        )

    def _ask(self, args: ToolArgs, execution_id: str) -> ToolOutcome:
        question, choices = args.get("question"), args.get("options")
        if not isinstance(question, str) or not question.strip() or not isinstance(choices, list):
            return ToolOutcome(text_result(BAD_CHOICES, is_error=True))
        values = cast(list[Any], choices)
        if not 2 <= len(values) <= 4 or any(
            not isinstance(choice, str) or not choice.strip() or len(choice.strip()) > 80
            for choice in values
        ):
            return ToolOutcome(text_result(BAD_CHOICES, is_error=True))
        labels = [self.results.redact(choice.strip()) for choice in cast(list[str], values)]
        if len(set(labels)) != len(labels):
            return ToolOutcome(text_result(BAD_CHOICES, is_error=True))
        detail = args.get("detail")
        self._emit(
            AskEvent(
                execution_id=execution_id,
                text=self.results.redact(question.strip()),
                detail=self.results.redact(detail) if isinstance(detail, str) else None,
                actions=[
                    AskChoice(id=f"choice-{index}", label=label)
                    for index, label in enumerate(labels, 1)
                ],
            )
        )
        return ToolOutcome(text_result(WAITING_FOR_CHOICE, terminate=True), paused=True)

    def _request_secret(self, args: ToolArgs, execution_id: str) -> ToolOutcome:
        """Pause for the person to type the value; the run gets back only the name."""
        name = str(args.get("name", ""))
        if not valid_name(name):
            return ToolOutcome(text_result(secrets_prompt.REQUEST_SECRET_BAD_NAME, is_error=True))
        origin = None
        if args.get("origin"):
            origin = https_origin(str(args["origin"]))
            if origin is None:
                return ToolOutcome(
                    text_result(secrets_prompt.REQUEST_SECRET_BAD_ORIGIN, is_error=True)
                )
        header = cast(dict[str, Any] | None, args.get("header"))
        self._emit(
            AskEvent(
                execution_id=execution_id,
                text=self.results.redact(str(args.get("purpose", "")).strip()),
                secret=SecretAsk(
                    name=name,
                    origin=origin,
                    header={key: str(value) for key, value in header.items()}
                    if origin and header
                    else None,
                    one_time_code=bool(args.get("one_time_code")),
                ),
            )
        )
        return ToolOutcome(
            text_result(secrets_prompt.WAITING_FOR_SECRET, terminate=True), paused=True
        )

    async def _find(self, args: ToolArgs) -> ToolOutcome:
        """Load deferred tools by exact name (≤5) or by a query (top 10), from built-in
        tools or connectors; tools in a catalog are reached through their catalog."""
        search = self.request.search_tools
        if search is None:
            return ToolOutcome(text_result(tools_prompt.NO_DEFERRED_TOOLS, is_error=True))
        names, query, source = args.get("names"), args.get("query"), args.get("source")
        behind_catalog = set(self.request.tool_catalogs.values())

        def eligible(tool: ConnectorTool) -> bool:
            builtin = tool.connector in {"builtin", "trading"}
            return tool.connector not in behind_catalog and (
                source is None or (source == "builtin") == builtin
            )

        found: list[ConnectorTool] = []
        unavailable: dict[str, str] = {}
        unknown: list[str] = []
        if isinstance(names, list) and names:
            for name in cast(list[object], names)[:FIND_NAMES_LIMIT]:
                wanted = str(name)
                match = next(
                    (t for t in await search(wanted) if t.name == wanted and eligible(t)), None
                )
                if match is not None:
                    found.append(match)
                elif wanted in self.request.unavailable_tools:
                    unavailable[wanted] = self.request.unavailable_tools[wanted]
                else:
                    unknown.append(wanted)
        elif isinstance(query, str) and query.strip():
            found = [tool for tool in await search(query) if eligible(tool)][:TOOL_SEARCH_LIMIT]
        else:
            return ToolOutcome(text_result(tools_prompt.FIND_NEEDS_INPUT, is_error=True))
        named = {_deferred_name(tool): tool for tool in found}
        self._found.update(named)
        body = {
            "tools": [
                {
                    "name": name,
                    "description": tool.description[:DESCRIPTION_LIMIT],
                    "parameters": tool.parameters,
                }
                for name, tool in named.items()
            ],
            "unavailable": unavailable,
            "unknown": unknown,
        }
        return ToolOutcome(text_result(result_json(body)))

    async def _catalog_read(self, connector: str, action: str, args: ToolArgs) -> ToolOutcome:
        search = self.request.search_tools
        if search is None:
            return ToolOutcome(text_result(tools_prompt.NO_DEFERRED_TOOLS, is_error=True))
        if action == "search_tools":
            matches = [
                tool
                for tool in await search(str(args.get("query", "")))
                if tool.connector == connector
            ][:TOOL_SEARCH_LIMIT]
            self._found.update({_deferred_name(tool): tool for tool in matches})
            body: object = [
                {"id": tool.name, "description": tool.description[:DESCRIPTION_LIMIT]}
                for tool in matches
            ]
            return ToolOutcome(text_result(result_json(body)))
        identifier = str(args.get("id", ""))
        match = next(
            (
                t
                for t in await search(identifier)
                if t.connector == connector and t.name == identifier
            ),
            None,
        )
        if match is None:
            return ToolOutcome(text_result(tools_prompt.CATALOG_UNKNOWN_ID, is_error=True))
        self._found[_deferred_name(match)] = match
        return ToolOutcome(text_result(result_json(loaded_tool(match))))

    async def _delegate(
        self,
        tool: ConnectorTool,
        args: ToolArgs,
        execution_id: str,
        update: ToolUpdate,
        *,
        via_use_tool: bool = False,
    ) -> ToolOutcome:
        dispatch = self.request.execute_tool
        if dispatch is None:
            raise RuntimeError("Tool dispatch is unavailable")
        value = await dispatch(
            tool.name, args, execution_id, ToolRoute(tool.connector, via_use_tool), update
        )
        if not isinstance(value, ToolOutcome):
            return ToolOutcome(value)
        if value.ask is not None:
            redact = self.results.redact
            detail = value.ask.detail
            self._emit(
                value.ask.model_copy(
                    update={
                        "text": redact(value.ask.text),
                        "detail": None if detail is None else redact(detail),
                    }
                )
            )
        return value

    def settle(self, tool: ConnectorTool, outcome: ToolOutcome) -> AgentToolResult:
        self.paused |= outcome.paused
        if outcome.terminated_reply is not None:
            self.terminated_reply = self.results.redact(outcome.terminated_reply)
        result = replace(
            outcome.result,
            terminate=outcome.result.terminate
            or outcome.paused
            or outcome.terminated_reply is not None,
        )
        verbatim = (
            tool.connector == "builtin" and tool.name in {"skill_read", "list_agents"}
        ) or tool.connector in self.request.verbatim_mcp_servers
        return self.results.bound(
            result, verbatim=verbatim, recover=self.request.context_strategy != "current"
        )


async def _validation_only(*unused: Any) -> AgentToolResult:
    raise RuntimeError("Deferred tools go through the runtime executor")
