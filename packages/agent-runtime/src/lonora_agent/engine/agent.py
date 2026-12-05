# Derived from @earendil-works/pi-agent-core 1.7.0 (MIT): dist/agent.js
"""Own one agent's event subscribers, pending messages and active turn."""

import asyncio
from collections import deque
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import replace
from typing import Literal

from lonora_contracts.agent_errors import RunHistoryWriteError
from lonora_contracts.agent_messages import ImageContent, Message, TextContent, UserMessage
from lonora_contracts.agent_runtime import ExecutionMode
from lonora_contracts.model_stream import StreamFn

from .events import AgentEnd, AgentEvent, Emit, MessageEnd, MessageStart, TurnEnd
from .loop import (
    AgentState,
    ConvertToLlm,
    FinishTurnHook,
    GetApiKey,
    LoopConfig,
    PrepareNextTurnHook,
    PrepareRequestHook,
    TransformContext,
    assistant_failure,
    check_continuation,
    run_agent_loop,
    run_agent_loop_continue,
)
from .messages import now_ms
from .tools import AfterToolCall, BeforeToolCall

QueueMode = Literal["all", "one-at-a-time"]


class PendingMessageQueue:
    def __init__(self, mode: QueueMode) -> None:
        self._mode = mode
        self._items: deque[Message] = deque()

    def append(self, message: Message) -> None:
        self._items.append(message)

    async def drain(self) -> Sequence[Message]:
        if self._mode == "all":
            messages = tuple(self._items)
            self._items.clear()
            return messages
        return (self._items.popleft(),) if self._items else ()


class Agent:
    def __init__(
        self,
        *,
        session_id: str,
        stream_fn: StreamFn,
        initial_state: AgentState,
        get_api_key: GetApiKey | None = None,
        finish_turn: FinishTurnHook | None = None,
        prepare_next_turn: PrepareNextTurnHook | None = None,
        prepare_request: PrepareRequestHook | None = None,
        transform_context: TransformContext | None = None,
        convert_to_llm: ConvertToLlm | None = None,
        before_tool_call: BeforeToolCall | None = None,
        after_tool_call: AfterToolCall | None = None,
        steering_mode: QueueMode = "all",
        follow_up_mode: QueueMode = "one-at-a-time",
        tool_execution: ExecutionMode = "parallel",
    ) -> None:
        self.state = replace(
            initial_state, tools=list(initial_state.tools), messages=list(initial_state.messages)
        )
        self._steering = PendingMessageQueue(steering_mode)
        self._follow_up = PendingMessageQueue(follow_up_mode)
        self._config = LoopConfig(
            session_id=session_id,
            stream_fn=stream_fn,
            get_api_key=get_api_key,
            tool_execution=tool_execution,
            finish_turn=finish_turn,
            prepare_next_turn=prepare_next_turn,
            prepare_request=prepare_request,
            transform_context=transform_context,
            convert_to_llm=convert_to_llm,
            before_tool_call=before_tool_call,
            after_tool_call=after_tool_call,
            get_steering_messages=self._steering.drain,
            get_follow_up_messages=self._follow_up.drain,
        )
        self._listeners: dict[Emit, None] = {}
        self._event_lock = asyncio.Lock()
        self._idle = asyncio.Event()
        self._idle.set()
        self._signal: asyncio.Event | None = None

    def subscribe(self, listener: Emit) -> Callable[[], None]:
        self._listeners[listener] = None

        def unsubscribe() -> None:
            self._listeners.pop(listener, None)

        return unsubscribe

    async def _emit(self, event: AgentEvent) -> None:
        async with self._event_lock:
            for listener in tuple(self._listeners):
                await listener(event)

    def steer(self, message: Message) -> None:
        self._steering.append(message)

    def follow_up(self, message: Message) -> None:
        self._follow_up.append(message)

    async def prompt(
        self, text_or_messages: str | Sequence[Message], images: Sequence[ImageContent] = ()
    ) -> None:
        messages = text_or_messages
        if isinstance(messages, str):
            messages = [
                UserMessage(content=[TextContent(text=messages), *images], timestamp=now_ms())
            ]
        elif images:
            raise ValueError("Images must be supplied in the message content")

        async def run(signal: asyncio.Event) -> None:
            await run_agent_loop(messages, self.state, self._config, self._emit, signal)

        await self._run(run)

    async def continue_(self) -> None:
        if not self._idle.is_set():
            raise RuntimeError("Agent is already processing.")
        check_continuation(self.state)

        async def run(signal: asyncio.Event) -> None:
            await run_agent_loop_continue(self.state, self._config, self._emit, signal)

        await self._run(run)

    def abort(self) -> None:
        if self._signal is not None:
            self._signal.set()

    async def wait_for_idle(self) -> None:
        await self._idle.wait()

    async def _run(self, run: Callable[[asyncio.Event], Awaitable[None]]) -> None:
        if not self._idle.is_set():
            raise RuntimeError("Agent is already processing.")
        self._idle.clear()
        signal = asyncio.Event()
        self._signal = signal
        try:
            await run(signal)
        except RunHistoryWriteError:
            raise
        except Exception as error:  # noqa: BLE001 - malformed streams end with a typed assistant error
            message = assistant_failure(self.state, str(error), aborted=signal.is_set())
            await self._emit(MessageStart(message))
            self.state.messages.append(message)
            await self._emit(MessageEnd(message))
            await self._emit(TurnEnd(message, ()))
            await self._emit(AgentEnd((message,)))
        finally:
            self._signal = None
            self._idle.set()
