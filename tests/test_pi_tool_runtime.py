"""Tool output recovery, pause cards and reply continuation in the v2 runtime."""

import asyncio
import json
import re
from collections.abc import AsyncIterator, Callable
from contextlib import aclosing
from typing import Any, cast

import pytest
from lonora_agent.engine.tools import AgentToolResult, ToolArgs, ToolUpdate
from lonora_agent.prompts.automated_prompt import SILENT_TOOL_CONTINUATION_PROMPT
from lonora_agent.runtime.pi_runtime import PiAgentRuntime
from lonora_agent.runtime.port import AgentRunModel, AgentRunRequest, ToolRoute
from lonora_agent.runtime.replies import strip_no_response_reply
from lonora_agent.runtime.tool_results import TOOL_RESULT_TEXT_LIMIT, ToolResultRecovery
from lonora_contracts.agent_errors import ModelOutputError, TransientModelError
from lonora_contracts.agent_messages import (
    AssistantContent,
    AssistantMessage,
    TextContent,
    ToolCall,
    Usage,
    UserMessage,
)
from lonora_contracts.agent_runtime import (
    AskEvent,
    ConnectorTool,
    DoneEvent,
    ProgressEvent,
    TextEvent,
    TurnCheckpoint,
)
from lonora_contracts.model_stream import (
    AssistantMessageEvent,
    LlmContext,
    ModelInfo,
    StreamDelta,
    StreamDone,
    StreamError,
    StreamOptions,
    StreamStart,
)

MODEL = AgentRunModel("test", "fake", "fake")


def request() -> AgentRunRequest:
    return AgentRunRequest(
        space_id="space",
        agent_id="agent",
        thread_id="thread",
        run_id="run",
        prompt="Begin",
        instructions="Example",
        model=MODEL,
    )


def reply(*content: AssistantContent) -> AssistantMessage:
    return AssistantMessage(
        provider=MODEL.provider,
        api=MODEL.api,
        model=MODEL.id,
        usage=Usage(),
        stop_reason="stop",
        content=list(content),
        timestamp=1,
    )


def tool(name: str, *, connector: str = "fixture") -> ConnectorTool:
    return ConnectorTool(
        name=name,
        label=name,
        connector=connector,
        category="tests",
        execution_mode="sequential",
        parameters={"type": "object"},
        description="Test tool",
        consequential=False,
        mutates_money=False,
    )


def test_large_tool_result_can_be_read_by_cursor_without_retaining_secrets() -> None:
    secret = "fixture-private-value"
    text = "نص عربي طويل! " * 1_100 + secret
    store = ToolResultRecovery({"KEY": secret})
    bound = store.bound(AgentToolResult([TextContent(text=text)]))
    retained = [part.text for part in bound.content if isinstance(part, TextContent)]
    assert sum(map(len, retained)) <= TOOL_RESULT_TEXT_LIMIT
    match = re.search(r'id "([A-Za-z0-9_-]+)"', retained[0])
    assert match is not None
    identifier = match.group(1)
    offset = 0
    pages: list[str] = []
    while True:
        encoded = store.read(identifier, offset)
        assert len(encoded.encode()) <= 4_096
        page = cast(dict[str, Any], json.loads(encoded))
        assert page["offset"] == offset and page["untrusted"] is True
        pages.append(page["text"])
        if "nextOffset" not in page:
            break
        offset = page["nextOffset"]
    assert "".join(pages) == text.replace(secret, "[secret:KEY]")
    assert "unavailable" in ToolResultRecovery().read(identifier, 0)


@pytest.mark.asyncio
async def test_cut_reply_stream_continues_without_repeating_the_overlap() -> None:
    reads = 0

    async def stream(
        model: ModelInfo, context: LlmContext, options: StreamOptions
    ) -> AsyncIterator[AssistantMessageEvent]:
        nonlocal reads
        reads += 1
        yield StreamStart(reply())
        if reads == 1:
            partial = reply(TextContent(text="We reviewed the orders"))
            yield StreamDelta("text_delta", partial, "We reviewed the orders")
            yield StreamError("error", partial, cause=TransientModelError("Connection lost"))
        else:
            assert isinstance(context.messages[-1], UserMessage)
            assert "cut off by a connection error" in str(context.messages[-1].content)
            yield StreamDelta("text_delta", reply(TextContent(text="or")), "or")
            final = reply(TextContent(text="orders and the fills."))
            yield StreamDelta("text_delta", final, "ders and the fills.")
            yield StreamDone("stop", final)

    seen = [event async for event in PiAgentRuntime(stream).run(request(), signal=asyncio.Event())]
    assert reads == 2
    assert (
        "".join(event.text for event in seen if isinstance(event, TextEvent))
        == "We reviewed the orders and the fills."
    )
    assert seen[-1] == DoneEvent(text="We reviewed the orders and the fills.")


