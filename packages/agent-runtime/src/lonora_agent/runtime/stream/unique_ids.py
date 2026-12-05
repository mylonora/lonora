# Derived from Rakazo (Apache-2.0): packages/adapters/src/runs/turn/tool-call-ids.ts
"""Give every tool call a transcript ID while retaining its provider identity."""

from collections.abc import AsyncIterator, Sequence
from dataclasses import replace

from lonora_contracts.agent_messages import AssistantContent, AssistantMessage, Message, ToolCall
from lonora_contracts.model_stream import AssistantMessageEvent, StreamDone

from .frames import open_stream


class RunToolCallIds:
    def __init__(self, history: Sequence[Message] = ()) -> None:
        self._used = {
            part.id
            for message in history
            if isinstance(message, AssistantMessage)
            for part in message.content
            if isinstance(part, ToolCall) and part.id
        }
        self._next = 1

    def unique(self, message: AssistantMessage) -> AssistantMessage:
        content: list[AssistantContent] = []
        for part in message.content:
            if not isinstance(part, ToolCall):
                content.append(part)
                continue
            identifier = part.id
            if not identifier or identifier in self._used:
                while (identifier := f"call_{self._next}") in self._used:
                    self._next += 1
                self._next += 1
                part = part.model_copy(
                    update={
                        "id": identifier,
                        "provider_call_id": part.provider_call_id or part.id or None,
                    }
                )
            self._used.add(identifier)
            content.append(part)
        return message.model_copy(update={"content": content})


async def unique_tool_call_id_stream(
    source: AsyncIterator[AssistantMessageEvent], ids: RunToolCallIds
) -> AsyncIterator[AssistantMessageEvent]:
    async with open_stream(source):
        async for event in source:
            yield (
                replace(event, message=ids.unique(event.message))
                if isinstance(event, StreamDone)
                else event
            )
