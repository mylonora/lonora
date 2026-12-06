# Derived from Rakazo (Apache-2.0): packages/adapters/src/routines/strategic-initiative.ts
"""The daily check-in (08 §6): once a day an agent with stale open scratchpad work gets one
run that may only remind or ask, and work forgotten for two weeks is parked."""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from lonora_db.client import Database
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.billing.hold import current_billing_hold
from ..prompts.work_prompt import CHECK_IN_PROMPT, check_in_item
from ..runs.service import RUN_READY_CHANNEL, create_run

CHECK_IN_INTERVAL = timedelta(hours=24)
FAILED_CHECK_IN_BACKOFF = timedelta(days=7)
STALE_ITEM = timedelta(hours=12)
PARK_ITEM = timedelta(days=14)
MAX_ITEMS_IN_PROMPT = 5
MAX_STALE_ITEMS_SCANNED = 50
CHECK_IN_SAFE_TOOLS = frozenset({"ask_user"})
CHECK_IN_NONCE_PREFIX = "strategic-initiative"
SWEEP_EVERY_SECONDS = 3600


def is_check_in(client_nonce: str | None) -> bool:
    return bool(client_nonce and client_nonce.startswith(CHECK_IN_NONCE_PREFIX + ":"))


def check_in_tool_allowed(client_nonce: str | None, tool_name: str) -> bool:
    """The dispatch-time guard: a check-in can call nothing but the safe tools."""
    return not is_check_in(client_nonce) or tool_name in CHECK_IN_SAFE_TOOLS


def check_in_prompt(items: Sequence[Any]) -> str:
    return CHECK_IN_PROMPT.format(
        items="\n".join(
            check_in_item(number, item.title, item.notes)
            for number, item in enumerate(items[:MAX_ITEMS_IN_PROMPT], start=1)
        )
    )


async def park_forgotten_open_work(session: AsyncSession, now: datetime) -> int:
    """Park open items untouched for 14 days, except those a pending follow-up names."""
    result = await session.execute(
        text("""UPDATE ln_scratchpad_items i SET status = 'parked', updated_at = :now
            WHERE i.status = 'open' AND i.updated_at <= :cutoff
              AND NOT EXISTS (SELECT 1 FROM ln_routines r
                  WHERE r.agent_id = i.agent_id AND r.active AND r.missed_at IS NULL
                    AND position(r.id IN i.notes) > 0)"""),
        {"now": now, "cutoff": now - PARK_ITEM},
    )
    return result.rowcount or 0  # type: ignore[attr-defined]


async def sweep_check_ins(session: AsyncSession, now: datetime) -> int:
    """Enqueue today's check-in for every eligible agent; nothing during a billing hold."""
    if await current_billing_hold(session) is not None:
        return 0
    await park_forgotten_open_work(session, now)
    agents = (
        await session.execute(
            text("""SELECT a.id, a.space_id, m.user_id, t.id AS thread_id
                FROM ln_agents a
                JOIN ln_space_members m ON m.space_id = a.space_id AND m.role = 'owner'
                JOIN LATERAL (SELECT id FROM ln_threads
                    WHERE agent_id = a.id AND kind = 'chat' ORDER BY created_at LIMIT 1) t ON true
                WHERE a.archived_at IS NULL
                  AND coalesce((a.settings ->> 'daily_check_ins')::boolean, true)
                  AND EXISTS (SELECT 1 FROM ln_scratchpad_items i
                      WHERE i.agent_id = a.id AND i.user_id = m.user_id AND i.status = 'open'
                        AND i.updated_at <= :stale)
                  AND NOT EXISTS (SELECT 1 FROM ln_runs r
                      WHERE r.agent_id = a.id AND r.client_nonce LIKE :prefix
                        AND (r.created_at > :day
                          OR (r.status = 'failed' AND r.created_at > :backoff
                              AND r.error_code IS DISTINCT FROM 'billing_hold')))"""),
            {
                "stale": now - STALE_ITEM,
                "prefix": CHECK_IN_NONCE_PREFIX + ":%",
                "day": now - CHECK_IN_INTERVAL,
                "backoff": now - FAILED_CHECK_IN_BACKOFF,
            },
        )
    ).all()
    started = 0
    for agent in agents:
        items = (
            await session.execute(
                text("""SELECT title, notes FROM ln_scratchpad_items
                    WHERE agent_id = :agent AND user_id = :user AND status = 'open'
                      AND updated_at <= :stale
                    ORDER BY updated_at, id LIMIT :limit"""),
                {
                    "agent": agent.id,
                    "user": agent.user_id,
                    "stale": now - STALE_ITEM,
                    "limit": MAX_STALE_ITEMS_SCANNED,
                },
            )
        ).all()
        run = await create_run(
            session,
            thread_id=agent.thread_id,
            agent_id=agent.id,
            user_id=agent.user_id,
            trigger="routine",
            prompt=check_in_prompt(items),
            source_message_id=None,
            client_nonce=f"{CHECK_IN_NONCE_PREFIX}:{agent.id}:{now.astimezone(UTC).date()}",
        )
        await session.execute(
            text("SELECT pg_notify(:channel, :id)"), {"channel": RUN_READY_CHANNEL, "id": run.id}
        )
        started += 1
    return started


async def check_in_sweep(db: Database) -> None:
    async with db.sessions.begin() as session:
        await sweep_check_ins(session, datetime.now(UTC))
