# Derived from Rakazo (Apache-2.0): packages/adapters/src/runtime/pi/pi-runtime.ts
"""Bridge one Pi-engine turn to the run executor's typed event stream."""

import asyncio
import json
import os
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import suppress
from copy import deepcopy
from dataclasses import dataclass
from time import perf_counter
from typing import Literal

from lonora_contracts.agent_errors import ModelError, ModelOutputError, RunHistoryWriteError
from lonora_contracts.agent_messages import (
    AssistantMessage,
    TextContent,
    ToolCall,
    ToolResultMessage,
    Usage,
    UserMessage,
)
from lonora_contracts.agent_runtime import (
    ConnectorTool,
    DoneEvent,
    ExecutionMode,
    ProgressEvent,
    RuntimeEvent,
    SteeredEvent,
    TextEvent,
    ThinkingEvent,
    ToolEvent,
    TurnCheckpoint,
    TurnEvent,
    YieldedEvent,
)
from lonora_contracts.model_stream import (
    AssistantMessageEvent,
    LlmContext,
    ModelInfo,
    StreamDelta,
    StreamFn,
    StreamOptions,
)

from ..engine.agent import Agent
from ..engine.events import AgentEvent, MessageEnd, MessageStart, MessageUpdate, ToolExecutionEnd
from ..engine.loop import AgentState, ContextUpdate, FinishTurn, Turn
from ..engine.messages import now_ms
from ..engine.tools import AgentTool, AgentToolResult, ToolArgs, ToolUpdate, validate_tool_arguments
from ..models.providers.base import operator_key
from ..prompts.automated_prompt import (
    CUT_REPLY_CONTINUATION_PROMPT,
    SILENT_ALLOWED_TOOL_CONTINUATION_PROMPT,
    SILENT_TOOL_CONTINUATION_PROMPT,
    cut_reply_at_limit_prompt,
    mid_task_message_from_prompt,
    mid_task_message_prompt,
)
from ..prompts.context_prompt import navigation_snapshots_prompt, snapshot_entry
from ..prompts.history_prompt import CONVERSATION_START, speaker_prompt
from ..prompts.runtime_prompt import (
    ADDITIONAL_USER_CONTEXT,
    AUTOMATED_MESSAGE,
    EMPTY_RESPONSE,
    MISSING_TOOL_FINAL_RESPONSE_ERROR,
    MODEL_IMAGE_INPUT_ERROR,
    SKIPPED_TOOL_BUDGET,
    STOPPED,
    tool_budget_progress,
    tool_budget_reply,
    uncertain_result,
)
from .checkpoint import restore_turn_checkpoint
from .context_policy import CacheReuse, ContextCacheTracker, ContextPolicy
from .history import TranscriptPrompt, capture_turn_transcript, to_history
from .port import AgentRunModel, AgentRunRequest, RuntimeDescriptor, ToolAudit, ToolRoute
from .replies import continuation_text, could_be_silent, is_placeholder, strip_no_response_reply
from .stream.fallback import FallbackStream, ResolveKey
from .stream.frames import open_stream
from .stream.observed import observed_stream
from .stream.reliable import reliable_model_stream
from .stream.thinking_activity import split_leading_think, with_thinking_activity
from .stream.unique_ids import RunToolCallIds, unique_tool_call_id_stream
from .tool_wrapper import ToolHost, bound_tools, requires_sequential, text_result

_ANSWERED_ON_RESUME = frozenset({"ask_user", "request_secret", "request_takeover"})
_MAX_SILENT_TOOL_CONTINUATIONS = 3


@dataclass(frozen=True)
class _Failed:
    error: Exception


class _EventQueue:
    def __init__(self) -> None:
        self._queue: asyncio.Queue[RuntimeEvent | _Failed | None] = asyncio.Queue()

    def push(self, event: RuntimeEvent) -> None:
        self._queue.put_nowait(event)

    def fail(self, error: Exception) -> None:
        self._queue.put_nowait(_Failed(error))

    def close(self) -> None:
        self._queue.put_nowait(None)

    async def __aiter__(self) -> AsyncIterator[RuntimeEvent]:
        while (item := await self._queue.get()) is not None:
            if isinstance(item, _Failed):
                raise item.error
            yield item


@dataclass(frozen=True)
class _ActiveRun:
    cancel: asyncio.Event
    task: asyncio.Task[None]


