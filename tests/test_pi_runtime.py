"""The disconnected v2 runtime preserves tool and publication boundaries."""

import asyncio
import base64
from collections.abc import AsyncIterator, Callable
from contextlib import aclosing
from datetime import UTC, datetime

import pytest
from lonora_agent.engine.tools import AgentToolResult, ToolArgs, ToolUpdate
from lonora_agent.runtime.checkpoint import (
    open_checkpoint,
    restore_turn_checkpoint,
    seal_checkpoint,
)
from lonora_agent.runtime.history import HistoryItem, TurnTranscript, to_history
from lonora_agent.runtime.pi_runtime import PiAgentRuntime
from lonora_agent.runtime.port import AgentRunModel, AgentRunRequest, ToolRoute
from lonora_contracts.agent_messages import (
    AssistantContent,
    AssistantMessage,
    TextContent,
    ThinkingContent,
    ToolCall,
    ToolResultMessage,
    Usage,
)
from lonora_contracts.agent_runtime import (
    ConnectorTool,
    DoneEvent,
    RuntimeEvent,
    TextEvent,
    ToolEvent,
    TurnCheckpoint,
    YieldedEvent,
)
from lonora_contracts.model_stream import (
    AssistantMessageEvent,
    LlmContext,
    ModelInfo,
    StreamDelta,
    StreamDone,
    StreamOptions,
    StreamStart,
)
from lonora_security.envelope import InvalidEnvelope, RecordCipher

MODEL = AgentRunModel("test", "fake", "fake")


def request() -> AgentRunRequest:
    return AgentRunRequest(
        space_id="space",
        agent_id="agent",
        thread_id="thread",
        run_id="run",
        source_message_id="prompt",
        prompt="Hello",
        instructions="Example",
        model=MODEL,
    )


def reply(*content: AssistantContent) -> AssistantMessage:
    return AssistantMessage(
        model=MODEL.id,
        provider=MODEL.provider,
        api=MODEL.api,
        usage=Usage(),
        timestamp=1,
        content=list(content),
        stop_reason="stop",
    )


def fixture_tool(*, money: bool) -> ConnectorTool:
    return ConnectorTool(
        name="apply",
        label="Apply",
        description="Test action",
        connector="fixture",
        category="tests",
        consequential=money,
        mutates_money=money,
        execution_mode="parallel",
        parameters={"type": "object", "properties": {"quantity": {"type": "integer"}}},
    )


@pytest.mark.asyncio
async def test_visible_output_and_contiguous_replay_exclude_billing_notice() -> None:
    private = ThinkingContent(thinking="private", signature="internal")
    complete = reply(private, TextContent(text="Hello there"))

    async def stream(
        model: ModelInfo, context: LlmContext, options: StreamOptions
    ) -> AsyncIterator[AssistantMessageEvent]:
        assert all("raw billing notice" not in str(message.content) for message in context.messages)
        yield StreamStart(reply())
        yield StreamDelta("thinking_delta", reply(private), "private")
        yield StreamDelta("text_delta", complete, "Hello")
        yield StreamDone("stop", complete)

    seen: list[TurnTranscript] = []

    async def capture(transcript: TurnTranscript) -> None:
        seen.append(transcript)

    at = datetime(2026, 12, 4, tzinfo=UTC)
    notice = HistoryItem(
        id="notice",
        role="system",
        content="raw billing notice",
        created_at=at,
        blocks=[{"type": "billing_notice"}],
    )
    current = request().model_copy(update={"history": [notice], "on_transcript": capture})
    runtime = PiAgentRuntime(stream)
    events = [event async for event in runtime.run(current, signal=asyncio.Event())]
    assert events == [
        TextEvent(text="Hello"),
        TextEvent(text=" there"),
        DoneEvent(text="Hello there"),
    ]
    assert len(seen) == 1 and seen[0].represents == ["prompt"]
    stored_prompt = HistoryItem(id="prompt", role="user", content="Hello", created_at=at)
    stored_reply = HistoryItem(
        id="reply", role="assistant", content="Hello there", created_at=at, transcript=seen[0]
    )
    assert to_history([notice, stored_prompt, stored_reply], MODEL, []) == seen[0].messages


