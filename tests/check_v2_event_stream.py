"""Check delivered order, private scope, changes and fence refusals on PostgreSQL."""

import asyncio
import json
from contextlib import aclosing

from check_streaming import test_settings
from check_v2_run_creation import OWNER, SPACE, THREAD, enqueue, populate
from lonora_agent.runs.claim import claim_run
from lonora_bus.event_store import append_event
from lonora_bus.signals import PostgresSignals
from lonora_bus.v2_events import EVENT_CHANNEL, current_v2_cursor, publish_change, stream_v2_events
from lonora_contracts.agent_errors import RunHistoryWriteError
from lonora_db.client import Database
from lonora_db.events import events_after
from sqlalchemy import text


async def test_commit_order(db: Database, signals: PostgresSignals) -> int:
    async with signals.subscribe(EVENT_CHANNEL) as notices, db.sessions() as first:
        async with first.begin():
            late = await append_event(
                first, thread_id=THREAD, kind="thread.meta", payload={"text": "Late"}
            )
            assert notices.empty()
            async with db.sessions.begin() as second:
                early = await append_event(
                    second,
                    thread_id="another-thread",
                    kind="thread.meta",
                    payload={"text": "Early"},
                )
            assert late.cursor < early.cursor
            payload = await asyncio.wait_for(notices.get(), 3)
            assert payload is not None
            assert json.loads(payload) == {"topic": f"space:{SPACE}", "cursor": early.cursor}
            async with db.sessions() as read:
                boundary = await current_v2_cursor(read, OWNER)
        await asyncio.wait_for(notices.get(), 3)
    async with db.sessions() as read:
        end = await current_v2_cursor(read, OWNER)
        assert end == boundary + 1
    async with db.sessions() as read:
        rows = await events_after(read, OWNER, boundary)
        assert len(rows) == 1 and rows[0].cursor == late.cursor
    return end


async def test_stream(db: Database, signals: PostgresSignals, cursor: int) -> None:
    async with db.sessions.begin() as session:
        await session.execute(
            text("UPDATE ln_threads SET kind = 'helper' WHERE id = 'another-thread'")
        )
        await append_event(
            session,
            thread_id="another-thread",
            kind="thread.meta",
            payload={"text": "Private helper"},
        )
        await append_event(
            session, thread_id=THREAD, kind="thread.meta", payload={"text": "Visible"}
        )
    async with aclosing(stream_v2_events(db, signals, OWNER, cursor)) as events:
        event = await asyncio.wait_for(anext(events), 4)
        assert event["type"] == "event" and event["event"]["payload"] == {"text": "Visible"}
        assert event["event"]["space_id"] == SPACE and event["event"]["seq"] == 2
        async with db.sessions.begin() as session:
            await publish_change(session, [OWNER, OWNER], "memory")
        assert await asyncio.wait_for(anext(events), 4) == {"type": "change", "change": "memory"}
        await signals.close()
        async with db.sessions.begin() as session:
            await append_event(
                session, thread_id=THREAD, kind="thread.meta", payload={"text": "During reconnect"}
            )
        event = await asyncio.wait_for(anext(events), 4)
        assert event["event"]["payload"] == {"text": "During reconnect"}
    async with db.sessions() as read:
        assert await current_v2_cursor(read, "nonmember") == 0


async def test_fence(db: Database) -> None:
    async with db.sessions.begin() as session:
        run = await enqueue(session, "event-fence", source="source-1")
    claim = await claim_run(db, run.id, "event-worker")
    assert claim is not None
    async with db.sessions.begin() as session:
        await append_event(
            session,
            thread_id=run.thread_id,
            kind="thread.progress",
            lease=claim.lease,
            transient=True,
            activity=True,
            payload={"text": "Current"},
        )
        try:
            await append_event(
                session,
                thread_id=run.thread_id,
                kind="thread.progress",
                lease=claim.lease.model_copy(update={"fence": claim.lease.fence + 1}),
                transient=True,
                payload={"text": "Stale"},
            )
        except RunHistoryWriteError:
            pass
        else:
            raise AssertionError("A stale event append succeeded")
        assert (
            await session.scalar(
                text("SELECT count(*) FROM ln_events WHERE run_id = :id"), {"id": run.id}
            )
            == 1
        )
        assert await session.scalar(
            text("SELECT first_response_at FROM ln_runs WHERE id = :id"), {"id": run.id}
        )


async def main() -> None:
    db = Database.connect(test_settings().database_url)
    signals = PostgresSignals(db.engine.url)
    try:
        await populate(db)
        cursor = await test_commit_order(db, signals)
        await test_stream(db, signals, cursor)
        await test_fence(db)
        print("PASS v2 committed delivery, scope, reconnect, changes and stale event refusals")
    finally:
        await signals.close()
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
