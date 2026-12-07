# Derived from Rakazo (Apache-2.0): apps/api/src/content/page-collaboration.ts
# Derived from Rakazo (Apache-2.0): apps/api/src/content/page-revisions.ts
# Derived from Rakazo (Apache-2.0): packages/runtime/src/pages/page-revision.ts
"""Grants, comments and revisions (09 §9.4.6). People see a shared page by grant; anyone who
reads a version may comment on a section; the owner, or a grantee, may ask the page's agent to
revise from a comment, and the owner publishes the draft as a new version. A comment alone
never starts a run; the revision is one metered model call with no tools."""

import asyncio
import hashlib
import re
import uuid
from collections.abc import Mapping
from contextlib import aclosing
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from lonora_bus.v2_events import publish_change
from lonora_contracts.agent_runtime import DoneEvent
from lonora_contracts.pages import IMAGE_REFERENCE
from lonora_core.user_error import LonoraError
from lonora_db.client import Database
from lonora_security.secrets import SecretBox, SecretScan
from sqlalchemy import RowMapping, bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.types import Text

from ..models.billing.hold import current_billing_hold, dev_unmetered
from ..models.config import load_current_config
from ..models.credits.meter import CreditMeter
from ..models.errors import ModelNotConfigured
from ..models.resolution import role_model
from ..prompts.page_revision_prompt import PAGE_REVISION_INSTRUCTIONS, page_revision_prompt
from ..runs.jobs import enqueue_job
from ..runtime.port import AgentRunRequest, AgentRuntime, with_runtime_cleanup
from ..tools.secrets import secret_values
from .checker import PageChecker, PageCheckerUnavailable
from .store import Page, PageContent, PageNotFound, PageView, insert_version, lock_page, readers

MAX_GRANTS = 50
COMMENTS_PER_HOUR = 30
OWNER_REVISIONS_PER_DAY = 10
SHARED_REVISIONS_PER_DAY = 5
REVIEWER_REVISIONS_PER_DAY = 3
MODEL_TIMEOUT_S = 90
MAX_DRAFT_ATTEMPTS = 3
PENDING_LIMIT = timedelta(minutes=30)
PAGE_REVISE_JOB = "page.revise"
_FENCE = re.compile(r"^\s*```[a-zA-Z]*\n(.*?)\n?```\s*$", re.DOTALL)
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


async def owned_page(session: AsyncSession, page_id: str, user_id: str) -> Page:
    page = await lock_page(session, page_id)
    if page.user_id != user_id:
        raise PageNotFound()
    return page


# Grants


async def page_grants(session: AsyncSession, page_id: str) -> list[dict[str, Any]]:
    rows = await session.execute(
        text("""SELECT id, recipient_email, bound, first_version FROM ln_page_grants
            WHERE page_id = :page ORDER BY recipient_email"""),
        {"page": page_id},
    )
    return [
        {"id": id_, "email": email, "bound": bound, "first_version": first}
        for id_, email, bound, first in rows
    ]


async def grant_page(session: AsyncSession, page: Page, email: str) -> dict[str, Any]:
    """Shares the page with a person of this installation, from its current version."""
    address = email.strip().lower()
    if not _EMAIL.match(address) or len(address) > 254:
        raise LonoraError("page_grant_email_invalid", 400)
    user_id = await session.scalar(
        text("SELECT id FROM ln_users WHERE lower(email) = :email"), {"email": address}
    )
    if user_id is None:
        raise LonoraError("page_grant_unknown_person", 404)
    if user_id == page.user_id:
        raise LonoraError("page_grant_self", 400)
    count = await session.scalar(
        text("SELECT count(*) FROM ln_page_grants WHERE page_id = :page"), {"page": page.id}
    )
    if (count or 0) >= MAX_GRANTS:
        raise LonoraError("page_grant_limit", 409)
    grant_id = await session.scalar(
        text("""INSERT INTO ln_page_grants (id, page_id, recipient_email, user_id, first_version)
            VALUES (:id, :page, :email, :user, :first)
            ON CONFLICT (page_id, recipient_email) DO UPDATE SET user_id = EXCLUDED.user_id
            RETURNING id"""),
        dict(
            id=str(uuid.uuid4()),
            page=page.id,
            email=address,
            user=user_id,
            first=page.current_version,
        ),
    )
    await publish_change(session, await readers(session, page.id), "pages")
    return {"id": grant_id, "email": address}


