"""Prove the page store on PostgreSQL (09 §9.4): versions with compare-and-swap, the owner's
list order, grantee reads from their first version, the link token swap with its sealed
secret, pictures stored once, reader state, and removal of every row, secret and picture."""

import asyncio
import io
import tempfile
from collections.abc import Awaitable
from pathlib import Path

from check_streaming import test_settings
from cryptography.fernet import Fernet
from lonora_agent.computer.homes import LocalAgentHomeStore
from lonora_agent.pages.images import page_image, store_image
from lonora_agent.pages.reader_state import page_state, save_page_state
from lonora_agent.pages.shares import shared_page_id
from lonora_agent.pages.store import (
    PageContent,
    PageNotFound,
    PageStore,
    PageVersionConflict,
)
from lonora_contracts.pages import SHARE_TOKEN_RE
from lonora_db.client import Database
from lonora_security.secrets import SecretBox
from PIL import Image
from sqlalchemy import text

OWNER, READER, STRANGER, SPACE = "pages-owner", "pages-reader", "pages-stranger", "pages-space"


async def seed(db: Database) -> None:
    async with db.sessions.begin() as session:
        await session.execute(
            text("""INSERT INTO ln_owners (id, singleton, email, password_hash, created_at)
                VALUES ('pages-install', 1, 'install@example.test', 'fixture', now())""")
        )
        for user in (OWNER, READER, STRANGER):
            await session.execute(
                text("""INSERT INTO ln_users (id, email, name, created_at)
                    VALUES (:id, :email, 'Fixture', now())"""),
                {"id": user, "email": f"{user}@example.test"},
            )
        await session.execute(
            text("""INSERT INTO ln_spaces (id, name, kind, owner_user_id, created_at)
                VALUES (:id, 'Fixture', 'personal', :owner, now())"""),
            {"id": SPACE, "owner": OWNER},
        )


async def expect_missing(call: Awaitable[object]) -> None:
    try:
        await call
    except PageNotFound:
        return
    raise AssertionError("expected page_not_found")


async def count(db: Database, sql: str, **values: str) -> int:
    async with db.sessions() as session:
        return int(await session.scalar(text(sql), values) or 0)


def picture() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (3200, 800), "teal").save(out, "PNG")
    return out.getvalue()


async def main() -> None:
    db = Database.connect(test_settings().database_url)
    try:
        await seed(db)
        with tempfile.TemporaryDirectory() as folder:
            objects = LocalAgentHomeStore(Path(folder))
            store = PageStore(db, SecretBox(Fernet.generate_key().decode()), objects)

            async def made(title: str, source: str) -> str:
                return await store.create(
                    space_id=SPACE,
                    user_id=OWNER,
                    agent_id=None,
                    group_id=None,
                    content=PageContent(title, source, ""),
                )

            first = await made("  First  page ", "<p>1</p>")
            second = await made("Second", "<p>2</p>")
            pages, cursor = await store.list(OWNER)
            assert [p.id for p in pages] == [second, first] and cursor is None
            assert pages[1].title == "First page"
            await store.pin(first, OWNER, True)
            pages, _ = await store.list(OWNER, limit=1)
            assert [p.id for p in pages] == [first]
            assert (await store.list(OWNER, agent_id="no-such-agent"))[0] == []
            assert (await store.list(OWNER, group_id="no-such-group"))[0] == []

            try:
                await store.add_version(first, 2, PageContent("x", "", ""))
                raise AssertionError("a stale version must conflict")
            except PageVersionConflict as conflict:
                assert conflict.current == 1
            version = await store.add_version(
                first, 1, PageContent("First, again", "<p>v2</p>", "")
            )
            assert version == 2

            await expect_missing(store.view(first, STRANGER))
            await expect_missing(store.rename(first, READER, "Taken"))
            async with db.sessions.begin() as session:
                await session.execute(
                    text("""INSERT INTO ln_page_grants (id, page_id, recipient_email, user_id,
                            bound, first_version)
                        VALUES ('grant-1', :page, 'reader@example.test', :user, true, 2)"""),
                    {"page": first, "user": READER},
                )
            await expect_missing(store.view(first, READER))  # still private
            assert await store.set_visibility(first, OWNER, "people") is None
            seen = await store.view(first, READER)
            assert seen.version.source == "<p>v2</p>" and not seen.owner
            await expect_missing(store.view(first, READER, version=1))
            assert (await store.view(first, OWNER, version=1)).version.source == "<p>1</p>"

            token = await store.set_visibility(first, OWNER, "link")
            assert token is not None and SHARE_TOKEN_RE.match(token)
            assert await store.share_token(first, OWNER) == token
            async with db.sessions() as session:
                assert await shared_page_id(session, token) == first
            again = await store.set_visibility(first, OWNER, "link")
            assert again is not None and again != token
            async with db.sessions() as session:
                assert await shared_page_id(session, token) is None
                assert await shared_page_id(session, again) == first
            shares = "SELECT count(*) FROM ln_secrets WHERE kind = 'page_share'"
            assert await count(db, shares) == 1
            await store.set_visibility(first, OWNER, "private")
            assert await count(db, shares) == 0
            await store.set_visibility(first, OWNER, "link")

            async with db.sessions.begin() as session:
                digest = await store_image(session, objects, first, SPACE, page_image(picture()))
                assert digest == await store_image(
                    session, objects, first, SPACE, page_image(picture())
                )
                await save_page_state(session, first, READER, {"tab": "news", "seen": [1, 2]})
            async with db.sessions() as session:
                assert await page_state(session, first, READER) == {"tab": "news", "seen": [1, 2]}
            stored = Path(folder) / f"pages/{first}/{digest}.webp"
            with Image.open(stored) as image:
                assert image.format == "WEBP" and image.size == (1600, 400)
            images = "SELECT count(*) FROM ln_page_images WHERE page_id = :page"
            assert await count(db, images, page=first) == 1

            await expect_missing(store.remove(first, READER))
            await store.remove(first, OWNER)
            assert not stored.exists()
            assert await count(db, shares) == 0
            for table in ("ln_page_versions", "ln_page_images", "ln_page_grants"):
                rows = f"SELECT count(*) FROM {table} WHERE page_id = :page"
                assert await count(db, rows, page=first) == 0
            pages, _ = await store.list(OWNER)
            assert [p.id for p in pages] == [second]
        print(
            "PASS v2 pages: versions, list order, grantee reads, link token swap, pictures, "
            "reader state and removal"
        )
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
