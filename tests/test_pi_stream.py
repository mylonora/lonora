"""Stream recovery can switch transports without replaying visible output or billing."""

import asyncio
from collections.abc import AsyncIterator

import pytest
from lonora_agent.runtime.pi_runtime import PiAgentRuntime
from lonora_agent.runtime.port import AgentRunModel, AgentRunRequest, ModelRef
from lonora_agent.runtime.stream.fallback import FallbackStream
from lonora_agent.runtime.stream.observed import ModelCall, observed_stream
from lonora_agent.runtime.stream.reliable import reliable_model_stream
from lonora_agent.runtime.stream.thinking_activity import with_thinking_activity
from lonora_agent.runtime.stream.unique_ids import RunToolCallIds
from lonora_contracts.agent_errors import AccountModelError, TransientModelError
from lonora_contracts.agent_messages import (
    AssistantContent,
    AssistantMessage,
    ImageContent,
    TextContent,
    ToolCall,
    Usage,
    UserMessage,
)
from lonora_contracts.model_stream import (
    AssistantMessageEvent,
    LlmContext,
    ModelInfo,
    StreamBoundary,
    StreamDelta,
    StreamDone,
    StreamError,
    StreamOptions,
    StreamStart,
)

PRIMARY = AgentRunModel("main", "fixture-primary", "wire", ("text", "image"), offering_id="main")
BACKUP = AgentRunModel("backup", "fixture-backup", "wire", ("text", "image"), offering_id="backup")
TEXT_ONLY = AgentRunModel("text", "fixture-backup", "wire", offering_id="text-only")
CONTEXT = LlmContext((UserMessage(content="Hello", timestamp=1),))


def reply(model: ModelInfo, *parts: AssistantContent) -> AssistantMessage:
    return AssistantMessage(
        provider=model.provider,
        model=model.id,
        api=model.api,
        content=list(parts),
        stop_reason="stop",
        timestamp=1,
        usage=Usage(),
    )


@pytest.mark.asyncio
async def test_fallback_discards_unpublished_frames_and_resolves_its_own_credential() -> None:
    tried: list[tuple[str, str | None]] = []

    async def resolve(ref: ModelRef) -> AgentRunModel:
        return TEXT_ONLY if ref.offering_id == "text-only" else BACKUP

    async def key(model: AgentRunModel) -> str:
        return f"fixture-key-for-{model.id}"

    async def transport(
        model: ModelInfo, context: LlmContext, options: StreamOptions
    ) -> AsyncIterator[AssistantMessageEvent]:
        tried.append((model.id, options.api_key))
        if model == PRIMARY:
            yield StreamStart(reply(model))
            yield StreamBoundary("thinking_start", reply(model))
            yield StreamDelta("thinking_delta", reply(model), "private thought")
            yield StreamError("error", reply(model), code="rate_limit_exceeded", status_code=429)
        else:
            yield StreamDone("stop", reply(model, TextContent(text="Recovered")))

    fallback = FallbackStream(
        PRIMARY,
        transport,
        backups=[ModelRef("text-only"), ModelRef("backup")],
        resolve=resolve,
        get_key=key,
        retry_delays=(),
    )
    picture = UserMessage(content=[ImageContent(data="AA==", mime_type="image/png")], timestamp=1)
    events = [
        event
        async for event in fallback.stream(
            PRIMARY, LlmContext((picture,)), StreamOptions(asyncio.Event(), "run")
        )
    ]
    assert tried == [("main", "fixture-key-for-main"), ("backup", "fixture-key-for-backup")]
    assert events == [StreamDone("stop", reply(BACKUP, TextContent(text="Recovered")))]


class Meter:
    def __init__(self, *, refuse: bool = False) -> None:
        self.refuse = refuse
        self.events: list[tuple[str, str]] = []

    async def before_call(self, call: ModelCall) -> None:
        self.events.append(("reserve", call.id))
        if self.refuse:
            raise AccountModelError("Billing hold")

    async def request_id(self, call: ModelCall, provider_request_id: str) -> None:
        self.events.append((provider_request_id, call.id))

    async def after_call(self, call: ModelCall, usage: Usage | None, *, stopped: bool) -> None:
        self.events.append(("settle", call.id))


