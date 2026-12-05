"""Resolve v2 tool calls against the run registry and enforce read-only dispatch."""

from collections.abc import Awaitable, Callable, Sequence
from typing import Any

from lonora_contracts.agent_messages import TextContent, ToolCall
from lonora_contracts.agent_runtime import ConnectorTool

from ..engine.tools import (
    AgentTool,
    AgentToolResult,
    ToolArgs,
    ToolArgumentError,
    ToolUpdate,
    validate_tool_arguments,
)
from ..prompts.runtime_prompt import (
    INVALID_RUN_TOOL_ARGUMENTS,
    READ_ONLY_RUN_TOOL,
    UNKNOWN_RUN_TOOL,
)
from ..runtime.port import AgentRunRequest, ToolDispatch, ToolOutcome, ToolRoute


async def _validation_only(*_unused: Any) -> AgentToolResult:
    raise RuntimeError("Registration does not dispatch a tool")


def _refused(reason: str) -> AgentToolResult:
    return AgentToolResult([TextContent(text=reason)], is_error=True)


async def execute_tool(
    definition: ConnectorTool | None,
    args: ToolArgs,
    execution_id: str,
    route: ToolRoute,
    update: ToolUpdate,
    *,
    dispatch: ToolDispatch | None,
    before_dispatch: Callable[[], Awaitable[None]],
) -> AgentToolResult | ToolOutcome:
    if definition is None or definition.connector != route.connector or dispatch is None:
        return _refused(UNKNOWN_RUN_TOOL)
    if definition.consequential or definition.mutates_money:
        return _refused(READ_ONLY_RUN_TOOL)
    tool = AgentTool(
        definition.name,
        definition.label,
        definition.description,
        definition.parameters,
        _validation_only,
    )
    try:
        arguments = validate_tool_arguments(
            tool, ToolCall(id=execution_id, name=tool.name, arguments=args)
        )
    except ToolArgumentError:
        return _refused(INVALID_RUN_TOOL_ARGUMENTS)
    await before_dispatch()
    return await dispatch(tool.name, arguments, execution_id, route, update)


def bind_tool_execution(
    request: AgentRunRequest,
    *,
    before_dispatch: Callable[[], Awaitable[None]],
) -> AgentRunRequest:
    registry = {(definition.connector, definition.name): definition for definition in request.tools}
    search = request.search_tools

    async def find(query: str) -> Sequence[ConnectorTool]:
        matches = await search(query) if search else ()
        for definition in matches:
            registry.setdefault((definition.connector, definition.name), definition)
        return matches

    async def guarded(
        name: str,
        args: ToolArgs,
        execution_id: str,
        route: ToolRoute,
        update: ToolUpdate,
    ) -> AgentToolResult | ToolOutcome:
        return await execute_tool(
            registry.get((route.connector, name)),
            args,
            execution_id,
            route,
            update,
            dispatch=request.execute_tool,
            before_dispatch=before_dispatch,
        )

    return request.model_copy(
        update={"execute_tool": guarded, "search_tools": find if search else None}
    )
