from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .event_publication import PUBLIC_CURSOR as PUBLIC_CURSOR
from .event_publication import public_cursor_expression as public_cursor_expression
from .event_publication import publish_committed as publish_committed
from .schema import EventRow


def event_data(row: EventRow) -> dict[str, Any]:
    return {
        "cursor": int(row.payload.get(PUBLIC_CURSOR, row.cursor)),
        "kind": row.kind,
        "thread_id": row.thread_id,
        "agent_id": row.agent_id,
        "run_id": row.run_id,
        "payload": {key: value for key, value in row.payload.items() if key != PUBLIC_CURSOR},
        "created_at": row.created_at.isoformat(),
    }


async def events_after(
    session: AsyncSession,
    owner_id: str,
    cursor: int,
    thread_id: str | None = None,
    limit: int = 200,
) -> list[EventRow]:
    await publish_committed(session)
    public = public_cursor_expression()
    query = select(EventRow).where(EventRow.owner_id == owner_id, public > cursor)
    if thread_id:
        query = query.where(EventRow.thread_id == thread_id)
    return list((await session.scalars(query.order_by(public).limit(min(limit, 500)))).all())


async def current_event_cursor(session: AsyncSession, owner_id: str) -> int:
    """Capture a live baseline before consumers refresh canonical snapshots.

    Reconnects still replay their exact cursor; only a new live subscriber skips
    historical delivery. Snapshot refresh after ready closes the admission gap.
    """
    await publish_committed(session)
    public = public_cursor_expression()
    return int(
        (await session.scalar(select(func.max(public)).where(EventRow.owner_id == owner_id))) or 0
    )


def emit(
    session: AsyncSession,
    owner_id: str,
    kind: str,
    *,
    thread_id: str | None = None,
    agent_id: str | None = None,
    run_id: str | None = None,
    payload: dict[str, Any] | None = None,
) -> None:
    session.add(
        EventRow(
            owner_id=owner_id,
            kind=kind,
            thread_id=thread_id,
            agent_id=agent_id,
            run_id=run_id,
            payload=payload or {},
        )
    )
