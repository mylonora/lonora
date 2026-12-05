"""Remind an owner once per waiting episode and expire stale runs safely."""

from dataclasses import dataclass
from typing import Any

from lonora_bus.event_store import append_event
from lonora_contracts.domain import new_id
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from ..prompts.run_status_prompt import stuck_work_stopped
from .claim import cancel_run_locked, load_run, lock_run_thread
from .service import RunRecord

STUCK_WORK_NOTIFY_AFTER = 4 * 60 * 60
STUCK_WORK_EXPIRE_AFTER = 24 * 60 * 60


@dataclass(frozen=True)
class StuckWorkPolicy:
    notify_after: int = STUCK_WORK_NOTIFY_AFTER
    expire_after: int = STUCK_WORK_EXPIRE_AFTER

    def __post_init__(self) -> None:
        if any(
            not 60 <= seconds <= 30 * 24 * 60 * 60
            for seconds in (self.notify_after, self.expire_after)
        ):
            raise ValueError("Stuck-work intervals must be between one minute and 30 days")


async def _write_stop_notice(session: AsyncSession, run: RunRecord) -> None:
    message_id = new_id()
    body = stuck_work_stopped(run.status)
    blocks = [{"kind": "meta", "text": body}]
    statement = text("""INSERT INTO ln_messages (
            id, thread_id, agent_id, space_id, seq, role, content, created_at,
            author_kind, blocks, attachment_ids, mentions, client_nonce
        )
        SELECT :id, id, :agent, space_id, next_seq, 'system', :body, now(),
               'system', :blocks, '[]', '{}', :nonce
        FROM ln_threads WHERE id = :thread
        ON CONFLICT (thread_id, client_nonce) DO NOTHING RETURNING seq""").bindparams(
        bindparam("blocks", type_=JSONB),
    )
    seq = await session.scalar(
        statement,
        dict(
            id=message_id,
            body=body,
            blocks=blocks,
            thread=run.thread_id,
            agent=run.agent_id,
            nonce=f"stuck-expired:{run.id}",
        ),
    )
    if seq is None:
        return
    await session.execute(
        text("UPDATE ln_threads SET next_seq = next_seq + 1 WHERE id = :thread"),
        {"thread": run.thread_id},
    )
    await append_event(
        session,
        thread_id=run.thread_id,
        kind="thread.message.created",
        agent_id=run.agent_id,
        run_id=run.id,
        payload={"message_id": message_id, "seq": seq, "role": "system", "blocks": blocks},
    )


async def process_stuck_runs(session: AsyncSession, policy: StuckWorkPolicy) -> None:
    candidates = (
        await session.execute(
            text("""SELECT r.id, r.status, r.updated_at, greatest(r.updated_at, r.wake_at) AS episode,
                           greatest(r.updated_at, r.wake_at) <= now() - make_interval(secs => :expire) AS expired
                    FROM ln_runs r WHERE r.status IN ('queued', 'waiting_takeover')
                      AND r.client_nonce IS NOT NULL AND r.space_id IS NOT NULL
                      AND greatest(r.updated_at, r.wake_at) <= now() - make_interval(secs => :earliest)
                      AND (greatest(r.updated_at, r.wake_at) <= now() - make_interval(secs => :expire)
                           OR NOT EXISTS (SELECT 1 FROM ln_events e WHERE e.run_id = r.id
                               AND e.kind = 'thread.meta' AND e.payload->>'notice' = 'stuck'
                               AND e.created_at >= greatest(r.updated_at, r.wake_at)))
                    ORDER BY greatest(r.updated_at, r.wake_at) LIMIT 100"""),
            dict(
                earliest=min(policy.notify_after, policy.expire_after), expire=policy.expire_after
            ),
        )
    ).all()
    for candidate in candidates:
        if await lock_run_thread(session, candidate.id) is None:
            continue
        run = await load_run(session, candidate.id)
        if run is None or run.status != candidate.status:
            continue
        if candidate.expired:
            if await cancel_run_locked(
                session,
                run=run,
                reason="stuck_work",
                updated_at=candidate.updated_at,
                error_message=stuck_work_stopped(run.status),
            ):
                await _write_stop_notice(session, run)
            continue
        unchanged = await session.scalar(
            text("""SELECT 1 FROM ln_runs WHERE id = :id AND updated_at = :observed AND status = :status
                    AND NOT EXISTS (SELECT 1 FROM ln_events e WHERE e.run_id = :id
                        AND e.kind = 'thread.meta' AND e.payload->>'notice' = 'stuck'
                        AND e.created_at >= :episode)"""),
            dict(
                id=run.id,
                observed=candidate.updated_at,
                status=run.status,
                episode=candidate.episode,
            ),
        )
        if unchanged:
            payload: dict[str, Any] = {
                "notice": "stuck",
                "status": run.status,
                "waited_since": candidate.episode.isoformat(),
            }
            await append_event(
                session,
                thread_id=run.thread_id,
                agent_id=run.agent_id,
                run_id=run.id,
                kind="thread.meta",
                payload=payload,
            )
