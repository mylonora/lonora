"""The page store (09 §9.4.7): pages, their versions, and the owner's list, rename, pin,
visibility and removal. Every write tells the owner and the page's grantees that pages
changed; a reader who may not see a page is told it does not exist."""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from lonora_bus.v2_events import publish_change
from lonora_contracts.pages import (
    PAGE_ICON_COLORS,
    PAGE_LIST_DEFAULT_LIMIT,
    PAGE_LIST_MAX_LIMIT,
    PAGE_TITLE_MAX_LENGTH,
    PageVisibility,
)
from lonora_core.user_error import LonoraError
from lonora_db.client import Database
from lonora_security.secrets import SecretBox
from sqlalchemy import RowMapping, bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.types import Text

from ..computer.homes import AgentHomeStore
from .shares import clear_share, open_share, set_share


class PageNotFound(LonoraError):
    def __init__(self) -> None:
        super().__init__("page_not_found", 404)


class PageVersionConflict(LonoraError):
    def __init__(self, current: int) -> None:
        super().__init__("page_version_conflict", 409)
        self.current = current


@dataclass(frozen=True)
class Page:
    id: str
    space_id: str
    user_id: str
    agent_id: str | None
    group_id: str | None
    title: str
    icon: str | None
    icon_color: str | None
    visibility: PageVisibility
    pinned_at: datetime | None
    current_version: int
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class PageVersion:
    version: int
    title: str
    source: str
    code: str
    images: Mapping[str, str]
    abilities: Sequence[str]


@dataclass(frozen=True)
class PageView:
    page: Page
    version: PageVersion
    # The reader's own access: the owner, or a grantee who sees versions from first_version.
    owner: bool
    first_version: int


PAGE_COLUMNS = """p.id, p.space_id, p.user_id, p.agent_id, p.group_id, p.title, p.icon,
    p.icon_color, p.visibility, p.pinned_at, p.current_version, p.created_at, p.updated_at"""


def _page(row: RowMapping) -> Page:
    return Page(**{name: row[name] for name in Page.__dataclass_fields__})


def _title(title: str) -> str:
    cleaned = " ".join(title.split())
    if not cleaned or len(cleaned) > PAGE_TITLE_MAX_LENGTH:
        raise LonoraError("page_title_invalid", 400)
    return cleaned


def _color(color: str | None) -> str | None:
    if color is not None and color not in PAGE_ICON_COLORS:
        raise LonoraError("page_icon_color_invalid", 400)
    return color


