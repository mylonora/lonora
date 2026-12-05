"""Write sequenced events in the transaction that changes a thread."""

from dataclasses import dataclass
from typing import Any

from lonora_core.user_error import LonoraError
from sqlalchemy import JSON, bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True)
class EventRef:
    cursor: int
    seq: int


async def append_event(
    session: AsyncSession,
    *,
    thread_id: str,
    kind: str,
    payload: dict[str, Any],
    agent_id: str | None = None,
    run_id: str | None = None,
    transient: bool = False,
) -> EventRef:
    """Use the thread's row lock to keep event numbers in commit order."""
    statement = text("""WITH next AS (
        UPDATE ln_threads SET next_event_seq = next_event_seq + 1
        WHERE id = :thread_id AND space_id IS NOT NULL
        RETURNING owner_id, space_id, next_event_seq - 1 AS seq
    )
    INSERT INTO ln_events (owner_id, space_id, thread_id, agent_id, run_id, kind, payload,
                           seq, transient, created_at)
    SELECT owner_id, space_id, :thread_id, :agent_id, :run_id, :kind, :payload, seq, :transient, now()
    FROM next
    RETURNING cursor, seq""").bindparams(bindparam("payload", type_=JSON))
    event = (
        await session.execute(
            statement,
            dict(
                thread_id=thread_id,
                kind=kind,
                payload=payload,
                agent_id=agent_id,
                run_id=run_id,
                transient=transient,
            ),
        )
    ).one_or_none()
    if event is None:
        raise LonoraError("thread_not_found", 404)
    return EventRef(event.cursor, event.seq)
