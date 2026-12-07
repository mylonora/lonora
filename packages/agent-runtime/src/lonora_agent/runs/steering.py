"""Keep messages that steer a run durable until a turn consumes them."""

from lonora_contracts.domain import new_id
from lonora_core.user_error import LonoraError
from sqlalchemy import String, bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession

from ..prompts.run_status_prompt import STEERING_CONTINUATION_PROMPT
from ..runtime.port import SteeringItem
from .claim import Claim, lock_run_thread, require_active_lease
from .service import RunModelPin, RunRecord, RunTrigger, create_run, supersede_queued

PERSON_TRIGGERS = {"user", "follow_up", "resume", "call_end", "reaction"}


async def enqueue_steering(
    session: AsyncSession,
    *,
    thread_id: str,
    agent_id: str,
    user_id: str,
    message_id: str,
    origin: RunTrigger = "user",
    run_id: str | None = None,
) -> None:
    scope = await session.scalar(
        text("""SELECT t.space_id FROM ln_threads t
                JOIN ln_agents a ON a.id = :agent AND a.space_id = t.space_id
                JOIN ln_space_members m ON m.space_id = t.space_id AND m.user_id = :user_id
                JOIN ln_messages msg ON msg.id = :message AND msg.thread_id = t.id
                WHERE t.id = :thread FOR UPDATE OF t"""),
        dict(thread=thread_id, agent=agent_id, user_id=user_id, message=message_id),
    )
    if scope is None:
        raise LonoraError("message_not_found", 404)
    if run_id is not None and not await session.scalar(
        text("""SELECT 1 FROM ln_runs WHERE id = :id AND thread_id = :thread AND agent_id = :agent
                  AND user_id = :user_id AND status IN ('queued','leased','running')"""),
        dict(id=run_id, thread=thread_id, agent=agent_id, user_id=user_id),
    ):
        run_id = None
    await session.execute(
        text("""INSERT INTO ln_steering (
                    id, space_id, run_id, agent_id, user_id, message_id, origin_trigger, consumed
                ) VALUES (:id, :space, :run, :agent, :user_id, :message, :origin, false)
                ON CONFLICT (message_id, agent_id) DO NOTHING"""),
        dict(
            id=new_id(),
            space=scope,
            run=run_id,
            agent=agent_id,
            user_id=user_id,
            message=message_id,
            origin=origin,
        ),
    )


async def admit_message(
    session: AsyncSession,
    *,
    thread_id: str,
    agent_id: str,
    user_id: str,
    message_id: str,
    prompt: str,
    client_nonce: str | None = None,
) -> RunRecord | None:
    """A person's message steers the agent's running run, else starts a new one that
    replaces earlier queued work; returns the new run."""
    active = await session.scalar(
        text("""SELECT id FROM ln_runs WHERE thread_id = :thread AND agent_id = :agent
                  AND status IN ('leased','running') ORDER BY created_at DESC LIMIT 1"""),
        dict(thread=thread_id, agent=agent_id),
    )
    if active is not None:
        await enqueue_steering(
            session,
            thread_id=thread_id,
            agent_id=agent_id,
            user_id=user_id,
            message_id=message_id,
            run_id=active,
        )
        return None
    run = await create_run(
        session,
        thread_id=thread_id,
        agent_id=agent_id,
        user_id=user_id,
        trigger="user",
        prompt=prompt,
        source_message_id=message_id,
        client_nonce=client_nonce or f"message:{message_id}",
    )
    await supersede_queued(session, thread_id=thread_id, agent_id=agent_id, new_run_id=run.id)
    return run


