"""The run a built-in v2 tool handler works for, as the run's assembly knows it."""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from lonora_contracts.agent_messages import TextContent
from lonora_db.client import Database

from ..engine.tools import AgentToolResult
from ..runtime.port import ClaimedEffect


@dataclass(frozen=True)
class ToolRun:
    db: Database
    run_id: str
    agent_id: str
    space_id: str
    user_id: str | None
    helper: bool
    model_name: str | None = None
    secrets: Mapping[str, str] = field(default_factory=dict[str, str])
    thread_id: str | None = None
    time_zone: str = "UTC"
    # Searching the agent's other chats is open only to direct runs of a person (06 §6.7).
    my_chats_allowed: bool = False
    trigger: str = "user"
    # The engine's id of the call being handled; idempotency keys derive from it.
    call_id: str = ""
    # The ledger row a consequential call runs under, with what its approval card pinned.
    effect: ClaimedEffect | None = None
    # The person's request, which names the sites the run may trust (05 §5).
    prompt: str = ""


def tool_result(body: dict[str, Any], *, is_error: bool = False) -> AgentToolResult:
    return AgentToolResult(
        [TextContent(text=json.dumps(body, ensure_ascii=False))], is_error=is_error
    )


def tool_error(message: str, **detail: Any) -> AgentToolResult:
    return tool_result({"error": message, **detail}, is_error=True)
