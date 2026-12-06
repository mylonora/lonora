"""A reader's saved page state (09 §9.4.2): a flat map of small JSON values per reader and
page. A state that grows too big loses its oldest keys first."""

import json
import uuid
from typing import Any, cast

from lonora_contracts.pages import (
    PAGE_STATE_KEY,
    PAGE_STATE_MAX_BYTES,
    PAGE_STATE_MAX_DEPTH,
    PAGE_STATE_MAX_KEYS,
)
from lonora_core.user_error import LonoraError
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession


def _depth(value: Any) -> int:
    items: list[Any] = []
    if isinstance(value, dict):
        items = list(cast(dict[str, Any], value).values())
    elif isinstance(value, list):
        items = cast(list[Any], value)
    else:
        return 0
    return 1 + max((_depth(item) for item in items), default=0)


def _size(values: dict[str, Any]) -> int:
    return len(json.dumps(values, separators=(",", ":"), ensure_ascii=False).encode())


def fit_page_state(values: dict[str, Any]) -> dict[str, Any]:
    """Checks every key and value, then drops the oldest keys until the state fits."""
    for key, value in values.items():
        if not PAGE_STATE_KEY.match(key) or _depth(value) > PAGE_STATE_MAX_DEPTH:
            raise LonoraError("page_state_invalid", 400)
    kept = dict(values)
    while kept and (len(kept) > PAGE_STATE_MAX_KEYS or _size(kept) > PAGE_STATE_MAX_BYTES):
        del kept[next(iter(kept))]
    return kept


_SAVE = text("""INSERT INTO ln_page_reader_states (id, page_id, user_id, space_id, "values")
    SELECT :id, p.id, :user, p.space_id, :values FROM ln_pages p WHERE p.id = :page
    ON CONFLICT (page_id, user_id)
    DO UPDATE SET "values" = EXCLUDED."values", updated_at = now()""").bindparams(
    bindparam("values", type_=JSONB)
)


async def save_page_state(
    session: AsyncSession, page_id: str, user_id: str, values: dict[str, Any]
) -> dict[str, Any]:
    kept = fit_page_state(values)
    await session.execute(
        _SAVE, {"id": str(uuid.uuid4()), "page": page_id, "user": user_id, "values": kept}
    )
    return kept


async def page_state(session: AsyncSession, page_id: str, user_id: str) -> dict[str, Any]:
    found = await session.scalar(
        text("""SELECT "values" FROM ln_page_reader_states
            WHERE page_id = :page AND user_id = :user"""),
        {"page": page_id, "user": user_id},
    )
    return dict(found or {})
