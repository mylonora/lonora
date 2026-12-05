# Derived from @earendil-works/pi-ai 1.7.0 (MIT): dist/api/transform-messages.js
"""Prepare a transcript for the selected provider at its wire boundary."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from time import time_ns

from .agent_messages import (
    AssistantContent,
    AssistantMessage,
    ImageContent,
    Message,
    SystemMessage,
    TextContent,
    ThinkingContent,
    ToolCall,
    ToolResultMessage,
    VisibleContent,
)
from .model_stream import ModelInfo

NormalizeToolId = Callable[[str, ModelInfo, AssistantMessage], str]


def now_ms() -> int:
    return time_ns() // 1_000_000


def _replace_images(content: Sequence[VisibleContent], placeholder: str) -> list[VisibleContent]:
    visible: list[VisibleContent] = []
    for block in content:
        if isinstance(block, ImageContent):
            previous = visible[-1] if visible else None
            if not isinstance(previous, TextContent) or previous.text != placeholder:
                visible.append(TextContent(text=placeholder))
        else:
            visible.append(block)
    return visible


@dataclass(frozen=True)
class ErrorToolImages:
    content: list[VisibleContent]
    caption: str
    images: list[ImageContent]


def split_error_tool_result_images(result: ToolResultMessage) -> ErrorToolImages | None:
    if not result.is_error:
        return None
    images = [block for block in result.content if isinstance(block, ImageContent)]
    if not images:
        return None
    return ErrorToolImages(
        content=_replace_images(result.content, "(image attached after the tool results)"),
        caption=f"Images from the error result of tool call {result.tool_call_id} ({result.tool_name}):",
        images=images,
    )


def _assistant_content(
    message: AssistantMessage,
    model: ModelInfo,
    normalize_tool_call_id: NormalizeToolId | None,
    tool_ids: dict[str, str],
) -> list[AssistantContent]:
    same = (message.provider, message.api, message.model) == (model.provider, model.api, model.id)
    content: list[AssistantContent] = []
    for block in message.content:
        if isinstance(block, ThinkingContent):
            if same and (block.redacted or block.signature or block.thinking.strip()):
                content.append(block)
        elif same:
            content.append(block)
        elif isinstance(block, TextContent):
            content.append(TextContent(text=block.text))
        else:
            identifier = (
                normalize_tool_call_id(block.id, model, message)
                if normalize_tool_call_id
                else block.id
            )
            if identifier != block.id:
                tool_ids[block.id] = identifier
            content.append(block.model_copy(update={"id": identifier, "thought_signature": None}))
    return content


def transform_messages(
    messages: Sequence[Message],
    model: ModelInfo,
    normalize_tool_call_id: NormalizeToolId | None = None,
) -> list[Message]:
    result: list[Message] = []
    pending: dict[str, ToolCall] = {}
    answered: set[str] = set()
    deferred_system: list[SystemMessage] = []
    tool_ids: dict[str, str] = {}
    vision = "image" in model.input

    def finish_tool_results() -> None:
        result.extend(
            ToolResultMessage(
                tool_call_id=call.id,
                tool_name=call.name,
                content=[TextContent(text="No result provided")],
                is_error=True,
                timestamp=now_ms(),
            )
            for call in pending.values()
            if call.id not in answered
        )
        pending.clear()
        answered.clear()
        result.extend(deferred_system)
        deferred_system.clear()

    for original in messages:
        message = original
        # A caller can construct a message without validation when loading old history.
        if message.content is None:  # pyright: ignore[reportUnnecessaryComparison]
            message = message.model_copy(update={"content": []})
        if isinstance(message, AssistantMessage):
            finish_tool_results()
            if message.stop_reason in ("error", "aborted"):
                continue
            content = _assistant_content(message, model, normalize_tool_call_id, tool_ids)
            pending.update((block.id, block) for block in content if isinstance(block, ToolCall))
            result.append(message.model_copy(update={"content": content}))
        elif isinstance(message, ToolResultMessage):
            identifier = tool_ids.get(message.tool_call_id, message.tool_call_id)
            answered.add(identifier)
            visible = (
                message.content
                if vision
                else _replace_images(
                    message.content, "(tool image omitted: model does not support images)"
                )
            )
            result.append(
                message.model_copy(update={"tool_call_id": identifier, "content": visible})
            )
        elif isinstance(message, SystemMessage):
            if pending:
                deferred_system.append(message)
            else:
                result.append(message)
        else:
            finish_tool_results()
            if not vision and isinstance(message.content, list):
                message = message.model_copy(
                    update={
                        "content": _replace_images(
                            message.content, "(image omitted: model does not support images)"
                        )
                    }
                )
            result.append(message)
    finish_tool_results()
    return result
