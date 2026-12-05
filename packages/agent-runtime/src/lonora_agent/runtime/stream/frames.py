"""Common stream ownership and terminal error frames."""

from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager

from lonora_contracts.agent_errors import ModelError
from lonora_contracts.agent_messages import AssistantMessage, Usage
from lonora_contracts.model_stream import (
    AssistantMessageEvent,
    ModelInfo,
    StreamError,
    StreamOptions,
)
from lonora_contracts.model_transcript import now_ms


@asynccontextmanager
async def open_stream(
    events: AsyncIterator[AssistantMessageEvent],
) -> AsyncGenerator[AsyncIterator[AssistantMessageEvent], None]:
    try:
        yield events
    finally:
        if isinstance(events, AsyncGenerator):
            await events.aclose()


def stream_failure(
    model: ModelInfo,
    options: StreamOptions,
    error: ModelError,
    *,
    code: str | None = None,
    partial: AssistantMessage | None = None,
) -> StreamError:
    reason = "aborted" if options.signal.is_set() else "error"
    previous = partial or AssistantMessage(
        provider=model.provider,
        model=model.id,
        api=model.api,
        content=[],
        usage=Usage(),
        stop_reason=reason,
        timestamp=now_ms(),
    )
    message = str(error)
    if options.api_key:
        message = message.replace(options.api_key, "[redacted]")
    return StreamError(
        reason,
        previous.model_copy(update={"stop_reason": reason, "error_message": message}),
        cause=type(error)(message),
        code=code,
    )
