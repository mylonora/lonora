"""The page viewer document and the bridge parsers (09 §9.4.8). The Android host builds the
same document from the same template; the shared link viewer is built here."""

import json
import re
from collections.abc import Mapping
from typing import Any, Literal, cast
from urllib.parse import urlsplit

from lonora_contracts.pages import (
    PAGE_ASK_MAX_LENGTH,
    PAGE_COPY_MAX_LENGTH,
    PAGE_LINK_MAX_LENGTH,
    PAGE_REPLY_MAX_LENGTH,
    PAGE_SECTION_MAX,
    PAGE_SECTION_OCCURRENCE_MAX,
)
from lonora_core.user_error import LonoraError

from .reader_state import fit_page_state

SANDBOXED_PAGE_CSP = (
    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; "
    "media-src data: blob:; font-src data:; form-action 'none'; base-uri 'none'"
)
PAGE_SECTIONS_MAX = 80
PAGE_ASK_ID_MAX_LENGTH = 64
# What the runtime shows when the page's code fails, in the reader's language.
ERROR_TITLES = {"en": "This page couldn't be shown.", "ar": "تعذّر عرض هذه الصفحة."}
_CLOSE_SCRIPT = re.compile(r"</(script)", re.IGNORECASE)


def page_viewer_document(
    *,
    runtime_js: str,
    code: str,
    theme: Literal["light", "dark"],
    lang: str,
    images: Mapping[str, str],
    state: Mapping[str, Any] | None,
    review: bool,
    review_anchor: str | None,
    review_anchor_occurrence: int | None,
    touch: bool,
    reply: bool,
    ask: bool,
    confirm_actions: bool,
    bottom_inset_px: int,
) -> str:
    """`images` maps a page's picture names to data: URIs; the page has no network."""
    language = "ar" if lang.startswith("ar") else "en"
    boot: dict[str, Any] = {
        "code": code,
        "theme": theme,
        "errorTitle": ERROR_TITLES[language],
        "lang": language,
        "images": dict(images),
    }
    if state is not None:
        boot["state"] = dict(state)
    if review:
        boot["review"] = True
        if review_anchor is not None:
            boot["reviewAnchor"] = review_anchor
        if review_anchor_occurrence is not None:
            boot["reviewAnchorOccurrence"] = review_anchor_occurrence
    flags = "".join(
        f" {name}"
        for name, on in (
            ("data-touch", touch),
            ("data-reply", reply),
            ("data-ask", ask),
            ("data-confirm-actions", confirm_actions),
        )
        if on
    )
    direction = "rtl" if language == "ar" else "ltr"
    runtime = _CLOSE_SCRIPT.sub(r"<\\/\1", runtime_js)
    boot_json = json.dumps(boot, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    return (
        f'<!doctype html><html lang="{language}" dir="{direction}" data-theme="{theme}"{flags}'
        f' style="--ln-bottom-inset:{max(0, int(bottom_inset_px))}px"><head><meta charset="utf-8">'
        f'<meta http-equiv="Content-Security-Policy" content="{SANDBOXED_PAGE_CSP}">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<script>{runtime}</script></head>"
        f'<body><div id="root"></div><script>LonoraPage.mount({boot_json})</script></body></html>'
    )


def _object(data: object) -> dict[str, Any] | None:
    return cast(dict[str, Any], data) if isinstance(data, dict) else None


def page_reply_text(value: object) -> str | None:
    """A line for the chat's composer: whitespace collapsed, 1 to 300 characters."""
    if not isinstance(value, str | int | float) or isinstance(value, bool):
        return None
    text = " ".join(str(value).split())
    return text if 0 < len(text) <= PAGE_REPLY_MAX_LENGTH else None


def page_ask_request(data: object) -> tuple[str, str] | None:
    body = _object(data)
    if body is None:
        return None
    ask_id, text = body.get("id"), body.get("text")
    if not isinstance(ask_id, str) or not 0 < len(ask_id) <= PAGE_ASK_ID_MAX_LENGTH:
        return None
    if not isinstance(text, str) or not 0 < len(text.strip()) <= PAGE_ASK_MAX_LENGTH:
        return None
    return ask_id, text.strip()


def page_copy_request(data: object) -> tuple[str, str] | None:
    body = _object(data)
    if body is None:
        return None
    copy_id, text = body.get("id"), body.get("text")
    if not isinstance(copy_id, str) or not isinstance(text, str):
        return None
    return (copy_id, text) if 0 < len(text) <= PAGE_COPY_MAX_LENGTH else None


def page_link_request(data: object) -> str | None:
    body = _object(data)
    url = body.get("url") if body is not None else None
    if not isinstance(url, str) or not 0 < len(url) <= PAGE_LINK_MAX_LENGTH:
        return None
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    if parts.scheme in ("http", "https"):
        return url if parts.netloc else None
    return url if parts.scheme == "mailto" and parts.path else None


def page_state_request(data: object) -> dict[str, Any] | None:
    body = _object(data)
    values = _object(body.get("values")) if body is not None else None
    if values is None:
        return None
    try:
        return fit_page_state(values)
    except LonoraError:
        return None


def page_review_sections(data: object) -> list[dict[str, Any]]:
    """The headings a review can anchor to, each with its occurrence among same-named ones."""
    body = _object(data)
    anchors = body.get("anchors") if body is not None else None
    if not isinstance(anchors, list):
        return []
    sections: list[dict[str, Any]] = []
    for item in cast(list[object], anchors)[:PAGE_SECTIONS_MAX]:
        anchor = _object(item)
        if anchor is None:
            continue
        section, occurrence = anchor.get("section"), anchor.get("sectionOccurrence")
        if not isinstance(section, str) or not 0 < len(section) <= PAGE_SECTION_MAX:
            continue
        if (
            not isinstance(occurrence, int)
            or isinstance(occurrence, bool)
            or not 0 <= occurrence <= PAGE_SECTION_OCCURRENCE_MAX
        ):
            continue
        sections.append({"section": section, "sectionOccurrence": occurrence})
    return sections
