# Derived from @earendil-works/pi-agent-core 1.7.0 (MIT): dist/types.d.ts
"""Internal events. The runtime projects these onto the public event contract."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

from lonora_contracts.agent_messages import AssistantMessage, Message, ToolResultMessage
from lonora_contracts.model_stream import AssistantMessageEvent

if TYPE_CHECKING:
    from .tools import AgentToolResult


@dataclass(frozen=True)
class AgentStart:
    type: Literal["agent_start"] = field(init=False, default="agent_start")


@dataclass(frozen=True)
class AgentEnd:
    messages: tuple[Message, ...]
    type: Literal["agent_end"] = field(init=False, default="agent_end")


@dataclass(frozen=True)
class TurnStart:
    type: Literal["turn_start"] = field(init=False, default="turn_start")


@dataclass(frozen=True)
class TurnEnd:
    message: AssistantMessage
    tool_results: tuple[ToolResultMessage, ...]
    type: Literal["turn_end"] = field(init=False, default="turn_end")


@dataclass(frozen=True)
class MessageStart:
    message: Message
    type: Literal["message_start"] = field(init=False, default="message_start")


@dataclass(frozen=True)
class MessageUpdate:
    message: AssistantMessage
    assistant_message_event: AssistantMessageEvent
    type: Literal["message_update"] = field(init=False, default="message_update")


@dataclass(frozen=True)
class MessageEnd:
    message: Message
    type: Literal["message_end"] = field(init=False, default="message_end")


@dataclass(frozen=True)
class ToolExecutionStart:
    tool_call_id: str
    tool_name: str
    args: dict[str, Any]
    type: Literal["tool_execution_start"] = field(init=False, default="tool_execution_start")


@dataclass(frozen=True)
class ToolExecutionUpdate:
    tool_call_id: str
    tool_name: str
    args: dict[str, Any]
    partial_result: Any
    type: Literal["tool_execution_update"] = field(init=False, default="tool_execution_update")


@dataclass(frozen=True)
class ToolExecutionEnd:
    tool_call_id: str
    tool_name: str
    result: AgentToolResult
    is_error: bool
    duration_ms: int | None
    type: Literal["tool_execution_end"] = field(init=False, default="tool_execution_end")


AgentEvent = (
    AgentStart
    | AgentEnd
    | TurnStart
    | TurnEnd
    | MessageStart
    | MessageUpdate
    | MessageEnd
    | ToolExecutionStart
    | ToolExecutionUpdate
    | ToolExecutionEnd
)
Emit = Callable[[AgentEvent], Awaitable[None]]
