"""Page contracts shared by the server and the page kit (09 §9.4.2)."""

# Derived from Rakazo (Apache-2.0): packages/contracts/src/artifacts/pages.ts

import re
from typing import Literal

PAGE_TITLE_MAX_LENGTH = 200
PAGE_LIST_MAX_LIMIT = 60
PAGE_LIST_DEFAULT_LIMIT = 30
PAGE_SOURCE_MAX_BYTES = 256 * 1024
PAGE_IMAGES_MAX = 24
PAGE_IMAGE_PREFIX = "image:"
PAGE_IMAGE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
IMAGE_REFERENCE = re.compile(r"(?<![\w-])image:([A-Za-z0-9][A-Za-z0-9_.-]{0,63})")
PAGE_ICON_COLORS = (
    "blue",
    "indigo",
    "purple",
    "pink",
    "red",
    "orange",
    "yellow",
    "green",
    "teal",
    "gray",
)
PageVisibility = Literal["private", "people", "link"]
PAGE_VISIBILITIES: tuple[PageVisibility, ...] = ("private", "people", "link")
PAGE_ABILITIES = ("ask", "notify")
PAGE_ASK_MAX_LENGTH = 2000
PAGE_ANSWER_MAX_LENGTH = 20000
PAGE_NOTIFY_TITLE_MAX_LENGTH = 120
PAGE_NOTIFY_BODY_MAX_LENGTH = 400
PAGE_STATE_MAX_BYTES = 64 * 1024
PAGE_STATE_MAX_KEYS = 100
PAGE_STATE_MAX_DEPTH = 6
PAGE_STATE_KEY = re.compile(r"^(?!__proto__$)[A-Za-z0-9_.:-]{1,64}$")
PAGE_SECTION_MAX = 200
PAGE_SECTION_OCCURRENCE_MAX = 79
PAGE_COMMENT_MAX = 4000
PAGE_COPY_MAX_LENGTH = 20000
PAGE_REPLY_MAX_LENGTH = 300
PAGE_LINK_MAX_LENGTH = 4096
# 32 random bytes, base64url.
SHARE_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")
PAGE_APP_TOKEN_RE = re.compile(r"^lnpa_[A-Za-z0-9_-]{43}$")
PAGE_IMAGE_SOURCE_MAX_BYTES = 10 * 1024 * 1024
PAGE_IMAGE_MAX_EDGE = 1600
PAGE_IMAGE_WEBP_QUALITY = 80


def share_path(title: str, token: str) -> str:
    """`/p/<slug>-<token>`: the slug is only for people; the token alone finds the page."""
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60].strip("-")
    return f"/p/{slug + '-' if slug else ''}{token}"
