# Derived from Rakazo (Apache-2.0): packages/memory/src/index.ts
"""Revisioned Markdown memory documents of an agent or of a whole space (06 §6.2)."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from lonora_bus.v2_events import publish_change
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .edits import entries_of
from .expiry import without_stamp
from .paths import MEMORY_INDEX_PATH, is_deletable

Scope = Literal["bot", "shared"]


@dataclass(frozen=True)
class MemoryOwner:
    space_id: str
    scope: Scope
    agent_id: str | None  # required for "bot", None for "shared"


@dataclass(frozen=True)
class StoredDocument:
    id: str
    path: str
    content: str
    version: int
    updated_at: datetime


class MemoryRevisionConflict(Exception):
    pass


_OWNER = "space_id = :space AND scope = :scope AND agent_id IS NOT DISTINCT FROM :agent"


def _owner(owner: MemoryOwner) -> dict[str, str | None]:
    return {"space": owner.space_id, "scope": owner.scope, "agent": owner.agent_id}


async def _changed(session: AsyncSession, space_id: str) -> None:
    members = await session.scalars(
        text("SELECT user_id FROM ln_space_members WHERE space_id = :space"), {"space": space_id}
    )
    await publish_change(session, members, "memory")


async def saved_by_run(
    session: AsyncSession, thread_id: str, run_ids: list[str]
) -> dict[str, list[dict[str, str]]]:
    """The entries this run added or replaced and that are still in memory."""
    if not run_ids:
        return {}
    rows = await session.execute(
        text("""SELECT v.source_run_id, d.id, d.path, d.content AS current_content,
                       v.content, prior.content AS previous_content
                 FROM ln_memory_document_revisions v
                 JOIN ln_memory_documents d ON d.id = v.document_id
                 JOIN ln_threads t ON t.id = :thread AND t.space_id = d.space_id
                 JOIN ln_runs r ON r.id = v.source_run_id AND r.thread_id = t.id
                     AND (d.scope = 'shared' OR d.agent_id = r.agent_id)
                 LEFT JOIN ln_memory_document_revisions prior ON prior.document_id = d.id
                     AND prior.version = v.version - 1
                 WHERE v.source_thread_id = t.id AND v.source_run_id = ANY(:runs)
                 ORDER BY v.created_at, d.id, v.version"""),
        dict(thread=thread_id, runs=run_ids),
    )
    found: dict[str, dict[tuple[str, str], dict[str, str]]] = {}
    for row in rows:
        old = set(entries_of(row.previous_content or ""))
        current = set(entries_of(row.current_content))
        for entry in entries_of(row.content):
            if entry not in old and entry in current:
                found.setdefault(row.source_run_id, {})[(row.id, entry)] = {
                    "key": row.path,
                    "text": without_stamp(entry),
                }
    return {run_id: list(entries.values()) for run_id, entries in found.items()}


class MemoryStore:
    async def read(
        self, session: AsyncSession, owner: MemoryOwner, path: str | None = None
    ) -> list[StoredDocument]:
        rows = await session.execute(
            text(f"""SELECT id, path, content, version, updated_at FROM ln_memory_documents
                WHERE {_OWNER} AND (CAST(:path AS varchar) IS NULL OR path = :path)
                ORDER BY updated_at DESC"""),
            {**_owner(owner), "path": path},
        )
        return [StoredDocument(**row) for row in rows.mappings()]

    async def commit(
        self,
        session: AsyncSession,
        owner: MemoryOwner,
        path: str,
        content: str,
        expected_version: int | None,
        *,
        source_run_id: str | None,
        source_thread_id: str | None,
    ) -> StoredDocument:
        row = (
            await session.execute(
                text(f"""SELECT id, version FROM ln_memory_documents
                    WHERE {_OWNER} AND path = :path FOR UPDATE"""),
                {**_owner(owner), "path": path},
            )
        ).one_or_none()
        if row is None:
            if expected_version not in (None, 0):
                raise MemoryRevisionConflict(path)
            document_id, version = str(uuid.uuid4()), 1
            try:
                async with session.begin_nested():
                    await session.execute(
                        text("""INSERT INTO ln_memory_documents
                            (id, space_id, scope, agent_id, path, content, version)
                            VALUES (:id, :space, :scope, :agent, :path, :content, 1)"""),
                        {**_owner(owner), "id": document_id, "path": path, "content": content},
                    )
            except IntegrityError as error:
                raise MemoryRevisionConflict(path) from error
        else:
            if expected_version is not None and expected_version != row.version:
                raise MemoryRevisionConflict(path)
            document_id, version = row.id, row.version + 1
            await session.execute(
                text("""UPDATE ln_memory_documents
                    SET content = :content, version = :version, updated_at = now()
                    WHERE id = :id"""),
                {"id": document_id, "content": content, "version": version},
            )
        await session.execute(
            text("""INSERT INTO ln_memory_document_revisions
                (id, document_id, version, content, source_run_id, source_thread_id)
                VALUES (:id, :document, :version, :content, :run, :thread)"""),
            {
                "id": str(uuid.uuid4()),
                "document": document_id,
                "version": version,
                "content": content,
                "run": source_run_id,
                "thread": source_thread_id,
            },
        )
        await _changed(session, owner.space_id)
        updated_at = await session.scalar(
            text("SELECT updated_at FROM ln_memory_documents WHERE id = :id"), {"id": document_id}
        )
        assert updated_at is not None
        return StoredDocument(document_id, path, content, version, updated_at)

    async def remove(self, session: AsyncSession, owner: MemoryOwner, path: str) -> bool:
        if not is_deletable(path):
            raise ValueError(MEMORY_INDEX_PATH)
        removed = await session.execute(
            text(f"DELETE FROM ln_memory_documents WHERE {_OWNER} AND path = :path RETURNING id"),
            {**_owner(owner), "path": path},
        )
        if removed.first() is None:
            return False
        await _changed(session, owner.space_id)
        return True


__all__ = ["MemoryOwner", "MemoryRevisionConflict", "MemoryStore", "Scope", "StoredDocument"]
