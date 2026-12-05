# Derived from Rakazo (Apache-2.0): packages/adapters/src/runtime/pi/pi-runtime-fallback.ts
"""Recover a model step before publishing its output or committing any tool call."""

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from dataclasses import replace
from typing import Literal

from lonora_contracts.agent_errors import (
    AccountModelError,
    ContextBudgetError,
    ModelError,
    ModelOutputError,
    TransientModelError,
)
from lonora_contracts.agent_messages import (
    AssistantMessage,
    ImageContent,
    TextContent,
    ThinkingContent,
    ToolCall,
)
from lonora_contracts.model_stream import (
    AssistantMessageEvent,
    LlmContext,
    ModelInfo,
    StreamDelta,
    StreamDone,
    StreamError,
    StreamFn,
    StreamOptions,
)

from ..port import AgentRunModel, ModelChanged, ModelRef, ResolveModel
from .frames import open_stream, stream_failure

MODEL_PROVIDER_RETRY_DELAYS_S = (2, 8, 20)
EMPTY_REPLY_RETRIES = 2
MAX_SELF_RECOVERIES_PER_RUN = 3
ResolveKey = Callable[[AgentRunModel], Awaitable[str | None]]
CutReply = Literal["connection", "limit"]
_LOG = logging.getLogger(__name__)


def _failure(error: StreamError) -> ModelError:
    if error.cause is not None:
        return error.cause
    text = error.error.error_message or "Model stream failed"
    if error.code == "context_length_exceeded":
        return ContextBudgetError(text)
    if error.status_code in (408, 429) or (
        error.status_code is not None and error.status_code >= 500
    ):
        return TransientModelError(text)
    return ModelError(text)


def _switchable(event: StreamError, error: ModelError) -> bool:
    if isinstance(error, (AccountModelError, ContextBudgetError)):
        return False
    code = event.code or ""
    if code in {
        "invalid_api_key",
        "insufficient_quota",
        "overloaded",
        "rate_limit_exceeded",
        "provider_unavailable",
    }:
        return True
    status = event.status_code
    if status in (401, 408, 429) or (status is not None and status >= 500):
        return True
    text = str(error).casefold()
    return any(
        indicator in text for indicator in ("invalid_api_key", "overloaded", "rate limit")
    ) or (
        status in (400, 402, 403)
        and any(indicator in text for indicator in ("quota", "balance", "credit"))
    )