async def revoke_grant(session: AsyncSession, page_id: str, grant_id: str) -> None:
    told = await readers(session, page_id)
    removed = await session.scalar(
        text("DELETE FROM ln_page_grants WHERE id = :id AND page_id = :page RETURNING id"),
        {"id": grant_id, "page": page_id},
    )
    if removed is None:
        raise PageNotFound()
    await publish_change(session, told, "pages")


async def bind_grant(session: AsyncSession, page_id: str, user_id: str) -> None:
    """The grantee's first open."""
    await session.execute(
        text("""UPDATE ln_page_grants SET bound = true
            WHERE page_id = :page AND user_id = :user AND NOT bound"""),
        {"page": page_id, "user": user_id},
    )


# Comments


def _comment(row: RowMapping) -> dict[str, Any]:
    return {
        "id": row["id"],
        "author_id": row["author_id"],
        "version": row["version"],
        "section": row["section"],
        "section_occurrence": row["section_occurrence"],
        "body": row["body"],
        "created_at": row["created_at"].isoformat(),
        "resolved_at": row["resolved_at"].isoformat() if row["resolved_at"] else None,
    }


_COMMENT_COLUMNS = (
    "id, page_id, author_id, version, section, section_occurrence, body, created_at, resolved_at"
)


async def page_comments(
    session: AsyncSession, view: PageView, user_id: str
) -> list[dict[str, Any]]:
    """The comments on the versions this reader may see, each with its newest revision request
    this reader may follow (all of them for the owner, their own for a reviewer)."""
    rows = await session.execute(
        text("""SELECT c.id, c.author_id, c.version, c.section, c.section_occurrence, c.body,
                c.created_at, c.resolved_at, r.id AS revision_id, r.status AS revision_status
            FROM ln_page_comments c
            LEFT JOIN LATERAL (SELECT id, status FROM ln_page_revision_requests
                WHERE comment_id = c.id AND (:owner OR requester_id = :user)
                ORDER BY created_at DESC, id LIMIT 1) r ON true
            WHERE c.page_id = :page AND c.version >= :first ORDER BY c.created_at, c.id"""),
        {"page": view.page.id, "first": view.first_version, "owner": view.owner, "user": user_id},
    )
    return [
        {
            **_comment(row),
            "revision": {"id": row["revision_id"], "status": row["revision_status"]}
            if row["revision_id"]
            else None,
        }
        for row in rows.mappings()
    ]


async def add_comment(
    session: AsyncSession,
    view: PageView,
    user_id: str,
    *,
    version: int,
    section: str,
    occurrence: int | None,
    body: str,
    submission_id: str,
) -> dict[str, Any]:
    """The comment; sending the same submission again returns the first one."""
    if not view.first_version <= version <= view.page.current_version:
        raise PageNotFound()
    comment_id = hashlib.sha256(f"{view.page.id}\n{user_id}\n{submission_id}".encode()).hexdigest()
    found = (
        (
            await session.execute(
                text(f"SELECT {_COMMENT_COLUMNS} FROM ln_page_comments WHERE id = :id"),
                {"id": comment_id},
            )
        )
        .mappings()
        .first()
    )
    if found is not None:
        return _comment(found)
    recent = await session.scalar(
        text("""SELECT count(*) FROM ln_page_comments
            WHERE author_id = :user AND created_at > now() - interval '1 hour'"""),
        {"user": user_id},
    )
    if (recent or 0) >= COMMENTS_PER_HOUR:
        raise LonoraError("rate_limited", 429)
    row = (
        (
            await session.execute(
                text(f"""INSERT INTO ln_page_comments
                (id, page_id, author_id, version, section, section_occurrence, body)
                VALUES (:id, :page, :user, :version, :section, :occurrence, :body)
                RETURNING {_COMMENT_COLUMNS}"""),
                dict(
                    id=comment_id,
                    page=view.page.id,
                    user=user_id,
                    version=version,
                    section=section,
                    occurrence=occurrence,
                    body=body,
                ),
            )
        )
        .mappings()
        .one()
    )
    await publish_change(session, await readers(session, view.page.id), "pages")
    return _comment(row)


