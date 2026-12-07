"""What a routine run's assembly needs from its routine (08 §3.7)."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..prompts.routine_prompt import late_routine_run_instruction, routine_run_instruction
from ..runs.service import RunRecord
from .schedule import parse_time

LATE_ROUTINE_RUN = timedelta(minutes=15)


@dataclass(frozen=True)
class RoutineTurn:
    routine_id: str
    in_chat: bool
    note: str
    late_note: str | None


def due_at(run: RunRecord) -> datetime | None:
    """The occurrence a timer run was due for: its nonce carries it, as the claim clears
    `wake_at`."""
    prefix = f"routine-timer:{run.routine_id}:"
    if not run.client_nonce.startswith(prefix):
        return None
    return parse_time(run.client_nonce[len(prefix) :])


async def routine_turn(session: AsyncSession, run: RunRecord, now: datetime) -> RoutineTurn | None:
    if run.trigger != "routine" or run.routine_id is None:
        return None
    routine = (
        await session.execute(
            text("""SELECT title, in_chat, ends_at, next_wake_at, timezone
                FROM ln_routines WHERE id = :id"""),
            {"id": run.routine_id},
        )
    ).one_or_none()
    if routine is None:
        return None
    last_run = routine.ends_at is not None and routine.next_wake_at is None
    due = due_at(run)
    late = due is not None and now - due >= LATE_ROUTINE_RUN
    return RoutineTurn(
        routine_id=run.routine_id,
        in_chat=routine.in_chat,
        note=routine_run_instruction(
            routine.title or "", alongside_chat=not routine.in_chat, last_run=last_run
        ),
        late_note=late_routine_run_instruction(due, now, routine.timezone)
        if late and due is not None
        else None,
    )
