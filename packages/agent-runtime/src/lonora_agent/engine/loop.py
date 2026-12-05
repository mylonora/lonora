# Derived from @earendil-works/pi-agent-core 1.7.0 (MIT): dist/agent-loop.js
"""One loop for model calls, tools, steering and follow-ups."""

import asyncio
from collections.abc import AsyncGenerator, Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import Literal

from lonora_contracts.agent_errors import ModelError, sanitize_sensitive_text
from lonora_contracts.agent_messages import (
    AssistantMessage,
    Message,
    SystemMessage,
    TextContent,
    ToolCall,
    ToolResultMessage,
    Usage,
)
from lonora_contracts.agent_runtime import ExecutionMode
from lonora_contracts.model_stream import (
    LlmContext,
    ModelInfo,
    StreamDone,
    StreamError,
    StreamFn,
    StreamOptions,
    StreamStart,
)

from .events import (
    AgentEnd,
    AgentStart,
    Emit,
    MessageEnd,
    MessageStart,
    MessageUpdate,
    TurnEnd,
    TurnStart,
)
from .messages import declare_tool_changes, now_ms
from .tools import (
    AfterToolCall,
    AgentTool,
    BeforeToolCall,
    execute_tool_calls,
    fail_truncated_calls,
)


@dataclass
class AgentState:
    system_prompt: str
    model: ModelInfo
    thinking_level: str | None = None
    tools: list[AgentTool] = field(default_factory=list[AgentTool])
    messages: list[Message] = field(default_factory=list[Message])


@dataclass(frozen=True)
class Turn:
    message: AssistantMessage
    tool_results: tuple[ToolResultMessage, ...]
    context: AgentState
    new_messages: tuple[Message, ...]


@dataclass(frozen=True)
class ContextUpdate:
    context: AgentState | None = None
    model: ModelInfo | None = None
    thinking_level: str | None = None
    messages: tuple[Message, ...] = ()


@dataclass(frozen=True)
class PrepareRequest:
    context: AgentState
    model: ModelInfo
    thinking_level: str


@dataclass(frozen=True)
class FinishTurn:
    action: Literal["end", "continue"]


PrepareNextTurnHook = Callable[[Turn], Awaitable[ContextUpdate | None]]
PrepareRequestHook = Callable[[PrepareRequest, asyncio.Event], Awaitable[ContextUpdate | None]]
FinishTurnHook = Callable[[Turn, asyncio.Event], Awaitable[FinishTurn | None]]
GetApiKey = Callable[[str], Awaitable[str | None]]
GetMessages = Callable[[], Awaitable[Sequence[Message]]]
TransformContext = Callable[[Sequence[Message], asyncio.Event], Awaitable[Sequence[Message]]]
ConvertToLlm = Callable[[Sequence[Message]], Awaitable[Sequence[Message]]]


@dataclass(frozen=True)
class LoopConfig:
    session_id: str
    stream_fn: StreamFn
    tool_execution: ExecutionMode = "parallel"
    get_api_key: GetApiKey | None = None
    convert_to_llm: ConvertToLlm | None = None
    transform_context: TransformContext | None = None
    prepare_next_turn: PrepareNextTurnHook | None = None
    prepare_request: PrepareRequestHook | None = None
    finish_turn: FinishTurnHook | None = None
    get_steering_messages: GetMessages | None = None
    get_follow_up_messages: GetMessages | None = None
    before_tool_call: BeforeToolCall | None = None
    after_tool_call: AfterToolCall | None = None


def _apply(context: AgentState, update: ContextUpdate) -> None:
    if update.context is not None and update.context is not context:
        replacement = update.context
        context.system_prompt = replacement.system_prompt
        context.model = replacement.model
        context.thinking_level = replacement.thinking_level
        context.messages = list(replacement.messages)
        context.tools = list(replacement.tools)
    if update.model is not None:
        context.model = update.model
    if update.thinking_level is not None:
        context.thinking_level = None if update.thinking_level == "off" else update.thinking_level


def assistant_failure(context: AgentState, text: str, *, aborted: bool) -> AssistantMessage:
    return AssistantMessage(
        content=[TextContent(text="")],
        api=context.model.api,
        provider=context.model.provider,
        model=context.model.id,
        usage=Usage(),
        stop_reason="aborted" if aborted else "error",
        error_message=sanitize_sensitive_text(text),
        thinking_level=context.thinking_level or "off",
        timestamp=now_ms(),
    )


