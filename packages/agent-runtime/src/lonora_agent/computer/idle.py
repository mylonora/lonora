# Derived from Rakazo (Apache-2.0): packages/runtime/src/computers/computer-idle.ts
"""Idle sleep (09 §5.4): a running computer with no holds is suspended after ten minutes
without use, or after two hours of running however busy it looked."""

import logging
import os
from collections.abc import Mapping
from datetime import timedelta

from lonora_db.client import Database
from sqlalchemy import text

from ..runs.jobs import claim_sweep
from .service import ComputerService

SWEEP_SECONDS = 30
HOLDS = ("computer_run", "takeover", "background_work")
log = logging.getLogger(__name__)


def idle_after(environ: Mapping[str, str] = os.environ) -> timedelta | None:
    """LONORA_COMPUTER_IDLE_MS, at least 30 s; "0" turns idle sleep off."""
    ms = int(environ.get("LONORA_COMPUTER_IDLE_MS", "600000"))
    return None if ms == 0 else timedelta(milliseconds=max(ms, 30_000))


def max_active(environ: Mapping[str, str] = os.environ) -> timedelta:
    return timedelta(milliseconds=int(environ.get("LONORA_COMPUTER_MAX_ACTIVE_MS", "7200000")))


async def due_computers(db: Database, idle: timedelta | None, active: timedelta) -> list[str]:
    async with db.sessions() as session:
        found = await session.scalars(
            text("""SELECT id FROM ln_computers WHERE state = 'running'
                AND ((CAST(:idle AS interval) IS NOT NULL
                      AND COALESCE(last_used_at, running_since) + CAST(:idle AS interval) < now())
                  OR running_since + CAST(:active AS interval) < now())
                ORDER BY id"""),
            dict(idle=idle, active=active),
        )
        return list(found)


async def computer_idle(service: ComputerService, db: Database, worker_id: str) -> None:
    """The `computer_idle` step: one Worker at a time recovers stuck computers, then puts
    idle ones to sleep."""
    if not await claim_sweep(db, "computer_idle", worker_id, SWEEP_SECONDS * 4):
        return
    await service.recover_stuck()
    await sleep_idle_computers(service, db)


async def sleep_idle_computers(
    service: ComputerService, db: Database, environ: Mapping[str, str] = os.environ
) -> dict[str, str]:
    """One pass of the `computer_idle` step: each due computer's outcome."""
    outcomes: dict[str, str] = {}
    for computer_id in await due_computers(db, idle_after(environ), max_active(environ)):
        try:
            outcomes[computer_id] = await service.sleep_if_idle(computer_id)
        except Exception as error:  # one computer's failure never stops the sweep
            log.warning(
                "computer_sleep_failed computer=%s type=%s", computer_id, type(error).__name__
            )
            outcomes[computer_id] = "failed"
    return outcomes
