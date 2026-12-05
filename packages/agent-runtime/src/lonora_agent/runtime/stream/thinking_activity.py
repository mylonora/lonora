# Derived from Rakazo (Apache-2.0): packages/adapters/src/runtime/pi/stream/pi-thinking-activity.ts
"""Report a boolean activity marker before fallback buffers model frames."""

from collections.abc import AsyncIterator, Callable

from lonora_contracts.model_stream import AssistantMessageEvent

from .frames import open_stream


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
