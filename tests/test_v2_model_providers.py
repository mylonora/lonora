"""Exercise the v2 provider transports with the public wire formats offline."""

import asyncio
import json
from collections.abc import Sequence
from dataclasses import replace
from typing import Any, cast

import httpx
import pytest
from lonora_agent.models.providers.base import operator_key
from lonora_agent.models.providers.fake import FakeModel
from lonora_agent.models.providers.registry import ProviderRegistry
from lonora_agent.runtime.pi_runtime import PiAgentRuntime
from lonora_agent.runtime.port import AgentRunRequest
from lonora_contracts.agent_messages import (
    AssistantMessage,
    SystemMessage,
    TextContent,
    ThinkingContent,
    ToolCall,
    ToolDecl,
    Usage,
    UserMessage,
)
from lonora_contracts.agent_runtime import DoneEvent
from lonora_contracts.model_stream import (
    AgentRunModel,
    LlmContext,
    StreamDone,
    StreamError,
    StreamOptions,
)

CONTEXT = LlmContext(
    (
        SystemMessage(
            content="Example",
            tools_added=[
                ToolDecl(name="inspect", description="Examine", parameters={"type": "object"})
            ],
            timestamp=0,
        ),
        UserMessage(content="Inspect", timestamp=1),
    )
)
CALL_ID = "call-fixture"
CREDENTIAL_REF = "LONORA_PROVIDER_KEY_TEST_FIXTURE"
CREDENTIAL = "fixture-provider-key"


def offer(api: str) -> AgentRunModel:
    return AgentRunModel(
        "test",
        "fixture",
        api,
        base_url="https://provider.example.invalid/v1",
        credential_ref=CREDENTIAL_REF,
        reasoning=True,
        adaptive_thinking=True,
    )


def response(
    events: Sequence[dict[str, Any] | str], *, header: str = "x-request-id"
) -> httpx.Response:
    stream = "".join(
        "data: " + (json.dumps(event) if isinstance(event, dict) else event) + "\n\n"
        for event in events
    )
    return httpx.Response(
        200, text=stream, headers={"Content-Type": "text/event-stream", header: "fixture-request"}
    )


