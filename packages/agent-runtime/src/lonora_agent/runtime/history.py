# Derived from Rakazo (Apache-2.0): packages/adapters/src/runtime/pi/pi-runtime-history.ts
# Derived from Rakazo (Apache-2.0): packages/adapters/src/runtime/pi/pi-runtime-transcript.ts
"""Rebuild model history from stored messages, tool segments and turn transcripts."""

from collections.abc import Sequence
from datetime import UTC, datetime
from hashlib import sha256
from typing import Any, Literal

from lonora_contracts.agent_messages import (
    AssistantContent,
    AssistantMessage,
    ImageContent,
    Message,
    ModelMessageContract,
    TextContent,
    ToolCall,
    ToolResultMessage,
    Usage,
    UserMessage,
    VisibleContent,
)
from lonora_contracts.model_stream import ModelInfo
from pydantic import Field, ValidationError, model_validator

from ..prompts.history_prompt import (
    HISTORY_SCREENSHOT,
    earlier_images_note,
    omitted_image_note,
    speaker_prompt,
    system_note,
    unavailable_tool_note,
)
from .checkpoint import without_saved_tool_evidence

HISTORY_FORMAT_VERSION = 5
MAX_TRANSCRIPT_CHARS = 256_000


class TranscriptPrompt(ModelMessageContract):
    at: int = Field(ge=0)
    id: str


class TurnTranscript(ModelMessageContract):
    version: Literal[1] = 1
    represents: list[str]
    messages: list[Message] = Field(min_length=2)
    prompt: TranscriptPrompt | None = None

    @model_validator(mode="after")
    def ends_in_reply(self) -> "TurnTranscript":
        if self.messages[-1].role != "assistant":
            raise ValueError("A stored turn must end with an assistant message")
        return self


class ToolSegment(ModelMessageContract):
    name: str
    args: dict[str, Any]
    result: str
    is_error: bool = False
    screenshot: ImageContent | None = None


class HistoryItem(ModelMessageContract):
    id: str
    created_at: datetime
    role: Literal["user", "assistant", "system"]
    content: str
    speaker: str | None = None
    segments: list[ToolSegment] = Field(default_factory=list[ToolSegment])
    images: list[ImageContent] = Field(default_factory=list[ImageContent])
    blocks: list[dict[str, Any]] = Field(default_factory=list[dict[str, Any]])
    transcript: TurnTranscript | None = None


def read_turn_transcript(serialized: str | None) -> TurnTranscript | None:
    if not serialized or len(serialized) > MAX_TRANSCRIPT_CHARS:
        return None
    try:
        return TurnTranscript.model_validate_json(serialized)
    except ValidationError:
        return None


def capture_turn_transcript(
    messages: Sequence[Message], ids: Sequence[str], prompt: TranscriptPrompt | None
) -> TurnTranscript | None:
    if len(messages) < 2 or not isinstance(last := messages[-1], AssistantMessage):
        return None
    if (
        last.stop_reason != "stop"
        or any(isinstance(block, ToolCall) for block in last.content)
        or not any(isinstance(block, TextContent) and block.text.strip() for block in last.content)
        or any(
            isinstance(message.content, list)
            and any(isinstance(part, ImageContent) for part in message.content)
            for message in messages
        )
    ):
        return None
    captured = TurnTranscript(
        represents=list(ids), messages=without_saved_tool_evidence(messages), prompt=prompt
    )
    return captured if len(captured.model_dump_json()) <= MAX_TRANSCRIPT_CHARS else None


def _assistant(content: list[AssistantContent], model: ModelInfo, at: int) -> AssistantMessage:
    return AssistantMessage(
        api=model.api,
        provider="lonora-history",
        model="history",
        content=content,
        timestamp=at,
        usage=Usage(),
        stop_reason="tool_use" if any(isinstance(block, ToolCall) for block in content) else "stop",
    )


