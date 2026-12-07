"""Pages (09 §9.4.5, §9.4.7): the owner's list and page, its settings, reader state, pictures
and asks, pages shared with the person, and the public link viewer."""

import base64
import hashlib
import os
import time
from collections import defaultdict, deque
from collections.abc import AsyncIterator
from functools import cache
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response, StreamingResponse
from lonora_agent.computer.homes import AgentHomeStore, home_store
from lonora_agent.models.billing.hold import current_billing_hold
from lonora_agent.pages.apps import install_page_app, open_page_app, remove_page_app
from lonora_agent.pages.ask import (
    ASK_BUSY,
    ASK_FAILED,
    ask_event,
    asked_run,
    busy_for_someone_else,
    follow_ask,
    page_chat,
    page_reply,
)
from lonora_agent.pages.images import read_image
from lonora_agent.pages.reader_state import page_state, save_page_state
from lonora_agent.pages.revisions import (
    add_comment,
    ask_revision,
    bind_grant,
    grant_page,
    owned_page,
    page_comments,
    page_grants,
    page_revision,
    publish_revision,
    resolve_comment,
    revoke_grant,
)
from lonora_agent.pages.shares import shared_page_id
from lonora_agent.pages.store import Page, PageNotFound, PageStore, PageView
from lonora_agent.pages.viewer import SANDBOXED_PAGE_CSP, page_viewer_document
from lonora_agent.runs.service import start_after_commit
from lonora_auth.identity import OwnerIdentity
from lonora_contracts.blocks import BILLING_NOTICE_TEXT
from lonora_contracts.domain import MessageCreate
from lonora_contracts.pages import (
    PAGE_ABILITIES,
    PAGE_APP_TOKEN_RE,
    PAGE_ASK_MAX_LENGTH,
    PAGE_COMMENT_MAX,
    PAGE_LIST_DEFAULT_LIMIT,
    PAGE_LIST_MAX_LIMIT,
    PAGE_SECTION_MAX,
    PAGE_SECTION_OCCURRENCE_MAX,
    PAGE_TITLE_MAX_LENGTH,
    SHARE_TOKEN_RE,
    PageVisibility,
    share_path,
)
from lonora_core.user_error import LonoraError
from lonora_db.messages import send_message
from lonora_security.secrets import SecretBox
from pydantic import BaseModel, Field
from sqlalchemy import text

from ..middleware.owner import base_runtime as runtime
from ..middleware.owner import require_owner
from ..v2_admission import admit_v2

router = APIRouter(tags=["pages"])
# The link viewer is served outside /api, at the address the share link names.
public_router = APIRouter(tags=["pages"])
PAGE_RUNTIME_SCRIPT = "/app/page-kit/page-runtime.js"
SHARED_READS_PER_MINUTE = 120
SHARED_IMAGE_READS_PER_MINUTE = 480
PUBLIC_HEADERS = {
    "Cache-Control": "no-store",
    "X-Robots-Tag": "noindex",
    "Referrer-Policy": "no-referrer",
}


class Rename(BaseModel):
    title: str = Field(min_length=1, max_length=PAGE_TITLE_MAX_LENGTH)


class Visibility(BaseModel):
    visibility: PageVisibility


class Pin(BaseModel):
    pinned: bool


class ReaderState(BaseModel):
    values: dict[str, Any]


class AppInstall(BaseModel):
    abilities: list[str] = Field(default_factory=list, max_length=len(PAGE_ABILITIES))


class Grant(BaseModel):
    email: str = Field(min_length=3, max_length=254)


class Comment(BaseModel):
    version: int = Field(ge=1)
    section: str = Field(min_length=1, max_length=PAGE_SECTION_MAX)
    section_occurrence: int | None = Field(default=None, ge=0, le=PAGE_SECTION_OCCURRENCE_MAX)
    body: str = Field(min_length=1, max_length=PAGE_COMMENT_MAX)
    submission_id: str = Field(min_length=8, max_length=100)


