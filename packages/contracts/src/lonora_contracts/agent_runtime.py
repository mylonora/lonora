# Derived from Rakazo (Apache-2.0): packages/adapter-kit/src/types.ts
# Derived from Rakazo (Apache-2.0): packages/adapters/src/runs/turn/turn-checkpoint.ts
"""Internal v2 events and the contract passed to the run executor."""

from collections.abc import Callable
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import Field, field_validator

from .agent_messages import Message, ModelMessageContract, ToolDecl
from .blocks import TradeOrderFacts

ExecutionMode = Literal["parallel", "sequential"]
UsageOperationKind = Literal[
    "answer", "setup", "retrieval", "subagent", "compaction", "review", "voice"
]


class ConnectorTool(ToolDecl):
    name: str = Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    label: str
    execution_mode: ExecutionMode
    connector: str
    category: str
    consequential: bool
    mutates_money: bool

    @field_validator("parameters")
    @classmethod
    def object_schema(cls, schema: dict[str, Any]) -> dict[str, Any]:
        if schema.get("type") != "object":
            raise ValueError("tool_parameters_must_be_an_object_schema")
        return schema


class CountedTokens(ModelMessageContract):
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    if_stopped: bool = False


class AgentUsage(ModelMessageContract):
    provider_request_id: str | None = None
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    cache_read_tokens: int | None = Field(default=None, ge=0)
    cache_write_tokens: int | None = Field(default=None, ge=0)
    cache_write_1h_tokens: int | None = Field(default=None, ge=0)
    reasoning_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)
    cost_usd: Decimal | None = Field(default=None, allow_inf_nan=False)
    cost_source: (
        Literal["deployment-tariff", "provider-rejection", "reconciled-estimate", "list-estimate"]
        | None
    ) = None
    pricing_snapshot: dict[str, Any] | None = None
    pricing_version: int | None = None
    usage_source: str | None = None
    counted_tokens: CountedTokens | None = None


class CheckpointOffering(ModelMessageContract):
    provider: str
    model: str
    offering_id: str | None = None
    thinking_level: str | None = None


class ComputerModeCheckpoint(ModelMessageContract):
    version: Literal[1] = 1
    mode: Literal["main", "computer"]
    main: CheckpointOffering
    computer: CheckpointOffering


class TurnCheckpoint(ModelMessageContract):
    """Versioned run state. The runtime seals this before a durable write."""

    version: Literal[1] = 1
    provider: str
    model: str
    system_prompt: str
    pending_tool_call_id: str | None
    messages: list[Message]
    history_message_ids: list[str] = Field(default_factory=list[str])
    found_connector_tools: list[tuple[str, str]] = Field(default_factory=list[tuple[str, str]])
    tool_call_count: int = Field(default=0, ge=0)
    execution_mode: ExecutionMode
    computer_mode: ComputerModeCheckpoint | None = None
    agent_namespace: str = "main"


class TextEvent(ModelMessageContract):
    type: Literal["text"] = "text"
    text: str


class ThinkingEvent(ModelMessageContract):
    type: Literal["thinking"] = "thinking"
    active: bool


class TurnEvent(ModelMessageContract):
    type: Literal["turn"] = "turn"


class SteeredEvent(ModelMessageContract):
    type: Literal["steered"] = "steered"
    from_run_user: bool


class ProgressEvent(ModelMessageContract):
    type: Literal["progress"] = "progress"
    text: str
    activity: bool


class ToolEvent(ModelMessageContract):
    type: Literal["tool"] = "tool"
    name: str
    args: dict[str, Any]
    execution_id: str
    response: int
    via_use_tool: bool


class AskChoice(ModelMessageContract):
    id: str = Field(pattern=r"^(choice-[0-9]+|allow|always|deny)$")
    label: str


class SecretAsk(ModelMessageContract):
    """What `request_secret` asks the person to type; the value never enters the run."""

    name: str
    origin: str | None = None
    header: dict[str, str] | None = None
    one_time_code: bool = False


class AskEvent(ModelMessageContract):
    type: Literal["ask"] = "ask"
    execution_id: str
    text: str
    detail: str | None = None
    actions: list[AskChoice] = Field(default_factory=list[AskChoice])
    approval_effect_id: str | None = None
    secret: SecretAsk | None = None
    trade_order: TradeOrderFacts | None = None


class TakeoverEvent(ModelMessageContract):
    type: Literal["takeover"] = "takeover"
    execution_id: str
    reason: str


class UsageEvent(AgentUsage):
    type: Literal["usage"] = "usage"
    provider: str
    model: str
    call_id: str
    agent_namespace: str
    operation_kind: UsageOperationKind
    accounted: bool


class YieldedEvent(ModelMessageContract):
    type: Literal["yielded"] = "yielded"
    checkpoint: TurnCheckpoint
    answer: Callable[[bool], None] = Field(exclude=True)


class DoneEvent(ModelMessageContract):
    type: Literal["done"] = "done"
    text: str | None = None


RuntimeEvent = Annotated[
    TextEvent
    | ThinkingEvent
    | TurnEvent
    | SteeredEvent
    | ProgressEvent
    | ToolEvent
    | AskEvent
    | TakeoverEvent
    | UsageEvent
    | YieldedEvent
    | DoneEvent,
    Field(discriminator="type"),
]