def _compatible(model: AgentRunModel, context: LlmContext, reasoning: str | None) -> bool:
    characters, images = 0, 0
    for message in context.messages:
        if isinstance(message.content, str):
            characters += len(message.content)
        else:
            for block in message.content:
                if isinstance(block, ImageContent):
                    images += 1
                else:
                    characters += len(block.model_dump_json())
    if reasoning not in (None, "off") and not model.reasoning:
        return False
    if images and (
        "image" not in model.input
        or (model.max_images_per_prompt is not None and images > model.max_images_per_prompt)
    ):
        return False
    context_tokens = characters // 3
    return (
        context_tokens
        + max(256, context_tokens // 10)
        + min(model.max_tokens, model.context_window // 4)
        <= model.context_window
    )


def _drop_thinking(context: LlmContext) -> LlmContext:
    return LlmContext(
        tuple(
            message.model_copy(
                update={
                    "content": [
                        part.model_copy(update={"text_signature": None})
                        if isinstance(part, TextContent)
                        else part.model_copy(update={"thought_signature": None})
                        for part in message.content
                        if not isinstance(part, ThinkingContent)
                    ]
                }
            )
            if isinstance(message, AssistantMessage)
            else message
            for message in context.messages
        )
    )


def _reply_text(message: AssistantMessage) -> str:
    return "".join(block.text for block in message.content if isinstance(block, TextContent))


def _without_unfinished_calls(message: AssistantMessage) -> AssistantMessage:
    return message.model_copy(
        update={
            "stop_reason": "stop",
            "error_message": None,
            "content": [part for part in message.content if not isinstance(part, ToolCall)],
        }
    )


def _lower_reasoning(level: str | None) -> str | None:
    levels = ("off", "minimal", "low", "medium", "high", "xhigh")
    return levels[levels.index(level) - 1] if level in levels[1:] else None


class FallbackStream:
    def __init__(
        self,
        target: AgentRunModel,
        stream: StreamFn,
        *,
        backups: Sequence[ModelRef] = (),
        resolve: ResolveModel | None = None,
        get_key: ResolveKey | None = None,
        on_change: ModelChanged | None = None,
        retry_delays: Sequence[float] = MODEL_PROVIDER_RETRY_DELAYS_S,
    ) -> None:
        self.target: AgentRunModel = target
        self._primary = target
        self._stream = stream
        self._backups = iter(backups)
        self._resolve = resolve
        self._get_key = get_key
        self._on_change = on_change
        self._attempted: set[str] = {target.offering_id} if target.offering_id else set()
        self._retry_delays = retry_delays
        self._self_recoveries = 0
        self.cut: CutReply | None = None
        self.failure: ModelError | None = None

    async def _switch(self, context: LlmContext, reasoning: str | None) -> bool:
        if self._resolve is None:
            return False
        for ref in self._backups:
            if ref.offering_id in self._attempted:
                continue
            self._attempted.add(ref.offering_id)
            target = await self._resolve(ref)
            if target is None or not _compatible(target, context, reasoning):
                continue
            self.target = target
            if self._on_change is not None:
                await self._on_change(target.provider, target.id)
            return True
        return False

    def _recover(self) -> bool:
        if self._self_recoveries >= MAX_SELF_RECOVERIES_PER_RUN:
            return False
        self._self_recoveries += 1
        return True

    async def stream(
        self, model: ModelInfo, context: LlmContext, options: StreamOptions
    ) -> AsyncIterator[AssistantMessageEvent]:
        self.cut = None
        self.failure = None
        errors: list[str] = []
        retry = iter(self._retry_delays)
        empty = 0
        renewed = False
        reasoning = options.reasoning
        max_tokens = options.max_tokens
        while not options.signal.is_set():
            target = self.target
            if self._get_key:
                key = await self._get_key(target)
            else:
                key = (
                    options.api_key
                    if target.offering_id == self._primary.offering_id
                    and target.provider == self._primary.provider
                    and target.id == self._primary.id
                    else None
                )
            if target.credential_ref is not None and not key:
                _LOG.warning(
                    "model_operator_key_problem",
                    extra={
                        "offering_id": target.offering_id,
                        "config_version": target.config_version,
                        "status": 401,
                    },
                )
                if await self._switch(context, reasoning):
                    empty, max_tokens = 0, None
                    continue
                self.failure = ModelError("A configured model credential is unavailable")
                yield stream_failure(target, options, self.failure, code="invalid_api_key")
                return
            output = min(
                max_tokens or target.max_tokens,
                target.max_tokens,
                max(1, target.context_window // 4),
            )
            attempt = replace(
                options,
                api_key=key,
                reasoning=reasoning if reasoning != "off" else None,
                max_tokens=output,
                max_retries=0,
            )
            buffered: list[AssistantMessageEvent] = []
            visible = False
            partial: AssistantMessage | None = None
            terminal: StreamDone | StreamError | None = None
            source = self._stream(target, context, attempt)
            async with open_stream(source):
                async for event in source:
                    partial = event.partial
                    if isinstance(event, (StreamDone, StreamError)):
                        terminal = event
                        break
                    if not visible:
                        buffered.append(event)
                        if (
                            isinstance(event, StreamDelta)
                            and event.type == "text_delta"
                            and event.delta
                        ):
                            visible = True
                            for pending in buffered:
                                yield pending
                            buffered.clear()
                    else:
                        yield event
            if terminal is None:
                if partial is not None and partial.stop_reason in ("stop", "length", "tool_use"):
                    terminal = StreamDone(partial.stop_reason, partial)
                else:
                    terminal = stream_failure(
                        target,
                        attempt,
                        TransientModelError("Model stream closed early"),
                        partial=partial,
                    )
            if isinstance(terminal, StreamDone):
                calls = [part for part in terminal.message.content if isinstance(part, ToolCall)]
                text = _reply_text(terminal.message)
                if not visible and any(call.arguments_error for call in calls) and self._recover():
                    continue
                if terminal.reason == "length":
                    if calls and not visible:
                        lowered = _lower_reasoning(reasoning)
                        if (
                            output < min(target.max_tokens, target.context_window // 4)
                            and self._recover()
                        ):
                            max_tokens = output * 2
                            continue
                        if lowered is not None and self._recover():
                            reasoning = lowered
                            continue
                        self.failure = ModelOutputError(
                            "Model output ended before the tool call was complete"
                        )
                        yield stream_failure(target, attempt, self.failure)
                        return
                    elif text and not calls:
                        self.cut = "limit"
                        terminal = StreamDone("stop", _without_unfinished_calls(terminal.message))
                if not text.strip() and not calls and not visible:
                    if empty < EMPTY_REPLY_RETRIES:
                        empty += 1
                        continue
                    if await self._switch(context, reasoning):
                        empty, max_tokens = 0, None
                        continue
                for pending in buffered:
                    yield pending
                yield terminal
                return
            failure = _failure(terminal)
            if key and key in str(failure):
                failure = type(failure)(str(failure).replace(key, "[redacted]"))
                terminal = replace(
                    terminal,
                    cause=failure,
                    error=terminal.error.model_copy(update={"error_message": str(failure)}),
                )
            if terminal.reason == "aborted" or isinstance(failure, AccountModelError):
                self.failure = failure
                yield terminal
                return
            if visible:
                if isinstance(failure, TransientModelError):
                    self.cut = "connection"
                    yield StreamDone("stop", _without_unfinished_calls(terminal.error))
                else:
                    self.failure = failure
                    yield terminal
                return
            if (
                terminal.context_window
                and 0 < terminal.context_window < target.context_window
                and self._recover()
            ):
                self.target = replace(target, context_window=terminal.context_window)
                continue
            if terminal.output_limit and 0 < terminal.output_limit < output and self._recover():
                max_tokens = terminal.output_limit
                continue
            if (
                terminal.reasoning_levels
                and reasoning not in terminal.reasoning_levels
                and self._recover()
            ):
                reasoning = terminal.reasoning_levels[-1]
                continue
            if terminal.code == "mismatched_signature" and self._recover():
                context = _drop_thinking(context)
                continue
            if terminal.code == "idle_timeout" and not renewed:
                renewed = True
                continue
            errors.append(f"{target.provider}/{target.id}: {failure}")
            if _switchable(terminal, failure) and await self._switch(context, reasoning):
                empty, max_tokens = 0, None
                continue
            delay = (
                next(retry, None)
                if isinstance(failure, TransientModelError) and terminal.code != "idle_timeout"
                else None
            )
            if delay is not None:
                try:
                    await asyncio.wait_for(options.signal.wait(), delay)
                except TimeoutError:
                    pass
                continue
            self.failure = (
                type(failure)("; ".join(dict.fromkeys(errors))) if len(errors) > 1 else failure
            )
            yield stream_failure(target, attempt, self.failure, partial=terminal.error)
            return
        yield stream_failure(self.target, options, ModelError("Operation aborted"))
