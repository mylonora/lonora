"""Assign global delivery order to events that are visible after commit."""

import time

from sqlalchemy import JSON, bindparam, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from .schema import EventRow, SettingRow

PUBLIC_CURSOR = "_ln_public_cursor"


def public_cursor_expression() -> ColumnElement[int]:
    """Keep this trusted JSON key literal so prepared plans can use its index.

    JSONStrIndexType preserves SQLite's JSON path translation in unit fixtures;
    only this server constant is expanded, never user input.
    """
    key = bindparam(
        "public_event_key",
        PUBLIC_CURSOR,
        type_=JSON.JSONStrIndexType(),
        literal_execute=True,
    )
    return EventRow.payload[key].as_integer()


async def publish_committed(session: AsyncSession, force: bool = False) -> None:
    """Assign delivery order after producers commit, so a late commit cannot fall behind a cursor."""
    if session.get_bind().dialect.name == "postgresql":
        await session.execute(text("SELECT pg_advisory_xact_lock(1524053101)"))
    counter = await session.get(SettingRow, "event_publication", with_for_update=True)
    maximum = int((await session.scalar(select(func.max(EventRow.cursor)))) or 0)
    if counter is None:
        counter = SettingRow(key="event_publication", payload={"last": maximum})
        session.add(counter)
        await session.flush()
    state = dict(counter.payload)
    now = time.time()
    # The partial unpublished index makes this probe cheap even when idle.
    # A primary-key maximum is not a commit watermark: a lower ID can commit
    # late. Always probe rather than hiding that committed event for five seconds.
    rows = (
        await session.scalars(
            select(EventRow)
            .where(public_cursor_expression().is_(None))
            .order_by(EventRow.cursor)
            .limit(1000)
            .with_for_update(skip_locked=True)
        )
    ).all()
    cursor = int(state.get("last", maximum))
    assigned: list[dict[str, int]] = []
    for row in rows:
        cursor += 1
        row.payload = {**row.payload, PUBLIC_CURSOR: cursor}
        assigned.append({"public": cursor, "event": row.cursor})
    if assigned and session.get_bind().dialect.name == "postgresql":
        # 0213's column stays unmapped, like every expand column, so older revisions still load.
        await session.execute(
            text("UPDATE ln_events SET public_cursor = :public WHERE cursor = :event"), assigned
        )
    counter.payload = {
        "last": cursor,
        "primary_max": maximum,
        "scan_at": now if len(rows) < 1000 else 0,
    }
    await session.commit()
