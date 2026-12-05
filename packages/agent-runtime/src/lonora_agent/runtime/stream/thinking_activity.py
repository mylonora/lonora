# Derived from Rakazo (Apache-2.0): packages/adapters/src/runtime/pi/stream/pi-thinking-activity.ts
"""Report a boolean activity marker before fallback buffers model frames."""

from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, replace

from lonora_contracts.agent_messages import (
    AssistantContent,
    AssistantMessage,
    TextContent,
    ThinkingContent,
)
from lonora_contracts.model_stream import (
    AssistantMessageEvent,
    StreamBoundary,
    StreamDelta,
    StreamDone,
    StreamError,
)

from .frames import open_stream

_OPEN = "<think>"
_CLOSE = "</think>"


@dataclass(frozen=True)
class _Split:
    visible: str
    thinking: str = ""
    in_thinking: bool = False
    found: bool = False


def _split(text: str, finished: bool) -> _Split:
    leading = text.lstrip()
    if not finished and _OPEN.startswith(leading) and not leading.startswith(_OPEN):
        return _Split("")
    if not leading.startswith(_OPEN):
        return _Split(text)
    thought, close, visible = leading[len(_OPEN) :].partition(_CLOSE)
    if close:
        return _Split(visible, thought, found=True)
    if not finished:
        held = next(
            (size for size in reversed(range(1, len(_CLOSE))) if thought.endswith(_CLOSE[:size])), 0
        )
        if held:
            thought = thought[:-held]
    return _Split("", thought, in_thinking=not finished, found=True)


def _parsed(message: AssistantMessage, split: _Split) -> AssistantMessage:
    content: list[AssistantContent] = []
    replaced = False
    for part in message.content:
        if isinstance(part, TextContent):
            if not replaced:
                if split.found:
                    content.append(ThinkingContent(thinking=split.thinking))
                if split.visible:
                    content.append(TextContent(text=split.visible))
                replaced = True
        else:
            content.append(part)
    return message.model_copy(update={"content": content})


async def split_leading_think(
    source: AsyncIterator[AssistantMessageEvent],
) -> AsyncIterator[AssistantMessageEvent]:
    """Turn an OpenAI-compatible leading think tag into internal thinking frames."""
    raw = ""
    previous = _Split("")
    async with open_stream(source):
        async for event in source:
            if isinstance(event, StreamDelta) and event.type == "text_delta":
                raw += event.delta
                split = _split(raw, False)
                partial = (
                    _parsed(event.partial, split)
                    if split.found or not split.visible
                    else event.partial
                )
                if split.found and not previous.found:
                    yield StreamBoundary("thinking_start", partial)
                if thought := split.thinking.removeprefix(previous.thinking):
                    yield StreamDelta("thinking_delta", partial, thought)
                if (
                    split.found
                    and not split.in_thinking
                    and (previous.in_thinking or not previous.found)
                ):
                    yield StreamBoundary("thinking_end", partial)
                if visible := split.visible.removeprefix(previous.visible):
                    yield StreamDelta("text_delta", partial, visible)
                previous = split
            elif isinstance(event, (StreamDone, StreamError)):
                full = "".join(
                    block.text for block in event.partial.content if isinstance(block, TextContent)
                )
                split = _split(full, True)
                partial = _parsed(event.partial, split) if split.found else event.partial
                yield (
                    replace(event, message=partial)
                    if isinstance(event, StreamDone)
                    else replace(event, error=partial)
                )
            else:
                split = _split(raw, False)
                yield (
                    replace(event, partial=_parsed(event.partial, split))
                    if split.found or not split.visible
                    else event
                )


async def with_thinking_activity(
    source: AsyncIterator[AssistantMessageEvent], set_thinking: Callable[[bool], None]
) -> AsyncIterator[AssistantMessageEvent]:
    active = False
    async with open_stream(source):
        try:
            async for event in source:
                if event.type != "thinking_delta":
                    thinking = event.type == "thinking_start"
                    if thinking != active:
                        active = thinking
                        set_thinking(active)
                yield event
        finally:
            if active:
                set_thinking(False)
