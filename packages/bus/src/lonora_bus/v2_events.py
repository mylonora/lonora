"""Deliver v2 frames from committed events and content-free change signals."""

import asyncio
import json
from collections.abc import AsyncGenerator, Iterable
from typing import Any, cast

from lonora_db.client import Database
from lonora_db.event_publication import PUBLIC_CURSOR, publish_committed
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from .signals import SIGNAL_ERRORS, PostgresSignals

EVENT_CHANNEL = "lonora_events"
CHANGE_CHANNEL = "lonora_changes"
EVENT_BATCH = 200
CATCH_UP_SECONDS = 30
DISCONNECTED_SECONDS = 0.4
CHANGE_KINDS = frozenset(
    {
        "pages",
        "routines",
        "memory",
        "preferences",
        "artifacts",
        "billing",
        "tickets",
        "inbox",
        "market_quotes",
        "charts",
        "chart_scene",
        "market_opportunities",
        "market_connections",
        "market_account",
        "workspace_running",
    }
)
_TERMINAL_EVENTS = {
    "run.completed",
    "run.failed",
    "run.cancelled",
    "run.waiting_input",
    "computer.takeover.requested",
}


def _forward(row: Any) -> bool:
    if row.thread_kind == "helper":
        return False
    if row.trigger != "tickets" and row.thread_kind != "peer":
        return True
    if row.kind in _TERMINAL_EVENTS:
        return True
    if row.kind not in ("thread.message.created", "thread.message.updated"):
        return False
    visible = {"ask", "computer"}
    if row.thread_kind == "peer":
        visible.update({"agent_message_sent", "agent_message_received"})
    return any(
        isinstance(block, dict) and cast(dict[str, Any], block).get("kind") in visible
        for block in (row.payload.get("blocks") or ())
    )


async def current_v2_cursor(session: AsyncSession, user_id: str) -> int:
    await publish_committed(session)
    return int(
        await session.scalar(
            text("""SELECT coalesce(max(e.public_cursor), 0)
        FROM ln_events e JOIN ln_space_members m ON m.space_id = e.space_id
        WHERE m.user_id = :user_id"""),
            {"user_id": user_id},
        )
        or 0
    )


_EVENTS = """SELECT e.cursor, e.public_cursor, e.seq, e.space_id,
    e.thread_id, e.agent_id, e.run_id, e.kind, e.payload, e.created_at,
    t.kind AS thread_kind, r.trigger
FROM ln_events e JOIN ln_space_members m ON m.space_id = e.space_id
LEFT JOIN ln_threads t ON t.id = e.thread_id AND t.space_id = e.space_id
LEFT JOIN ln_runs r ON r.id = e.run_id AND r.space_id = e.space_id
WHERE m.user_id = :user_id AND e.public_cursor > :cursor{thread}
ORDER BY e.public_cursor LIMIT :limit"""


async def thread_events(
    session: AsyncSession, user_id: str, thread_id: str, after: int, limit: int
) -> dict[str, Any]:
    """One chat's events after a cursor, for a client that missed some (11 §10.2). The
    cursor moves past events that are not shown, so the next page never repeats them."""
    await publish_committed(session)
    rows = (
        await session.execute(
            text(_EVENTS.format(thread=" AND e.thread_id = :thread_id")),
            dict(user_id=user_id, cursor=after, thread_id=thread_id, limit=limit),
        )
    ).all()
    return {
        "events": [_frame(row)["event"] for row in rows if _forward(row)],
        "cursor": rows[-1].public_cursor if rows else after,
        "more": len(rows) == limit,
    }


async def _batch(db: Database, user_id: str, cursor: int) -> tuple[frozenset[str], list[Any]]:
    async with db.sessions() as session:
        await publish_committed(session)
        spaces = frozenset(
            await session.scalars(
                text("SELECT space_id FROM ln_space_members WHERE user_id = :user_id"),
                {"user_id": user_id},
            )
        )
        rows = (
            await session.execute(
                text(_EVENTS.format(thread="")),
                dict(user_id=user_id, cursor=cursor, limit=EVENT_BATCH),
            )
        ).all()
        return spaces, list(rows)


