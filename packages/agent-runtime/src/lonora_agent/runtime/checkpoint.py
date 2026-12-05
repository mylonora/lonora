# Derived from Rakazo (Apache-2.0): packages/adapters/src/runs/turn/turn-checkpoint.ts
"""Serialize and restore only the tool state safe to put into a durable checkpoint."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from lonora_contracts.agent_messages import AssistantMessage, Message, ToolCall, ToolResultMessage
from lonora_contracts.agent_runtime import TurnCheckpoint
from lonora_security.envelope import InvalidEnvelope, RecordCipher, SealedRecord
from pydantic import ValidationError


def without_saved_tool_evidence(messages: Sequence[Message]) -> list[Message]:
    return [
        message.model_copy(update={"details": None})
        if isinstance(message, ToolResultMessage)
        else message
        for message in messages
    ]


def seal_checkpoint(checkpoint: TurnCheckpoint, run_id: str, cipher: RecordCipher) -> SealedRecord:
    safe = checkpoint.model_copy(
        update={"messages": without_saved_tool_evidence(checkpoint.messages)}
    )
    return cipher.seal(safe.model_dump_json().encode(), run_id)


def open_checkpoint(
    envelope: Mapping[str, object], run_id: str, cipher: RecordCipher
) -> TurnCheckpoint:
    try:
        return TurnCheckpoint.model_validate_json(cipher.open(envelope, run_id))
    except ValidationError:
        raise InvalidEnvelope("Invalid turn checkpoint") from None


@dataclass(frozen=True)
class RestorePlan:
    messages: list[Message]
    reenter: tuple[ToolCall, ...]
    uncertain: tuple[ToolCall, ...]


def restore_turn_checkpoint(checkpoint: TurnCheckpoint) -> RestorePlan:
    messages = without_saved_tool_evidence(checkpoint.messages)
    while (
        messages
        and isinstance(last := messages[-1], AssistantMessage)
        and last.stop_reason in ("error", "aborted")
    ):
        messages.pop()
    for index in reversed(range(len(messages))):
        message = messages[index]
        if isinstance(message, AssistantMessage):
            break
    else:
        return RestorePlan(messages, (), ())
    answered = {
        result.tool_call_id
        for result in messages[index + 1 :]
        if isinstance(result, ToolResultMessage)
    }
    reenter: list[ToolCall] = []
    uncertain: list[ToolCall] = []
    after_pending = False
    for part in message.content:
        if not isinstance(part, ToolCall):
            continue
        pending = part.id == checkpoint.pending_tool_call_id
        can_reenter = pending or (after_pending and checkpoint.execution_mode == "sequential")
        after_pending |= pending
        if part.id not in answered:
            (reenter if can_reenter else uncertain).append(part)
    return RestorePlan(messages, tuple(reenter), tuple(uncertain))
