"""Resolve v2 tool calls against the run registry; consequential ones go through the ledger."""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from lonora_contracts.agent_messages import TextContent, ToolCall, VisibleContent
from lonora_contracts.agent_runtime import ConnectorTool
from lonora_contracts.runs import Lease
from lonora_db.client import Database
from pydantic import TypeAdapter

from ..approvals import effects
from ..engine.tools import (
    AgentTool,
    AgentToolResult,
    ToolArgs,
    ToolArgumentError,
    ToolUpdate,
    validate_tool_arguments,
)
from ..prompts.runtime_prompt import (
    DENIED_ACTION_ERROR,
    INVALID_RUN_TOOL_ARGUMENTS,
    READ_ONLY_RUN_TOOL,
    UNKNOWN_RUN_TOOL,
    uncertain_result,
)
from ..runtime.port import AgentRunRequest, ToolDispatch, ToolOutcome, ToolRoute
from .claim import require_active_lease

# The approval gate (4.4) decides a consequential call: an approval source, or its own result.
Authorize = Callable[
    [ConnectorTool, ToolArgs], Awaitable[effects.ApprovalSource | AgentToolResult | ToolOutcome]
]
_CONTENT = TypeAdapter(list[VisibleContent])


async def _validation_only(*_unused: Any) -> AgentToolResult:
    raise RuntimeError("Registration does not dispatch a tool")


def _refused(reason: str) -> AgentToolResult:
    return AgentToolResult([TextContent(text=reason)], is_error=True)


def _stored(result: AgentToolResult) -> dict[str, Any]:
    return {
        "content": _CONTENT.dump_python(result.content, mode="json"),
        "is_error": result.is_error,
    }


def _restored(stored: dict[str, Any]) -> AgentToolResult:
    return AgentToolResult(_CONTENT.validate_python(stored["content"]), is_error=stored["is_error"])


@dataclass
class EffectLedger:
    """One attempt's view of `ln_external_effects`; every write is fenced by the run lease."""

    db: Database
    lease: Lease
    space_id: str
    occurrences: effects.OccurrenceCounter = field(default_factory=effects.OccurrenceCounter)

    async def execute(
        self,
        definition: ConnectorTool,
        args: ToolArgs,
        source: effects.ApprovalSource,
        run: Callable[[], Awaitable[AgentToolResult | ToolOutcome]],
    ) -> AgentToolResult | ToolOutcome:
        async with self.db.sessions.begin() as session:
            await require_active_lease(session, self.lease)
            row = await effects.record_effect(
                session,
                run_id=self.lease.run_id,
                space_id=self.space_id,
                tool=definition.name,
                connector=definition.connector,
                args=args,
                request={"tool": definition.name, "connector": definition.connector, "args": args},
                occurrence=self.occurrences.next(definition.name, args),
            )
            action = effects.resolve_duplicate(row)
            if action == "return" and row.result is not None:
                return _restored(row.result)
            if action == "refuse":
                return _refused(DENIED_ACTION_ERROR)
            claimed = False
            if action == "execute":
                claimed = await effects.claim_intended(
                    session, row.id, lease=self.lease, source=source
                )
            elif action == "claim_approved":
                claimed = await effects.claim_approved(session, row.id, lease=self.lease)
            if not claimed:
                await effects.mark_uncertain(session, row.id)
                return _refused(
                    uncertain_result(definition.name, mutates_money=definition.mutates_money)
                )
        try:
            outcome = await run()
        except BaseException:
            # The call may have reached the outside world: never run it again.
            async with self.db.sessions.begin() as session:
                await effects.mark_uncertain(session, row.id)
            raise
        result = outcome.result if isinstance(outcome, ToolOutcome) else outcome
        async with self.db.sessions.begin() as session:
            await effects.complete(session, row.id, _stored(result))
        return outcome


async def execute_tool(
    definition: ConnectorTool | None,
    args: ToolArgs,
    execution_id: str,
    route: ToolRoute,
    update: ToolUpdate,
    *,
    dispatch: ToolDispatch | None,
    before_dispatch: Callable[[], Awaitable[None]],
    authorize: Authorize | None = None,
    ledger: EffectLedger | None = None,
) -> AgentToolResult | ToolOutcome:
    if definition is None or definition.connector != route.connector or dispatch is None:
        return _refused(UNKNOWN_RUN_TOOL)
    consequential = definition.consequential or definition.mutates_money
    if consequential and (authorize is None or ledger is None):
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

    async def run() -> AgentToolResult | ToolOutcome:
        await before_dispatch()
        return await dispatch(tool.name, arguments, execution_id, route, update)

    if not consequential:
        return await run()
    assert authorize is not None and ledger is not None
    decision = await authorize(definition, arguments)
    if not isinstance(decision, str):
        return decision
    return await ledger.execute(definition, arguments, decision, run)


def bind_tool_execution(
    request: AgentRunRequest,
    *,
    before_dispatch: Callable[[], Awaitable[None]],
    authorize: Authorize | None = None,
    ledger: EffectLedger | None = None,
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
            authorize=authorize,
            ledger=ledger,
        )

    return request.model_copy(
        update={"execute_tool": guarded, "search_tools": find if search else None}
    )
