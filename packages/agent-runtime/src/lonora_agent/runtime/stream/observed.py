# Derived from Rakazo (Apache-2.0): packages/adapters/src/runtime/pi/usage/pi-usage.ts
"""Reserve and settle each HTTP attempt through a meter supplied by the caller."""

import asyncio
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, replace
from typing import Protocol, runtime_checkable
from uuid import uuid4

from lonora_contracts.agent_errors import ModelError
from lonora_contracts.agent_messages import Usage
from lonora_contracts.agent_runtime import UsageOperationKind
from lonora_contracts.model_stream import (
    AssistantMessageEvent,
    LlmContext,
    ModelInfo,
    StreamDone,
    StreamError,
    StreamFn,
    StreamOptions,
)

from ..token_estimate import estimate_context_tokens
from .frames import open_stream

_CACHE_APIS = frozenset({"anthropic-messages", "openai-responses", "openai-completions"})


@dataclass(frozen=True)
class ModelCall:
    id: str
    run_id: str
    namespace: str
    kind: UsageOperationKind
    model: ModelInfo
    context: LlmContext
    max_output_tokens: int | None
    cache_retention: str | None
    input_tokens_estimate: int


@runtime_checkable
class ModelCallObserver(Protocol):
    async def before_call(self, call: ModelCall) -> None: ...
    async def request_id(self, call: ModelCall, provider_request_id: str) -> None: ...
    async def after_call(self, call: ModelCall, usage: Usage | None, *, stopped: bool) -> None: ...


PrepareContext = Callable[[LlmContext, ModelInfo, StreamOptions], LlmContext]


async def observed_stream(
    stream: StreamFn,
    model: ModelInfo,
    context: LlmContext,
    options: StreamOptions,
    *,
    run_id: str,
    namespace: str,
    kind: UsageOperationKind,
    observer: ModelCallObserver | None,
    prepare_context: PrepareContext | None = None,
    on_usage: Callable[[Usage], None] | None = None,
) -> AsyncIterator[AssistantMessageEvent]:
    if options.signal.is_set():
        raise asyncio.CancelledError
    retention = options.cache_retention
    if retention is None and model.api in _CACHE_APIS:
        retention = "short"
    if retention in ("short", "long") and model.api not in _CACHE_APIS:
        raise ModelError("The selected model API does not support cache retention")
    prepared = prepare_context(context, model, options) if prepare_context else context
    call = ModelCall(
        str(uuid4()),
        run_id,
        namespace,
        kind,
        model,
        prepared,
        options.max_tokens,
        retention,
        estimate_context_tokens(prepared.messages),
    )

    async def request_id(identifier: str) -> None:
        if observer is not None:
            await observer.request_id(call, identifier)
        if options.on_request_id is not None:
            await options.on_request_id(identifier)

    if observer is not None:
        await observer.before_call(call)
    settled = False
    usage: Usage | None = None
    try:
        source = stream(
            model,
            prepared,
            replace(options, cache_retention=retention, max_retries=0, on_request_id=request_id),
        )
        async with open_stream(source):
            async for event in source:
                usage = event.partial.usage
                if isinstance(event, (StreamDone, StreamError)):
                    if on_usage is not None:
                        on_usage(usage)
                    if observer is not None:
                        settled = True
                        await observer.after_call(call, usage, stopped=event.reason == "aborted")
                yield event
    finally:
        if observer is not None and not settled:
            await observer.after_call(call, usage, stopped=options.signal.is_set())
