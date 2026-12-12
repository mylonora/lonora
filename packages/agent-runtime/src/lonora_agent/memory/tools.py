# Derived from Rakazo (Apache-2.0): packages/adapters/src/runs/tools/run-tools-memory.ts
"""Handlers of the memory tools (06 §6.5)."""

from datetime import UTC, datetime
from typing import Any, cast

from lonora_security.secrets import SecretScan
from sqlalchemy import text

from ..engine.tools import AgentToolResult, ToolArgs
from ..prompts.memory_prompt import (
    ARCHIVE_NOT_EDITABLE,
    INDEX_NOT_DELETABLE,
    MEMORY_REVISION_CONFLICT,
    NO_SHARED_DOCUMENT,
    SHARED_NEEDS_MEMBER,
)
from ..tools.run import ToolRun, tool_error, tool_result
from .edits import EditError, MemoryOperation, edit_memory
from .expiry import stamp_entry, user_memory_date
from .paths import MEMORY_ARCHIVE_PATH, MEMORY_INDEX_PATH, agent_memory_max_bytes, is_deletable
from .semantic import resolve_provider
from .store import MemoryOwner, MemoryRevisionConflict, MemoryStore

COMMIT_ATTEMPTS = 3
STORE = MemoryStore()


def _operations(args: ToolArgs, today: str, redact: SecretScan) -> list[MemoryOperation]:
    operations: list[MemoryOperation] = []
    for raw in cast(list[dict[str, Any]], args["operations"]):
        action = raw["action"]
        content = redact.text(str(raw.get("content") or ""))
        if action != "remove" and content.strip():
            content = stamp_entry(content, today, redact.text(str(raw.get("until") or "")))
        operations.append(
            MemoryOperation(action, content, redact.text(str(raw.get("old_text") or "")))
        )
    return operations


async def _member(run: ToolRun) -> bool:
    if run.user_id is None:
        return False
    async with run.db.sessions() as session:
        found = await session.scalar(
            text("SELECT 1 FROM ln_space_members WHERE space_id = :space AND user_id = :user"),
            {"space": run.space_id, "user": run.user_id},
        )
    return found is not None


async def remember(run: ToolRun, args: ToolArgs, now: datetime | None = None) -> AgentToolResult:
    shared = bool(args.get("shared"))
    if shared and not await _member(run):
        return tool_error(SHARED_NEEDS_MEMBER)
    operations = _operations(
        args, user_memory_date(run.time_zone, now or datetime.now(UTC)), SecretScan(run.secrets)
    )
    owner = (
        MemoryOwner(run.space_id, "shared", None)
        if shared
        else MemoryOwner(run.space_id, "bot", run.agent_id)
    )
    limit = agent_memory_max_bytes()
    for _ in range(COMMIT_ATTEMPTS):
        async with run.db.sessions.begin() as session:
            documents = {doc.path: doc for doc in await STORE.read(session, owner)}
            requested = str(args.get("path") or MEMORY_INDEX_PATH)
            path = requested if requested in documents else MEMORY_INDEX_PATH
            if path == MEMORY_ARCHIVE_PATH:
                return tool_error(ARCHIVE_NOT_EDITABLE)
            document = documents.get(path)
            edit = edit_memory(document.content if document else "", operations, limit)
            if isinstance(edit, EditError):
                return (
                    tool_error(edit.error, entries=edit.entries)
                    if edit.entries
                    else (tool_error(edit.error))
                )
            try:
                saved = await STORE.commit(
                    session,
                    owner,
                    path,
                    edit.content,
                    document.version if document else 0,
                    source_run_id=run.run_id,
                    source_thread_id=run.thread_id,
                )
            except MemoryRevisionConflict:
                continue
        body: dict[str, Any] = {
            "path": path,
            "version": saved.version,
            "bytes": len(edit.content.encode()),
            "limit": limit,
        }
        if edit.already_saved:
            body["already_saved"] = edit.already_saved
        return tool_result(body)
    return tool_error(MEMORY_REVISION_CONFLICT)


async def delete_shared_memory(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    path = str(args["path"])
    if not is_deletable(path) or path == MEMORY_ARCHIVE_PATH:
        return tool_error(INDEX_NOT_DELETABLE)
    if not await _member(run):
        return tool_error(SHARED_NEEDS_MEMBER)
    async with run.db.sessions.begin() as session:
        removed = await STORE.remove(session, MemoryOwner(run.space_id, "shared", None), path)
    return tool_result({"deleted": path}) if removed else tool_error(NO_SHARED_DOCUMENT)


async def semantic_memory(run: ToolRun, name: str, args: ToolArgs) -> AgentToolResult:
    """A provider handles these; without one they are never offered (06 §6.8)."""
    provider = resolve_provider(run.space_id)
    if provider is None:
        raise LookupError(name)
    if name == "save_memory":
        return tool_result(await provider.save(run.space_id, run.agent_id, str(args["content"])))
    if name == "recall_memory":
        found = await provider.recall(run.space_id, run.agent_id, str(args["query"]))
        return tool_result({"memories": found})
    if name == "reflect_memory":
        return tool_result(await provider.reflect(run.space_id, run.agent_id, str(args["query"])))
    return tool_result(await provider.forget(run.space_id, run.agent_id, str(args["id"])))