async def stream_assistant_response(
    context: AgentState, config: LoopConfig, signal: asyncio.Event, emit: Emit
) -> AssistantMessage:
    model = context.model
    if signal.is_set():
        failure = assistant_failure(context, "Operation aborted", aborted=True)
        await _append(context, failure, emit)
        return failure
    history: Sequence[Message] = tuple(context.messages)
    if config.transform_context:
        history = await config.transform_context(history, signal)
    if config.convert_to_llm:
        history = await config.convert_to_llm(history)
    if context.system_prompt:
        history = [SystemMessage(content=context.system_prompt, timestamp=0), *history]
    key = await config.get_api_key(model.provider) if config.get_api_key else None
    reasoning = None if context.thinking_level == "off" else context.thinking_level
    partial: AssistantMessage | None = None
    position: int | None = None
    try:
        stream = config.stream_fn(
            model,
            LlmContext(tuple(history)),
            StreamOptions(signal, config.session_id, reasoning, key),
        )
        try:
            async for event in stream:
                partial = event.partial
                if isinstance(event, (StreamDone, StreamError)):
                    partial = partial.model_copy(update={"stop_reason": event.reason})
                    break
                if isinstance(event, StreamStart) and position is None:
                    position = len(context.messages)
                    context.messages.append(partial)
                    await emit(MessageStart(partial))
                elif position is not None:
                    context.messages[position] = partial
                    await emit(MessageUpdate(partial, event))
        finally:
            if isinstance(stream, AsyncGenerator):
                await stream.aclose()
    except BaseException as error:
        if position is not None:
            del context.messages[position]
        if isinstance(error, Exception) and key and key in str(error):
            raise ModelError(str(error).replace(key, "[redacted]")) from None
        raise
    if partial is None:
        raise RuntimeError("The model stream ended without a message")
    error_message = partial.error_message
    if error_message:
        if key:
            error_message = error_message.replace(key, "[redacted]")
        error_message = sanitize_sensitive_text(error_message)
    result = partial.model_copy(
        update={"thinking_level": reasoning or "off", "error_message": error_message}
    )
    if position is None:
        await _append(context, result, emit)
    else:
        context.messages[position] = result
        await emit(MessageEnd(result))
    return result


async def _append(context: AgentState, message: Message, emit: Emit) -> None:
    await emit(MessageStart(message))
    context.messages.append(message)
    await emit(MessageEnd(message))


async def run_agent_loop(
    prompts: Sequence[Message],
    context: AgentState,
    config: LoopConfig,
    emit: Emit,
    signal: asyncio.Event,
) -> None:
    initial = declare_tool_changes(
        context.messages, prompts, [tool.declaration() for tool in context.tools]
    )
    await emit(AgentStart())
    await emit(TurnStart())
    for message in initial:
        await _append(context, message, emit)
    await _run_loop(context, initial, config, emit, signal)


async def run_agent_loop_continue(
    context: AgentState, config: LoopConfig, emit: Emit, signal: asyncio.Event
) -> None:
    check_continuation(context)
    await emit(AgentStart())
    await emit(TurnStart())
    await _run_loop(context, [], config, emit, signal)


def check_continuation(context: AgentState) -> None:
    if not context.messages:
        raise ValueError("Cannot continue: no messages in context")
    if context.messages[-1].role == "assistant":
        raise ValueError("Cannot continue from message role: assistant")


async def _read(callback: GetMessages | None) -> Sequence[Message]:
    return await callback() if callback is not None else ()


async def _run_loop(
    context: AgentState, new: list[Message], config: LoopConfig, emit: Emit, signal: asyncio.Event
) -> None:
    last_turn: Turn | None = None
    explicit_continuation = False
    pending = await _read(config.get_steering_messages)
    while True:
        more_tool_calls = True
        while more_tool_calls or pending:
            prepared: tuple[Message, ...] = ()
            if last_turn is not None:
                if config.prepare_next_turn:
                    update = await config.prepare_next_turn(last_turn)
                    if update is not None:
                        _apply(context, update)
                        prepared = update.messages
                if not pending:
                    pending = await _read(config.get_steering_messages)
                await emit(TurnStart())
            messages = declare_tool_changes(
                context.messages,
                (*prepared, *pending),
                [tool.declaration() for tool in context.tools],
            )
            for message in messages:
                await _append(context, message, emit)
                new.append(message)
            pending = ()
            if config.prepare_request:
                update = await config.prepare_request(
                    PrepareRequest(context, context.model, context.thinking_level or "off"), signal
                )
                if update is not None:
                    _apply(context, update)
            assistant = await stream_assistant_response(context, config, signal, emit)
            new.append(assistant)
            results: tuple[ToolResultMessage, ...] = ()
            more_tool_calls = False
            failed = assistant.stop_reason in ("error", "aborted")
            if not failed:
                calls = [block for block in assistant.content if isinstance(block, ToolCall)]
                if calls:
                    if assistant.stop_reason == "length":
                        batch = await fail_truncated_calls(calls, context.messages, emit)
                    else:
                        batch = await execute_tool_calls(
                            assistant,
                            calls,
                            context.tools,
                            context.messages,
                            signal,
                            emit,
                            execution_mode=config.tool_execution,
                            before=config.before_tool_call,
                            after=config.after_tool_call,
                        )
                    results = batch.messages
                    more_tool_calls = not batch.terminate
                    new.extend(results)
            last_turn = Turn(assistant, results, context, tuple(new))
            decision = await config.finish_turn(last_turn, signal) if config.finish_turn else None
            await emit(TurnEnd(assistant, results))
            if failed or (decision and decision.action == "end"):
                await emit(AgentEnd(tuple(new)))
                return
            pending = await _read(config.get_steering_messages)
            explicit_continuation = bool(decision and decision.action == "continue")
            if more_tool_calls or pending:
                explicit_continuation = False
        pending = await _read(config.get_follow_up_messages)
        if pending or explicit_continuation:
            explicit_continuation = False
            continue
        await emit(AgentEnd(tuple(new)))
        return
