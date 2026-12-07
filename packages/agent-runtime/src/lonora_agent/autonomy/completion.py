# Derived from Rakazo (Apache-2.0): packages/adapters/src/runs/assembly/run-routines.ts
# Derived from Rakazo (Apache-2.0): packages/adapters/src/routines/routine-failure-pause.ts
"""What a finished routine run does to its routine: a spent one-shot is deleted, one
transient failure retries once, repeated failures pause it, and refused model access backs
off (08 §3.8). A billing hold is never a failure."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..prompts import autonomy_prompt as messages
from ..runs.messages import create_message
from ..runs.service import RunRecord, create_run

ROUTINE_RETRY_DELAY = timedelta(minutes=12)
RETRY_NEEDS_NEXT_WAKE_AFTER = timedelta(minutes=30)
ROUTINE_FAILURE_PAUSE_AFTER = 5
BACKOFF_START = timedelta(minutes=5)
BACKOFF_CAP = timedelta(hours=24)
ACCOUNT_REFUSALS = {
    "model_unavailable": "access",
    "model_not_configured": "model",
    "model_unpriced": "model",
}
NOT_FAILURES = {"billing_hold", "superseded", "routine_coalesced"}


def account_backoff(failures: int) -> timedelta:
    return min(BACKOFF_START * 2 ** max(failures - 1, 0), BACKOFF_CAP)


async def _retry(session: AsyncSession, run: RunRecord, routine_id: str) -> None:
    retry = await create_run(
        session,
        thread_id=run.thread_id,
        agent_id=run.agent_id,
        user_id=run.user_id,
        trigger="routine",
        prompt=run.prompt,
        source_message_id=None,
        client_nonce=f"routine-retry:{run.id}",
        routine_id=routine_id,
        wake_at=datetime.now(UTC) + ROUTINE_RETRY_DELAY,
    )
    await session.execute(
        text("UPDATE ln_runs SET retry_of_run_id = :origin WHERE id = :id"),
        {"origin": run.id, "id": retry.id},
    )


async def on_routine_run_complete(
    session: AsyncSession, run: RunRecord, *, error_code: str | None, did_work: bool
) -> None:
    """In the finalizing transaction. `did_work`: a tool call or an assistant message."""
    if run.routine_id is None:
        return
    routine = (
        await session.execute(
            text("""SELECT id, title, agent_id, run_at, next_wake_at, webhook_enabled,
                    account_failures, failure_streak, failure_cause
                FROM ln_routines WHERE id = :id FOR UPDATE"""),
            {"id": run.routine_id},
        )
    ).one_or_none()
    if routine is None or error_code in NOT_FAILURES:
        return
    if error_code is None:
        if routine.run_at is not None and routine.next_wake_at is None:
            if not routine.webhook_enabled:
                await session.execute(
                    text("DELETE FROM ln_routines WHERE id = :id"), {"id": routine.id}
                )
                return
        await session.execute(
            text("""UPDATE ln_routines SET account_failures = 0, failure_streak = 0,
                    failure_cause = NULL WHERE id = :id"""),
            {"id": routine.id},
        )
        return
    now = datetime.now(UTC)
    refusal = ACCOUNT_REFUSALS.get(error_code)
    if refusal is not None:
        failures = routine.account_failures + 1
        await session.execute(
            text("""UPDATE ln_routines SET account_failures = :failures,
                    next_wake_at = CASE WHEN next_wake_at IS NULL THEN NULL
                        ELSE greatest(next_wake_at, :until) END
                WHERE id = :id"""),
            {"id": routine.id, "failures": failures, "until": now + account_backoff(failures)},
        )
        return
    streak = routine.failure_streak + 1 if routine.failure_cause == error_code else 1
    if streak >= ROUTINE_FAILURE_PAUSE_AFTER:
        await session.execute(
            text("""UPDATE ln_routines SET failure_streak = :streak, failure_cause = :cause,
                    failure_paused = true, failure_paused_at = now(), active = false
                WHERE id = :id"""),
            {"id": routine.id, "streak": streak, "cause": error_code[:16]},
        )
        notice = messages.ROUTINE_FAILURE_PAUSED.format(name=routine.title, count=streak)
        await create_message(
            session,
            thread_id=run.thread_id,
            agent_id=run.agent_id,
            role="system",
            blocks=[{"kind": "text", "text": notice}],
            client_nonce=f"routine-paused:{run.id}",
            automated=True,
        )
        return
    await session.execute(
        text(
            "UPDATE ln_routines SET failure_streak = :streak, failure_cause = :cause WHERE id = :id"
        ),
        {"id": routine.id, "streak": streak, "cause": error_code[:16]},
    )
    if error_code != "model_transient" or did_work:
        return
    already_retry = await session.scalar(
        text("SELECT retry_of_run_id IS NOT NULL FROM ln_runs WHERE id = :id"), {"id": run.id}
    )
    effects = await session.scalar(
        text("SELECT EXISTS (SELECT 1 FROM ln_external_effects WHERE run_id = :id)"),
        {"id": run.id},
    )
    far = routine.next_wake_at is None or routine.next_wake_at - now > RETRY_NEEDS_NEXT_WAKE_AFTER
    if not already_retry and not effects and far:
        await _retry(session, run, routine.id)
