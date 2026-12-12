"""Protocol 2 reads and marks of a thread: message pages, the legacy projection the shipped
app reads, stop, unread, snooze and notification preferences (11 §§3.4, 8.6, 10)."""

from datetime import datetime
from typing import Any

from lonora_bus.v2_events import current_v2_cursor
from lonora_contracts.blocks import blocks_plain_text, parse_blocks_lenient
from lonora_contracts.threads import (
    MESSAGE_PAGE_MAX,
    MessagePage,
    NotificationPreferences,
    SavedMemory,
    ThreadMessage,
)
from lonora_core.user_error import LonoraError
from lonora_db.reactions import reactions_by_message
from lonora_db.schema import GroupRow
from sqlalchemy import text
from sqlalchemy.engine import Row
from sqlalchemy.ext.asyncio import AsyncSession

from ..memory.store import saved_by_run
from ..models.billing.hold import current_billing_hold
from .claim import cancel_run_locked, load_run
from .service import create_run

# The shipped app cannot answer an ask block: it reads the question and this line.
UPDATE_TO_ANSWER = "(حدّث التطبيق للرد · Update the app to answer.)"
ACTIVE = "('queued','leased','running','waiting_input','waiting_takeover')"
_FIELDS = """id, thread_id, seq, role, author_kind, author_agent_id, author_user_id, blocks,
    content, reply_to, run_id, call_id, automated, created_at, client_nonce"""


def message_dto(row: Row[Any], reactions: list[dict[str, Any]] | None = None) -> ThreadMessage:
    blocks = parse_blocks_lenient(row.blocks) if row.blocks is not None else []
    if row.blocks is None and row.content:
        blocks = [{"kind": "text", "text": row.content}]
    role = "agent" if row.role == "assistant" else row.role
    return ThreadMessage(
        id=row.id,
        thread_id=row.thread_id,
        seq=row.seq,
        role=role if role in ("user", "agent", "system") else "system",
        author_kind=row.author_kind or role,
        author_agent_id=row.author_agent_id,
        author_user_id=row.author_user_id,
        blocks=blocks,
        reply_to=row.reply_to,
        run_id=row.run_id,
        call_id=row.call_id,
        automated=bool(row.automated),
        created_at=row.created_at,
        reactions=reactions or [],
    )


