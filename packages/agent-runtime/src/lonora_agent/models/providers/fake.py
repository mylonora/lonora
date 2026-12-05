"""Offline typed model frames for runtime and engine tests."""

from collections.abc import AsyncIterator, Iterable

from lonora_contracts.agent_errors import ModelError
from lonora_contracts.agent_messages import AssistantMessage, ToolCall
from lonora_contracts.model_stream import (
    AssistantMessageEvent,
    LlmContext,
    ModelInfo,
    StreamDone,
    StreamOptions,
    StreamStart,
)

from .base import MessageAssembly, failure


class FakeModel:
    def __init__(self, replies: Iterable[AssistantMessage]) -> None:
        self._replies = iter(replies)
        self.contexts: list[LlmContext] = []

    async def stream(
        self, model: ModelInfo, context: LlmContext, options: StreamOptions
    ) -> AsyncIterator[AssistantMessageEvent]:
        assembly = MessageAssembly(model)
        if options.signal.is_set():
            yield failure(assembly, options, ModelError("Operation aborted"))
            return
        self.contexts.append(context)
        reply = next(self._replies, None)
        if reply is None:
            yield failure(assembly, options, ModelError("The fake model has no remaining reply"))
            return
        if reply.stop_reason in ("error", "aborted"):
            yield failure(assembly, options, ModelError(reply.error_message or "Scripted error"))
            return
        if options.on_response_headers:
            options.on_response_headers(200)
        yield StreamStart(assembly.snapshot())
        reason = reply.stop_reason
        if reason == "stop" and any(isinstance(block, ToolCall) for block in reply.content):
            reason = "tool_use"
        yield StreamDone(
            reason,
            reply.model_copy(
                update={
                    "provider": model.provider,
                    "model": model.id,
                    "api": model.api,
                    "stop_reason": reason,
                }
            ),
        )