async def resolve_comment(session: AsyncSession, comment_id: str, owner_id: str) -> None:
    page_id = await session.scalar(
        text("SELECT page_id FROM ln_page_comments WHERE id = :id"), {"id": comment_id}
    )
    if page_id is None:
        raise PageNotFound()
    await owned_page(session, page_id, owner_id)
    await session.execute(
        text("""UPDATE ln_page_comments SET resolved_at = now()
            WHERE id = :id AND resolved_at IS NULL"""),
        {"id": comment_id},
    )
    await publish_change(session, await readers(session, page_id), "pages")


# Revisions


@dataclass(frozen=True)
class _Request:
    id: str
    status: str
    requester_id: str
    comment_id: str
    page_id: str
    version: int
    section: str
    occurrence: int | None
    body: str
    expired: bool


async def _request(session: AsyncSession, revision_id: str) -> _Request | None:
    row = (
        await session.execute(
            text("""SELECT r.id, r.status, r.requester_id, r.comment_id, c.page_id, c.version,
                    c.section, c.section_occurrence, c.body,
                    r.created_at < now() - CAST(:limit AS interval) AS expired
                FROM ln_page_revision_requests r JOIN ln_page_comments c ON c.id = r.comment_id
                WHERE r.id = :id FOR UPDATE OF r"""),
            {"id": revision_id, "limit": PENDING_LIMIT},
        )
    ).first()
    return (
        _Request(
            row.id,
            row.status,
            row.requester_id,
            row.comment_id,
            row.page_id,
            row.version,
            row.section,
            row.section_occurrence,
            row.body,
            row.expired,
        )
        if row
        else None
    )


async def ask_revision(session: AsyncSession, comment_id: str, user_id: str) -> str:
    """Asks the page's agent to revise from the comment; the job starts at once."""
    found = (
        await session.execute(
            text("""SELECT c.page_id, c.version, c.resolved_at, g.id AS grant_id,
                    g.first_version FROM ln_page_comments c
                LEFT JOIN ln_page_grants g ON g.page_id = c.page_id AND g.user_id = :user
                WHERE c.id = :id"""),
            {"id": comment_id, "user": user_id},
        )
    ).first()
    if found is None:
        raise PageNotFound()
    page = await lock_page(session, found.page_id)
    owner = page.user_id == user_id
    if not owner and (
        found.grant_id is None
        or page.visibility not in ("people", "link")
        or found.first_version > found.version
    ):
        raise PageNotFound()
    active = page.agent_id is not None and await session.scalar(
        text("SELECT 1 FROM ln_agents WHERE id = :agent AND space_id = :space AND NOT paused"),
        {"agent": page.agent_id, "space": page.space_id},
    )
    if found.resolved_at is not None or found.version != page.current_version or not active:
        raise LonoraError("page_revision_unavailable", 409)
    if await current_billing_hold(session) is not None:
        raise LonoraError("billing_hold", 409)
    counts = (
        await session.execute(
            text("""SELECT count(*) FILTER (WHERE r.requester_id = :owner) AS owner,
                    count(*) FILTER (WHERE r.requester_id <> :owner) AS shared,
                    count(*) FILTER (WHERE r.requester_id = :user) AS mine
                FROM ln_page_revision_requests r JOIN ln_page_comments c ON c.id = r.comment_id
                WHERE c.page_id = :page AND r.created_at > now() - interval '1 day'"""),
            {"owner": page.user_id, "user": user_id, "page": page.id},
        )
    ).one()
    if (owner and counts.owner >= OWNER_REVISIONS_PER_DAY) or (
        not owner
        and (counts.shared >= SHARED_REVISIONS_PER_DAY or counts.mine >= REVIEWER_REVISIONS_PER_DAY)
    ):
        raise LonoraError("rate_limited", 429)
    revision_id = str(uuid.uuid4())
    await session.execute(
        text("""INSERT INTO ln_page_revision_requests
            (id, comment_id, requester_id, consent_space_id, grant_id)
            VALUES (:id, :comment, :user, :space, :grant)"""),
        dict(
            id=revision_id,
            comment=comment_id,
            user=user_id,
            space=page.space_id,
            grant=None if owner else found.grant_id,
        ),
    )
    await enqueue_job(
        session, f"page-revise:{revision_id}", PAGE_REVISE_JOB, {"revision_id": revision_id}
    )
    return revision_id


