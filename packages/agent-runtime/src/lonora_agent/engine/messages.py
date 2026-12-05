# Derived from @earendil-works/pi-agent-core 1.7.0 (MIT): dist/agent-loop.js
# Derived from @earendil-works/pi-ai 1.7.0 (MIT): dist/utils/transcript.js
"""Replay the tool declarations that made up an agent's history."""

from collections.abc import Sequence

from lonora_contracts.agent_messages import Message, SystemMessage, ToolDecl
from lonora_contracts.model_transcript import now_ms as now_ms
from lonora_contracts.model_transcript import (
    split_error_tool_result_images as split_error_tool_result_images,
)
from lonora_contracts.model_transcript import transform_messages as transform_messages


def declare_tool_changes(
    history: Sequence[Message], pending: Sequence[Message], tools: Sequence[ToolDecl]
) -> list[Message]:
    messages = list(pending)
    system_index = next(
        (i for i in reversed(range(len(messages))) if isinstance(messages[i], SystemMessage)), None
    )
    baseline: dict[str, ToolDecl] = {}
    for message in history:
        _apply_tool_changes(baseline, message)
    for index, message in enumerate(messages):
        if index != system_index:
            _apply_tool_changes(baseline, message)
    current = {tool.name: tool for tool in tools}
    added = [tool for name, tool in current.items() if baseline.get(name) != tool]
    removed = [name for name, tool in baseline.items() if current.get(name) != tool]
    if system_index is not None:
        messages[system_index] = messages[system_index].model_copy(
            update={"tools_added": added, "tools_removed": removed}
        )
    elif added or removed:
        message = SystemMessage(
            content="", tools_added=added, tools_removed=removed, timestamp=now_ms()
        )
        first_turn = next(
            (i for i, item in enumerate(messages) if item.role != "system"), len(messages)
        )
        messages.insert(first_turn, message)
    return messages


def _apply_tool_changes(tools: dict[str, ToolDecl], message: Message) -> None:
    if isinstance(message, SystemMessage):
        for name in message.tools_removed:
            tools.pop(name, None)
        tools.update((tool.name, tool) for tool in message.tools_added)