class PiAgentRuntime:
    def __init__(self, stream_fn: StreamFn, *, get_api_key: ResolveKey | None = None) -> None:
        self._stream_fn = stream_fn
        self._get_api_key = get_api_key or operator_key
        self._runs: dict[str, _ActiveRun] = {}
        self._cache = ContextCacheTracker()

    def describe(self) -> RuntimeDescriptor:
        return RuntimeDescriptor("pi", frozenset({"streaming", "compaction", "tools"}))

    async def run(
        self, request: AgentRunRequest, *, signal: asyncio.Event
    ) -> AsyncGenerator[RuntimeEvent, None]:
        if request.run_id in self._runs:
            raise RuntimeError("Run is already active")
        queue = _EventQueue()
        cancel = asyncio.Event()
        if signal.is_set():
            cancel.set()

        async def watch_request() -> None:
            await signal.wait()
            cancel.set()

        watcher = asyncio.create_task(watch_request())
        task = asyncio.create_task(self._produce(request, queue, cancel))
        self._runs[request.run_id] = _ActiveRun(cancel, task)
        try:
            async for event in queue:
                yield event
        finally:
            cancel.set()
            watcher.cancel()
            if not task.done():
                task.cancel()
            try:
                await asyncio.gather(task, watcher, return_exceptions=True)
            finally:
                self._runs.pop(request.run_id, None)

    async def abort(self, run_id: str) -> None:
        active = self._runs.get(run_id)
        if active is not None:
            active.cancel.set()
            try:
                await asyncio.shield(active.task)
            except asyncio.CancelledError:
                if not active.task.cancelled():
                    raise

    async def _produce(
        self, request: AgentRunRequest, queue: _EventQueue, cancel: asyncio.Event
    ) -> None:
        try:
            if cancel.is_set():
                queue.push(DoneEvent(text=STOPPED))
                return
            turn = _TurnExecution(request, queue, self._stream_fn, self._get_api_key, self._cache)
            await turn.run(cancel)
        except Exception as error:  # noqa: BLE001 - a runtime error terminates the iterator
            queue.fail(error)
        finally:
            queue.close()


