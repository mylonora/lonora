"""Provider stream types shared by the engine and wire transports."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Literal

from .agent_errors import ModelError
from .agent_messages import AssistantMessage, Message, ToolCall


@dataclass(frozen=True)
class ModelInfo:
    id: str
    provider: str
    api: str
    input: tuple[Literal["text", "image"], ...] = ("text",)


@dataclass(frozen=True)
class AgentRunModel(ModelInfo):
    base_url: str | None = None
    credential_ref: str | None = None
    offering_id: str | None = None
    config_version: int | None = None
    thinking_level: str | None = None
    max_tokens: int = 4096
    context_window: int = 32_768
    max_images_per_prompt: int | None = None
    reasoning: bool = False
    cache_retention_ms: int = 0
    adaptive_thinking: bool = False
    replay_reasoning: bool = False
    temperature: float | None = None
    completion_token_parameter: Literal["max_tokens", "max_completion_tokens"] = "max_tokens"


@dataclass(frozen=True)
class LlmContext:
    messages: tuple[Message, ...]


@dataclass(frozen=True)
class StreamOptions:
    signal: asyncio.Event
    session_id: str
    reasoning: str | None = None
    api_key: str | None = field(default=None, repr=False, compare=False)
    max_tokens: int | None = None
    connect_timeout_s: float = 30
    header_timeout_s: float = 120
    max_retries: int = 0
    cache_retention: Literal["off", "short", "long"] | None = None
    on_response_headers: Callable[[int], None] | None = field(default=None, repr=False)
    on_activity: Callable[[], None] | None = field(default=None, repr=False)
    on_request_id: Callable[[str], Awaitable[None]] | None = field(default=None, repr=False)


@dataclass(frozen=True)
class StreamStart:
    partial: AssistantMessage
    type: Literal["start"] = field(init=False, default="start")


@dataclass(frozen=True)
class StreamBoundary:
    type: Literal["text_start", "text_end", "thinking_start", "thinking_end", "tool_call_start"]
    partial: AssistantMessage


@dataclass(frozen=True)
class StreamDelta:
    type: Literal["text_delta", "thinking_delta", "tool_call_delta"]
    partial: AssistantMessage
    delta: str


@dataclass(frozen=True)
class StreamToolCallEnd:
    partial: AssistantMessage
    tool_call: ToolCall
    type: Literal["tool_call_end"] = field(init=False, default="tool_call_end")


@dataclass(frozen=True)
class StreamDone:
    reason: Literal["stop", "length", "tool_use"]
    message: AssistantMessage
    type: Literal["done"] = field(init=False, default="done")

    @property
    def partial(self) -> AssistantMessage:
        return self.message


@dataclass(frozen=True)
class StreamError:
    reason: Literal["aborted", "error"]
    error: AssistantMessage
    cause: ModelError | None = field(default=None, repr=False, compare=False)
    status_code: int | None = None
    code: str | None = None
    context_window: int | None = None
    output_limit: int | None = None
    reasoning_levels: tuple[str, ...] = ()
    type: Literal["error"] = field(init=False, default="error")

    @property
    def partial(self) -> AssistantMessage:
        return self.error


AssistantMessageEvent = (
    StreamStart | StreamBoundary | StreamDelta | StreamToolCallEnd | StreamDone | StreamError
)
StreamFn = Callable[[ModelInfo, LlmContext, StreamOptions], AsyncIterator[AssistantMessageEvent]]
