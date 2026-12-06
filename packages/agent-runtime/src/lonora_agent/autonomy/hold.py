"""What autonomy does during a billing hold (08 §3.11.1).

Nothing that would call a model starts: prompt routine occurrences are skipped with one
history row per hold episode, one-shots due then are marked missed, and watch fires are
suppressed without consuming the change.
"""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Row
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.billing.hold import HoldState
from ..runs.service import insert_terminal_history_run
from .routines import timing_of
from .schedule import next_wake


def hold_history_nonce(routine_id: str, hold: HoldState) -> str:
    return f"billing-hold:{routine_id}:{hold.since.isoformat()}"


async def record_hold_skip(
    session: AsyncSession,
    routine: Row[Any],
    thread_id: str,
    scheduled_for: datetime,
    hold: HoldState,
) -> None:
    """One `skipped: billing_hold` history row per routine per hold episode."""
    await insert_terminal_history_run(
        session,
        thread_id=thread_id,
        agent_id=routine.agent_id,
        user_id=routine.created_by_user_id,
        routine_id=routine.id,
        client_nonce=hold_history_nonce(routine.id, hold),
        wake_at=scheduled_for,
    )


def _recurring(routine: Row[Any]) -> bool:
    return bool(routine.cron or routine.interval_seconds)


async def _miss_one_shot(session: AsyncSession, routine_id: str, scheduled_for: datetime) -> bool:
    return (
        await session.scalar(
            text("""UPDATE ln_routines SET active = false, next_wake_at = NULL, missed_at = now()
                WHERE id = :id AND active AND next_wake_at = :due RETURNING id"""),
            {"id": routine_id, "due": scheduled_for},
        )
        is not None
    )


async def _rearm(
    session: AsyncSession, routine: Row[Any], scheduled_for: datetime, now: datetime
) -> datetime | None:
    nxt = next_wake(timing_of(routine), after=now, anchor=scheduled_for, ends_at=routine.ends_at)
    await session.execute(
        text("""UPDATE ln_routines SET next_wake_at = :next,
                next_run_at = coalesce(:next, next_run_at),
                active = (CAST(:next AS timestamptz) IS NOT NULL OR webhook_enabled)
            WHERE id = :id AND active AND next_wake_at = :due"""),
        {"id": routine.id, "next": nxt, "due": scheduled_for},
    )
    return nxt


async def skip_occurrence_for_hold(
    session: AsyncSession,
    routine: Row[Any],
    thread_id: str,
    scheduled_for: datetime,
    hold: HoldState,
) -> None:
    """A prompt routine's occurrence during a hold: a one-shot is missed, a recurring one
    moves to its next occurrence after now; neither runs (08 §3.11.1)."""
    if _recurring(routine):
        await _rearm(session, routine, scheduled_for, datetime.now(UTC))
    else:
        await _miss_one_shot(session, routine.id, scheduled_for)
    await record_hold_skip(session, routine, thread_id, scheduled_for, hold)


async def suppress_watch_fire_for_hold(
    session: AsyncSession,
    routine: Row[Any],
    thread_id: str,
    scheduled_for: datetime,
    nxt: datetime,
    hold: HoldState,
) -> None:
    """A generic watch found a change during a hold: check again later, but keep the old
    state so the change is still seen after resume."""
    await session.execute(
        text("UPDATE ln_routines SET next_wake_at = :next WHERE id = :id"),
        {"id": routine.id, "next": nxt},
    )
    await record_hold_skip(session, routine, thread_id, scheduled_for, hold)
