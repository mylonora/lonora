# Derived from Rakazo (Apache-2.0): packages/db/prisma/schema.prisma (ComputerExecutionLease)
"""The computer execution lease (09 §5.4): one live run per computer. Its fence is the run's
own lease fence, so the run executor renews and releases it with the run lease."""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import timedelta

from lonora_db.client import Database
from sqlalchemy import text

EXECUTION_LEASE = timedelta(minutes=5)
BUSY_WAIT_SECONDS = 60.0
LIVE_LEASE = """EXISTS (SELECT 1 FROM ln_computer_execution_leases l
    WHERE l.computer_id = c.id AND l.expires_at > now())"""


async def acquire_lease(
    db: Database,
    *,
    computer_id: str,
    agent_id: str,
    run_id: str,
    fence: int,
    wait_seconds: float = BUSY_WAIT_SECONDS,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> bool:
    """Take or keep the lease for this run and fence. While another live run holds it, try
    again each second for up to `wait_seconds`; False when it stays held."""
    tries = max(1, int(wait_seconds) + 1)
    for attempt in range(tries):
        async with db.sessions.begin() as session:
            taken = await session.scalar(
                text("""INSERT INTO ln_computer_execution_leases
                        (computer_id, agent_id, run_id, fence, expires_at)
                    VALUES (:computer, :agent, :run, :fence, now() + make_interval(secs => :ttl))
                    ON CONFLICT (computer_id, agent_id) DO UPDATE
                    SET run_id = EXCLUDED.run_id, fence = EXCLUDED.fence,
                        expires_at = EXCLUDED.expires_at
                    WHERE ln_computer_execution_leases.expires_at <= now()
                       OR (ln_computer_execution_leases.run_id = EXCLUDED.run_id
                           AND ln_computer_execution_leases.fence <= EXCLUDED.fence)
                    RETURNING fence"""),
                dict(
                    computer=computer_id,
                    agent=agent_id,
                    run=run_id,
                    fence=fence,
                    ttl=EXECUTION_LEASE.total_seconds(),
                ),
            )
        if taken is not None:
            return True
        if attempt + 1 < tries:
            await sleep(1.0)
    return False
