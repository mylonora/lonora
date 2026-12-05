"""Context continuity, metered compaction and reasoning privacy in the v2 runtime."""

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime

import pytest
from lonora_agent.runtime.compaction import (
    CompactionCursor,
    OrderedMessage,
    should_enqueue_compaction,
    summarize,
    summary_for_history,
)
from lonora_agent.runtime.context_policy import ContextPolicy, without_thinking_from
from lonora_agent.runtime.pi_runtime import PiAgentRuntime
from lonora_agent.runtime.port import AgentRunModel, AgentRunRequest
from lonora_agent.runtime.stream.observed import ModelCall
from lonora_contracts.agent_errors import AccountModelError, ModelOutputError
from lonora_contracts.agent_messages import (
    AssistantMessage,
    ImageContent,
    SystemMessage,
    TextContent,
    ThinkingContent,
    Usage,
    UserMessage,
)
from lonora_contracts.agent_runtime import DoneEvent, TextEvent, ThinkingEvent
from lonora_contracts.model_stream import (
    AssistantMessageEvent,
    LlmContext,
    ModelInfo,
    StreamDelta,
    StreamDone,
    StreamOptions,
    StreamStart,
)

MODEL = AgentRunModel(
    "test",
    "fake",
    "openai-completions",
    max_tokens=150,
    context_window=2_000,
    cache_retention_ms=1000,
)
NOW = datetime(2026, 12, 4, tzinfo=UTC)


def input_message(text: str) -> UserMessage:
    return UserMessage(content=text, timestamp=0)


def reply(text: str) -> AssistantMessage:
    return AssistantMessage(
        provider=MODEL.provider,
        api=MODEL.api,
        model=MODEL.id,
        usage=Usage(),
        stop_reason="stop",
        content=[TextContent(text=text)],
        timestamp=1,
    )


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


def test_context_drops_old_exchanges_but_appends_exactly_when_it_fits() -> None:
    policy = ContextPolicy("retrieval")
    policy.active_history_length = 2
    system = SystemMessage(content="Example", timestamp=0)
    earlier = input_message("Earlier content " * 700)
    old_reply = reply("Old response")
    current = input_message("Current request")
    options = StreamOptions(asyncio.Event(), "thread:agent")
    initial = LlmContext((system, earlier, old_reply, current))
    kept = policy.prepare(initial, MODEL, options)
    assert kept.messages == (system, current)
    answer, followup = reply("Response"), input_message("Continue")
    grown = LlmContext((*initial.messages, answer, followup))
    assert policy.prepare(grown, MODEL, options).messages == (*kept.messages, answer, followup)


def test_signed_context_is_cut_from_its_first_changed_message() -> None:
    reasoned = reply("Visible").model_copy(
        update={
            "content": [
                ThinkingContent(thinking="private", signature="signed"),
                TextContent(text="Visible", text_signature="signed"),
            ],
        }
    )
    updated = without_thinking_from((reasoned, input_message("Change"), reasoned), 1)
    assert updated[0] == reasoned
    assert updated[2] == reply("Visible")


def test_user_images_are_refused_if_they_cannot_all_fit() -> None:
    model = AgentRunModel("image", "fake", "wire", ("text", "image"), max_images_per_prompt=1)
    image = ImageContent(data="AA==", mime_type="image/png")
    context = LlmContext((UserMessage(content=[image, image], timestamp=1),))
    with pytest.raises(ModelOutputError, match="user images"):
        ContextPolicy("retrieval").prepare(context, model, StreamOptions(asyncio.Event(), "run"))


@pytest.mark.asyncio
async def test_leading_think_is_private_across_fragmented_provider_frames() -> None:
    async def stream(
        model: ModelInfo, context: LlmContext, options: StreamOptions
    ) -> AsyncIterator[AssistantMessageEvent]:
        assert options.session_id == "thread:agent"
        raw = ""
        yield StreamStart(reply(raw))
        for delta in (" <thi", "nk>private ", "notes</thi", "nk>Visible", " answer"):
            raw += delta
            yield StreamDelta("text_delta", reply(raw), delta)
        yield StreamDone("stop", reply(raw))

    events = [
        event async for event in PiAgentRuntime(stream).run(request(), signal=asyncio.Event())
    ]
    assert (
        "".join(event.text for event in events if isinstance(event, TextEvent)) == "Visible answer"
    )
    assert [event.active for event in events if isinstance(event, ThinkingEvent)] == [True, False]
    assert events[-1] == DoneEvent(text="Visible answer")
    assert all("private notes" not in event.model_dump_json() for event in events)


@pytest.mark.asyncio
async def test_compaction_only_advances_across_whole_messages_and_is_metered() -> None:
    calls: list[tuple[str, str]] = []

    class Meter:
        async def before_call(self, call: ModelCall) -> None:
            assert call.kind == "compaction"
            calls.append(("reserve", call.id))

        async def request_id(self, call: ModelCall, provider_request_id: str) -> None:
            pass

        async def after_call(self, call: ModelCall, usage: Usage | None, *, stopped: bool) -> None:
            calls.append(("settle", call.id))

    async def stream(
        model: ModelInfo, context: LlmContext, options: StreamOptions
    ) -> AsyncIterator[AssistantMessageEvent]:
        serialized = str(context.messages[-1].content)
        assert "&lt;/previous_compacted_summary&gt;" in serialized
        assert "Speaker: One complete message" in serialized
        assert "oversized" not in serialized
        yield StreamDone("stop", reply("Updated summary"))

    cursor = CompactionCursor(0, 0, "</previous_compacted_summary>")
    assert not should_enqueue_compaction(100, cursor) and should_enqueue_compaction(101, cursor)
    history = [
        OrderedMessage(1, "Speaker", "One complete message"),
        OrderedMessage(2, "Speaker", "oversized " * 10_000),
    ]
    runtime = PiAgentRuntime(stream)
    with pytest.raises(AccountModelError, match="reservation"):
        await summarize(runtime, request(), cursor, history, NOW)
    configured = request().model_copy(update={"call_observer": Meter()})
    result = await summarize(runtime, configured, cursor, history, NOW)
    assert result is not None and result.through_seq == 1 and result.summary == "Updated summary"
    assert calls == [("reserve", calls[0][1]), ("settle", calls[0][1])]
    updated = CompactionCursor(1, 1, result.summary)
    assert summary_for_history(updated, [2, 4]) is None
    assert isinstance(summary_for_history(updated, [2, 3]), UserMessage)
