# Derived from Rakazo (Apache-2.0): packages/adapter-kit/src/interfaces.ts
"""The external semantic memory interface; no provider ships, so none resolves (06 §6.8)."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from lonora_contracts.agent_runtime import ConnectorTool

SEMANTIC_TOOL_NAMES = frozenset({"save_memory", "recall_memory", "reflect_memory", "forget_memory"})


@dataclass(frozen=True)
class ProviderCapabilities:
    recall_each_run: bool = False
    recall_on_request_only: bool = False
    purges_by_thread: bool = False
    forgets: bool = False
    reflects: bool = False


class SemanticMemoryProvider(Protocol):
    capabilities: ProviderCapabilities

    async def recall(self, space_id: str, agent_id: str, query: str) -> list[dict[str, Any]]: ...
    async def save(self, space_id: str, agent_id: str, content: str) -> dict[str, Any]: ...
    async def purge_history(self, space_id: str, thread_id: str) -> None: ...
    async def forget(self, space_id: str, agent_id: str, memory_id: str) -> dict[str, Any]: ...
    async def reflect(self, space_id: str, agent_id: str, query: str) -> dict[str, Any]: ...


PROVIDERS: dict[str, Callable[[dict[str, Any]], SemanticMemoryProvider]] = {}


def resolve_provider(space_id: str) -> SemanticMemoryProvider | None:
    del space_id
    return None


def select_memory_tools(
    tools: Sequence[ConnectorTool], configured: bool, forgets: bool, reflects: bool
) -> list[ConnectorTool]:
    """Semantic tools only with a provider, and forget/reflect only when it has the verb."""

    def offered(name: str) -> bool:
        if name not in SEMANTIC_TOOL_NAMES:
            return True
        if not configured:
            return False
        return (name != "forget_memory" or forgets) and (name != "reflect_memory" or reflects)

    return [tool for tool in tools if offered(tool.name)]