def _frame(row: Any) -> dict[str, Any]:
    return {
        "type": "event",
        "event": {
            "cursor": row.public_cursor,
            "seq": row.seq,
            "space_id": row.space_id,
            "thread_id": row.thread_id,
            "agent_id": row.agent_id,
            "run_id": row.run_id,
            "kind": row.kind,
            "created_at": row.created_at.isoformat(),
            "payload": {key: value for key, value in row.payload.items() if key != PUBLIC_CURSOR},
        },
    }


def _notice(payload: str) -> dict[str, Any]:
    try:
        value = json.loads(payload)
    except ValueError:
        return {}
    return cast(dict[str, Any], value) if isinstance(value, dict) else {}


def _drain_changes(
    first: str, queue: asyncio.Queue[str | None], user_id: str
) -> tuple[set[str], bool]:
    kinds: set[str] = set()
    payload: str | None = first
    while payload is not None:
        notice = _notice(payload)
        kind = notice.get("change")
        if (
            notice.get("topic") == f"user:{user_id}"
            and isinstance(kind, str)
            and kind in CHANGE_KINDS
        ):
            kinds.add(kind)
        if queue.empty():
            return kinds, False
        payload = queue.get_nowait()
    return kinds, True


async def stream_v2_events(
    db: Database,
    signals: PostgresSignals,
    user_id: str,
    cursor: int,
) -> AsyncGenerator[dict[str, Any], None]:
    while True:
        try:
            async with (
                signals.subscribe(EVENT_CHANNEL) as notices,
                signals.subscribe(CHANGE_CHANNEL) as changes,
            ):
                event_task = asyncio.create_task(notices.get())
                change_task = asyncio.create_task(changes.get())
                try:
                    while True:
                        spaces, events = await _batch(db, user_id, cursor)
                        for event in events:
                            cursor = event.public_cursor
                            if _forward(event):
                                yield _frame(event)
                        if len(events) == EVENT_BATCH:
                            continue
                        topics = {f"space:{space}" for space in spaces}
                        deadline = asyncio.get_running_loop().time() + CATCH_UP_SECONDS
                        reconnect = False
                        while not reconnect:
                            remaining = max(0, deadline - asyncio.get_running_loop().time())
                            done, _ = await asyncio.wait(
                                (event_task, change_task),
                                timeout=remaining,
                                return_when=asyncio.FIRST_COMPLETED,
                            )
                            if not done:
                                break
                            if change_task in done:
                                change = change_task.result()
                                if change is None:
                                    reconnect = True
                                else:
                                    kinds, reconnect = _drain_changes(change, changes, user_id)
                                    change_task = asyncio.create_task(changes.get())
                                    for kind in sorted(kinds):
                                        yield {"type": "change", "change": kind}
                            if event_task in done:
                                notice = event_task.result()
                                if notice is None:
                                    reconnect = True
                                else:
                                    event_task = asyncio.create_task(notices.get())
                                    topic = _notice(notice).get("topic")
                                    if isinstance(topic, str) and topic in topics:
                                        break
                        if reconnect:
                            break
                finally:
                    event_task.cancel()
                    change_task.cancel()
                    await asyncio.gather(event_task, change_task, return_exceptions=True)
        except (SQLAlchemyError, *SIGNAL_ERRORS):
            # During a LISTEN outage, committed rows are still available for catch-up.
            try:
                _, events = await _batch(db, user_id, cursor)
            except (SQLAlchemyError, *SIGNAL_ERRORS):
                events = []
            for event in events:
                cursor = event.public_cursor
                if _forward(event):
                    yield _frame(event)
            await asyncio.sleep(DISCONNECTED_SECONDS)


async def publish_change(session: AsyncSession, user_ids: Iterable[str], kind: str) -> None:
    if kind not in CHANGE_KINDS:
        raise ValueError("Invalid change kind")
    for user_id in set(user_ids):
        await session.execute(
            text("SELECT pg_notify(:channel, :payload)"),
            dict(
                channel=CHANGE_CHANNEL,
                payload=json.dumps({"topic": f"user:{user_id}", "change": kind}),
            ),
        )