@pytest.mark.asyncio
async def test_resume_uses_sealed_validated_arguments_and_the_same_effect_id() -> None:
    current = request()
    proposal = reply(
        ToolCall(
            id="call", provider_call_id="provider-call", name="apply", arguments={"quantity": "42"}
        )
    )
    saved: list[TurnCheckpoint] = []
    calls: list[tuple[str, ToolArgs]] = []
    sent = 0
    hold = asyncio.Event()
    effect_id: str | None = None

    async def stream(
        model: ModelInfo, context: LlmContext, options: StreamOptions
    ) -> AsyncIterator[AssistantMessageEvent]:
        if any(isinstance(message, ToolResultMessage) for message in context.messages):
            yield StreamDone("stop", reply(TextContent(text="Recovered")))
        else:
            yield StreamDone("tool_use", proposal)

    async def store(capture: Callable[[], TurnCheckpoint], identifier: str, durable: bool) -> None:
        nonlocal effect_id
        assert durable
        effect_id = identifier
        saved.append(capture())

    async def dispatch(
        name: str, args: ToolArgs, identifier: str, route: ToolRoute, update: ToolUpdate
    ) -> AgentToolResult:
        nonlocal sent
        assert identifier == effect_id and route.connector == "fixture"
        calls.append((identifier, args))
        if sent:
            return AgentToolResult([TextContent(text="Already recorded")])
        sent += 1
        await hold.wait()
        raise AssertionError("Expected the fixture process to close")

    configured = current.model_copy(
        update={
            "execute_tool": dispatch,
            "on_checkpoint": store,
            "tools": [fixture_tool(money=True)],
        }
    )
    runtime = PiAgentRuntime(stream)
    async with (
        asyncio.timeout(3),
        aclosing(runtime.run(configured, signal=asyncio.Event())) as started,
    ):
        async for event in started:
            if isinstance(event, ToolEvent):
                assert event.args == {"quantity": 42}
                break
    assert (
        sent == 1
        and saved[0].pending_tool_call_id == "call"
        and saved[0].execution_mode == "sequential"
    )
    cipher = RecordCipher(base64.urlsafe_b64encode(bytes(32)).decode())
    envelope = seal_checkpoint(saved[0], current.run_id, cipher)
    assert "provider-call" not in envelope["ct"]
    with pytest.raises(InvalidEnvelope):
        open_checkpoint(envelope, "different-run", cipher)
    restored = open_checkpoint(envelope, current.run_id, cipher)
    resume = configured.model_copy(update={"turn_checkpoint": restored})
    async with asyncio.timeout(3):
        events = [event async for event in runtime.run(resume, signal=asyncio.Event())]
    assert events[-1] == DoneEvent(text="Recovered")
    assert sent == 1 and calls == [
        ('["pi-tool","main","provider-call"]', {"quantity": 42}),
        ('["pi-tool","main","provider-call"]', {"quantity": 42}),
    ]


def test_parallel_sibling_is_uncertain_on_resume() -> None:
    first = ToolCall(id="a", name="apply", arguments={})
    second = ToolCall(id="b", name="apply", arguments={})
    checkpoint = TurnCheckpoint(
        provider=MODEL.provider,
        model=MODEL.id,
        system_prompt="Example",
        pending_tool_call_id="a",
        messages=[reply(first, second)],
        execution_mode="parallel",
    )
    plan = restore_turn_checkpoint(checkpoint)
    assert plan.reenter == (first,) and plan.uncertain == (second,)


@pytest.mark.asyncio
async def test_yield_waits_for_durable_ack_and_ends_the_turn() -> None:
    proposal = reply(ToolCall(id="call", name="apply", arguments={"quantity": 1}))
    turns = 0

    async def stream(
        model: ModelInfo, context: LlmContext, options: StreamOptions
    ) -> AsyncIterator[AssistantMessageEvent]:
        nonlocal turns
        turns += 1
        yield StreamDone("tool_use", proposal)

    async def dispatch(
        name: str, args: ToolArgs, identifier: str, route: ToolRoute, update: ToolUpdate
    ) -> AgentToolResult:
        return AgentToolResult([TextContent(text="Completed")])

    configured = request().model_copy(
        update={"execute_tool": dispatch, "tools": [fixture_tool(money=False)]}
    )
    configured.yield_signal.set()
    runtime = PiAgentRuntime(stream)
    events: list[RuntimeEvent] = []
    async with asyncio.timeout(3):
        async for event in runtime.run(configured, signal=asyncio.Event()):
            events.append(event)
            if isinstance(event, YieldedEvent):
                assert event.checkpoint.pending_tool_call_id is None
                assert event.checkpoint.messages[-1].role == "tool_result"
                event.answer(True)
    assert turns == 1 and isinstance(events[-1], YieldedEvent)