@pytest.mark.asyncio
async def test_anthropic_preserves_signatures_tools_and_cache_usage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(CREDENTIAL_REF, CREDENTIAL)
    model = replace(offer("anthropic-messages"), base_url="https://provider.example.invalid")
    requests: list[dict[str, Any]] = []
    identifiers: list[str] = []

    async def request_id(value: str) -> None:
        identifiers.append(value)

    def handle(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/messages" and request.headers["x-api-key"] == CREDENTIAL
        requests.append(cast(dict[str, Any], json.loads(request.content)))
        return response(
            [
                {
                    "type": "message_start",
                    "message": {
                        "usage": {
                            "input_tokens": 9,
                            "cache_read_input_tokens": 2,
                            "cache_creation_input_tokens": 3,
                            "cache_creation": {"ephemeral_1h_input_tokens": 3},
                        }
                    },
                },
                {
                    "type": "content_block_start",
                    "index": 0,
                    "content_block": {"type": "thinking", "thinking": ""},
                },
                {
                    "type": "content_block_delta",
                    "index": 0,
                    "delta": {"type": "thinking_delta", "thinking": "private"},
                },
                {
                    "type": "content_block_delta",
                    "index": 0,
                    "delta": {"type": "signature_delta", "signature": "signed"},
                },
                {"type": "content_block_stop", "index": 0},
                {
                    "type": "content_block_start",
                    "index": 1,
                    "content_block": {
                        "type": "tool_use",
                        "id": CALL_ID,
                        "name": "inspect",
                        "input": {},
                    },
                },
                {
                    "type": "content_block_delta",
                    "index": 1,
                    "delta": {"type": "input_json_delta", "partial_json": '{"name":"fixture"}'},
                },
                {"type": "content_block_stop", "index": 1},
                {
                    "type": "message_delta",
                    "delta": {"stop_reason": "tool_use"},
                    "usage": {"output_tokens": 6},
                },
                {"type": "message_stop"},
            ],
            header="request-id",
        )

    pool = ProviderRegistry(
        lambda url: httpx.AsyncClient(base_url=url, transport=httpx.MockTransport(handle))
    )
    try:
        options = StreamOptions(
            asyncio.Event(),
            "chat:agent",
            reasoning="medium",
            api_key=await operator_key(model),
            cache_retention="long",
            on_request_id=request_id,
        )
        events = [event async for event in pool.stream(model, CONTEXT, options)]
    finally:
        await pool.close()
    assert identifiers == ["fixture-request"]
    assert requests[0]["system"][-1]["cache_control"] == {"type": "ephemeral", "ttl": "1h"}
    assert requests[0]["tools"][-1]["cache_control"]["ttl"] == "1h"
    assert requests[0]["thinking"] == {"type": "adaptive"}
    done = events[-1]
    assert isinstance(done, StreamDone) and done.reason == "tool_use"
    assert done.message.content == [
        ThinkingContent(thinking="private", signature="signed"),
        ToolCall(id=CALL_ID, name="inspect", arguments={"name": "fixture"}),
    ]
    assert done.message.usage.cache_write == 3 and done.message.usage.cache_read == 2
    assert (
        done.message.usage.raw is not None
        and done.message.usage.raw["cache_creation"]["ephemeral_1h_input_tokens"] == 3
    )


@pytest.mark.asyncio
async def test_compatible_wire_joins_token_usage_after_split_tool_arguments() -> None:
    model = replace(offer("openai-completions"), completion_token_parameter="max_completion_tokens")
    seen: list[dict[str, Any]] = []

    def handle(request: httpx.Request) -> httpx.Response:
        assert (
            request.url.path == "/v1/chat/completions"
            and request.headers["Authorization"] == f"Bearer {CREDENTIAL}"
        )
        seen.append(cast(dict[str, Any], json.loads(request.content)))
        return response(
            [
                {"choices": [{"delta": {"reasoning_content": "Private"}}]},
                {
                    "choices": [
                        {
                            "delta": {
                                "tool_calls": [
                                    {
                                        "index": 0,
                                        "id": CALL_ID,
                                        "function": {"name": "inspect", "arguments": '{"count":'},
                                    }
                                ]
                            }
                        }
                    ]
                },
                {
                    "choices": [
                        {
                            "delta": {
                                "tool_calls": [{"index": 0, "function": {"arguments": "4}"}}]
                            },
                            "finish_reason": "tool_calls",
                        }
                    ]
                },
                {
                    "choices": [],
                    "usage": {
                        "prompt_tokens": 20,
                        "completion_tokens": 5,
                        "prompt_tokens_details": {"cached_tokens": 3},
                    },
                },
                "[DONE]",
            ]
        )

    pool = ProviderRegistry(
        lambda url: httpx.AsyncClient(base_url=url, transport=httpx.MockTransport(handle))
    )
    try:
        events = [
            event
            async for event in pool.stream(
                model,
                CONTEXT,
                StreamOptions(asyncio.Event(), "chat:agent", api_key=CREDENTIAL, max_tokens=620),
            )
        ]
    finally:
        await pool.close()
    assert (
        seen[0]["stream_options"]["include_usage"] is True
        and seen[0]["max_completion_tokens"] == 620
    )
    done = events[-1]
    assert isinstance(done, StreamDone) and done.reason == "tool_use"
    assert done.message.usage.input == 17 and done.message.usage.cache_read == 3
    assert done.message.content == [
        ThinkingContent(thinking="Private"),
        ToolCall(id=CALL_ID, name="inspect", arguments={"count": 4}),
    ]


@pytest.mark.asyncio
async def test_responses_retains_encrypted_thinking_without_storing_turns() -> None:
    model = offer("openai-responses")
    payloads: list[dict[str, Any]] = []
    connection: list[httpx.AsyncClient] = []

    def handle(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/responses"
        payloads.append(cast(dict[str, Any], json.loads(request.content)))
        thought = {
            "type": "reasoning",
            "id": "rs_fixture",
            "encrypted_content": "encrypted-fixture",
            "summary": [{"type": "summary_text", "text": "Private"}],
        }
        return response(
            [
                {
                    "type": "response.reasoning_summary_text.delta",
                    "output_index": 0,
                    "delta": "Private",
                },
                {"type": "response.output_item.done", "output_index": 0, "item": thought},
                {
                    "type": "response.output_text.delta",
                    "output_index": 1,
                    "content_index": 0,
                    "delta": "Done",
                },
                {
                    "type": "response.completed",
                    "response": {
                        "output": [
                            thought,
                            {
                                "type": "message",
                                "content": [{"type": "output_text", "text": "Done"}],
                            },
                        ],
                        "usage": {"input_tokens": 3, "output_tokens": 2},
                    },
                },
            ]
        )

    def factory(url: httpx.URL) -> httpx.AsyncClient:
        client = httpx.AsyncClient(base_url=url, transport=httpx.MockTransport(handle))
        connection.append(client)
        return client

    pool = ProviderRegistry(factory)
    options = StreamOptions(
        asyncio.Event(), "chat:agent", reasoning="xhigh", api_key=CREDENTIAL, cache_retention="long"
    )
    try:
        events = [event async for event in pool.stream(model, CONTEXT, options)]
        done = events[-1]
        assert isinstance(done, StreamDone)
        next_context = LlmContext(
            (*CONTEXT.messages, done.message, UserMessage(content="Again", timestamp=2))
        )
        _ = [event async for event in pool.stream(model, next_context, options)]
        assert len(connection) == 1
        await pool.retain([replace(model, credential_ref="LONORA_PROVIDER_KEY_OTHER")])
        assert connection[0].is_closed
    finally:
        await pool.close()
    sent = payloads[1]
    assert (
        sent["store"] is False
        and sent["prompt_cache_key"] == "chat:agent"
        and sent["prompt_cache_retention"] == "24h"
    )
    assert sent["reasoning"]["effort"] == "high"
    assert [
        item["encrypted_content"] for item in sent["input"] if item.get("type") == "reasoning"
    ] == ["encrypted-fixture"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("provider_code", "error_code"),
    [("invalid_api_key", "invalid_api_key"), (f"rejected-{CREDENTIAL}", None)],
)
async def test_provider_error_is_terminal_and_redacts_a_rejected_credential(
    provider_code: str, error_code: str | None
) -> None:
    request_ids: list[str] = []

    async def record_request_id(identifier: str) -> None:
        request_ids.append(identifier)

    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401,
            headers={"x-request-id": f"echo-{CREDENTIAL}"},
            json={
                "error": {
                    "code": provider_code,
                    "message": f"Rejected {CREDENTIAL}",
                    "supported_efforts": ["low", CREDENTIAL, "high"],
                }
            },
        )

    pool = ProviderRegistry(
        lambda url: httpx.AsyncClient(base_url=url, transport=httpx.MockTransport(handle))
    )
    try:
        events = [
            event
            async for event in pool.stream(
                offer("openai-responses"),
                CONTEXT,
                StreamOptions(
                    asyncio.Event(),
                    "chat:agent",
                    api_key=CREDENTIAL,
                    on_request_id=record_request_id,
                ),
            )
        ]
    finally:
        await pool.close()
    assert len(events) == 1 and isinstance(events[0], StreamError)
    assert events[0].status_code == 401 and events[0].code == error_code
    assert request_ids == []
    assert events[0].reasoning_levels == ("low", "high")
    assert events[0].error.error_message == "Rejected [redacted]"


@pytest.mark.asyncio
async def test_fake_model_runs_the_same_runtime() -> None:
    model = AgentRunModel("test", "fake", "fake")
    fake = FakeModel(
        [
            AssistantMessage(
                model=model.id,
                provider=model.provider,
                api=model.api,
                usage=Usage(),
                content=[TextContent(text="Fixture reply")],
                stop_reason="stop",
                timestamp=1,
            )
        ]
    )
    request = AgentRunRequest(
        space_id="space",
        agent_id="agent",
        thread_id="chat",
        run_id="run",
        prompt="Begin",
        instructions="Example",
        model=model,
    )
    events = [
        event async for event in PiAgentRuntime(fake.stream).run(request, signal=asyncio.Event())
    ]
    assert len(fake.contexts) == 1 and events[-1] == DoneEvent(text="Fixture reply")
