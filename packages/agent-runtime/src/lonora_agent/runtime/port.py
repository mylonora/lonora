# Derived from Rakazo (Apache-2.0): packages/adapter-kit/src/interfaces.ts
# Derived from Rakazo (Apache-2.0): packages/adapter-kit/src/types.ts
"""The only interface run orchestration needs from the v2 runtime."""

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable, Sequence
from contextlib import aclosing
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from lonora_contracts.agent_messages import ImageContent, ModelMessageContract, UserMessage
from lonora_contracts.agent_runtime import (
    AskEvent,
    ConnectorTool,
    RuntimeEvent,
    TurnCheckpoint,
    UsageOperationKind,
)
from lonora_contracts.blocks import TradeOrderFacts
from lonora_contracts.model_stream import AgentRunModel as AgentRunModel
from pydantic import ConfigDict, Field

from ..engine.tools import AgentToolResult, ToolArgs, ToolUpdate
from .history import HistoryItem, TurnTranscript
from .stream.observed import ModelCallObserver


@dataclass(frozen=True)
class RuntimeDescriptor:
    id: str
    capabilities: frozenset[str]


@dataclass(frozen=True)
class ModelRef:
    offering_id: str


@dataclass(frozen=True)
class ClaimedEffect:
    """The ledger row a consequential call runs under, and how the gate allowed it."""

    key: str
    source: Literal["rule", "mode", "checker", "person"]
    card_facts: dict[str, Any] | None = None


@dataclass(frozen=True)
class ToolRoute:
    connector: str
    via_use_tool: bool = False
    effect: ClaimedEffect | None = None


@dataclass(frozen=True)
class CardSummary:
    """A connector's own card text for one call, built from the resolved request; ``facts``
    is what the card captured (a quote, ticket states) for the door after approval. A new
    order's ``order`` facts are the card's header, so its ``lines`` are then only the agent's
    own words."""

    title: str
    lines: tuple[str, ...] = ()
    facts: dict[str, Any] | None = None
    order: TradeOrderFacts | None = None


@dataclass(frozen=True)
class SteeringItem:
    id: str
    text: str
    origin: str


@dataclass(frozen=True)
class ToolOutcome:
    result: AgentToolResult
    paused: bool = False
    terminated_reply: str | None = None
    ask: AskEvent | None = None


@dataclass(frozen=True)
class ToolAudit:
    execution_id: str
    name: str
    route: ToolRoute
    duration_ms: int
    outcome: Literal["finished", "failed", "paused"]
    # The result carried text others wrote, though the tool usually returns the agent's own.
    outside: bool = False


ToolDispatch = Callable[
    [str, ToolArgs, str, ToolRoute, ToolUpdate], Awaitable[AgentToolResult | ToolOutcome]
]
ToolSearch = Callable[[str], Awaitable[Sequence[ConnectorTool]]]
# A connector's card for one gated call; the third argument is the call's effect key.
SummarizeCall = Callable[[ConnectorTool, ToolArgs, str], Awaitable[CardSummary | None]]


@dataclass(frozen=True)
class Reconciled:
    """What an uncertain effect's outcome is known to be; ``settled`` when every part is final."""

    result: AgentToolResult
    settled: bool


# The outcome of a call that may already have acted, from the effect key and what its
# handler recorded before acting; never runs the call again (10 §8.3).
ReconcileCall = Callable[
    [ConnectorTool, ToolArgs, str, dict[str, Any]], Awaitable[Reconciled | None]
]
ToolCompleted = Callable[[ToolAudit], Awaitable[None]]
SaveCheckpoint = Callable[[Callable[[], TurnCheckpoint], str, bool], Awaitable[None]]
SaveTranscript = Callable[[TurnTranscript], Awaitable[None]]
ClaimSteering = Callable[[frozenset[str]], Awaitable[Sequence[SteeringItem]]]
ResolveModel = Callable[[ModelRef], Awaitable[AgentRunModel | None]]
ModelChanged = Callable[[str, str], Awaitable[None]]


class AgentRunRequest(ModelMessageContract):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    space_id: str
    agent_id: str
    thread_id: str
    run_id: str
    source_message_id: str | None = None
    usage_operation_kind: UsageOperationKind = "answer"
    agent_namespace: str = "main"
    prompt: str = Field(repr=False)
    prompt_speaker: str | None = None
    instructions: str = Field(repr=False)
    history: list[HistoryItem] = Field(default_factory=list[HistoryItem], repr=False)
    current_turn_images: list[ImageContent] = Field(default_factory=list[ImageContent], repr=False)
    context_strategy: Literal["current", "retrieval", "snapshots", "cache-aware"] = "retrieval"
    context_additions: list[UserMessage] = Field(default_factory=list[UserMessage], repr=False)
    tools: list[ConnectorTool] = Field(default_factory=list[ConnectorTool])
    execute_tool: ToolDispatch | None = Field(default=None, exclude=True, repr=False)
    search_tools: ToolSearch | None = Field(default=None, exclude=True, repr=False)
    summarize_call: SummarizeCall | None = Field(default=None, exclude=True, repr=False)
    reconcile_call: ReconcileCall | None = Field(default=None, exclude=True, repr=False)
    on_tool_completed: ToolCompleted | None = Field(default=None, exclude=True, repr=False)
    verbatim_mcp_servers: frozenset[str] = frozenset()
    # Tools reachable only through find_tool; why tools are off in this run; catalog
    # prefix -> connector (09 §1.4).
    deferred_tools: tuple[str, ...] = ()
    unavailable_tools: dict[str, str] = Field(default_factory=dict[str, str])
    tool_catalogs: dict[str, str] = Field(default_factory=dict[str, str])
    # Values a run may meet in tool results, by secret name; redacted before the model (P-9).
    result_secrets: dict[str, str] = Field(default_factory=dict[str, str], exclude=True, repr=False)
    model: AgentRunModel
    fallback_models: list[ModelRef] = Field(default_factory=list[ModelRef])
    resolve_fallback_model: ResolveModel | None = Field(default=None, exclude=True, repr=False)
    on_model_change: ModelChanged | None = Field(default=None, exclude=True, repr=False)
    call_observer: ModelCallObserver | None = Field(default=None, exclude=True, repr=False)
    turn_checkpoint: TurnCheckpoint | None = Field(default=None, repr=False)
    on_checkpoint: SaveCheckpoint | None = Field(default=None, exclude=True, repr=False)
    yield_signal: asyncio.Event = Field(default_factory=asyncio.Event, exclude=True, repr=False)
    resume_tool_result: AgentToolResult | None = Field(default=None, repr=False)
    on_transcript: SaveTranscript | None = Field(default=None, exclude=True, repr=False)
    claim_steering: ClaimSteering | None = Field(default=None, exclude=True, repr=False)
    allow_silent_empty: bool = False
    empty_response_text: str | None = None
    can_message_user: bool = True


class RuntimeIterator(Protocol):
    def __aiter__(self) -> AsyncIterator[RuntimeEvent]: ...
    def __anext__(self) -> Awaitable[RuntimeEvent]: ...
    def aclose(self) -> Awaitable[None]: ...


class AgentRuntime(Protocol):
    def describe(self) -> RuntimeDescriptor: ...
    def run(self, request: AgentRunRequest, *, signal: asyncio.Event) -> RuntimeIterator: ...
    async def abort(self, run_id: str) -> None: ...


async def with_runtime_cleanup(
    events: RuntimeIterator, abort_event: asyncio.Event
) -> AsyncGenerator[RuntimeEvent, None]:
    async with aclosing(events):
        try:
            async for event in events:
                yield event
        finally:
            abort_event.set()