async def lock_page(session: AsyncSession, page_id: str) -> Page:
    """The page row, locked for the rest of the transaction."""
    row = (
        (
            await session.execute(
                text(f"SELECT {PAGE_COLUMNS} FROM ln_pages p WHERE p.id = :id FOR UPDATE"),
                {"id": page_id},
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        raise PageNotFound()
    return _page(row)


async def readers(session: AsyncSession, page_id: str) -> list[str]:
    """The owner and every bound grantee: who hears that the page changed."""
    rows = await session.execute(
        text("""SELECT user_id FROM ln_pages WHERE id = :id
            UNION SELECT user_id FROM ln_page_grants WHERE page_id = :id AND user_id IS NOT NULL"""),
        {"id": page_id},
    )
    return [user_id for (user_id,) in rows]


_VERSION = text("""INSERT INTO ln_page_versions (id, page_id, version, title, source, code,
        images, abilities, run_id)
    VALUES (:id, :page, :version, :title, :source, :code, :images, :abilities, :run)""").bindparams(
    bindparam("images", type_=JSONB), bindparam("abilities", type_=ARRAY(Text))
)


@dataclass(frozen=True)
class PageContent:
    title: str
    source: str
    code: str
    images: Mapping[str, str] = field(default_factory=dict[str, str])
    abilities: Sequence[str] = ()
    icon: str | None = None
    icon_color: str | None = None


async def insert_page(
    session: AsyncSession,
    *,
    page_id: str,
    space_id: str,
    user_id: str,
    agent_id: str | None,
    group_id: str | None,
    content: PageContent,
) -> None:
    """A new page row; its first version follows with `insert_version`."""
    await session.execute(
        text("""INSERT INTO ln_pages (id, space_id, user_id, agent_id, group_id, title, icon,
                icon_color)
            VALUES (:id, :space, :user, :agent, :group, :title, :icon, :color)"""),
        {
            "id": page_id,
            "space": space_id,
            "user": user_id,
            "agent": agent_id,
            "group": group_id,
            "title": _title(content.title),
            "icon": content.icon,
            "color": _color(content.icon_color),
        },
    )


async def insert_version(
    session: AsyncSession,
    page_id: str,
    version: int,
    content: PageContent,
    run_id: str | None = None,
) -> None:
    """Writes `version` and makes it the page's current one, then tells its readers."""
    title = _title(content.title)
    await session.execute(
        _VERSION,
        {
            "id": str(uuid.uuid4()),
            "page": page_id,
            "version": version,
            "title": title,
            "source": content.source,
            "code": content.code,
            "images": dict(content.images),
            "abilities": list(content.abilities),
            "run": run_id,
        },
    )
    await session.execute(
        text("""UPDATE ln_pages SET current_version = :version, title = :title,
            icon = COALESCE(:icon, icon), icon_color = COALESCE(:color, icon_color),
            updated_at = now() WHERE id = :id"""),
        {
            "id": page_id,
            "version": version,
            "title": title,
            "icon": content.icon,
            "color": _color(content.icon_color),
        },
    )
    await publish_change(session, await readers(session, page_id), "pages")


async def run_page_blocks(
    session: AsyncSession, run_id: str, *, routine: bool
) -> list[dict[str, object]]:
    """One `page` block per page the run saved, at its last version; a routine's refresh of a
    page it did not create posts none."""
    rows = await session.execute(
        text("""SELECT DISTINCT ON (v.page_id) v.page_id, v.version, v.title
            FROM ln_page_versions v
            WHERE v.run_id = :run AND (NOT :routine OR EXISTS (
                SELECT 1 FROM ln_page_versions first WHERE first.page_id = v.page_id
                  AND first.version = 1 AND first.run_id = :run))
            ORDER BY v.page_id, v.version DESC"""),
        {"run": run_id, "routine": routine},
    )
    return [
        {"kind": "page", "page_id": page_id, "version": version, "title": title}
        for page_id, version, title in rows
    ]


class PageStore:
    def __init__(self, db: Database, box: SecretBox, objects: AgentHomeStore):
        self.db, self.box, self.objects = db, box, objects

    async def create(
        self,
        *,
        space_id: str,
        user_id: str,
        agent_id: str | None,
        group_id: str | None,
        content: PageContent,
        page_id: str | None = None,
    ) -> str:
        page_id = page_id or str(uuid.uuid4())
        async with self.db.sessions.begin() as session:
            await insert_page(
                session,
                page_id=page_id,
                space_id=space_id,
                user_id=user_id,
                agent_id=agent_id,
                group_id=group_id,
                content=content,
            )
            await insert_version(session, page_id, 1, content)
        return page_id

    async def add_version(self, page_id: str, expected_version: int, content: PageContent) -> int:
        """A new current version when the page is still at `expected_version`."""
        async with self.db.sessions.begin() as session:
            page = await lock_page(session, page_id)
            if page.current_version != expected_version:
                raise PageVersionConflict(page.current_version)
            await insert_version(session, page_id, page.current_version + 1, content)
        return page.current_version + 1

    async def list(
        self,
        user_id: str,
        *,
        limit: int = PAGE_LIST_DEFAULT_LIMIT,
        cursor: str | None = None,
        agent_id: str | None = None,
        group_id: str | None = None,
    ) -> tuple[list[Page], str | None]:
        """The user's own pages, optionally one agent's or group's: pinned first, then newest."""
        limit = max(1, min(limit, PAGE_LIST_MAX_LIMIT))
        offset = int(cursor) if cursor and cursor.isdigit() else 0
        async with self.db.sessions() as session:
            rows = (
                (
                    await session.execute(
                        text(f"""SELECT {PAGE_COLUMNS} FROM ln_pages p WHERE p.user_id = :user
                            AND (CAST(:agent AS text) IS NULL OR p.agent_id = :agent)
                            AND (CAST(:group AS text) IS NULL OR p.group_id = :group)
                            ORDER BY p.pinned_at DESC NULLS LAST, p.updated_at DESC, p.id
                            LIMIT :limit OFFSET :offset"""),
                        {
                            "user": user_id,
                            "agent": agent_id,
                            "group": group_id,
                            "limit": limit + 1,
                            "offset": offset,
                        },
                    )
                )
                .mappings()
                .all()
            )
        pages = [_page(row) for row in rows[:limit]]
        return pages, str(offset + limit) if len(rows) > limit else None

    async def view(self, page_id: str, user_id: str, version: int | None = None) -> PageView:
        """A version the reader may see: any for the owner, a grantee's from their first."""
        async with self.db.sessions() as session:
            row = (
                (
                    await session.execute(
                        text(f"""SELECT {PAGE_COLUMNS}, g.first_version FROM ln_pages p
                            LEFT JOIN ln_page_grants g ON g.page_id = p.id AND g.user_id = :user
                            WHERE p.id = :id AND (p.user_id = :user OR (
                                g.id IS NOT NULL AND p.visibility IN ('people','link')))"""),
                        {"id": page_id, "user": user_id},
                    )
                )
                .mappings()
                .first()
            )
            if row is None:
                raise PageNotFound()
            page = _page(row)
            owner = page.user_id == user_id
            first = 1 if owner else int(row["first_version"])
            wanted = version or page.current_version
            if wanted < first or wanted > page.current_version:
                raise PageNotFound()
            found = (
                (
                    await session.execute(
                        text("""SELECT version, title, source, code, images, abilities
                            FROM ln_page_versions WHERE page_id = :id AND version = :version"""),
                        {"id": page_id, "version": wanted},
                    )
                )
                .mappings()
                .one()
            )
        return PageView(
            page,
            PageVersion(
                found["version"],
                found["title"],
                found["source"],
                found["code"],
                dict(found["images"] or {}),
                list(found["abilities"]),
            ),
            owner,
            first,
        )

    async def _owned(self, session: AsyncSession, page_id: str, user_id: str) -> Page:
        page = await lock_page(session, page_id)
        if page.user_id != user_id:
            raise PageNotFound()
        return page

    async def rename(self, page_id: str, user_id: str, title: str) -> None:
        async with self.db.sessions.begin() as session:
            await self._owned(session, page_id, user_id)
            await session.execute(
                text("UPDATE ln_pages SET title = :title, updated_at = now() WHERE id = :id"),
                {"id": page_id, "title": _title(title)},
            )
            await publish_change(session, await readers(session, page_id), "pages")

    async def pin(self, page_id: str, user_id: str, pinned: bool) -> None:
        async with self.db.sessions.begin() as session:
            await self._owned(session, page_id, user_id)
            await session.execute(
                text("""UPDATE ln_pages SET pinned_at = CASE WHEN :pinned
                    THEN COALESCE(pinned_at, now()) END WHERE id = :id"""),
                {"id": page_id, "pinned": pinned},
            )
            await publish_change(session, [user_id], "pages")

    async def set_visibility(
        self, page_id: str, user_id: str, visibility: PageVisibility
    ) -> str | None:
        """Swaps the share token in one transaction; returns the new link token, if any."""
        async with self.db.sessions.begin() as session:
            page = await self._owned(session, page_id, user_id)
            token = await set_share(session, self.box, page.id, page.space_id, visibility)
            await publish_change(session, await readers(session, page_id), "pages")
        return token

    async def share_token(self, page_id: str, user_id: str) -> str | None:
        """The owner's current link token, to copy the link again."""
        async with self.db.sessions() as session:
            secret_id = await session.scalar(
                text("""SELECT share_secret_id FROM ln_pages
                    WHERE id = :id AND user_id = :user AND visibility = 'link'"""),
                {"id": page_id, "user": user_id},
            )
            return None if secret_id is None else await open_share(session, self.box, secret_id)

    async def remove(self, page_id: str, user_id: str) -> None:
        """Only the owner removes a page: its rows, its link secret and its pictures."""
        async with self.db.sessions.begin() as session:
            await self._owned(session, page_id, user_id)
            told = await readers(session, page_id)
            keys = list(
                await session.scalars(
                    text("SELECT storage_key FROM ln_page_images WHERE page_id = :id"),
                    {"id": page_id},
                )
            )
            await clear_share(session, page_id)
            await session.execute(text("DELETE FROM ln_pages WHERE id = :id"), {"id": page_id})
            await publish_change(session, told, "pages")
        for key in keys:
            await self.objects.delete(key)
