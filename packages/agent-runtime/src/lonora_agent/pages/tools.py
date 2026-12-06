"""The `save_page` tool (09 §9.4.3): the kit guide, the agent's page list, reads, icon
changes and saves checked by the page kit. A save to a page others can see waits for the
person's approval, and the approval pins the version and visibility it was given for."""

import dataclasses
import difflib
import json
import uuid
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol, cast

import httpx
from lonora_contracts.agent_messages import TextContent
from lonora_contracts.agent_runtime import ConnectorTool
from lonora_contracts.pages import (
    IMAGE_REFERENCE,
    PAGE_ICON_COLORS,
    PAGE_IMAGE_NAME,
    PAGE_IMAGE_SOURCE_MAX_BYTES,
    PAGE_IMAGES_MAX,
    PAGE_LIST_DEFAULT_LIMIT,
    PAGE_TITLE_MAX_LENGTH,
)
from lonora_core.user_error import LonoraError
from lonora_security.secrets import SecretScan
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..approvals.rules import (
    effective_rules,
    effective_target,
    load_preference,
    mode_from_preference,
    outbound_site_gate,
)
from ..approvals.sites import load_trust, site_host
from ..computer.homes import AgentHomeStore
from ..engine.tools import AgentToolResult, ToolArgs
from ..prompts import tools_prompt as prompt
from ..runtime.port import CardSummary
from ..runtime.tool_results import TOOL_RESULT_TEXT_LIMIT
from ..tools.run import ToolRun, tool_error, tool_result
from ..tools.web_tools import fetch_page
from .checker import PageCheck, PageCheckerUnavailable
from .images import PageImage, page_image, store_image
from .reader_state import page_state
from .store import PageContent, insert_page, insert_version, lock_page

PROBLEMS_SHOWN = 20
# Lines of unchanged source kept around each change on a shared page's approval card.
CHANGE_CONTEXT = 40
CARD_DETAIL_LIMIT = 4_000


def _object(properties: dict[str, Any]) -> dict[str, Any]:
    return {"type": "object", "properties": properties, "additionalProperties": False}


SAVE_PAGE = ConnectorTool(
    name="save_page",
    label=prompt.SAVE_PAGE_LABEL,
    description=prompt.SAVE_PAGE,
    parameters=_object(
        {
            "help": {"type": "boolean", "description": prompt.SAVE_PAGE_HELP},
            "list": {"type": "boolean", "description": prompt.SAVE_PAGE_LIST},
            "query": {"type": "string", "maxLength": 200, "description": prompt.SAVE_PAGE_QUERY},
            "cursor": {
                **_object(
                    {"pageId": {"type": "string"}, "updatedAt": {"type": "string"}},
                ),
                "required": ["pageId", "updatedAt"],
                "description": prompt.SAVE_PAGE_CURSOR,
            },
            "pageId": {"type": "string", "description": prompt.SAVE_PAGE_ID},
            "title": {"type": "string", "description": prompt.SAVE_PAGE_TITLE},
            "source": {"type": "string", "description": prompt.SAVE_PAGE_SOURCE},
            "edits": {
                "type": "array",
                "minItems": 1,
                "items": {
                    **_object({"find": {"type": "string"}, "replace": {"type": "string"}}),
                    "required": ["find", "replace"],
                },
                "description": prompt.SAVE_PAGE_EDITS,
            },
            "icon": {"type": "string", "maxLength": 64, "description": prompt.SAVE_PAGE_ICON},
            "iconColor": {
                "type": "string",
                "enum": list(PAGE_ICON_COLORS),
                "description": prompt.SAVE_PAGE_ICON_COLOR,
            },
            "images": {
                "type": "object",
                "additionalProperties": {"type": "string"},
                "description": prompt.SAVE_PAGE_IMAGES,
            },
        }
    ),
    execution_mode="sequential",
    connector="builtin",
    category="media",
    consequential=True,
    mutates_money=False,
)


class Checker(Protocol):
    async def check(self, source: str) -> PageCheck: ...


ReadPath = Callable[[str], Awaitable[dict[str, Any] | bytes]]


@dataclass(frozen=True)
class PageTools:
    checker: Checker
    objects: AgentHomeStore
    web_fetch: bool  # web addresses as picture sources only where web_fetch is offered
    read_path: ReadPath | None = None  # computer paths only where read_file is offered


@dataclass(frozen=True)
class _Current:
    id: str
    space_id: str
    user_id: str
    title: str
    visibility: str
    version: int
    source: str
    images: dict[str, str]
    updated_at: datetime