async def claim_steering(
    session: AsyncSession,
    claim: Claim,
    seen: frozenset[str],
) -> tuple[SteeringItem, ...]:
    run = claim.run
    await lock_run_thread(session, run.id)
    await require_active_lease(session, claim.lease)
    statement = text("""WITH chosen AS (
        SELECT s.id, s.origin_trigger, m.content, m.seq
        FROM ln_steering s JOIN ln_messages m ON m.id = s.message_id
        WHERE m.thread_id = :thread AND s.user_id = :user_id AND s.agent_id = :agent
          AND s.space_id = :space AND NOT s.consumed AND NOT (s.id = ANY(:seen))
          AND (s.claimed_attempt IS NULL OR s.claimed_attempt < :attempt)
          AND (s.run_id = :run OR (s.run_id IS NULL AND :conversational))
        FOR UPDATE OF s
    )
    UPDATE ln_steering s SET run_id = :run, claimed_at = now(), claimed_attempt = :attempt
    FROM chosen c WHERE s.id = c.id RETURNING s.id, c.origin_trigger, c.content, c.seq""").bindparams(
        bindparam("seen", type_=ARRAY(String)),
    )
    rows = (
        await session.execute(
            statement,
            dict(
                thread=run.thread_id,
                user_id=run.user_id,
                agent=run.agent_id,
                space=run.space_id,
                seen=list(seen),
                attempt=claim.attempt_number,
                run=run.id,
                conversational=run.trigger in PERSON_TRIGGERS,
            ),
        )
    ).all()
    return tuple(
        SteeringItem(row.id, row.content, row.origin_trigger or "user")
        for row in sorted(rows, key=lambda row: row.seq)
    )


async def consume_steering(session: AsyncSession, claim: Claim) -> None:
    await session.execute(
        text("""UPDATE ln_steering SET consumed = true
                WHERE run_id = :id AND claimed_attempt = :attempt AND NOT consumed"""),
        dict(id=claim.run.id, attempt=claim.attempt_number),
    )


async def release_steering(session: AsyncSession, run_id: str) -> None:
    await session.execute(
        text("""UPDATE ln_steering SET run_id = NULL, claimed_at = NULL, claimed_attempt = NULL
                WHERE run_id = :id AND NOT consumed"""),
        {"id": run_id},
    )


async def create_pending_steering_run(
    session: AsyncSession, finished: RunRecord
) -> RunRecord | None:
    first = (
        await session.execute(
            text("""SELECT s.id, s.user_id, s.message_id, s.origin_trigger, s.model_pin
                FROM ln_steering s JOIN ln_messages m ON m.id = s.message_id
                JOIN ln_space_members member ON member.space_id = s.space_id AND member.user_id = s.user_id
                JOIN ln_agents a ON a.id = s.agent_id AND a.archived_at IS NULL
                WHERE m.thread_id = :thread AND s.agent_id = :agent AND s.space_id = :space
                  AND s.run_id IS NULL AND NOT s.consumed
                ORDER BY m.seq LIMIT 1"""),
            dict(thread=finished.thread_id, agent=finished.agent_id, space=finished.space_id),
        )
    ).one_or_none()
    if first is None:
        return None
    origin = first.origin_trigger
    trigger: RunTrigger = (
        origin if origin in ("routine", "webhook", "agent_message") else "follow_up"
    )
    run = await create_run(
        session,
        thread_id=finished.thread_id,
        agent_id=finished.agent_id,
        user_id=first.user_id,
        trigger=trigger,
        prompt=STEERING_CONTINUATION_PROMPT,
        source_message_id=first.message_id,
        client_nonce=f"steering:{first.id}",
        model_pin=RunModelPin.model_validate(first.model_pin) if first.model_pin else None,
    )
    await session.execute(
        text("""UPDATE ln_steering s SET run_id = :run FROM ln_messages m
                WHERE m.id = s.message_id AND m.thread_id = :thread
                  AND s.agent_id = :agent AND s.user_id = :user_id AND s.run_id IS NULL
                  AND s.origin_trigger IS NOT DISTINCT FROM CAST(:origin AS varchar) AND NOT s.consumed"""),
        dict(
            run=run.id, thread=run.thread_id, agent=run.agent_id, user_id=run.user_id, origin=origin
        ),
    )
    return run
