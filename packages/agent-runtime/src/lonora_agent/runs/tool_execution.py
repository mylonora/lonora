"""Resolve v2 tool calls against the run registry; consequential ones go through the ledger."""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from lonora_contracts.agent_messages import TextContent, ToolCall, VisibleContent
from lonora_contracts.agent_runtime import ConnectorTool
from lonora_contracts.runs import Lease
from lonora_db.client import Database
from pydantic import TypeAdapter

from ..approvals import effects
from ..approvals.cards import approval_ask
from ..approvals.gate import AskApproval, GateDecision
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
    WAITING_FOR_APPROVAL,
    uncertain_result,
)
from ..runtime.port import (
    AgentRunRequest,
    ClaimedEffect,
    ReconcileCall,
    SummarizeCall,
    ToolDispatch,
    ToolOutcome,
    ToolRoute,
)
from .claim import require_active_lease

# The approval gate decides a new consequential call: an approval source, a card, or a refusal.
Authorize = Callable[[ConnectorTool, ToolArgs], Awaitable[GateDecision]]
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
    summarize: SummarizeCall | None = None
    reconcile: ReconcileCall | None = None

    async def execute(
        self,
        definition: ConnectorTool,
        args: ToolArgs,
        execution_id: str,
        authorize: Authorize,
        run: Callable[[ClaimedEffect], Awaitable[AgentToolResult | ToolOutcome]],
    ) -> AgentToolResult | ToolOutcome:
        run_id = self.lease.run_id
        occurrence = self.occurrences.next(definition.name, args)
        key = effects.effect_key(run_id, definition.name, args, occurrence)
        async with self.db.sessions.begin() as session:
            await require_active_lease(session, self.lease)
            known = await effects.find_effect(session, key)
        decision: GateDecision | None = None
        # Only a new call is gated: an answered card or an earlier attempt already decided.
        if known is None or effects.resolve_duplicate(known) in ("execute", "paused"):
            decision = await authorize(definition, args)
            if not isinstance(decision, (str, AskApproval)):
                return decision
        card = (
            await self.summarize(definition, args, key)
            if isinstance(decision, AskApproval) and self.summarize is not None
            else None
        )
        async with self.db.sessions.begin() as session:
            await require_active_lease(session, self.lease)
            row = await effects.record_effect(
                session,
                run_id=run_id,
                space_id=self.space_id,
                tool=definition.name,
                connector=definition.connector,
                args=args,
                request={"tool": definition.name, "connector": definition.connector, "args": args},
                occurrence=occurrence,
            )
            action = effects.resolve_duplicate(row)
            if action == "return" and row.result is not None:
                return _restored(row.result)
            if action == "refuse":
                return _restored(row.result) if row.result else _refused(DENIED_ACTION_ERROR)
            if action in ("execute", "paused") and isinstance(decision, AskApproval):
                if card is not None and card.facts is not None:
                    await effects.save_card_facts(session, row.id, card.facts)
                ask = approval_ask(execution_id, row.id, definition, args, decision, card)
                return ToolOutcome(_refused(WAITING_FOR_APPROVAL), paused=True, ask=ask)
            claimed: ClaimedEffect | None = None
            if action in ("execute", "paused") and isinstance(decision, str):
                if await effects.claim_intended(session, row.id, lease=self.lease, source=decision):
                    claimed = ClaimedEffect(row.key, decision)
            elif action == "claim_approved":
                if await effects.claim_approved(session, row.id, lease=self.lease):
                    claimed = ClaimedEffect(
                        row.key, "person", await effects.card_facts(session, row.id)
                    )
            notes: dict[str, Any] = {}
            if claimed is None:
                await effects.mark_uncertain(session, row.id)
                if self.reconcile is not None:
                    notes = await effects.annotations(session, row.id)
        if claimed is None:
            # It may already have acted: read its outcome, never run it again (10 §8.3).
            known = (
                await self.reconcile(definition, args, row.key, notes)
                if self.reconcile is not None and notes
                else None
            )
            if known is None:
                return _refused(
                    uncertain_result(definition.name, mutates_money=definition.mutates_money)
                )
            if known.settled:
                async with self.db.sessions.begin() as session:
                    await require_active_lease(session, self.lease)
                    await effects.complete(session, row.id, _stored(known.result))
            return known.result
        try:
            outcome = await run(claimed)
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

    async def run(effect: ClaimedEffect | None = None) -> AgentToolResult | ToolOutcome:
        await before_dispatch()
        claimed = route if effect is None else replace(route, effect=effect)
        return await dispatch(tool.name, arguments, execution_id, claimed, update)

    if not consequential:
        return await run()
    assert authorize is not None and ledger is not None
    return await ledger.execute(definition, arguments, execution_id, authorize, run)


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
