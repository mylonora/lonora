"""Reuse a client for each configured wire, endpoint and credential reference."""

import asyncio
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import aclosing
from dataclasses import dataclass

import httpx
from lonora_contracts.agent_errors import ModelError
from lonora_contracts.model_stream import (
    AgentRunModel,
    AssistantMessageEvent,
    LlmContext,
    ModelInfo,
    StreamOptions,
)

from .anthropic_messages import AnthropicMessages
from .base import HttpProvider, MessageAssembly, failure
from .openai_completions import OpenAICompletions
from .openai_responses import OpenAIResponses

_WIRES: dict[str, type[HttpProvider]] = {
    "anthropic-messages": AnthropicMessages,
    "openai-completions": OpenAICompletions,
    "openai-responses": OpenAIResponses,
}
ClientKey = tuple[str, str, str | None]
ClientFactory = Callable[[httpx.URL], httpx.AsyncClient]


@dataclass(frozen=True)
class _Connection:
    client: httpx.AsyncClient
    provider: HttpProvider


def _client(url: httpx.URL) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=url,
        follow_redirects=False,
        trust_env=False,
        timeout=httpx.Timeout(180, connect=30),
    )


def _endpoint(value: str | None) -> httpx.URL:
    url = httpx.URL(value or "")
    if (
        url.scheme != "https"
        or not url.host
        or url.username
        or url.password
        or url.query
        or url.fragment
    ):
        raise ValueError("Invalid model provider endpoint")
    api_path = url.path.rstrip("/") or "/v1"
    return url.copy_with(path=api_path + "/")


class ProviderRegistry:
    def __init__(self, client_factory: ClientFactory = _client) -> None:
        self._factory = client_factory
        self._connections: dict[ClientKey, _Connection] = {}

    async def stream(
        self, model: ModelInfo, context: LlmContext, options: StreamOptions
    ) -> AsyncIterator[AssistantMessageEvent]:
        if not isinstance(model, AgentRunModel) or model.api not in _WIRES:
            yield failure(MessageAssembly(model), options, ModelError("Unknown model wire format"))
            return
        try:
            endpoint = _endpoint(model.base_url)
        except (ValueError, httpx.InvalidURL):
            yield failure(
                MessageAssembly(model), options, ModelError("Invalid model provider endpoint")
            )
            return
        key = (model.api, str(endpoint), model.credential_ref)
        connection = self._connections.get(key)
        if connection is None:
            client = self._factory(endpoint)
            connection = self._connections[key] = _Connection(client, _WIRES[model.api](client))
        async with aclosing(connection.provider.stream(model, context, options)) as events:
            async for event in events:
                yield event

    async def retain(self, offerings: Sequence[AgentRunModel]) -> None:
        active = {
            (model.api, str(_endpoint(model.base_url)), model.credential_ref) for model in offerings
        }
        obsolete = [
            self._connections.pop(key) for key in tuple(self._connections) if key not in active
        ]
        await asyncio.gather(*(connection.client.aclose() for connection in obsolete))

    async def close(self) -> None:
        await self.retain(())
