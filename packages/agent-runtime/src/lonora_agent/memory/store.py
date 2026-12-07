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
