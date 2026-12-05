"""Write sequenced events in the transaction that changes a thread."""

from dataclasses import dataclass
from math import isfinite
from typing import Any, cast

from lonora_contracts.agent_errors import RunHistoryWriteError
from lonora_contracts.runs import Lease
from lonora_core.user_error import LonoraError
from sqlalchemy import JSON, bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True)
class EventRef:
    cursor: int
    seq: int


def _clean(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _clean(item)
            for key, item in cast(dict[object, object], value).items()
            if isinstance(key, str)
        }
    if isinstance(value, (tuple, list)):
        return [_clean(item) for item in cast(list[object] | tuple[object, ...], value)]
    if isinstance(value, str):
        return value[:100_000]
    if isinstance(value, float) and not isfinite(value):
        return None
    if isinstance(value, (str, bool, int, float)) or value is None:
        return value
    return None


async def append_event(
    session: AsyncSession,
    *,
    thread_id: str,
    kind: str,
    payload: dict[str, Any],
    agent_id: str | None = None,
    run_id: str | None = None,
    transient: bool = False,
    lease: Lease | None = None,
    activity: bool = False,
) -> EventRef:
    """Use the thread's row lock to keep event numbers in commit order."""
    if lease is not None:
        if run_id not in (None, lease.run_id):
            raise RunHistoryWriteError("run_lease_lost")
        run_id = lease.run_id
        await session.execute(
            text("SELECT id FROM ln_threads WHERE id = :thread FOR NO KEY UPDATE"),
            {"thread": thread_id},
        )
        active = await session.scalar(
            text("""SELECT id FROM ln_runs WHERE id = :run AND thread_id = :thread
                AND status = 'running' AND lease_owner = :owner AND lease_fence = :fence
                AND lease_expires_at > now() FOR UPDATE"""),
            dict(run=run_id, thread=thread_id, owner=lease.owner, fence=lease.fence),
        )
        if active is None:
            raise RunHistoryWriteError("run_lease_lost")
        if activity:
            await session.execute(
                text("""UPDATE ln_runs SET first_response_at = now() WHERE id = :run
                    AND lease_owner = :owner AND lease_fence = :fence AND first_response_at IS NULL"""),
                dict(run=run_id, owner=lease.owner, fence=lease.fence),
            )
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
                payload=_clean(payload),
                agent_id=agent_id,
                run_id=run_id,
                transient=transient,
            ),
        )
    ).one_or_none()
    if event is None:
        raise LonoraError("thread_not_found", 404)
    return EventRef(event.cursor, event.seq)
