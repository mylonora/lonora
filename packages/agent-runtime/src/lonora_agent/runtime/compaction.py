# Derived from Rakazo (Apache-2.0): packages/adapters/src/runtime/context/history-compaction.ts
"""Plan, meter and store a bounded between-run history summary."""

import asyncio
from collections.abc import Sequence
from contextlib import aclosing
from dataclasses import dataclass
from datetime import datetime
from html import escape

from lonora_contracts.agent_errors import AccountModelError, ModelOutputError
from lonora_contracts.agent_messages import UserMessage
from lonora_contracts.agent_runtime import DoneEvent
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..prompts.compaction_prompt import (
    MAX_COMPACTED_SUMMARY_CHARS,
    compaction_instructions,
    compaction_prompt,
    format_compacted_summary,
)
from .port import AgentRunRequest, AgentRuntime, with_runtime_cleanup

COMPACTION_BATCH_SIZE = 50
HISTORY_WINDOW_SIZE = 50
MAX_TRANSCRIPT_CHARS = 40_000


@dataclass(frozen=True)
class CompactionCursor:
    through_seq: int | None
    version: int
    summary: str | None
    retry_after_seq: int | None = None


@dataclass(frozen=True)
class OrderedMessage:
    seq: int
    speaker: str
    text: str


@dataclass(frozen=True)
class CompactionResult:
    through_seq: int
    summary: str


def should_enqueue_compaction(
    next_message_seq: int,
    cursor: CompactionCursor,
    *,
    window: int = HISTORY_WINDOW_SIZE,
    batch: int = COMPACTION_BATCH_SIZE,
) -> bool:
    return next_message_seq - (cursor.through_seq or 0) - 1 >= window + batch and (
        cursor.retry_after_seq is None or next_message_seq >= cursor.retry_after_seq
    )


def _batch(history: Sequence[OrderedMessage], after: int) -> tuple[str, int]:
    parts: list[str] = []
    size = 0
    through = after
    for item in history[:COMPACTION_BATCH_SIZE]:
        if item.seq != through + 1:
            break
        speaker = " ".join(item.speaker.split())
        line = f"{speaker}: {escape(item.text, quote=False)}"
        cost = len(line) + (2 if parts else 0)
        if size + cost > MAX_TRANSCRIPT_CHARS:
            break
        parts.append(line)
        size += cost
        through = item.seq
    return "\n\n".join(parts), through


async def summarize(
    runtime: AgentRuntime,
    request: AgentRunRequest,
    cursor: CompactionCursor,
    history: Sequence[OrderedMessage],
    now: datetime,
) -> CompactionResult | None:
    transcript, through = _batch(history, cursor.through_seq or 0)
    if not transcript:
        return None
    if request.call_observer is None:
        raise AccountModelError("Compaction requires a model-call reservation")
    prompt = compaction_prompt(cursor.summary, transcript)
    timeout = 120 + 360 * min(1.0, max(0, len(prompt) - 8_000) / 32_000)
    compact = request.model_copy(
        update={
            "usage_operation_kind": "compaction",
            "history": [],
            "tools": [],
            "context_additions": [],
            "instructions": compaction_instructions(now),
            "prompt": prompt,
            "prompt_speaker": None,
            "source_message_id": None,
            "current_turn_images": [],
            "turn_checkpoint": None,
            "context_strategy": "current",
            "allow_silent_empty": True,
            "claim_steering": None,
            "on_transcript": None,
            "execute_tool": None,
        }
    )
    cancel = asyncio.Event()
    result: str | None = None
    async with (
        asyncio.timeout(timeout),
        aclosing(with_runtime_cleanup(runtime.run(compact, signal=cancel), cancel)) as events,
    ):
        async for event in events:
            if isinstance(event, DoneEvent):
                result = event.text
    if not result or not result.strip():
        raise ModelOutputError("The compaction call returned no summary")
    return CompactionResult(through, result.strip())


async def write_compaction(
    session: AsyncSession,
    *,
    space_id: str,
    thread_id: str,
    cursor: CompactionCursor,
    result: CompactionResult,
) -> bool:
    params = {
        "space": space_id,
        "thread": thread_id,
        "previous": cursor.through_seq,
        "version": cursor.version,
        "summary": result.summary,
        "through": result.through_seq,
    }
    if len(result.summary) > MAX_COMPACTED_SUMMARY_CHARS:
        update = "history_compaction_retry_after_seq = next_seq + 50"
    else:
        update = """history_compaction_summary = :summary, history_compaction_through_seq = :through,
            history_compaction_version = COALESCE(history_compaction_version, 0) + 1,
            history_compaction_retry_after_seq = NULL"""
    statement = text(f"""UPDATE ln_threads SET {update}
        WHERE id = :thread AND space_id = :space
          AND history_compaction_through_seq IS NOT DISTINCT FROM :previous
          AND COALESCE(history_compaction_version, 0) = :version
        RETURNING id""")
    return await session.scalar(statement, params) is not None


def summary_for_history(cursor: CompactionCursor, sequences: Sequence[int]) -> UserMessage | None:
    through = cursor.through_seq
    if not cursor.summary or through is None or not sequences:
        return None
    if any(seq != through + index for index, seq in enumerate(sequences, 1)):
        return None
    return UserMessage(content=format_compacted_summary(through, cursor.summary), timestamp=0)