class Ask(BaseModel):
    text: str = Field(min_length=1, max_length=PAGE_ASK_MAX_LENGTH)
    client_nonce: str = Field(min_length=8, max_length=100)


@cache
def page_runtime() -> tuple[str, str]:
    """The page runtime and its ETag."""
    source = Path(os.environ.get("LONORA_PAGE_RUNTIME", PAGE_RUNTIME_SCRIPT)).read_text()
    return source, f'"page-runtime-{hashlib.sha256(source.encode()).hexdigest()[:22]}"'


@cache
def page_objects() -> AgentHomeStore:
    return home_store()


def pages(request: Request) -> PageStore:
    rt = runtime(request)
    return PageStore(
        rt.db, SecretBox(rt.settings.encryption_key.get_secret_value()), page_objects()
    )


class _Limiter:
    """A per-address count of public reads in the last minute."""

    def __init__(self) -> None:
        self.calls: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    def check(self, request: Request, bucket: str, limit: int) -> None:
        now = time.monotonic()
        queue = self.calls[(request.client.host if request.client else "unknown", bucket)]
        while queue and queue[0] < now - 60:
            queue.popleft()
        if len(queue) >= limit:
            raise LonoraError("rate_limited", 429)
        queue.append(now)
        if len(self.calls) > 10000:
            self.calls = defaultdict(
                deque,
                {key: value for key, value in self.calls.items() if value and value[-1] > now - 60},
            )


limiter = _Limiter()


def _summary(page: Page) -> dict[str, Any]:
    return {
        "id": page.id,
        "title": page.title,
        "icon": page.icon,
        "icon_color": page.icon_color,
        "visibility": page.visibility,
        "version": page.current_version,
        "pinned_at": page.pinned_at.isoformat() if page.pinned_at else None,
        "updated_at": page.updated_at.isoformat(),
    }


@router.get("/pages")
async def list_pages(
    request: Request,
    limit: int = Query(default=PAGE_LIST_DEFAULT_LIMIT, ge=1, le=PAGE_LIST_MAX_LIMIT),
    cursor: str | None = None,
    agent_id: str | None = None,
    group_id: str | None = None,
    owner: OwnerIdentity = Depends(require_owner),
) -> dict[str, Any]:
    found, next_cursor = await pages(request).list(
        owner.id, limit=limit, cursor=cursor, agent_id=agent_id, group_id=group_id
    )
    return {"pages": [_summary(page) for page in found], "next_cursor": next_cursor}


