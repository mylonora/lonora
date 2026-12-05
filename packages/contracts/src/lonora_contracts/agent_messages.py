"""Model messages exchanged by the v2 engine and model transports."""

from typing import Annotated, Any, Literal

from pydantic import ConfigDict, Field

from .domain import Contract

StopReason = Literal["stop", "length", "tool_use", "error", "aborted"]


class ModelMessageContract(Contract):
    model_config = ConfigDict(frozen=True)


class TextContent(ModelMessageContract):
    type: Literal["text"] = "text"
    text: str
    text_signature: str | None = None


class ThinkingContent(ModelMessageContract):
    type: Literal["thinking"] = "thinking"
    thinking: str
    signature: str | None = None
    redacted: bool = False


class ImageContent(ModelMessageContract):
    type: Literal["image"] = "image"
    data: str
    mime_type: str


class ToolCall(ModelMessageContract):
    type: Literal["tool_call"] = "tool_call"
    id: str
    name: str
    arguments: dict[str, Any]
    thought_signature: str | None = None
    provider_call_id: str | None = None
    arguments_error: str | None = None


class ToolDecl(ModelMessageContract):
    name: str
    description: str
    parameters: dict[str, Any]


class SystemMessage(ModelMessageContract):
    role: Literal["system"] = "system"
    content: str | list[TextContent]
    tools_added: list[ToolDecl] = Field(default_factory=list[ToolDecl])
    tools_removed: list[str] = Field(default_factory=list[str])
    timestamp: int


VisibleContent = Annotated[TextContent | ImageContent, Field(discriminator="type")]
AssistantContent = Annotated[TextContent | ThinkingContent | ToolCall, Field(discriminator="type")]


class UserMessage(ModelMessageContract):
    role: Literal["user"] = "user"
    content: str | list[VisibleContent]
    timestamp: int


class Usage(ModelMessageContract):
    input: int = Field(default=0, ge=0)
    output: int = Field(default=0, ge=0)
    cache_read: int = Field(default=0, ge=0)
    cache_write: int = Field(default=0, ge=0)
    raw: dict[str, Any] | None = None


class AssistantMessage(ModelMessageContract):
    role: Literal["assistant"] = "assistant"
    content: list[AssistantContent]
    api: str
    provider: str
    model: str
    usage: Usage
    stop_reason: StopReason
    error_message: str | None = None
    thinking_level: str | None = None
    timestamp: int


class ToolResultMessage(ModelMessageContract):
    role: Literal["tool_result"] = "tool_result"
    tool_call_id: str
    tool_name: str
    content: list[VisibleContent]
    details: Any = None
    is_error: bool = False
    timestamp: int


Message = Annotated[
    SystemMessage | UserMessage | AssistantMessage | ToolResultMessage,
    Field(discriminator="role"),
]