@pytest.mark.asyncio
async def test_account_hold_never_opens_transport_or_swaps_to_a_backup() -> None:
    tried = 0

    async def transport(
        model: ModelInfo, context: LlmContext, options: StreamOptions
    ) -> AsyncIterator[AssistantMessageEvent]:
        nonlocal tried
        tried += 1
        yield StreamDone("stop", reply(model, TextContent(text="Should not appear")))

    async def resolve(ref: ModelRef) -> AgentRunModel:
        raise AssertionError("An account hold must not resolve a backup")

    meter = Meter(refuse=True)
    request = AgentRunRequest(
        space_id="space",
        agent_id="agent",
        thread_id="thread",
        run_id="run",
        prompt="Hello",
        instructions="Example",
        model=PRIMARY,
        fallback_models=[ModelRef("backup")],
        resolve_fallback_model=resolve,
        call_observer=meter,
    )
    with pytest.raises(AccountModelError, match="Billing hold"):
        async for _ in PiAgentRuntime(transport).run(request, signal=asyncio.Event()):
            pass
    assert tried == 0 and [event for event, _ in meter.events] == ["reserve"]


@pytest.mark.asyncio
async def test_observer_settles_one_attempt_with_its_provider_request_id() -> None:
    meter = Meter()

    async def transport(
        model: ModelInfo, context: LlmContext, options: StreamOptions
    ) -> AsyncIterator[AssistantMessageEvent]:
        assert options.max_retries == 0 and options.on_request_id is not None
        await options.on_request_id("fixture-request")
        yield StreamDone("stop", reply(model, TextContent(text="Hello")))

    stream = observed_stream(
        transport,
        PRIMARY,
        CONTEXT,
        StreamOptions(asyncio.Event(), "run"),
        run_id="run",
        namespace="main",
        kind="answer",
        observer=meter,
    )
    assert len([event async for event in stream]) == 1
    assert [event for event, _ in meter.events] == ["reserve", "fixture-request", "settle"]
    assert len({call_id for _, call_id in meter.events}) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("headers", [False, True])
async def test_stream_times_out_in_the_right_phase_and_closes_transport(headers: bool) -> None:
    closed = asyncio.Event()

    async def stall(
        model: ModelInfo, context: LlmContext, options: StreamOptions
    ) -> AsyncIterator[AssistantMessageEvent]:
        try:
            if headers:
                assert options.on_response_headers is not None
                options.on_response_headers(200)
            await asyncio.Event().wait()
            yield StreamStart(reply(model))
        finally:
            closed.set()

    options = StreamOptions(asyncio.Event(), "run", header_timeout_s=0.01)
    events = [
        event
        async for event in reliable_model_stream(
            stall, PRIMARY, CONTEXT, options, idle_timeout_s=0.01
        )
    ]
    assert len(events) == 1 and isinstance(events[0], StreamError) and closed.is_set()
    assert events[0].code == ("idle_timeout" if headers else "header_timeout")


@pytest.mark.asyncio
async def test_thinking_lifecycle_and_transient_cut_keep_only_visible_reply() -> None:
    flags: list[bool] = []

    async def source(
        model: ModelInfo, context: LlmContext, options: StreamOptions
    ) -> AsyncIterator[AssistantMessageEvent]:
        yield StreamStart(reply(model))
        yield StreamBoundary("thinking_start", reply(model))
        yield StreamDelta("thinking_delta", reply(model), "private")
        delta = reply(model, TextContent(text="Partial"))
        yield StreamDelta("text_delta", delta, "Partial")
        yield StreamError("error", delta, cause=TransientModelError("Lost connection"))

    def transport(
        model: ModelInfo, context: LlmContext, options: StreamOptions
    ) -> AsyncIterator[AssistantMessageEvent]:
        return with_thinking_activity(source(model, context, options), flags.append)

    fallback = FallbackStream(PRIMARY, transport)
    events = [
        event
        async for event in fallback.stream(PRIMARY, CONTEXT, StreamOptions(asyncio.Event(), "run"))
    ]
    assert flags == [True, False] and fallback.cut == "connection"
    assert events[-1] == StreamDone("stop", reply(PRIMARY, TextContent(text="Partial")))


def test_unique_ids_keep_provider_id_and_do_not_reuse_transcript_ids() -> None:
    first = ToolCall(id="repeat", name="test", arguments={})
    already_renamed = ToolCall(id="call_1", name="test", arguments={})
    ids = RunToolCallIds([reply(PRIMARY, first, already_renamed)])
    message = ids.unique(reply(PRIMARY, first, ToolCall(id="", name="test", arguments={})))
    assert message.content == [
        first.model_copy(update={"id": "call_2", "provider_call_id": "repeat"}),
        ToolCall(id="call_3", name="test", arguments={}),
    ]
