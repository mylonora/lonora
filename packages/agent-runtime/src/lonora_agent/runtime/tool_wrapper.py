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
    TakeoverEvent,
)

from ..engine.tools import AgentTool, AgentToolResult, ToolArgs, ToolUpdate, validate_tool_arguments
from ..prompts.runtime_prompt import BAD_CHOICES, TAKEOVER_REQUESTED, WAITING_FOR_CHOICE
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

    def resolve(self, tool: ConnectorTool, args: ToolArgs) -> ResolvedTool:
        if tool.connector != "builtin" or tool.name != "use_tool":
            return ResolvedTool(tool, args, args)
        name, arguments = args.get("name"), args.get("arguments")
        target = self._found.get(name) if isinstance(name, str) else None
        if target is None or not isinstance(arguments, dict):
            raise ValueError("Find this tool before calling it")
        definition = AgentTool(
            target.name, target.label, target.description, target.parameters, _validation_only
        )
        call = ToolCall(id="validation", name=target.name, arguments=cast(ToolArgs, arguments))
        prepared = validate_tool_arguments(definition, call)
        return ResolvedTool(target, prepared, {"name": name, "arguments": prepared}, True)

    async def dispatch(
        self, resolved: ResolvedTool, execution_id: str, update: ToolUpdate
    ) -> ToolOutcome:
        tool, args = resolved.tool, resolved.args
        if tool.connector == "builtin":
            if tool.name == "ask_user":
                return self._ask(args, execution_id)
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
        question, choices = args.get("text"), args.get("options")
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

    async def _find(self, args: ToolArgs) -> ToolOutcome:
        search = self.request.search_tools
        if search is None:
            return ToolOutcome(text_result("No deferred tools are available", is_error=True))
        found = {_deferred_name(tool): tool for tool in await search(str(args.get("query", "")))}
        self._found.update(found)
        return ToolOutcome(
            text_result(
                result_json(
                    [
                        {
                            "name": name,
                            "description": tool.description,
                            "parameters": tool.parameters,
                        }
                        for name, tool in found.items()
                    ]
                )
            )
        )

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
