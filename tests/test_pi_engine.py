"""Offline acceptance cases for the Pi loop and its history and tool boundaries."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from dataclasses import replace

import pytest
from lonora_agent.engine.agent import Agent
from lonora_agent.engine.events import (
    AgentEnd,
    AgentEvent,
    MessageEnd,
    ToolExecutionEnd,
    ToolExecutionStart,
)
from lonora_agent.engine.loop import AgentState, ContextUpdate, Turn
from lonora_agent.engine.messages import split_error_tool_result_images, transform_messages
from lonora_agent.engine.tools import (
    AgentTool,
    AgentToolResult,
    ToolArgs,
    ToolArgumentError,
    ToolUpdate,
    validate_tool_arguments,
)
from lonora_contracts.agent_messages import (
    AssistantContent,
    AssistantMessage,
    ImageContent,
    Message,
    SystemMessage,
    TextContent,
    ThinkingContent,
    ToolCall,
    ToolResultMessage,
    Usage,
    UserMessage,
)
from lonora_contracts.model_stream import (
    AssistantMessageEvent,
    LlmContext,
    ModelInfo,
    StreamDone,
    StreamOptions,
    StreamStart,
)

MODEL = ModelInfo("fixture", "test", "test-api", ("text", "image"))


def call(name: str, identifier: str | None = None) -> ToolCall:
    return ToolCall(id=identifier or name, name=name, arguments={})


def assistant(*content: AssistantContent) -> AssistantMessage:
    return AssistantMessage(
        provider=MODEL.provider,
        api=MODEL.api,
        model=MODEL.id,
        usage=Usage(),
        content=list(content),
        stop_reason="tool_use" if any(isinstance(c, ToolCall) for c in content) else "stop",
        timestamp=1,
    )


class Script:
    def __init__(self, responses: Sequence[AssistantMessage]) -> None:
        self.contexts: list[LlmContext] = []
        self.closed = 0
        self.responses = responses

    async def stream(
        self, model: ModelInfo, context: LlmContext, options: StreamOptions
    ) -> AsyncIterator[AssistantMessageEvent]:
        assert model == MODEL and not options.signal.is_set()
        response = self.responses[len(self.contexts)]
        self.contexts.append(context)
        try:
            yield StreamStart(response.model_copy(update={"content": []}))
            reason = response.stop_reason
            assert reason in ("stop", "length", "tool_use")
            yield StreamDone(reason, response)
        finally:
            self.closed += 1


def tool(name: str, action: Callable[[], Awaitable[AgentToolResult]]) -> AgentTool:
    async def execute(
        identifier: str, args: ToolArgs, signal: asyncio.Event, update: ToolUpdate
    ) -> AgentToolResult:
        return await action()

    return AgentTool(name, name, "Test tool", {"type": "object"}, execute)


def setup(script: Script, *tools: AgentTool) -> tuple[Agent, list[AgentEvent]]:
    agent = Agent(
        session_id="fixture",
        stream_fn=script.stream,
        initial_state=AgentState("Example", MODEL, tools=list(tools)),
    )
    events: list[AgentEvent] = []

    async def record(event: AgentEvent) -> None:
        events.append(event)

    agent.subscribe(record)
    return agent, events


@pytest.mark.asyncio
async def test_parallel_effects_can_finish_out_of_order_but_results_keep_order() -> None:
    second_done = asyncio.Event()
    completion: list[str] = []

    async def first() -> AgentToolResult:
        await second_done.wait()
        completion.append("first")
        return AgentToolResult([TextContent(text="first")])

    async def second() -> AgentToolResult:
        completion.append("second")
        second_done.set()
        return AgentToolResult([TextContent(text="second")])

    script = Script([assistant(call("first"), call("second")), assistant(TextContent(text="Done"))])
    agent, events = setup(script, tool("first", first), tool("second", second))
    async with asyncio.timeout(3):
        await agent.prompt("Check both")
    assert completion == ["second", "first"]
    tool_events = [
        (e.type, e.tool_call_id)
        for e in events
        if isinstance(e, (ToolExecutionStart, ToolExecutionEnd))
    ]
    assert tool_events == [
        ("tool_execution_start", "first"),
        ("tool_execution_start", "second"),
        ("tool_execution_end", "first"),
        ("tool_execution_end", "second"),
    ]
    assert [
        m.tool_call_id for m in script.contexts[1].messages if isinstance(m, ToolResultMessage)
    ] == ["first", "second"]
    assert script.closed == 2
    assert isinstance(events[-1], AgentEnd)


@pytest.mark.asyncio
async def test_a_sequential_tool_makes_prior_results_visible_before_the_next_call() -> None:
    async def first() -> AgentToolResult:
        return AgentToolResult([TextContent(text="first")])

    async def second() -> AgentToolResult:
        saw_first = any(
            isinstance(m, ToolResultMessage) and m.tool_call_id == "first"
            for m in agent.state.messages
        )
        return AgentToolResult([TextContent(text=str(saw_first))])

    script = Script([assistant(call("first"), call("second")), assistant()])
    agent, events = setup(
        script, tool("first", first), replace(tool("second", second), execution_mode="sequential")
    )
    await agent.prompt("Run both in order")
    boundary = [
        (e.type, e.tool_call_id)
        for e in events
        if isinstance(e, (ToolExecutionStart, ToolExecutionEnd))
    ]
    assert boundary == [
        ("tool_execution_start", "first"),
        ("tool_execution_end", "first"),
        ("tool_execution_start", "second"),
        ("tool_execution_end", "second"),
    ]
    first_end = next(
        i
        for i, event in enumerate(events)
        if isinstance(event, MessageEnd) and event.message.role == "tool_result"
    )
    second_start = next(
        i
        for i, event in enumerate(events)
        if event.type == "tool_execution_start" and event.tool_call_id == "second"
    )
    assert first_end < second_start
    results = [m for m in agent.state.messages if isinstance(m, ToolResultMessage)]
    assert results[1].content == [TextContent(text="True")]


@pytest.mark.asyncio
@pytest.mark.parametrize("second_terminates", [False, True])
async def test_batch_terminates_only_when_every_result_requests_it(second_terminates: bool) -> None:
    async def first() -> AgentToolResult:
        return AgentToolResult([], terminate=True)

    async def second() -> AgentToolResult:
        return AgentToolResult([], terminate=second_terminates)

    script = Script([assistant(call("first"), call("second")), assistant()])
    agent, _ = setup(script, tool("first", first), tool("second", second))
    await agent.prompt("Run two tools")
    assert len(script.contexts) == (1 if second_terminates else 2)


@pytest.mark.asyncio
async def test_length_stop_does_not_execute_salvaged_tool_arguments() -> None:
    executed = False

    async def action() -> AgentToolResult:
        nonlocal executed
        executed = True
        return AgentToolResult([])

    truncated = assistant(call("write")).model_copy(update={"stop_reason": "length"})
    script = Script([truncated, assistant()])
    agent, events = setup(script, tool("write", action))
    await agent.prompt("Continue")
    assert not executed
    finished = next(e for e in events if isinstance(e, ToolExecutionEnd))
    assert finished.duration_ms is None and finished.is_error
    assert finished.result.content == [
        TextContent(
            text=(
                'Tool call "write" was not executed: the response hit the output token limit, '
                "so its arguments may be truncated. Re-issue the tool call with complete arguments."
            )
        )
    ]


@pytest.mark.asyncio
async def test_steering_runs_before_follow_up_and_tool_changes_are_replayed() -> None:
    async def request_steering() -> AgentToolResult:
        agent.steer(UserMessage(content="First correction", timestamp=1))
        agent.steer(UserMessage(content="Second correction", timestamp=1))
        agent.follow_up(UserMessage(content="Later", timestamp=1))
        return AgentToolResult([TextContent(text="Tool checked")])

    async def prepare(turn: Turn) -> ContextUpdate | None:
        if turn.tool_results:
            return ContextUpdate(context=replace(turn.context, tools=[]), thinking_level="off")
        return None

    script = Script([assistant(call("check")), assistant(), assistant()])
    agent = Agent(
        session_id="fixture",
        stream_fn=script.stream,
        prepare_next_turn=prepare,
        initial_state=AgentState("Example", MODEL, "high", [tool("check", request_steering)]),
    )
    await agent.prompt("Start")
    _, corrected, followed = script.contexts
    assert [m.content for m in corrected.messages if isinstance(m, UserMessage)][-2:] == [
        "First correction",
        "Second correction",
    ]
    assert any(
        isinstance(m, SystemMessage) and m.tools_removed == ["check"] for m in corrected.messages
    )
    assert [m.content for m in followed.messages if isinstance(m, UserMessage)][-1] == "Later"
    assert agent.state.thinking_level is None


@pytest.mark.asyncio
async def test_stream_failure_cleans_partial_and_redacts_key_before_agent_settles() -> None:
    settled, release = asyncio.Event(), asyncio.Event()

    async def get_key(provider: str) -> str:
        return "test-only-key-material"

    async def broken(
        model: ModelInfo, context: LlmContext, options: StreamOptions
    ) -> AsyncIterator[AssistantMessageEvent]:
        yield StreamStart(assistant(TextContent(text="Incomplete")))
        raise RuntimeError(f"transport error for {options.api_key}")

    agent = Agent(
        session_id="fixture",
        stream_fn=broken,
        get_api_key=get_key,
        initial_state=AgentState("", MODEL),
    )

    async def listener(event: AgentEvent) -> None:
        if isinstance(event, AgentEnd):
            settled.set()
            await release.wait()

    agent.subscribe(listener)
    async with asyncio.timeout(3):
        task = asyncio.create_task(agent.prompt("Start"))
        await settled.wait()
        with pytest.raises(RuntimeError, match="already processing"):
            await agent.prompt("Start again")
        release.set()
        await agent.wait_for_idle()
        await task
    messages = [m for m in agent.state.messages if isinstance(m, AssistantMessage)]
    assert len(messages) == 1 and messages[0].stop_reason == "error"
    assert messages[0].error_message == "transport error for [redacted]"


def test_wire_history_preserves_same_model_signatures_and_repairs_tool_results() -> None:
    image = ImageContent(data="AA==", mime_type="image/png")
    signed = ThinkingContent(thinking="", signature="signed")
    first = call("one").model_copy(update={"thought_signature": "thought-signature"})
    source: list[Message] = [
        UserMessage(content=[image, image], timestamp=1),
        assistant(
            signed,
            ThinkingContent(thinking=" "),
            TextContent(text="Hi", text_signature="text-signature"),
            first,
            call("two"),
        ),
        SystemMessage(content="Pending", timestamp=1),
        ToolResultMessage(
            tool_call_id="one", tool_name="one", content=[image], is_error=True, timestamp=1
        ),
        assistant(TextContent(text="Dropped")).model_copy(update={"stop_reason": "aborted"}),
    ]
    same = transform_messages(source, MODEL)
    assert isinstance(same[1], AssistantMessage) and same[1].content[0] == signed
    assert same[1].content[1] == TextContent(text="Hi", text_signature="text-signature")
    user, sent, delivered, orphan, deferred = transform_messages(
        source,
        ModelInfo("foreign", "other", "other-api"),
        lambda identifier, _model, _message: "mapped-" + identifier,
    )
    assert isinstance(user, UserMessage) and user.content == [
        TextContent(text="(image omitted: model does not support images)")
    ]
    assert isinstance(sent, AssistantMessage)
    assert sent.content[0] == TextContent(text="Hi")
    assert sent.content[1] == call("one", "mapped-one")
    assert isinstance(delivered, ToolResultMessage) and delivered.tool_call_id == "mapped-one"
    assert delivered.content == [
        TextContent(text="(tool image omitted: model does not support images)")
    ]
    assert (
        isinstance(orphan, ToolResultMessage)
        and orphan.tool_call_id == "mapped-two"
        and orphan.is_error
    )
    assert deferred == source[2]
    original = source[3]
    assert isinstance(original, ToolResultMessage)
    attached = split_error_tool_result_images(original)
    assert attached is not None and attached.images == [image]
    assert attached.caption == "Images from the error result of tool call one (one):"


def test_tool_validation_coerces_copies_and_handles_references_at_their_paths() -> None:
    async def action() -> AgentToolResult:
        return AgentToolResult([])

    parameters: ToolArgs = {
        "type": "object",
        "$defs": {"quantity": {"type": "integer"}},
        "properties": {
            "units": {"type": "array", "items": {"$ref": "#/$defs/quantity"}},
            "note": {"type": "string"},
            "nullable": {"type": ["null", "string"]},
            "unknown": {
                "anyOf": [{"$ref": "https://example.invalid/tool.json"}, {"type": "string"}]
            },
        },
    }
    declaration = replace(tool("test", action), parameters=parameters)
    requested = call("test").model_copy(
        update={"arguments": {"units": "42", "note": None, "nullable": None, "unknown": "text"}}
    )
    result = validate_tool_arguments(declaration, requested)
    assert result == {"units": [42], "nullable": None, "unknown": "text"}
    assert requested.arguments["units"] == "42" and "note" in requested.arguments
    bad = requested.model_copy(update={"arguments": {"units": ["bad"]}})
    with pytest.raises(
        ToolArgumentError, match=r'Validation failed for tool "test":\n  - units\.0:'
    ):
        validate_tool_arguments(declaration, bad)
