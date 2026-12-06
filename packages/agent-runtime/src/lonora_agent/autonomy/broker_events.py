"""Broker events as v2 runs (10 §10.4): a closed trade or outside activity on an account
starts one unattended, tainted ``broker_event`` run in the agent's chat."""

import json

from lonora_trading.broker_events import BrokerEvent
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..prompts.market_prompt import broker_event_prompt
from ..runs.service import RUN_READY_CHANNEL, create_run


async def _label(session: AsyncSession, account_id: str) -> str:
    identity = (
        await session.execute(
            text("""SELECT state::jsonb -> 'broker_identity' ->> 'login' AS login,
                    state::jsonb -> 'broker_identity' ->> 'server' AS server
                FROM ln_broker_sessions WHERE id = :id"""),
            {"id": account_id},
        )
    ).one_or_none()
    login, server = (identity.login, identity.server) if identity else (None, None)
    return f"{login} ({server})" if login and server else str(login or account_id)


async def start_broker_event_run(session: AsyncSession, event: BrokerEvent) -> None:
    """Create the run once per event key, inside the producer's transaction; the Worker is
    signalled when that transaction commits."""
    target = (
        await session.execute(
            text("""SELECT t.id AS thread_id, m.user_id
                FROM ln_agents a
                JOIN ln_threads t ON t.agent_id = a.id AND t.kind = 'chat'
                JOIN ln_space_members m ON m.space_id = a.space_id AND m.role = 'owner'
                WHERE a.id = :agent AND a.archived_at IS NULL
                ORDER BY t.created_at LIMIT 1"""),
            {"agent": event.agent_id},
        )
    ).one_or_none()
    if target is None:
        return
    facts = {"kind": event.kind, "account": event.account_id, **event.facts}
    run = await create_run(
        session,
        thread_id=target.thread_id,
        agent_id=event.agent_id,
        user_id=target.user_id,
        trigger="broker_event",
        prompt=broker_event_prompt(
            await _label(session, event.account_id),
            json.dumps(facts, default=str, ensure_ascii=False),
        ),
        source_message_id=None,
        client_nonce=event.key,
    )
    await session.execute(
        text("SELECT pg_notify(:channel, :id)"), {"channel": RUN_READY_CHANNEL, "id": run.id}
    )