@router.get("/pages/shared")
async def shared_with_me(
    request: Request, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    """Pages shared with you: those where the person holds a grant."""
    async with runtime(request).db.sessions() as session:
        rows = (
            await session.execute(
                text("""SELECT p.id, p.title, p.icon, p.icon_color, p.current_version,
                        p.updated_at, u.name AS owner_name
                    FROM ln_page_grants g JOIN ln_pages p ON p.id = g.page_id
                    JOIN ln_users u ON u.id = p.user_id
                    WHERE g.user_id = :user AND p.visibility IN ('people','link')
                    ORDER BY p.updated_at DESC, p.id LIMIT :limit"""),
                {"user": owner.id, "limit": PAGE_LIST_MAX_LIMIT},
            )
        ).all()
    return {
        "pages": [
            {
                "id": row.id,
                "title": row.title,
                "icon": row.icon,
                "icon_color": row.icon_color,
                "version": row.current_version,
                "updated_at": row.updated_at.isoformat(),
                "owner_name": row.owner_name,
            }
            for row in rows
        ]
    }


@router.get("/pages/{page_id}")
async def get_page(
    request: Request,
    page_id: str,
    version: int | None = Query(default=None, ge=1),
    app_token: str | None = Header(default=None, alias="X-Lonora-Page-App"),
    owner: OwnerIdentity = Depends(require_owner),
) -> dict[str, Any]:
    store = pages(request)
    view = await store.view(page_id, owner.id, version)
    token = await store.share_token(page_id, owner.id) if view.owner else None
    async with runtime(request).db.sessions.begin() as session:
        state = await page_state(session, page_id, owner.id)
        if not view.owner:
            await bind_grant(session, page_id, owner.id)
        # Opened from the home screen: the app's abilities, and the app counts as used.
        app_abilities = (
            await open_page_app(session, app_token, page_id, owner.id)
            if app_token and PAGE_APP_TOKEN_RE.match(app_token)
            else None
        )
    return {
        **_summary(view.page),
        "version": view.version.version,
        "current_version": view.page.current_version,
        "first_version": view.first_version,
        "code": view.version.code,
        "images": dict(view.version.images),
        "abilities": list(view.version.abilities),
        "owner": view.owner,
        # The app joins the path with its server's address.
        "share_url": share_path(view.page.title, token) if token else None,
        "app_url": None,
        "reader_state": state,
        "app_abilities": app_abilities,
    }


@router.patch("/pages/{page_id}")
async def rename(
    request: Request, page_id: str, body: Rename, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    await pages(request).rename(page_id, owner.id, body.title)
    return {"ok": True}


@router.put("/pages/{page_id}/visibility")
async def set_visibility(
    request: Request, page_id: str, body: Visibility, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    store = pages(request)
    token = await store.set_visibility(page_id, owner.id, body.visibility)
    view = await store.view(page_id, owner.id)
    return {
        "visibility": body.visibility,
        "share_url": share_path(view.page.title, token) if token else None,
    }


@router.put("/pages/{page_id}/pin")
async def pin(
    request: Request, page_id: str, body: Pin, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    await pages(request).pin(page_id, owner.id, body.pinned)
    return {"ok": True}


@router.delete("/pages/{page_id}")
async def remove(
    request: Request, page_id: str, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    await pages(request).remove(page_id, owner.id)
    return {"ok": True}


@router.post("/pages/{page_id}/app")
async def add_app(
    request: Request, page_id: str, body: AppInstall, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    """Adds the page to the home screen; the token is shown once."""
    view = await pages(request).view(page_id, owner.id)
    async with runtime(request).db.sessions.begin() as session:
        app_id, token = await install_page_app(session, view, owner.id, body.abilities)
    return {"id": app_id, "token": token}


@router.delete("/pages/apps/{app_id}")
async def remove_app(
    request: Request, app_id: str, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    async with runtime(request).db.sessions.begin() as session:
        if not await remove_page_app(session, app_id, owner.id):
            raise PageNotFound()
    return {"ok": True}


@router.get("/pages/{page_id}/grants")
async def grants(
    request: Request, page_id: str, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    async with runtime(request).db.sessions.begin() as session:
        await owned_page(session, page_id, owner.id)
        return {"grants": await page_grants(session, page_id)}


@router.post("/pages/{page_id}/grants")
async def grant(
    request: Request, page_id: str, body: Grant, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    async with runtime(request).db.sessions.begin() as session:
        page = await owned_page(session, page_id, owner.id)
        return await grant_page(session, page, body.email)


@router.delete("/pages/{page_id}/grants/{grant_id}")
async def revoke(
    request: Request, page_id: str, grant_id: str, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    async with runtime(request).db.sessions.begin() as session:
        await owned_page(session, page_id, owner.id)
        await revoke_grant(session, page_id, grant_id)
    return {"ok": True}


@router.get("/pages/{page_id}/comments")
async def comments(
    request: Request, page_id: str, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    view = await pages(request).view(page_id, owner.id)
    async with runtime(request).db.sessions() as session:
        return {"comments": await page_comments(session, view, owner.id)}


@router.post("/pages/{page_id}/comments")
async def comment(
    request: Request, page_id: str, body: Comment, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    view = await pages(request).view(page_id, owner.id)
    async with runtime(request).db.sessions.begin() as session:
        return await add_comment(
            session,
            view,
            owner.id,
            version=body.version,
            section=body.section,
            occurrence=body.section_occurrence,
            body=body.body,
            submission_id=body.submission_id,
        )


@router.post("/pages/comments/{comment_id}/resolve")
async def resolve(
    request: Request, comment_id: str, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    async with runtime(request).db.sessions.begin() as session:
        await resolve_comment(session, comment_id, owner.id)
    return {"ok": True}


@router.post("/pages/comments/{comment_id}/revision")
async def revise(
    request: Request, comment_id: str, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    """Asks the page's agent for a draft; a billing hold refuses it."""
    async with runtime(request).db.sessions.begin() as session:
        return {"id": await ask_revision(session, comment_id, owner.id)}


@router.get("/pages/revisions/{revision_id}")
async def revision(
    request: Request, revision_id: str, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    async with runtime(request).db.sessions() as session:
        return await page_revision(session, revision_id, owner.id)


@router.post("/pages/revisions/{revision_id}/publish")
async def publish(
    request: Request, revision_id: str, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    async with runtime(request).db.sessions.begin() as session:
        return {"version": await publish_revision(session, revision_id, owner.id)}


@router.put("/pages/{page_id}/state")
async def save_state(
    request: Request, page_id: str, body: ReaderState, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    await pages(request).view(page_id, owner.id)
    async with runtime(request).db.sessions.begin() as session:
        kept = await save_page_state(session, page_id, owner.id, body.values)
    return {"values": kept}


def _image_response(data: bytes | None, headers: dict[str, str]) -> Response:
    if data is None:
        raise PageNotFound()
    return Response(data, media_type="image/webp", headers=headers)


@router.get("/pages/{page_id}/images/{digest}")
async def image(
    request: Request, page_id: str, digest: str, owner: OwnerIdentity = Depends(require_owner)
) -> Response:
    view = await pages(request).view(page_id, owner.id)
    async with runtime(request).db.sessions() as session:
        data = await read_image(session, page_objects(), view.page.id, digest)
    return _image_response(data, {"Cache-Control": "private, max-age=31536000, immutable"})


@router.post("/pages/{page_id}/ask")
async def ask(
    request: Request, page_id: str, body: Ask, owner: OwnerIdentity = Depends(require_owner)
) -> StreamingResponse:
    """Sends the page's question to its chat as the person, then follows the answer."""
    rt = runtime(request)
    view = await pages(request).view(page_id, owner.id)
    page = view.page
    if not view.owner or "ask" not in view.version.abilities:
        raise PageNotFound()
    nonce = "page-ask:" + hashlib.sha256(body.client_nonce.encode()).hexdigest()[:32]
    async with rt.db.sessions() as session:
        async with session.begin():
            thread_id = await page_chat(session, page)
            if thread_id is None or page.agent_id is None:
                raise LonoraError("page_has_no_chat", 409)
            if await busy_for_someone_else(session, thread_id, page.agent_id, owner.id):
                return _stream([ask_event("failed", text=ASK_BUSY)])
            hold = await current_billing_hold(session)
            message = MessageCreate(
                content=page_reply(page.id, page.title, body.text.strip()),
                client_nonce=nonce,
                mention_agent_ids=[page.agent_id] if page.group_id else [],
            )
            result = await send_message(session, owner.id, thread_id, message, admit=False)
            message_id = str(result["message"]["id"])
            started: list[str] = []
            if not result["deduplicated"]:
                started = await admit_v2(
                    session,
                    owner.id,
                    thread_id,
                    result,
                    hold,
                    agent_id=page.agent_id,
                    run_nonce=f"{nonce}:{message_id}",
                )
            run_id = await asked_run(session, thread_id, message_id)
        for started_id in started:
            await start_after_commit(session, started_id)
    if hold is not None:
        notice = BILLING_NOTICE_TEXT.get((hold.reason, "message"))
        return _stream([ask_event("failed", text=notice[1] if notice else ASK_FAILED)])
    if run_id is None:
        return _stream([ask_event("failed", text=ASK_FAILED)])
    return StreamingResponse(
        follow_ask(rt.db, rt.signals, page.space_id, run_id),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


def _stream(events: list[bytes]) -> StreamingResponse:
    async def each() -> AsyncIterator[bytes]:
        for event in events:
            yield event

    return StreamingResponse(each(), media_type="application/x-ndjson")


# The public link viewer: no model, no tools, nothing but the page's current version.


async def _shared_view(request: Request, token: str) -> PageView:
    async with runtime(request).db.sessions() as session:
        page_id = await shared_page_id(session, token)
        owner = (
            await session.scalar(
                text("SELECT user_id FROM ln_pages WHERE id = :id"), {"id": page_id}
            )
            if page_id
            else None
        )
    if page_id is None or owner is None:
        raise PageNotFound()
    return await pages(request).view(page_id, owner)


@router.get("/pages/shared/{token}")
async def shared_page(request: Request, token: str) -> Response:
    limiter.check(request, "page", SHARED_READS_PER_MINUTE)
    view = await _shared_view(request, token)
    body = {
        "title": view.page.title,
        "version": view.version.version,
        "code": view.version.code,
        "images": dict(view.version.images),
        "abilities": list(view.version.abilities),
        "icon": view.page.icon,
        "icon_color": view.page.icon_color,
    }
    return JSONResponse(body, headers=PUBLIC_HEADERS)


@router.get("/pages/shared/{token}/images/{digest}")
async def shared_image(request: Request, token: str, digest: str) -> Response:
    limiter.check(request, "image", SHARED_IMAGE_READS_PER_MINUTE)
    view = await _shared_view(request, token)
    async with runtime(request).db.sessions() as session:
        data = await read_image(session, page_objects(), view.page.id, digest)
    return _image_response(data, PUBLIC_HEADERS)


@router.get("/assets/page-runtime.js")
async def runtime_asset(request: Request) -> Response:
    source, etag = page_runtime()
    headers = {"ETag": etag, "Cache-Control": "public, no-cache"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(source, media_type="text/javascript", headers=headers)


@public_router.get("/p/{slug_token}", include_in_schema=False)
async def link_viewer(
    request: Request, slug_token: str, theme: Literal["light", "dark"] = "light"
) -> HTMLResponse:
    """`/p/<slug>-<token>`: the token is the address's last 43 characters."""
    limiter.check(request, "page", SHARED_READS_PER_MINUTE)
    token, prefix = slug_token[-43:], slug_token[:-43]
    if not SHARE_TOKEN_RE.match(token) or (prefix and not prefix.endswith("-")):
        raise PageNotFound()
    view = await _shared_view(request, token)
    images: dict[str, str] = {}
    async with runtime(request).db.sessions() as session:
        for name, digest in view.version.images.items():
            data = await read_image(session, page_objects(), view.page.id, digest)
            if data is not None:
                images[name] = "data:image/webp;base64," + base64.b64encode(data).decode()
    document = page_viewer_document(
        runtime_js=page_runtime()[0],
        code=view.version.code,
        theme=theme,
        lang=request.headers.get("accept-language", "en").strip().lower(),
        images=images,
        state=None,
        review=False,
        review_anchor=None,
        review_anchor_occurrence=None,
        touch=False,
        reply=False,
        ask=False,
        confirm_actions=False,
        bottom_inset_px=0,
    )
    return HTMLResponse(
        document,
        headers={
            **PUBLIC_HEADERS,
            "Content-Security-Policy": SANDBOXED_PAGE_CSP + "; sandbox allow-scripts",
        },
    )