async def page_revision(session: AsyncSession, revision_id: str, user_id: str) -> dict[str, Any]:
    """The request as its requester or the page's owner sees it; the draft is the owner's."""
    row = (
        await session.execute(
            text("""SELECT r.id, r.status, r.comment_id, r.requester_id, r.draft_source,
                    r.result_version, p.user_id AS owner_id
                FROM ln_page_revision_requests r JOIN ln_page_comments c ON c.id = r.comment_id
                JOIN ln_pages p ON p.id = c.page_id WHERE r.id = :id"""),
            {"id": revision_id},
        )
    ).first()
    if row is None or user_id not in (row.requester_id, row.owner_id):
        raise PageNotFound()
    return {
        "id": row.id,
        "status": row.status,
        "comment_id": row.comment_id,
        "draft_source": row.draft_source if user_id == row.owner_id else None,
        "result_version": row.result_version,
    }


_PUBLISHED = text("""UPDATE ln_page_revision_requests SET status = 'published',
        result_version = :version WHERE id = :id""")


async def publish_revision(session: AsyncSession, revision_id: str, owner_id: str) -> int:
    """The owner makes a ready draft the page's new version and resolves its comment."""
    request = await _request(session, revision_id)
    if request is None:
        raise PageNotFound()
    page = await owned_page(session, request.page_id, owner_id)
    draft = (
        await session.execute(
            text("""SELECT r.draft_source, r.draft_code, r.draft_abilities, v.images
                FROM ln_page_revision_requests r JOIN ln_page_versions v
                  ON v.page_id = :page AND v.version = :current
                WHERE r.id = :id"""),
            {"id": revision_id, "page": page.id, "current": page.current_version},
        )
    ).one()
    if request.status != "ready" or request.version != page.current_version:
        raise LonoraError("page_revision_unavailable", 409)
    current: dict[str, str] = dict(draft.images or {})
    shown = set(IMAGE_REFERENCE.findall(draft.draft_source))
    images = {name: digest for name, digest in current.items() if name in shown}
    version = page.current_version + 1
    await insert_version(
        session,
        page.id,
        version,
        PageContent(
            page.title,
            draft.draft_source,
            draft.draft_code,
            images=images,
            abilities=list(draft.draft_abilities or []),
        ),
    )
    await session.execute(_PUBLISHED, {"id": revision_id, "version": version})
    await session.execute(
        text("UPDATE ln_page_comments SET resolved_at = now() WHERE id = :id"),
        {"id": request.comment_id},
    )
    return version


