"""Return a finished helper's or agent request's outcome to whoever waits on it, once."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .returns import return_agent_message_outcome, return_helper_outcome

_RUN = """SELECT id, trigger, status, error_code, result, parent_run_id, thread_id, agent_id,
    user_id FROM ln_runs WHERE {where}"""


async def return_run_outcome(session: AsyncSession, run_id: str) -> None:
    run = (await session.execute(text(_RUN.format(where="id = :id")), {"id": run_id})).one()
    if run.trigger == "helper":
        await return_helper_outcome(session, run)
    elif run.trigger == "agent_message":
        await return_agent_message_outcome(session, run)


async def return_pending_outcomes(session: AsyncSession) -> None:
    """Deliver the outcomes a billing hold deferred (08 §3.11)."""
    rows = (
        await session.execute(
            text(
                _RUN.format(
                    where="""status IN ('completed','failed','cancelled')
                        AND trigger IN ('helper','agent_message')
                        AND outcome_returned_at IS NULL
                        AND finished_at > now() - interval '7 days'
                    ORDER BY finished_at FOR UPDATE SKIP LOCKED"""
                )
            )
        )
    ).all()
    for run in rows:
        if run.trigger == "helper":
            await return_helper_outcome(session, run)
        else:
            await return_agent_message_outcome(session, run)
