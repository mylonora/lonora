"""Page apps (09 §9.5.4): a page added to the home screen. The app holds an `lnpa_` token; an
app never opened within an hour of being added is removed."""

import hashlib
import secrets
import uuid
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from lonora_core.user_error import LonoraError
from lonora_db.client import Database
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..runs.jobs import enqueue_job
from .store import PageView

PAGE_APPS_MAX = 50
PAGE_APP_UNUSED_AFTER = timedelta(hours=1)
PAGE_APP_UNUSED_JOB = "page.app_unused"


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def install_page_app(
    session: AsyncSession, view: PageView, user_id: str, abilities: Sequence[str]
) -> tuple[str, str]:
    """The new app's id and token; it keeps the asked abilities the page's version has."""
    # One install at a time per person, so the count holds.
    await session.execute(
        text("SELECT 1 FROM ln_users WHERE id = :user FOR UPDATE"), {"user": user_id}
    )
    count = await session.scalar(
        text("SELECT count(*) FROM ln_page_apps WHERE user_id = :user"), {"user": user_id}
    )
    if (count or 0) >= PAGE_APPS_MAX:
        raise LonoraError("page_app_limit", 409)
    offered = set(view.version.abilities) - (set() if view.owner else {"ask"})
    kept = [ability for ability in dict.fromkeys(abilities) if ability in offered]
    app_id, token = str(uuid.uuid4()), "lnpa_" + secrets.token_urlsafe(32)
    await session.execute(
        text("""INSERT INTO ln_page_apps (id, page_id, user_id, space_id, token_hash, abilities)
            VALUES (:id, :page, :user, :space, :hash, :abilities)"""),
        dict(
            id=app_id,
            page=view.page.id,
            user=user_id,
            space=view.page.space_id,
            hash=_hash(token),
            abilities=kept,
        ),
    )
    await enqueue_job(
        session,
        f"page-app-unused:{app_id}",
        PAGE_APP_UNUSED_JOB,
        {"app_id": app_id},
        run_at=datetime.now(UTC) + PAGE_APP_UNUSED_AFTER,
    )
    return app_id, token


async def open_page_app(
    session: AsyncSession, token: str, page_id: str, user_id: str
) -> list[str] | None:
    """The app's abilities when the token is this person's app for this page; marks it used."""
    found = await session.scalar(
        text("""UPDATE ln_page_apps SET last_used_at = now()
            WHERE token_hash = :hash AND page_id = :page AND user_id = :user
            RETURNING abilities"""),
        {"hash": _hash(token), "page": page_id, "user": user_id},
    )
    return list(found) if found is not None else None


async def remove_page_app(session: AsyncSession, app_id: str, user_id: str) -> bool:
    removed = await session.scalar(
        text("DELETE FROM ln_page_apps WHERE id = :id AND user_id = :user RETURNING id"),
        {"id": app_id, "user": user_id},
    )
    return removed is not None


async def remove_unused_page_app(db: Database, payload: Mapping[str, Any]) -> None:
    """The `page.app_unused` job: an app that was never opened goes."""
    async with db.sessions.begin() as session:
        await session.execute(
            text("DELETE FROM ln_page_apps WHERE id = :id AND last_used_at IS NULL"),
            {"id": str(payload["app_id"])},
        )