def strip_fences(text_: str) -> str:
    match = _FENCE.match(text_)
    return (match.group(1) if match else text_).strip()


_SETTLE = text("""UPDATE ln_page_revision_requests SET status = :status,
        draft_source = :source, draft_code = :code, draft_abilities = :abilities
    WHERE id = :id AND status = 'pending'""").bindparams(bindparam("abilities", type_=ARRAY(Text)))


class PageReviser:
    """The `page.revise` job: one model call with no tools, then the page checker."""

    def __init__(
        self, db: Database, runtime: AgentRuntime, checker: PageChecker, box: SecretBox | None
    ) -> None:
        self.db, self.runtime, self.checker, self.box = db, runtime, checker, box

    async def __call__(self, payload: Mapping[str, Any]) -> None:
        revision_id = str(payload["revision_id"])
        async with self.db.sessions.begin() as session:
            request = await _request(session, revision_id)
            if request is None or request.status != "pending":
                return
            page = await lock_page(session, request.page_id)
            if request.expired or request.version != page.current_version:
                await self._settle(
                    session, revision_id, "failed" if request.expired else "cancelled"
                )
                return
            source = await session.scalar(
                text("SELECT source FROM ln_page_versions WHERE page_id = :p AND version = :v"),
                {"p": page.id, "v": page.current_version},
            )
            config = await load_current_config(session)
            if config is None:
                raise ModelNotConfigured
            _offering, model = role_model(config, "main")
        assert page.agent_id is not None
        secrets = (
            await secret_values(self.db, self.box, page.space_id, page.agent_id) if self.box else {}
        )
        scan = SecretScan(secrets)
        request_ = AgentRunRequest(
            space_id=page.space_id,
            agent_id=page.agent_id,
            thread_id=f"page-revision:{revision_id}",
            run_id=revision_id,
            usage_operation_kind="answer",
            prompt=page_revision_prompt(
                str(source), request.section, request.occurrence, request.body
            ),
            instructions=PAGE_REVISION_INSTRUCTIONS,
            context_strategy="current",
            model=model,
            call_observer=CreditMeter(
                self.db,
                page.space_id,
                request.requester_id,
                page.agent_id,
                metered=not dev_unmetered(),
            ),
        )
        for _ in range(MAX_DRAFT_ATTEMPTS):
            draft = strip_fences(await self._draft(request_))
            if not draft or scan.spans(draft):
                continue
            try:
                check = await self.checker.check(draft)
            except PageCheckerUnavailable:
                continue
            if check.code is None or any(p.severity == "error" for p in check.problems):
                continue
            async with self.db.sessions.begin() as session:
                await self._settle(
                    session, revision_id, "ready", draft, check.code, list(check.abilities)
                )
            return
        async with self.db.sessions.begin() as session:
            await self._settle(session, revision_id, "failed")

    async def _draft(self, request: AgentRunRequest) -> str:
        cancel = asyncio.Event()
        result = ""
        async with (
            asyncio.timeout(MODEL_TIMEOUT_S),
            aclosing(
                with_runtime_cleanup(self.runtime.run(request, signal=cancel), cancel)
            ) as events,
        ):
            async for event in events:
                if isinstance(event, DoneEvent):
                    result = event.text or ""
        return result

    async def _settle(
        self,
        session: AsyncSession,
        revision_id: str,
        status: str,
        source: str | None = None,
        code: str | None = None,
        abilities: list[str] | None = None,
    ) -> None:
        await session.execute(
            _SETTLE,
            dict(id=revision_id, status=status, source=source, code=code, abilities=abilities),
        )
        owner = await session.scalar(
            text("""SELECT p.user_id FROM ln_page_revision_requests r
                JOIN ln_page_comments c ON c.id = r.comment_id JOIN ln_pages p ON p.id = c.page_id
                WHERE r.id = :id"""),
            {"id": revision_id},
        )
        await publish_change(session, [owner] if owner else [], "pages")