class _TurnExecution:
    def __init__(
        self,
        request: AgentRunRequest,
        queue: _EventQueue,
        stream_fn: StreamFn,
        get_api_key: ResolveKey | None,
        cache: ContextCacheTracker,
    ) -> None:
        self.request = request
        self.queue = queue
        self._cache = cache
        additions = list(request.context_additions)
        if request.context_strategy == "snapshots" and len(request.history) > 16:
            entries = [
                snapshot_entry(
                    item.id, item.created_at.isoformat(), item.speaker or item.role, item.content
                )
                for item in request.history[-32:-16]
            ]
            additions.append(UserMessage(content=navigation_snapshots_prompt(entries), timestamp=0))
        strategy = request.context_strategy
        if (
            strategy == "retrieval"
            and request.model.cache_retention_ms > 0
            and any(tool.name in {"read_history", "search_history"} for tool in request.tools)
        ):
            strategy = "cache-aware"
        self._context = ContextPolicy(strategy, additions)
        self.tools = bound_tools(request.tools)
        self.tool_host = ToolHost(request, queue.push)
        self.seen: set[str] = set()
        self.latest: AssistantMessage | None = None
        self.replies: list[str] = []
        self.streamed = ""
        self.raw_reply = ""
        self.joining: str | None = None
        self.silent_continuations = 0
        self.finished_tools = False
        self.tool_limit = max(0, int(os.environ.get("LONORA_MAX_TOOL_CALLS_PER_TURN") or "0"))
        self.budget_exceeded = False
        self.yielded = False
        self.terminate = False
        self.responses = 0
        self.call_count = request.turn_checkpoint.tool_call_count if request.turn_checkpoint else 0
        self._wire = stream_fn
        self._thinking = False
        self._tool_ids = RunToolCallIds(
            request.turn_checkpoint.messages if request.turn_checkpoint else ()
        )
        self._fallback = FallbackStream(
            request.model,
            self._attempt,
            backups=request.fallback_models,
            resolve=request.resolve_fallback_model,
            get_key=get_api_key,
            on_change=self._change_model,
        )
        self.agent = Agent(
            session_id=f"{request.thread_id}:{request.agent_id}"
            + (f":{request.agent_namespace}" if request.agent_namespace != "main" else ""),
            stream_fn=self._stream,
            prepare_next_turn=self._next_turn,
            finish_turn=self._finish_turn,
            initial_state=AgentState(
                request.instructions,
                request.model,
                request.model.thinking_level,
                [self._bind(name, tool) for name, tool in self.tools.items()],
            ),
        )
        self.agent.subscribe(self._observe)

    async def _change_model(self, provider: str, model: str) -> None:
        self.agent.state.model = self._fallback.target
        if self.request.on_model_change:
            await self.request.on_model_change(provider, model)

    def _set_thinking(self, active: bool) -> None:
        if active != self._thinking:
            self._thinking = active
            self.queue.push(ThinkingEvent(active=active))

    def _observed(
        self, model: ModelInfo, context: LlmContext, options: StreamOptions
    ) -> AsyncIterator[AssistantMessageEvent]:
        request = self.request

        def remember_usage(usage: Usage) -> None:
            if isinstance(model, AgentRunModel) and model.offering_id and usage.input:
                self._cache.record(
                    (request.space_id, model.offering_id, model.id),
                    CacheReuse(usage.input, usage.cache_read),
                )

        return observed_stream(
            self._wire,
            model,
            context,
            options,
            run_id=request.run_id,
            namespace=request.agent_namespace,
            kind=request.usage_operation_kind,
            observer=request.call_observer,
            prepare_context=self._context.prepare,
            on_usage=remember_usage,
        )

    async def _attempt(
        self, model: ModelInfo, context: LlmContext, options: StreamOptions
    ) -> AsyncIterator[AssistantMessageEvent]:
        source = reliable_model_stream(self._observed, model, context, options)
        if model.api == "openai-completions":
            source = split_leading_think(source)
        events = with_thinking_activity(source, self._set_thinking)
        async with open_stream(events):
            async for event in events:
                yield event

    def _stream(
        self, model: ModelInfo, context: LlmContext, options: StreamOptions
    ) -> AsyncIterator[AssistantMessageEvent]:
        return unique_tool_call_id_stream(
            self._fallback.stream(model, context, options), self._tool_ids
        )

    async def _steering(self, *, initial: bool = False) -> list[UserMessage]:
        if self.request.claim_steering is None:
            return []
        messages: list[UserMessage] = []
        for item in await self.request.claim_steering(frozenset(self.seen)):
            if item.id in self.seen:
                continue
            self.seen.add(item.id)
            user = item.origin == "user"
            if initial:
                text = item.text if user else AUTOMATED_MESSAGE + item.text
            elif user:
                text = mid_task_message_prompt(item.text, self.request.can_message_user)
            else:
                source = {
                    "routine": "your scheduled task",
                    "broker_event": "a broker event",
                    "webhook": "a broker event",
                }.get(item.origin, "another member of this chat")
                text = AUTOMATED_MESSAGE + mid_task_message_from_prompt(item.text, source)
            self.queue.push(SteeredEvent(from_run_user=user))
            messages.append(UserMessage(content=text, timestamp=now_ms()))
        return messages

    async def _next_turn(self, turn: Turn) -> ContextUpdate | None:
        steering = await self._steering()
        return ContextUpdate(messages=tuple(steering)) if steering else None

    async def _finish_turn(self, turn: Turn, signal: asyncio.Event) -> FinishTurn | None:
        if (
            self.tool_host.paused
            or self.tool_host.terminated_reply is not None
            or self.budget_exceeded
        ):
            return FinishTurn("end")
        if (
            signal.is_set()
            or not self.request.yield_signal.is_set()
            or not turn.tool_results
            or self.terminate
        ):
            return None
        answered: asyncio.Future[bool] = asyncio.get_running_loop().create_future()

        def answer(accepted: bool) -> None:
            if not answered.done():
                answered.set_result(accepted)

        self.queue.push(YieldedEvent(checkpoint=self._checkpoint(None), answer=answer))
        settled = asyncio.create_task(signal.wait())
        try:
            await asyncio.wait((answered, settled), return_when=asyncio.FIRST_COMPLETED)
            self.yielded = answered.done() and answered.result()
        finally:
            settled.cancel()
            with suppress(asyncio.CancelledError):
                await settled
        return FinishTurn("end") if self.yielded or signal.is_set() else None

    def _mode(self) -> ExecutionMode:
        assistant = next(
            (
                message
                for message in reversed(self.agent.state.messages)
                if isinstance(message, AssistantMessage)
            ),
            None,
        )
        if assistant is not None and any(
            requires_sequential(tool)
            for block in assistant.content
            if isinstance(block, ToolCall) and (tool := self.tools.get(block.name)) is not None
        ):
            return "sequential"
        return "parallel"

    def _checkpoint(self, pending: str | None, args: ToolArgs | None = None) -> TurnCheckpoint:
        state = self.agent.state
        messages = list(state.messages)
        if args is not None:
            for index in reversed(range(len(messages))):
                message = messages[index]
                if isinstance(message, AssistantMessage):
                    messages[index] = message.model_copy(
                        update={
                            "content": [
                                part.model_copy(update={"arguments": deepcopy(args)})
                                if isinstance(part, ToolCall) and part.id == pending
                                else part
                                for part in message.content
                            ]
                        }
                    )
                    break
        return TurnCheckpoint(
            provider=state.model.provider,
            model=state.model.id,
            system_prompt=state.system_prompt,
            pending_tool_call_id=pending,
            messages=messages,
            history_message_ids=[item.id for item in self.request.history],
            found_connector_tools=self.tool_host.found(),
            tool_call_count=self.call_count,
            execution_mode=self._mode(),
            agent_namespace=self.request.agent_namespace,
        )

    def _bind(self, name: str, tool: ConnectorTool) -> AgentTool:
        async def execute(
            call_id: str, args: ToolArgs, signal: asyncio.Event, update: ToolUpdate
        ) -> AgentToolResult:
            provider_id = next(
                (
                    part.provider_call_id
                    for message in reversed(self.agent.state.messages)
                    if isinstance(message, AssistantMessage)
                    for part in message.content
                    if isinstance(part, ToolCall) and part.id == call_id
                ),
                None,
            )
            return await self._dispatch(tool, call_id, args, provider_id, signal, update)

        return AgentTool(
            name,
            tool.label,
            tool.description,
            tool.parameters,
            execute,
            "sequential" if requires_sequential(tool) else "parallel",
        )

    async def _dispatch(
        self,
        tool: ConnectorTool,
        call_id: str,
        args: ToolArgs,
        provider_id: str | None,
        signal: asyncio.Event,
        update: ToolUpdate,
    ) -> AgentToolResult:
        if signal.is_set():
            raise asyncio.CancelledError
        if self.tool_host.paused or self.tool_host.terminated_reply is not None:
            return AgentToolResult([], details={"skipped": True}, terminate=True)
        resolved = self.tool_host.resolve(tool, args)
        actual = resolved.tool
        raw = provider_id or call_id
        execution_id = json.dumps(
            ["pi-tool", self.request.agent_namespace, raw],
            separators=(",", ":"),
            ensure_ascii=False,
        )
        durable = (
            actual.consequential
            or actual.mutates_money
            or (actual.connector == "builtin" and actual.name in _ANSWERED_ON_RESUME)
        )
        checkpoint = self.request.on_checkpoint
        if durable and checkpoint is None:
            raise RunHistoryWriteError("Consequential tool requires a durable checkpoint")
        if checkpoint is not None:
            saved = self._checkpoint(call_id, resolved.checkpoint_args)
            await checkpoint(lambda: saved, execution_id, durable)
        if signal.is_set():
            raise asyncio.CancelledError
        if self.tool_host.paused or self.tool_host.terminated_reply is not None:
            return AgentToolResult([], details={"skipped": True}, terminate=True)
        if self.tool_limit and self.call_count >= self.tool_limit:
            if not self.budget_exceeded:
                self.queue.push(
                    ProgressEvent(text=tool_budget_progress(self.tool_limit), activity=False)
                )
            self.budget_exceeded = True
            return text_result(SKIPPED_TOOL_BUDGET, is_error=True, terminate=True)
        self.call_count += 1
        self.queue.push(
            ToolEvent(
                name=actual.name,
                args=deepcopy(resolved.args),
                execution_id=execution_id,
                response=self.responses,
                via_use_tool=resolved.via_use_tool,
            )
        )
        started = perf_counter()
        disposition: Literal["finished", "failed", "paused"] = "failed"
        outside = False
        try:
            outcome = await self.tool_host.dispatch(resolved, execution_id, update)
            disposition = (
                "paused"
                if outcome.paused
                else ("failed" if outcome.result.is_error else "finished")
            )
            outside = outcome.result.details == {"outside": True}
            return self.tool_host.settle(actual, outcome)
        finally:
            if self.request.on_tool_completed:
                await self.request.on_tool_completed(
                    ToolAudit(
                        execution_id,
                        actual.name,
                        ToolRoute(actual.connector, resolved.via_use_tool),
                        round((perf_counter() - started) * 1_000),
                        disposition,
                        outside,
                    )
                )

    async def _restore(self, checkpoint: TurnCheckpoint, cancel: asyncio.Event) -> None:
        restored = restore_turn_checkpoint(checkpoint)
        await self.tool_host.restore(checkpoint.found_connector_tools)
        self.agent.state.messages = restored.messages
        self.agent.state.system_prompt = checkpoint.system_prompt
        for call in restored.uncertain:
            tool = self.tools.get(call.name)
            self._record_restored(
                call,
                AgentToolResult(
                    [
                        TextContent(
                            text=uncertain_result(
                                call.name, mutates_money=bool(tool and tool.mutates_money)
                            )
                        )
                    ],
                    is_error=True,
                ),
            )
        for call in restored.reenter:
            tool = self.tools.get(call.name)
            if (
                call.id == checkpoint.pending_tool_call_id
                and tool is not None
                and tool.connector == "builtin"
                and tool.name in _ANSWERED_ON_RESUME
            ):
                result = self.request.resume_tool_result
                if result is None:
                    raise RunHistoryWriteError("A resumed question needs its stored answer")
            elif tool is None:
                result = AgentToolResult(
                    [TextContent(text=uncertain_result(call.name, mutates_money=False))],
                    is_error=True,
                )
            else:

                async def ignore_update(value: object) -> None:
                    pass

                # The dispatch callback reaches the effect ledger with the saved call ID and arguments.
                args = (
                    deepcopy(call.arguments)
                    if call.id == checkpoint.pending_tool_call_id
                    else validate_tool_arguments(self._bind(call.name, tool), call)
                )
                result = await self._dispatch(
                    tool, call.id, args, call.provider_call_id, cancel, ignore_update
                )
            self._record_restored(call, result)
            if result.terminate:
                self.terminate = True
                break

    def _record_restored(self, call: ToolCall, result: AgentToolResult) -> None:
        self.finished_tools = True
        self.agent.state.messages.append(
            ToolResultMessage(
                tool_call_id=call.id,
                tool_name=call.name,
                content=result.content,
                details=result.details,
                is_error=result.is_error,
                timestamp=now_ms(),
            )
        )

    async def _observe(self, event: AgentEvent) -> None:
        if isinstance(event, MessageStart) and isinstance(event.message, AssistantMessage):
            self.responses += 1
            self.streamed = ""
            self.raw_reply = ""
            if self.replies and self.joining is None:
                self.queue.push(TurnEvent())
        elif isinstance(event, MessageUpdate):
            step = event.assistant_message_event
            if isinstance(step, StreamDelta) and step.type == "text_delta" and step.delta:
                self.raw_reply += step.delta
                self._publish_text(self.raw_reply, finished=False)
        elif isinstance(event, MessageEnd) and isinstance(event.message, AssistantMessage):
            self.latest = event.message
            raw = "".join(
                block.text for block in event.message.content if isinstance(block, TextContent)
            )
            text = self._publish_text(raw, finished=True)
            continuing = self.joining is not None
            if text:
                if continuing and self.replies:
                    self.replies[-1] += text
                else:
                    self.replies.append(text)
            self.joining = None
            if self._fallback.cut and self.replies:
                self.joining = self.replies[-1]
                prompt = (
                    CUT_REPLY_CONTINUATION_PROMPT
                    if self._fallback.cut == "connection"
                    else cut_reply_at_limit_prompt(self.joining)
                )
                self._continue(prompt)
            elif (
                event.message.stop_reason == "stop"
                and not raw.strip()
                and self.finished_tools
                and not self.terminate
                and not self.tool_host.paused
                and not any(isinstance(block, ToolCall) for block in event.message.content)
                and self.silent_continuations < _MAX_SILENT_TOOL_CONTINUATIONS
            ):
                self.silent_continuations += 1
                self._continue(
                    SILENT_ALLOWED_TOOL_CONTINUATION_PROMPT
                    if self.request.allow_silent_empty
                    else SILENT_TOOL_CONTINUATION_PROMPT
                )
        elif isinstance(event, ToolExecutionEnd):
            self.terminate |= event.result.terminate
            self.finished_tools = True

    def _continue(self, text: str) -> None:
        self.agent.follow_up(UserMessage(content=AUTOMATED_MESSAGE + text, timestamp=now_ms()))

    def _publish_text(self, text: str, *, finished: bool) -> str:
        if self.joining is not None:
            text = continuation_text(self.joining, text, finished=finished)
        if could_be_silent(text) or is_placeholder(text):
            return ""
        text = strip_no_response_reply(text)
        if text.startswith(self.streamed) and (delta := text[len(self.streamed) :]):
            self.streamed = text
            self.queue.push(TextEvent(text=delta))
        return text

    async def run(self, cancel: asyncio.Event) -> None:
        request = self.request
        history = to_history(
            request.history,
            request.model,
            tuple(self.tools),
            deferred=request.deferred_tools,
            source_message_id=request.source_message_id,
        )
        prompt = speaker_prompt(request.prompt_speaker, request.prompt)
        if request.current_turn_images and "image" not in request.model.input:
            raise ModelOutputError(MODEL_IMAGE_INPUT_ERROR)
        restored = request.turn_checkpoint
        history_count = 0
        steering = await self._steering(initial=True)
        if cancel.is_set():
            self.queue.push(DoneEvent(text=STOPPED))
            return

        async def watch() -> None:
            await cancel.wait()
            self.agent.abort()

        watcher = asyncio.create_task(watch())
        try:
            if restored:
                await self._restore(restored, cancel)
                if not self.terminate:
                    new_items = [
                        item
                        for item in request.history
                        if item.id not in restored.history_message_ids
                    ]
                    self.agent.state.messages.extend(
                        to_history(
                            new_items,
                            request.model,
                            tuple(self.tools),
                            deferred=request.deferred_tools,
                        )
                    )
                    self.agent.state.messages.extend(steering)
                    if self.agent.state.messages and isinstance(
                        self.agent.state.messages[-1], AssistantMessage
                    ):
                        self.agent.state.messages.pop()
                    await self.agent.continue_()
            else:
                first = next((message for message in history if message.role != "system"), None)
                if first is not None and first.role != "user":
                    history.insert(0, UserMessage(content=CONVERSATION_START, timestamp=0))
                history_count = len(history)
                self._context.active_history_length = history_count
                self.agent.state.messages = history
                self._tool_ids = RunToolCallIds(history)
                if steering:
                    lines = [item.content for item in steering if isinstance(item.content, str)]
                    prompt += "\n\n" + ADDITIONAL_USER_CONTEXT + "\n" + "\n".join(lines)
                await self.agent.prompt(prompt, request.current_turn_images)
            await self.agent.wait_for_idle()
        finally:
            watcher.cancel()
            with suppress(asyncio.CancelledError):
                await watcher
        if self.yielded:
            return
        if self.budget_exceeded:
            text = tool_budget_reply(self.tool_limit)
            self.queue.push(TextEvent(text=text))
            self.queue.push(DoneEvent(text=text))
            return
        if self.tool_host.terminated_reply is not None:
            self.replies.append(self.tool_host.terminated_reply)
            self.queue.push(DoneEvent(text="\n\n".join(self.replies)))
            return
        if self.tool_host.paused:
            self.queue.push(DoneEvent())
            return
        if cancel.is_set():
            raise ModelError(STOPPED)
        if self.latest is not None and self.latest.stop_reason in ("error", "aborted"):
            raise self._fallback.failure or ModelError(self.latest.error_message or STOPPED)
        silent_after_tools = (
            self.finished_tools
            and self.silent_continuations >= _MAX_SILENT_TOOL_CONTINUATIONS
            and self.latest is not None
            and not any(
                isinstance(block, TextContent) and block.text.strip()
                for block in self.latest.content
            )
        )
        if silent_after_tools and not request.allow_silent_empty:
            raise ModelOutputError(MISSING_TOOL_FINAL_RESPONSE_ERROR)
        final = "" if silent_after_tools else "\n\n".join(self.replies)
        if final and request.on_transcript and not restored and not self.terminate:
            messages = self.agent.state.messages[history_count:]
            user_index = next(
                (index for index, message in enumerate(messages) if message.role == "user"), None
            )
            mark = (
                TranscriptPrompt(id=request.source_message_id, at=user_index)
                if request.source_message_id and user_index is not None
                else None
            )
            transcript = capture_turn_transcript(messages, [mark.id] if mark else [], mark)
            if transcript is not None:
                await request.on_transcript(transcript)
        if not final and not request.allow_silent_empty:
            final = request.empty_response_text or EMPTY_RESPONSE
            self.queue.push(TextEvent(text=final))
        self.queue.push(DoneEvent(text=final or None))
