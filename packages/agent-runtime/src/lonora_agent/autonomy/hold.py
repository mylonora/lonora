"""What autonomy does during a billing hold and how it resumes (08 §3.11).

Nothing that would call a model starts: prompt routine occurrences are skipped with one
history row per hold episode, one-shots due then are marked missed, and watch fires are
suppressed without consuming the change. Resume re-arms everything from now, with no
catch-up, once per hold episode.
"""

from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any

from lonora_bus.v2_events import publish_change
from lonora_db.client import Database
from sqlalchemy import text
from sqlalchemy.engine import Row
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.billing.hold import HoldState, current_billing_hold, owner_ids
from ..models.billing.subscription import read_subscription, subscription_active
from ..models.config import load_current_config
from ..notifications import push
from ..runs.jobs import record_marker
from ..runs.service import insert_terminal_history_run
from .routines import ROUTINE_FIELDS, timing_of
from .schedule import next_wake

RESUME_BATCH = 200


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


@dataclass(frozen=True)
class ResumeReport:
    skipped: str | None = None
    routines_rearmed: int = 0
    one_shots_missed: int = 0
    watches_reevaluated: int = 0
    market_watches_reevaluated: int = 0


def resume_receipt(hold_since: str) -> str:
    return f"resume-after-hold:{hold_since}"


async def _billing_clear(session: AsyncSession) -> bool:
    if await current_billing_hold(session) is not None:
        return False
    config = await load_current_config(session)
    balance = await session.scalar(
        text("SELECT balance_micros FROM ln_credit_accounts WHERE id = 'customer'")
    )
    return (
        config is not None
        and balance is not None
        and balance > config.minimum_balance_micros
        and subscription_active(await read_subscription(session), datetime.now(UTC))
    )


async def _resume_batch(session: AsyncSession, after: str) -> tuple[list[Row[Any]], ResumeReport]:
    """Re-arm one batch of routines of active agents in running spaces from now."""
    rows = list(
        (
            await session.execute(
                text(f"""SELECT {ROUTINE_FIELDS} FROM ln_routines r
                WHERE r.id > :after AND r.active AND NOT r.failure_paused
                  AND r.space_id IS NOT NULL
                  AND EXISTS (SELECT 1 FROM ln_agents a WHERE a.id = r.agent_id
                      AND a.archived_at IS NULL)
                  AND NOT EXISTS (SELECT 1 FROM ln_space_settings s WHERE s.space_id = r.space_id
                      AND s.key = 'paused' AND s.value = 'true'::jsonb)
                ORDER BY r.id LIMIT :limit FOR UPDATE"""),
                {"after": after, "limit": RESUME_BATCH},
            )
        ).all()
    )
    now = datetime.now(UTC)
    rearmed = missed = watches = markets = 0
    for routine in rows:
        watch: dict[str, Any] = routine.watch or {}
        if routine.kind == "watch" and watch.get("kind") == "market":
            await session.execute(
                text("""UPDATE ln_routines SET watch_state = jsonb_set(
                        coalesce(watch_state, '{}'::jsonb), '{next_check}', to_jsonb(:now))
                    WHERE id = :id"""),
                {"id": routine.id, "now": now.isoformat()},
            )
            markets += 1
        elif routine.kind == "watch":
            await session.execute(
                text("UPDATE ln_routines SET next_wake_at = now() WHERE id = :id"),
                {"id": routine.id},
            )
            watches += 1
        elif routine.next_wake_at is None:
            continue
        elif _recurring(routine):
            if routine.ends_at is None or routine.ends_at > now:
                await _rearm(session, routine, routine.next_wake_at, now)
                rearmed += 1
        elif routine.next_wake_at <= now:
            missed += await _miss_one_shot(session, routine.id, routine.next_wake_at)
    return rows, ResumeReport(None, rearmed, missed, watches, markets)


async def resume_after_hold(db: Database, payload: Mapping[str, Any]) -> ResumeReport:
    """The `resume_after_hold` Worker job, once per hold episode (08 §3.11.2). Runs cancelled
    by the hold, answered cards and the trading journal are left as they are."""
    since = str(payload["hold_since"])
    receipt = resume_receipt(since)
    async with db.sessions.begin() as session:
        stored = await session.scalar(
            text("SELECT result FROM ln_effect_receipts WHERE key = :key"), {"key": receipt}
        )
        if stored is not None:
            return ResumeReport(**stored)
        if not await _billing_clear(session):
            return ResumeReport(skipped="hold_active")
    totals = ResumeReport()
    after = ""
    while True:
        async with db.sessions.begin() as session:
            rows, batch = await _resume_batch(session, after)
        totals = ResumeReport(
            None,
            totals.routines_rearmed + batch.routines_rearmed,
            totals.one_shots_missed + batch.one_shots_missed,
            totals.watches_reevaluated + batch.watches_reevaluated,
            totals.market_watches_reevaluated + batch.market_watches_reevaluated,
        )
        if len(rows) < RESUME_BATCH:
            break
        after = rows[-1].id
    async with db.sessions.begin() as session:
        if await record_marker(session, receipt, asdict(totals)):
            # One push per resume (11 §8); open apps re-read billing.
            owners = await owner_ids(session)
            if await record_marker(
                session,
                f"billing:billing.resumed:{since}",
                {"kind": "billing", "key": "billing.resumed"},
            ):
                await push.notify_owner(
                    session, owners, key="billing.resumed", hold_reason=None, since=since
                )
            await publish_change(session, owners, "billing")
    return totals