class _Refused(Exception):
    def __init__(self, message: str) -> None:
        self.message = message


def _outside(body: dict[str, Any]) -> AgentToolResult:
    """A result that carries text others wrote: it marks the run as tainted (05 §4.3)."""
    return AgentToolResult(
        [TextContent(text=json.dumps(body, ensure_ascii=False))], details={"outside": True}
    )


async def _group(session: AsyncSession, thread_id: str | None) -> str | None:
    if thread_id is None:
        return None
    return await session.scalar(
        text("SELECT group_id FROM ln_threads WHERE id = :id"), {"id": thread_id}
    )


_REACHABLE = """p.space_id = :space AND (p.agent_id = :agent
    OR (p.group_id IS NOT NULL AND p.group_id = :group))"""


async def reachable_page(session: AsyncSession, run: ToolRun, page_id: str) -> _Current | None:
    """The agent's own page or one of its group chat's, with its current version."""
    row = (
        (
            await session.execute(
                text(f"""SELECT p.id, p.space_id, p.user_id, p.title, p.visibility,
                        p.current_version AS version, v.source, v.images, p.updated_at
                    FROM ln_pages p JOIN ln_page_versions v
                        ON v.page_id = p.id AND v.version = p.current_version
                    WHERE p.id = :id AND {_REACHABLE}"""),
                {
                    "id": page_id,
                    "space": run.space_id,
                    "agent": run.agent_id,
                    "group": await _group(session, run.thread_id),
                },
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        return None
    fields = {name: row[name] for name in _Current.__dataclass_fields__ if name != "images"}
    return _Current(**fields, images=dict(row["images"] or {}))


async def _list(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    cursor = cast(dict[str, str] | None, args.get("cursor"))
    query = str(args.get("query") or "").strip()
    async with run.db.sessions() as session:
        rows = (
            await session.execute(
                text(f"""SELECT p.id, p.title, p.current_version, p.visibility, p.updated_at
                    FROM ln_pages p WHERE {_REACHABLE}
                      AND (:query = '' OR p.title ILIKE '%' || :query || '%')
                      AND (CAST(:after AS timestamptz) IS NULL
                           OR (p.updated_at, p.id) < (CAST(:after AS timestamptz), :after_id))
                    ORDER BY p.updated_at DESC, p.id DESC LIMIT :limit"""),
                {
                    "space": run.space_id,
                    "agent": run.agent_id,
                    "group": await _group(session, run.thread_id),
                    "query": query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_"),
                    "after": datetime.fromisoformat(cursor["updatedAt"]) if cursor else None,
                    "after_id": cursor["pageId"] if cursor else "",
                    "limit": PAGE_LIST_DEFAULT_LIMIT + 1,
                },
            )
        ).all()
    pages = [
        {
            "pageId": row.id,
            "title": row.title,
            "version": row.current_version,
            "visibility": row.visibility,
            "updatedAt": row.updated_at.isoformat(),
        }
        for row in rows[:PAGE_LIST_DEFAULT_LIMIT]
    ]
    more = len(rows) > PAGE_LIST_DEFAULT_LIMIT
    while pages and len(json.dumps(pages, ensure_ascii=False)) > TOOL_RESULT_TEXT_LIMIT - 200:
        pages.pop()
        more = True
    body: dict[str, Any] = {"pages": pages}
    if more and pages:
        body["nextCursor"] = {"pageId": pages[-1]["pageId"], "updatedAt": pages[-1]["updatedAt"]}
    return _outside(body)


async def _read(run: ToolRun, page: _Current) -> AgentToolResult:
    async with run.db.sessions() as session:
        state = await page_state(session, page.id, run.user_id or page.user_id)
    shared = (
        {"sharedByLink": True}
        if page.visibility == "link"
        else {"sharedWithPeople": True}
        if page.visibility == "people"
        else {}
    )
    return _outside(
        {
            "pageId": page.id,
            "version": page.version,
            "title": page.title,
            **shared,
            "source": page.source,
            "readerState": state,
            "images": page.images,
        }
    )


def _edited(source: str, edits: list[dict[str, str]]) -> str:
    for edit in edits:
        if source.count(edit["find"]) != 1:
            raise _Refused(prompt.PAGE_EDIT_NOT_FOUND)
        source = source.replace(edit["find"], edit["replace"], 1)
    return source


def _new_source(page: _Current | None, args: ToolArgs) -> str:
    if args.get("source") is not None:
        return str(args["source"])
    edits = cast(list[dict[str, str]] | None, args.get("edits"))
    if page is None:
        raise _Refused(prompt.PAGE_EDITS_NEED_ID if edits else prompt.PAGE_NEEDS_SOURCE)
    return _edited(page.source, edits) if edits else page.source


def _problems(check: PageCheck) -> list[str]:
    errors = [problem for problem in check.problems if problem.severity == "error"]
    if not errors and check.code is not None:
        return []
    lines = [
        f"line {problem.line}: {problem.message}" if problem.line else problem.message
        for problem in errors[:PROBLEMS_SHOWN]
    ]
    return lines or [prompt.PAGE_PROBLEMS]


async def _picture(tools: PageTools, run: ToolRun, name: str, source: str) -> PageImage:
    if source.startswith(("https://", "http://")):
        host = site_host(source)
        if not tools.web_fetch or host is None:
            raise _Refused(prompt.page_image_needs_approval(host or source[:200]))
        trust = await load_trust(run.db, run.run_id, run.prompt)
        async with run.db.sessions() as session:
            target = await effective_target(
                session, user_id=run.user_id or "", space_id=run.space_id
            )
            rules = await effective_rules(session, target)
        if outbound_site_gate(site=host, trusted=trust.trusts(source), rules=rules) == "new":
            raise _Refused(prompt.page_image_needs_approval(host))
        try:
            _, response = await fetch_page(source, maximum_bytes=PAGE_IMAGE_SOURCE_MAX_BYTES)
        except (LonoraError, httpx.HTTPError):
            raise _Refused(prompt.PAGE_IMAGE_UNREADABLE.format(name=name)) from None
        raw = response.body
    elif source.startswith(("/", "~")) or "/" in source:
        if tools.read_path is None:
            raise _Refused(prompt.PAGE_IMAGE_NO_COMPUTER.format(name=name))
        data = await tools.read_path(source)
        if isinstance(data, dict):
            raise _Refused(prompt.PAGE_IMAGE_UNREADABLE.format(name=name))
        raw = data
    else:
        raise _Refused(prompt.PAGE_IMAGE_CHAT_FILES_UNAVAILABLE.format(name=name))
    try:
        return page_image(raw)
    except LonoraError:
        raise _Refused(prompt.PAGE_IMAGE_UNREADABLE.format(name=name)) from None


async def approval_mode(session: AsyncSession, run: ToolRun, user_id: str) -> str:
    target = await effective_target(session, user_id=run.user_id or user_id, space_id=run.space_id)
    return mode_from_preference(await load_preference(session, target))


def _writes(args: ToolArgs) -> bool:
    return any(args.get(name) is not None for name in ("title", "source", "edits", "images"))


async def _save(tools: PageTools, run: ToolRun, args: ToolArgs) -> AgentToolResult:
    page_id = cast(str | None, args.get("pageId"))
    title = args.get("title")
    if title is not None and not 1 <= len(" ".join(str(title).split())) <= PAGE_TITLE_MAX_LENGTH:
        raise _Refused(prompt.PAGE_TITLE_INVALID)
    page: _Current | None = None
    if page_id:
        async with run.db.sessions() as session:
            page = await reachable_page(session, run, page_id)
        if page is None:
            raise _Refused(prompt.PAGE_NOT_REACHABLE)
        if not _writes(args):
            if args.get("icon") is None and args.get("iconColor") is None:
                return await _read(run, page)
            return await _icon(run, page, args)
    elif title is None and args.get("source") is not None:
        raise _Refused(prompt.PAGE_NEEDS_TITLE)
    source = _new_source(page, args)
    title = str(title) if title is not None else page.title if page else ""
    if not title:
        raise _Refused(prompt.PAGE_NEEDS_TITLE)
    try:
        check = await tools.checker.check(source)
    except PageCheckerUnavailable:
        raise _Refused(prompt.PAGE_CHECKER_UNAVAILABLE) from None
    problems = _problems(check)
    if problems:
        raise _Refused("\n".join([prompt.PAGE_PROBLEMS, *problems]))
    sources = cast(dict[str, str], args.get("images") or {})
    if any(not PAGE_IMAGE_NAME.match(name) for name in sources):
        raise _Refused(prompt.PAGE_IMAGE_NAME_INVALID)
    shown = set(IMAGE_REFERENCE.findall(source))
    names = {name for name in [*(page.images if page else {}), *sources] if name in shown}
    if len(names) > PAGE_IMAGES_MAX:
        raise _Refused(prompt.PAGE_TOO_MANY_IMAGES)
    scan = SecretScan(run.secrets)
    if any(scan.spans(value) for value in (source, title, *sources)):
        raise _Refused(prompt.PAGE_HAS_SECRET)
    prepared = {
        name: await _picture(tools, run, name, value)
        for name, value in sources.items()
        if name in shown
    }
    content = PageContent(
        title,
        source,
        check.code or "",
        abilities=list(check.abilities),
        icon=cast(str | None, args.get("icon")),
        icon_color=cast(str | None, args.get("iconColor")),
    )
    async with run.db.sessions.begin() as session:
        if page is None:
            page_id = str(uuid.uuid4())
            owner = run.user_id or await session.scalar(
                text("SELECT owner_user_id FROM ln_spaces WHERE id = :id"), {"id": run.space_id}
            )
            space_id, version, kept = run.space_id, 1, {}
            await insert_page(
                session,
                page_id=page_id,
                space_id=space_id,
                user_id=str(owner),
                agent_id=run.agent_id,
                group_id=await _group(session, run.thread_id),
                content=content,
            )
        else:
            locked = await lock_page(session, page.id)
            pins = run.effect.card_facts if run.effect and run.effect.card_facts else None
            if locked.current_version != page.version or (
                (locked.current_version, locked.visibility)
                != (pins["approved_version"], pins["approved_visibility"])
                if pins
                else locked.visibility != "private"
                and await approval_mode(session, run, locked.user_id) != "never"
            ):
                raise _Refused(prompt.PAGE_CHANGED)
            page_id, space_id, version = page.id, page.space_id, page.version + 1
            kept = {name: page.images[name] for name in names if name in page.images}
        for name, image in prepared.items():
            kept[name] = await store_image(session, tools.objects, page_id, space_id, image)
        content = dataclasses.replace(content, images=kept)
        await insert_version(session, page_id, version, content, run_id=run.run_id)
    warnings = [problem.message for problem in check.problems if problem.severity == "warning"]
    body: dict[str, Any] = {
        "pageId": page_id,
        "version": version,
        "title": " ".join(title.split()),
        "mention": f"[{' '.join(title.split())}](page:{page_id})",
    }
    if warnings:
        body["warnings"] = warnings
    return tool_result(body)


async def _icon(run: ToolRun, page: _Current, args: ToolArgs) -> AgentToolResult:
    async with run.db.sessions.begin() as session:
        await lock_page(session, page.id)
        await session.execute(
            text("""UPDATE ln_pages SET icon = COALESCE(:icon, icon),
                icon_color = COALESCE(:color, icon_color), updated_at = now() WHERE id = :id"""),
            {"id": page.id, "icon": args.get("icon"), "color": args.get("iconColor")},
        )
    return tool_result({"pageId": page.id, "version": page.version, "title": page.title})


def page_handlers(tools: PageTools) -> dict[str, Callable[..., Awaitable[AgentToolResult]]]:
    async def save_page(run: ToolRun, args: ToolArgs) -> AgentToolResult:
        if args.get("help"):
            return tool_result({"guide": prompt.PAGE_KIT_GUIDE})
        if args.get("list"):
            return await _list(run, args)
        if args.get("source") is not None and args.get("edits"):
            return tool_error(prompt.PAGE_BOTH_SOURCE_AND_EDITS)
        try:
            return await _save(tools, run, args)
        except _Refused as refused:
            return tool_error(refused.message)

    return {"save_page": save_page}


async def shared_page_card(
    session: AsyncSession, run: ToolRun, args: ToolArgs
) -> CardSummary | None:
    """The approval card for a save to a page others can see (05 §6.4), or None when the
    save changes no shared page. Its facts pin the version and visibility it shows."""
    page_id = args.get("pageId")
    if not page_id or not _writes(args) or args.get("list") or args.get("help"):
        return None
    page = await reachable_page(session, run, str(page_id))
    if page is None or page.visibility == "private":
        return None
    try:
        source = _new_source(page, args)
    except _Refused:
        source = page.source
    changed = [
        line.rstrip("\n")
        for line in difflib.unified_diff(
            page.source.splitlines(), source.splitlines(), n=CHANGE_CONTEXT, lineterm=""
        )
    ][2:]
    images = cast(Mapping[str, str], args.get("images") or {})
    if images:
        changed += [
            prompt.PAGE_CARD_IMAGES,
            *(f"{name}: {value}" for name, value in images.items()),
        ]
    return CardSummary(
        prompt.shared_page_card_title(page.title),
        tuple(changed),
        {"approved_version": page.version, "approved_visibility": page.visibility},
    )


def card_too_large(card: CardSummary) -> bool:
    return len("\n".join(card.lines)) > CARD_DETAIL_LIMIT