@pytest.mark.asyncio
async def test_silent_sentinel_is_never_streamed() -> None:
    async def stream(
        model: ModelInfo, context: LlmContext, options: StreamOptions
    ) -> AsyncIterator[AssistantMessageEvent]:
        yield StreamStart(reply())
        yield StreamDelta("text_delta", reply(TextContent(text="NO_")), "NO_")
        silent = reply(TextContent(text="NO_RESPONSENO_RESPONSE"))
        yield StreamDelta("text_delta", silent, "RESPONSENO_RESPONSE")
        yield StreamDone("stop", silent)

    configured = request().model_copy(update={"allow_silent_empty": True})
    assert [
        event async for event in PiAgentRuntime(stream).run(configured, signal=asyncio.Event())
    ] == [DoneEvent()]
    assert strip_no_response_reply("NO_RESPONSE NO_RESPONSE_POLICY") == "NO_RESPONSE_POLICY"


@pytest.mark.asyncio
async def test_tool_budget_stops_the_batch_and_reports_the_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LONORA_MAX_TOOL_CALLS_PER_TURN", "1")
    dispatched: list[str] = []

    async def stream(
        model: ModelInfo, context: LlmContext, options: StreamOptions
    ) -> AsyncIterator[AssistantMessageEvent]:
        yield StreamDone(
            "tool_use",
            reply(
                ToolCall(id="one", name="inspect", arguments={}),
                ToolCall(id="two", name="inspect", arguments={}),
            ),
        )

    async def dispatch(
        name: str, args: ToolArgs, identifier: str, route: ToolRoute, update: ToolUpdate
    ) -> AgentToolResult:
        dispatched.append(identifier)
        return AgentToolResult([TextContent(text="Read completed")])

    configured = request().model_copy(update={"tools": [tool("inspect")], "execute_tool": dispatch})
    events = [
        event async for event in PiAgentRuntime(stream).run(configured, signal=asyncio.Event())
    ]
    assert dispatched == ['["pi-tool","main","one"]']
    assert any(
        event == ProgressEvent(text="Stopped: more than 1 tool calls in one turn.", activity=False)
        for event in events
    )
    assert events[-1] == DoneEvent(
        text="I stopped after reaching the limit of 1 tool calls in this turn. Send another message to continue."
    )


@pytest.mark.asyncio
async def test_ask_card_is_published_after_the_call_is_durable() -> None:
    saved: list[str] = []

    async def stream(
        model: ModelInfo, context: LlmContext, options: StreamOptions
    ) -> AsyncIterator[AssistantMessageEvent]:
        question = ToolCall(
            id="ask",
            name="ask_user",
            arguments={"question": "Which report?", "options": ["A", "B"]},
        )
        yield StreamDone("tool_use", reply(question))

    async def checkpoint(
        capture: Callable[[], TurnCheckpoint], identifier: str, durable: bool
    ) -> None:
        assert durable and capture().pending_tool_call_id == "ask"
        saved.append(identifier)

    configured = request().model_copy(
        update={"tools": [tool("ask_user", connector="builtin")], "on_checkpoint": checkpoint}
    )
    async with aclosing(PiAgentRuntime(stream).run(configured, signal=asyncio.Event())) as events:
        async for event in events:
            if isinstance(event, AskEvent):
                assert saved == [event.execution_id]
                assert [choice.label for choice in event.actions] == ["A", "B"]
                break
        else:
            pytest.fail("Expected a durable Ask event")


@pytest.mark.asyncio
async def test_silent_after_tools_has_three_follow_ups_before_output_error() -> None:
    seen_counts: set[int] = set()

    async def stream(
        model: ModelInfo, context: LlmContext, options: StreamOptions
    ) -> AsyncIterator[AssistantMessageEvent]:
        has_result = any(message.role == "tool_result" for message in context.messages)
        if not has_result:
            yield StreamDone("tool_use", reply(ToolCall(id="read", name="inspect", arguments={})))
        else:
            seen_counts.add(
                sum(
                    SILENT_TOOL_CONTINUATION_PROMPT in str(message.content)
                    for message in context.messages
                )
            )
            yield StreamDone("stop", reply())

    async def dispatch(
        name: str, args: ToolArgs, identifier: str, route: ToolRoute, update: ToolUpdate
    ) -> AgentToolResult:
        return AgentToolResult([TextContent(text="Read completed")])

    configured = request().model_copy(update={"tools": [tool("inspect")], "execute_tool": dispatch})
    with pytest.raises(ModelOutputError, match="did not write a final answer"):
        async for _ in PiAgentRuntime(stream).run(configured, signal=asyncio.Event()):
            pass
    assert seen_counts == {0, 1, 2, 3}
