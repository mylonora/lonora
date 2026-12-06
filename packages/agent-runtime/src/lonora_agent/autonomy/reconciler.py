"""The leader's routine pass: end routines past their end date (08 §3.6 (e)). Waking due
routines needs no leader, since every Worker's timers fire an occurrence once."""

from lonora_db.client import Database
from sqlalchemy import text

from .routines import ROUTINE_FIELDS
from .wake import end_routine

RECONCILE_INTERVAL = 30


async def reconcile_routines(db: Database) -> None:
    async with db.sessions.begin() as session:
        if not await session.scalar(
            text("SELECT pg_try_advisory_xact_lock(hashtext('routine_reconciler'))")
        ):
            return
        ended = (
            await session.execute(
                text(f"""SELECT {ROUTINE_FIELDS} FROM ln_routines
                    WHERE ends_at < now() AND space_id IS NOT NULL
                      AND NOT EXISTS (SELECT 1 FROM ln_runs r WHERE r.routine_id = ln_routines.id
                          AND r.status IN ('queued', 'leased', 'running', 'waiting_takeover'))
                    FOR UPDATE SKIP LOCKED"""),
            )
        ).all()
        for routine in ended:
            await end_routine(session, routine)
