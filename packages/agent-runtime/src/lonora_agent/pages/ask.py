"""A page asks its agent in the page's chat and follows the run to its answer (09 §9.4.5)."""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any, cast

from lonora_bus.signals import PostgresSignals
from lonora_bus.v2_events import EVENT_CHANNEL
from lonora_contracts.blocks import blocks_plain_text
from lonora_contracts.pages import PAGE_ANSWER_MAX_LENGTH
from lonora_core.run_state import TERMINAL
from lonora_db.client import Database
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .store import Page

PAGE_ASK_WAIT_SECONDS = 10 * 60
PAGE_ASK_HEARTBEAT_SECONDS = 10
ASK_BUSY = "The agent is busy with someone else's request."
ASK_STILL_WORKING = "The agent is still working. Its answer will be in the chat."
ASK_FAILED = "The agent couldn't answer."
ASK_NO_REPLY = "The agent didn't reply."


def page_reply(page_id: str, title: str, question: str) -> str:
    return f"[{title}](page:{page_id})\n{question}"


async def page_chat(session: AsyncSession, page: Page) -> str | None:
    """The group's chat, or the agent's chat the page was last saved in, else its first."""
    if page.group_id is None and page.agent_id is None:
        return None
    return await session.scalar(
        text("""SELECT t.id FROM ln_threads t
            WHERE t.space_id = :space AND CASE WHEN CAST(:group AS text) IS NOT NULL
                THEN t.group_id = :group ELSE t.agent_id = :agent AND t.group_id IS NULL END
            ORDER BY t.id IS DISTINCT FROM (
                SELECT r.thread_id FROM ln_page_versions v JOIN ln_runs r ON r.id = v.run_id
                WHERE v.page_id = :page ORDER BY v.version DESC LIMIT 1), t.created_at, t.id
            LIMIT 1"""),
        {"space": page.space_id, "group": page.group_id, "agent": page.agent_id, "page": page.id},
    )


async def busy_for_someone_else(
    session: AsyncSession, thread_id: str, agent_id: str, user_id: str
) -> bool:
    return bool(
        await session.scalar(
            text("""SELECT EXISTS (SELECT 1 FROM ln_runs WHERE thread_id = :thread
                AND agent_id = :agent AND user_id <> :user
                AND status IN ('queued','leased','running','waiting_input','waiting_takeover'))"""),
            {"thread": thread_id, "agent": agent_id, "user": user_id},
        )
    )


async def asked_run(session: AsyncSession, thread_id: str, message_id: str) -> str | None:
    """The run that answers the asking message: the one it started, or the one it steered."""
    return await session.scalar(
        text("""SELECT id FROM ln_runs WHERE thread_id = :thread AND source_message_id = :message
            UNION ALL SELECT run_id FROM ln_steering
            WHERE message_id = :message AND run_id IS NOT NULL
            LIMIT 1"""),
        {"thread": thread_id, "message": message_id},
    )


def ask_event(kind: str, **fields: Any) -> bytes:
    return (json.dumps({"type": kind, **fields}, ensure_ascii=False) + "\n").encode()


async def _outcome(db: Database, run_id: str) -> bytes | None:
    async with db.sessions() as session:
        status = await session.scalar(
            text("SELECT status FROM ln_runs WHERE id = :id"), {"id": run_id}
        )
        if status not in TERMINAL:
            return None
        if status != "completed":
            return ask_event("failed", text=ASK_FAILED)
        blocks = await session.scalar(
            text("""SELECT blocks FROM ln_messages WHERE run_id = :id AND role = 'agent'
                ORDER BY seq DESC LIMIT 1"""),
            {"id": run_id},
        )
    reply = blocks_plain_text(list(blocks or [])).strip()
    if not reply:
        return ask_event("failed", text=ASK_NO_REPLY)
    return ask_event("answer", text=reply[:PAGE_ANSWER_MAX_LENGTH])


async def follow_ask(
    db: Database,
    signals: PostgresSignals,
    space_id: str,
    run_id: str,
    *,
    wait_seconds: float = PAGE_ASK_WAIT_SECONDS,
) -> AsyncIterator[bytes]:
    """`working` heartbeats until the run settles, then its answer; the space's event signal
    wakes the check, and the heartbeat re-reads it as a safety net."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + wait_seconds
    async with signals.subscribe(EVENT_CHANNEL) as notices:
        while True:
            outcome = await _outcome(db, run_id)
            if outcome is not None:
                yield outcome
                return
            remaining = deadline - loop.time()
            if remaining <= 0:
                yield ask_event("failed", text=ASK_STILL_WORKING)
                return
            yield ask_event("working")
            try:
                async with asyncio.timeout(min(remaining, PAGE_ASK_HEARTBEAT_SECONDS)):
                    while True:
                        notice = await notices.get()
                        if notice is None or _topic(notice) == f"space:{space_id}":
                            break
            except TimeoutError:
                pass


def _topic(notice: str) -> object:
    try:
        value = json.loads(notice)
    except ValueError:
        return None
    return cast(dict[str, object], value).get("topic") if isinstance(value, dict) else None
