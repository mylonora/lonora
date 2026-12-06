# Derived from Rakazo (Apache-2.0): packages/adapters/src/memory/memory-context.ts
"""Archive ended entries and render the agent's memory for the model (06 §6.4)."""

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime

from lonora_db.client import Database

from ..prompts.memory_prompt import CLOSING, NEARLY_FULL, PREAMBLE, SCOPE_LABELS
from ..prompts.prompt_data import escape_prompt_data
from .edits import append_memory_fact
from .expiry import latest_ended_date, split_ended_entries
from .paths import (
    MEMORY_ARCHIVE_PATH,
    MEMORY_INDEX_PATH,
    NEARLY_FULL_FREE_BYTES,
    agent_memory_max_bytes,
    agent_memory_prompt_bytes,
)
from .store import MemoryOwner, MemoryRevisionConflict, MemoryStore, Scope, StoredDocument

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class DocumentUse:
    scope: Scope
    path: str
    version: int
    bytes: int
    truncated: bool = False


@dataclass
class MemoryPromptPlan:
    limit_bytes: int
    used_bytes: int = 0
    documents: list[DocumentUse] = field(default_factory=list[DocumentUse])
    omitted: list[DocumentUse] = field(default_factory=list[DocumentUse])


def _order(item: tuple[Scope, StoredDocument]) -> tuple[bool, bool, float, int, str, str]:
    scope, doc = item
    return (
        scope != "bot",
        doc.path != MEMORY_INDEX_PATH,
        -doc.updated_at.timestamp(),
        -doc.version,
        doc.path,
        doc.content,
    )


def _size(value: str) -> int:
    return len(value.encode())


def _keep_bytes(value: str, limit: int, *, keep_start: bool) -> str:
    data = value.encode()
    kept = data[:limit] if keep_start else data[len(data) - limit :]
    return kept.decode(errors="ignore")


def build_agent_memory_prompt(
    documents: Sequence[tuple[Scope, StoredDocument]], max_bytes: int, today: str
) -> tuple[str | None, MemoryPromptPlan]:
    plan = MemoryPromptPlan(limit_bytes=max_bytes)
    shown = sorted([item for item in documents if item[1].path != MEMORY_ARCHIVE_PATH], key=_order)
    if not shown:
        return None, plan
    parts = [PREAMBLE]
    used = _size(PREAMBLE) + _size(CLOSING)
    stopped = False
    for scope, doc in shown:
        content = escape_prompt_data(split_ended_entries(doc.content, today)[0])
        use = DocumentUse(scope, doc.path, doc.version, _size(content))
        if stopped:
            plan.omitted.append(use)
            continue
        usage = ""
        if doc.path == MEMORY_INDEX_PATH:
            limit = agent_memory_max_bytes()
            raw = _size(doc.content)
            usage = f", {raw} of {limit} bytes"
            if limit - raw < NEARLY_FULL_FREE_BYTES:
                usage += f", {NEARLY_FULL}"
        heading = (
            f"{'' if len(parts) == 1 else chr(10) + chr(10)}"
            f"## {SCOPE_LABELS[scope]}: {escape_prompt_data(doc.path)} (revision {doc.version}"
            f"{usage})\n"
        )
        room = max_bytes - used - _size(heading)
        if room <= 0:
            plan.omitted.append(use)
            stopped = True
            continue
        if use.bytes > room:
            content = _keep_bytes(content, room, keep_start=scope == "bot")
            use = DocumentUse(scope, doc.path, doc.version, _size(content), truncated=True)
            stopped = True
        parts += [heading, content]
        used += _size(heading) + _size(content)
        plan.documents.append(use)
    plan.used_bytes = used
    return "".join(parts) + CLOSING, plan


async def archive_ended_entries(
    db: Database,
    store: MemoryStore,
    owner: MemoryOwner,
    documents: list[StoredDocument],
    today: str,
    run_id: str | None,
) -> list[StoredDocument]:
    """Ended entries go to ARCHIVE.md first, so a crash repeats the move instead of losing them."""
    archive = next((doc for doc in documents if doc.path == MEMORY_ARCHIVE_PATH), None)
    moves = [
        (doc, *split_ended_entries(doc.content, today))
        for doc in documents
        if doc.path != MEMORY_ARCHIVE_PATH
    ]
    moves = [move for move in moves if move[2]]
    if not moves:
        return documents
    archived = archive.content if archive else ""
    for _, _, ended in moves:
        for entry in ended:
            archived = append_memory_fact(archived, entry)[0]
    kept = {doc.id: doc for doc in documents}
    async with db.sessions.begin() as session:
        await store.commit(
            session,
            owner,
            MEMORY_ARCHIVE_PATH,
            archived,
            archive.version if archive else 0,
            source_run_id=run_id,
            source_thread_id=None,
        )
    for doc, remaining, _ in moves:
        async with db.sessions.begin() as session:
            kept[doc.id] = await store.commit(
                session,
                owner,
                doc.path,
                remaining,
                doc.version,
                source_run_id=run_id,
                source_thread_id=None,
            )
    return list(kept.values())


async def _scope_documents(
    db: Database,
    store: MemoryStore,
    owner: MemoryOwner,
    today: str,
    run_id: str | None,
) -> list[tuple[Scope, StoredDocument]]:
    async with db.sessions() as session:
        documents = await store.read(session, owner)
    try:
        documents = await archive_ended_entries(db, store, owner, documents, today, run_id)
    except MemoryRevisionConflict:
        log.info("memory.archive_skipped", extra={"scope": owner.scope})
    except Exception:
        log.exception("memory.archive_failed", extra={"scope": owner.scope})
    return [(owner.scope, doc) for doc in documents]


async def load_agent_memory_context(
    db: Database,
    store: MemoryStore,
    *,
    space_id: str,
    agent_id: str,
    now: datetime,
    run_id: str | None = None,
    max_bytes: int | None = None,
) -> tuple[str | None, MemoryPromptPlan]:
    today = latest_ended_date(now)
    bot, shared = await asyncio.gather(
        _scope_documents(db, store, MemoryOwner(space_id, "bot", agent_id), today, run_id),
        _scope_documents(db, store, MemoryOwner(space_id, "shared", None), today, run_id),
    )
    rendered, plan = build_agent_memory_prompt(
        [*bot, *shared], max_bytes or agent_memory_prompt_bytes(), today
    )
    if plan.omitted or any(use.truncated for use in plan.documents):
        log.info(
            "memory.prompt_truncated",
            extra={"shown": len(plan.documents), "omitted": len(plan.omitted)},
        )
    return rendered, plan