async def message_page(
    session: AsyncSession,
    thread_id: str,
    *,
    floor: int,
    limit: int = MESSAGE_PAGE_MAX,
    before: int | None = None,
    around: int | None = None,
) -> MessagePage:
    """The latest messages before ``before``, or a page centred on ``around``; nothing at
    or before ``floor`` (the person's clear cursor)."""
    limit = min(limit, MESSAGE_PAGE_MAX)
    params: dict[str, Any] = dict(thread=thread_id, floor=floor, limit=limit)
    if around is None:
        params["before"] = before
        rows = list(
            (
                await session.execute(
                    text(f"""SELECT {_FIELDS} FROM ln_messages WHERE thread_id = :thread
                        AND seq > :floor AND (CAST(:before AS integer) IS NULL OR seq < :before)
                        ORDER BY seq DESC LIMIT :limit"""),
                    params,
                )
            ).all()
        )
        rows.reverse()
    else:
        params.update(around=around, half=limit // 2)
        rows = list(
            (
                await session.execute(
                    text(f"""(SELECT {_FIELDS} FROM ln_messages WHERE thread_id = :thread
                            AND seq > :floor AND seq < :around ORDER BY seq DESC LIMIT :half)
                        UNION ALL
                        (SELECT {_FIELDS} FROM ln_messages WHERE thread_id = :thread
                            AND seq > :floor AND seq >= :around ORDER BY seq
                            LIMIT :limit - :half)
                        ORDER BY seq"""),
                    params,
                )
            ).all()
        )
        if not any(row.seq == around for row in rows):
            raise LonoraError("message_not_found", 404)
    reactions = await _reactions(session, [row.id for row in rows])
    reply_runs = {
        row.id: row.run_id
        for row in rows
        if row.run_id is not None and row.client_nonce == f"reply:{row.run_id}"
    }
    saved = await saved_by_run(session, thread_id, list(reply_runs.values()))
    messages = [message_dto(row, reactions.get(row.id)) for row in rows]
    for message in messages:
        run_id = reply_runs.get(message.id)
        if run_id is not None:
            message.memories_saved = [SavedMemory(**entry) for entry in saved.get(run_id, [])]
    older = None
    if rows and await session.scalar(
        text("SELECT 1 FROM ln_messages WHERE thread_id = :t AND seq > :f AND seq < :s LIMIT 1"),
        dict(t=thread_id, f=floor, s=rows[0].seq),
    ):
        older = rows[0].seq
    return MessagePage(messages=messages, older_seq=older)


async def thread_snapshot(
    session: AsyncSession, user_id: str, thread_id: str, *, floor: int
) -> dict[str, Any]:
    """What a protocol 2 client opens a chat with: the event cursor to follow from, the
    last page, and the runs at work (11 §10.1)."""
    cursor = await current_v2_cursor(session, user_id)
    thread = (
        await session.execute(
            text("SELECT next_seq - 1 AS seq, group_id FROM ln_threads WHERE id = :id"),
            {"id": thread_id},
        )
    ).one()
    page = await message_page(session, thread_id, floor=floor)
    runs = [
        dict(row)
        for row in (
            await session.execute(
                text(f"""SELECT id, agent_id, status, trigger, created_at FROM ln_runs
                WHERE thread_id = :thread AND status IN {ACTIVE} ORDER BY created_at, id"""),
                {"thread": thread_id},
            )
        ).mappings()
    ]
    group = await session.get(GroupRow, thread.group_id) if thread.group_id else None
    members = [str(m) for m in group.payload.get("member_ids", [])] if group else []
    return {
        "cursor": cursor,
        "seq": thread.seq,
        **page.model_dump(mode="json"),
        "run": _run_json(runs[-1]) if runs else None,
        "active_runs": [_run_json(run) for run in runs],
        "members": members,
    }


async def inbox_state(
    session: AsyncSession, user_id: str, thread_ids: list[str]
) -> dict[str, dict[str, Any]]:
    """Per chat: the unread mark, whether a question waits on the person, and the run at
    work, for a protocol 2 inbox."""
    if not thread_ids:
        return {}
    rows = await session.execute(
        text(f"""SELECT t.id,
                COALESCE(r.unread, false) AS unread,
                r.snoozed_until,
                EXISTS (SELECT 1 FROM ln_runs w WHERE w.thread_id = t.id
                    AND w.status IN ('waiting_input', 'waiting_takeover')) AS pending_ask,
                (SELECT json_build_object('id', a.id, 'status', a.status, 'agent_id', a.agent_id)
                    FROM ln_runs a WHERE a.thread_id = t.id AND a.status IN {ACTIVE}
                    ORDER BY a.created_at DESC, a.id DESC LIMIT 1) AS active_run
            FROM ln_threads t
            LEFT JOIN ln_thread_reads r ON r.thread_id = t.id AND r.user_id = :user
            WHERE t.id = ANY(:ids)"""),
        dict(user=user_id, ids=thread_ids),
    )
    return {
        row.id: {
            "unread": row.unread,
            "pending_ask": row.pending_ask,
            "active_run": row.active_run,
            "snoozed_until": row.snoozed_until,
        }
        for row in rows
    }


def _run_json(run: dict[str, Any]) -> dict[str, Any]:
    return {**run, "created_at": run["created_at"].isoformat()}


async def retry_thread_run(session: AsyncSession, thread_id: str, run_id: str) -> str:
    """A person's retry of a failed reply: one new run with the same input, only when the
    failure stored ``retryable`` (no tool started, so no trade can repeat; 03 §7.15). A
    repeated request returns the same retry."""
    retry = await session.scalar(
        text("SELECT id FROM ln_runs WHERE retry_of_run_id = :id"), {"id": run_id}
    )
    if retry is not None:
        return str(retry)
    run = await load_run(session, run_id)
    if run is None or run.thread_id != thread_id:
        raise LonoraError("run_not_found", 404)
    retryable = await session.scalar(
        text("SELECT retryable AND status = 'failed' FROM ln_runs WHERE id = :id FOR UPDATE"),
        {"id": run_id},
    )
    if not retryable:
        raise LonoraError("run_not_retryable", 409)
    if await current_billing_hold(session) is not None:
        raise LonoraError("billing_hold", 409)
    new = await create_run(
        session,
        thread_id=thread_id,
        agent_id=run.agent_id,
        user_id=run.user_id,
        trigger=run.trigger,
        prompt=run.prompt,
        source_message_id=run.source_message_id,
        client_nonce=f"retry:{run.id}",
        model_pin=run.model_pin,
    )
    await session.execute(
        text("UPDATE ln_runs SET retry_of_run_id = :origin WHERE id = :id"),
        dict(origin=run.id, id=new.id),
    )
    if run.source_message_id is not None:
        await session.execute(
            text("UPDATE ln_messages SET run_id = :run WHERE id = :id"),
            dict(run=new.id, id=run.source_message_id),
        )
    return new.id


async def legacy_projection(session: AsyncSession, items: list[dict[str, Any]]) -> None:
    """compat-shim(after v0.3.0): v2 messages as the shipped app reads them: an agent writes
    as ``assistant``, the text is the blocks' plain text, and an ask asks to update the app."""
    ids = [item["id"] for item in items]
    if not ids:
        return
    stored = {
        row.id: row
        for row in await session.execute(
            text("""SELECT id, role, blocks FROM ln_messages
                WHERE id = ANY(:ids) AND blocks IS NOT NULL"""),
            {"ids": ids},
        )
    }
    for item in items:
        row = stored.get(item["id"])
        if row is None:
            continue
        blocks = parse_blocks_lenient(row.blocks)
        content = blocks_plain_text(blocks)
        if any(block.get("kind") == "ask" for block in blocks):
            content = f"{content}\n\n{UPDATE_TO_ANSWER}".strip()
        item["role"] = "user" if row.role == "user" else "assistant"
        item["content"] = content
        item["rich_content"] = None


async def stop_thread(session: AsyncSession, thread_id: str) -> list[str]:
    """Cancel the thread's unfinished runs and the helpers they started."""
    await session.execute(
        text("SELECT id FROM ln_threads WHERE id = :id FOR NO KEY UPDATE"), {"id": thread_id}
    )
    ids = list(
        await session.scalars(
            text(f"""SELECT id FROM ln_runs WHERE status IN {ACTIVE} AND (thread_id = :thread
                    OR parent_run_id IN (SELECT id FROM ln_runs WHERE thread_id = :thread
                        AND status IN {ACTIVE}))
                ORDER BY created_at, id"""),
            {"thread": thread_id},
        )
    )
    stopped: list[str] = []
    for run_id in ids:
        run = await load_run(session, run_id)
        if run is not None and await cancel_run_locked(session, run=run, reason="stopped"):
            stopped.append(run_id)
    return stopped


async def mark_thread_read(session: AsyncSession, thread_id: str, user_id: str, seq: int) -> None:
    """Max-wins; reading clears the unread mark."""
    await session.execute(
        text("""INSERT INTO ln_thread_reads (thread_id, user_id, space_id, unread, last_read_seq)
            SELECT id, :user, space_id, false, LEAST(:seq, next_seq - 1) FROM ln_threads
            WHERE id = :thread AND space_id IS NOT NULL
            ON CONFLICT (thread_id, user_id) DO UPDATE SET unread = false,
                last_read_seq = GREATEST(ln_thread_reads.last_read_seq, EXCLUDED.last_read_seq)"""),
        dict(thread=thread_id, user=user_id, seq=seq),
    )


async def mark_thread_unread(session: AsyncSession, thread_id: str, user_id: str) -> None:
    await _upsert(session, thread_id, user_id, "unread", True)


async def snooze_thread(
    session: AsyncSession, thread_id: str, user_id: str, until: datetime | None
) -> None:
    await _upsert(session, thread_id, user_id, "snoozed_until", until)


async def _upsert(
    session: AsyncSession, thread_id: str, user_id: str, column: str, value: Any
) -> None:
    await session.execute(
        text(f"""INSERT INTO ln_thread_reads (thread_id, user_id, space_id, {column})
            SELECT id, :user, space_id, :value FROM ln_threads
            WHERE id = :thread AND space_id IS NOT NULL
            ON CONFLICT (thread_id, user_id) DO UPDATE SET {column} = EXCLUDED.{column}"""),
        dict(thread=thread_id, user=user_id, value=value),
    )


async def read_preferences(
    session: AsyncSession, space_id: str, user_id: str
) -> NotificationPreferences:
    row = await _member_preferences(session, space_id, user_id)
    return NotificationPreferences(finish=row.finish, help=row.help, takeover=row.takeover)


async def write_preferences(
    session: AsyncSession, space_id: str, user_id: str, prefs: NotificationPreferences
) -> NotificationPreferences:
    await _member_preferences(session, space_id, user_id)
    await session.execute(
        text("""UPDATE ln_notification_prefs SET finish = :finish, help = :help,
            takeover = :takeover WHERE space_id = :space AND user_id = :user"""),
        dict(space=space_id, user=user_id, **prefs.model_dump()),
    )
    return prefs


async def _member_preferences(session: AsyncSession, space_id: str, user_id: str) -> Row[Any]:
    """A member's row, made on first read; a person outside the space reads nothing."""
    member = await session.scalar(
        text("SELECT 1 FROM ln_space_members WHERE space_id = :space AND user_id = :user"),
        dict(space=space_id, user=user_id),
    )
    if member is None:
        raise LonoraError("space_not_found", 404)
    await session.execute(
        text("""INSERT INTO ln_notification_prefs (space_id, user_id) VALUES (:space, :user)
            ON CONFLICT (space_id, user_id) DO NOTHING"""),
        dict(space=space_id, user=user_id),
    )
    return (
        await session.execute(
            text("""SELECT finish, help, takeover FROM ln_notification_prefs
                WHERE space_id = :space AND user_id = :user"""),
            dict(space=space_id, user=user_id),
        )
    ).one()


async def _reactions(session: AsyncSession, ids: list[str]) -> dict[str, list[dict[str, Any]]]:
    return await reactions_by_message(session, ids) if ids else {}
