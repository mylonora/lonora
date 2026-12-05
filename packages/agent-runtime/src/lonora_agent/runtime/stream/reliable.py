# Derived from Rakazo (Apache-2.0): packages/adapters/src/runtime/pi/stream/pi-runtime-stream.ts
"""Bound the time to response headers and idle time after successful headers."""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import replace

from lonora_contracts.agent_errors import ModelError, TransientModelError
from lonora_contracts.agent_messages import AssistantMessage
from lonora_contracts.model_stream import (
    AssistantMessageEvent,
    LlmContext,
    ModelInfo,
    StreamFn,
    StreamOptions,
    StreamStart,
)

from .frames import open_stream, stream_failure

HEADERS_TIMEOUT_S = 120.0
CONNECT_TIMEOUT_S = 30.0
IDLE_TIMEOUT_S = 180.0


async def reliable_model_stream(
    stream: StreamFn,
    model: ModelInfo,
    context: LlmContext,
    options: StreamOptions,
    *,
    idle_timeout_s: float = IDLE_TIMEOUT_S,
) -> AsyncIterator[AssistantMessageEvent]:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + options.header_timeout_s
    scope: asyncio.Timeout | None = None
    received = False
    partial: AssistantMessage | None = None

    def activity() -> None:
        nonlocal deadline
        if received:
            deadline = loop.time() + idle_timeout_s
            if scope is not None:
                scope.reschedule(deadline)
        if options.on_activity is not None:
            options.on_activity()

    def headers(status: int) -> None:
        nonlocal received
        if 200 <= status < 300:
            received = True
            activity()
        if options.on_response_headers is not None:
            options.on_response_headers(status)

    try:
        source = stream(
            model, context, replace(options, on_response_headers=headers, on_activity=activity)
        )
        async with open_stream(source):
            while True:
                try:
                    async with asyncio.timeout_at(deadline) as timeout:
                        scope = timeout
                        event = await anext(source)
                except StopAsyncIteration:
                    return
                finally:
                    scope = None
                if isinstance(event, StreamStart) and not received:
                    received = True
                if received:
                    deadline = loop.time() + idle_timeout_s
                partial = event.partial
                yield event
    except TimeoutError:
        code = "idle_timeout" if received else "header_timeout"
        message = "Model stream idle timeout" if received else "Model response header timeout"
        yield stream_failure(
            model, options, TransientModelError(message), code=code, partial=partial
        )
    except ModelError as error:
        yield stream_failure(model, options, error, partial=partial)