def _replay_tools(
    item: HistoryItem,
    model: ModelInfo,
    offered: frozenset[str],
    deferred: frozenset[str],
    at: int,
) -> list[Message]:
    messages: list[Message] = []
    screenshot_index = next(
        (i for i in reversed(range(len(item.segments))) if item.segments[i].screenshot is not None),
        None,
    )
    for index, segment in enumerate(item.segments):
        identifier = sha256(f"{item.id}:{index}".encode()).hexdigest()[:32]
        name, args = segment.name, segment.args
        content = segment.result
        if name in deferred and "use_tool" in offered:
            name, args = "use_tool", {"name": name, "arguments": args}
        elif name not in offered:
            content += unavailable_tool_note(name)
        messages.extend(
            (
                _assistant([ToolCall(id=identifier, name=name, arguments=args)], model, at),
                ToolResultMessage(
                    tool_call_id=identifier,
                    tool_name=name,
                    content=[TextContent(text=content)],
                    is_error=segment.is_error,
                    timestamp=at,
                ),
            )
        )
        if index == screenshot_index and segment.screenshot is not None:
            messages.append(
                UserMessage(
                    content=[TextContent(text=HISTORY_SCREENSHOT), segment.screenshot], timestamp=at
                )
            )
    return messages


def _stored_turn_matches(
    turn: TurnTranscript, previous_ids: Sequence[str], offered: frozenset[str]
) -> bool:
    if not turn.represents or list(previous_ids[-len(turn.represents) :]) != turn.represents:
        return False
    return all(
        call.name in offered
        for message in turn.messages
        if isinstance(message, AssistantMessage)
        for call in message.content
        if isinstance(call, ToolCall)
    )


def to_history(
    items: Sequence[HistoryItem],
    model: ModelInfo,
    tools: Sequence[str],
    *,
    deferred: Sequence[str] = (),
    source_message_id: str | None = None,
) -> list[Message]:
    offered, deferred_names = frozenset(tools), frozenset(deferred)
    prior = [item for item in items if item.id != source_message_id]
    last_image = next(
        (i for i in reversed(range(len(prior))) if prior[i].role == "user" and prior[i].images),
        None,
    )
    chunks: list[tuple[str, list[Message]]] = []
    for index, item in enumerate(prior):
        created = item.created_at.astimezone(UTC)
        at = int(created.timestamp() * 1_000)
        if (
            item.role == "system"
            and item.blocks
            and all(
                block.get("kind", block.get("type")) == "billing_notice" for block in item.blocks
            )
        ):
            chunks.append((item.id, []))
            continue
        if item.role == "assistant" and not item.speaker:
            turn = item.transcript
            if turn is not None and _stored_turn_matches(
                turn, [identifier for identifier, _ in chunks], offered
            ):
                replaced = chunks[-len(turn.represents) :]
                chunks[-len(turn.represents) :] = [(identifier, []) for identifier, _ in replaced]
                chunks.append((item.id, without_saved_tool_evidence(turn.messages)))
                continue
            messages = _replay_tools(item, model, offered, deferred_names, at) if offered else []
            if item.content.strip():
                messages.append(_assistant([TextContent(text=item.content)], model, at))
            chunks.append((item.id, messages))
            continue
        text = (
            system_note(item.content)
            if item.role == "system"
            else speaker_prompt(item.speaker, item.content)
        )
        if item.role == "user" and item.images:
            visible: list[VisibleContent] = [TextContent(text=text)] if text.strip() else []
            if index == last_image:
                visible.append(
                    TextContent(
                        text=earlier_images_note(
                            len(item.images), created.strftime("%Y-%m-%d %H:%M")
                        )
                    )
                )
                visible.extend(item.images)
            else:
                quote = next(
                    (
                        later.content[:160]
                        for later in prior[index + 1 :]
                        if later.role == "assistant"
                    ),
                    "",
                )
                visible.append(TextContent(text=omitted_image_note("Earlier image.", quote)))
            chunks.append((item.id, [UserMessage(content=visible, timestamp=at)]))
        else:
            chunks.append(
                (item.id, [UserMessage(content=text, timestamp=at)] if text.strip() else [])
            )
    return [message for _, chunk in chunks for message in chunk]
