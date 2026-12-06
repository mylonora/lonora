# Derived from Rakazo (Apache-2.0): packages/runtime/src/computers/computer-service.ts
"""Computer lifecycle (09 §5.3–5.5): stopped → booting → running → suspending → suspended,
with error and quarantined beside them. A computer starts only when a run's first computer
tool call asks for it, sleeps when idle, and keeps its home across sleeps."""

import asyncio
from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal

from lonora_db.client import Database
from sqlalchemy import text

from .client import SupervisorClient, SupervisorError
from .homes import AgentHomes
from .leases import LIVE_LEASE, acquire_lease

RECOVERY_LIMIT = 3
BOOT_WAIT_SECONDS = 120.0
# A computer left booting or suspending this long lost the process that was moving it.
STUCK_AFTER = "10 minutes"
BACKGROUND_MARKERS = "/tmp/lonora-background-"


class ComputerUnavailable(Exception):
    """computer_unavailable, computer_busy or computer_recovery_required."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class RunRef:
    run_id: str
    fence: int


@dataclass(frozen=True)
class ComputerRef:
    computer_id: str
    agent_id: str
    space_id: str


class ComputerService:
    def __init__(
        self,
        db: Database,
        client: SupervisorClient,
        homes: AgentHomes,
        *,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        boot_wait: float = BOOT_WAIT_SECONDS,
    ):
        self.db, self.client, self.homes, self.sleep = db, client, homes, sleep
        self.boot_wait = boot_wait
        self.locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    async def computer_for(self, agent_id: str) -> ComputerRef | None:
        async with self.db.sessions() as session:
            row = (
                await session.execute(
                    text("""SELECT id, agent_id, space_id FROM ln_computers
                        WHERE agent_id = :agent AND kind = 'docker'"""),
                    {"agent": agent_id},
                )
            ).first()
        return None if row is None else ComputerRef(row[0], row[1], row[2])

    async def sleeping_state(self, agent_id: str) -> str | None:
        """The state of the agent's computer when its home can be read without starting it."""
        async with self.db.sessions() as session:
            return await session.scalar(
                text("""SELECT state FROM ln_computers WHERE agent_id = :agent AND kind = 'docker'
                    AND state IN ('stopped','suspended') AND NOT restore_pending"""),
                {"agent": agent_id},
            )

    async def running(self, agent_id: str) -> bool:
        """Whether the agent's computer is up now; asking never starts it."""
        async with self.db.sessions() as session:
            return bool(
                await session.scalar(
                    text("""SELECT 1 FROM ln_computers WHERE agent_id = :agent
                        AND kind = 'docker' AND state = 'running'"""),
                    {"agent": agent_id},
                )
            )

    async def cancel_run_work(self, computer_id: str, run_id: str) -> None:
        """Stop what a cancelled run left running in the background (its markers)."""
        if await self._state(computer_id) == "running":
            await self.client.cancel_run_work(computer_id, run_id)

    async def _set(self, computer_id: str, sql: str, **values: object) -> str | None:
        async with self.db.sessions.begin() as session:
            return await session.scalar(
                text(f"UPDATE ln_computers c SET {sql} RETURNING c.state"),
                {"id": computer_id, **values},
            )

    async def _state(self, computer_id: str) -> str:
        async with self.db.sessions() as session:
            state = await session.scalar(
                text("SELECT state FROM ln_computers WHERE id = :id"), {"id": computer_id}
            )
        if state is None:
            raise ComputerUnavailable("computer_unavailable")
        return state

    async def ensure_running(self, computer: ComputerRef, run: RunRef | None = None) -> None:
        """Start the computer, or wake it, and wait until it runs."""
        async with self.locks[computer.computer_id]:
            waited = 0.0
            while True:
                state = await self._state(computer.computer_id)
                if state == "quarantined":
                    raise ComputerUnavailable("computer_recovery_required")
                if state == "running":
                    await self._set(computer.computer_id, "last_used_at = now() WHERE c.id = :id")
                    return
                async with self.db.sessions.begin() as session:
                    restore = await session.scalar(
                        text("""UPDATE ln_computers SET state = 'booting', error = NULL,
                                state_since = now()
                            WHERE id = :id AND state IN ('stopped','suspended','error')
                            RETURNING restore_pending"""),
                        {"id": computer.computer_id},
                    )
                if restore is not None:
                    await self._boot(computer, run, restore=restore)
                    return
                if waited >= self.boot_wait:  # another process is booting or suspending it
                    raise ComputerUnavailable("computer_busy")
                await self.sleep(0.5)
                waited += 0.5

    async def _boot(self, computer: ComputerRef, run: RunRef | None, *, restore: bool) -> None:
        try:
            if restore:
                await self.homes.hydrate(computer.agent_id)
            await self._provision(computer, run)
        except SupervisorError as first:
            if first.code == "egress_unverified":
                await self._quarantine(computer.computer_id, first.code)
                raise ComputerUnavailable("computer_recovery_required") from None
            if await self._recoveries(computer.computer_id) >= RECOVERY_LIMIT:
                await self._quarantine(computer.computer_id, first.code)
                raise ComputerUnavailable("computer_recovery_required") from None
            try:  # one automatic recovery: a fresh container over the same home
                await self.client.destroy(computer.computer_id)
                await self._provision(computer, run)
            except SupervisorError as second:
                await self._set(
                    computer.computer_id,
                    "state = 'error', error = :error WHERE c.id = :id",
                    error=second.code,
                )
                raise ComputerUnavailable("computer_unavailable") from None
        except BaseException:
            await self._set(
                computer.computer_id,
                "state = 'error', error = 'boot_failed' WHERE c.id = :id AND c.state = 'booting'",
            )
            raise
        await self._set(
            computer.computer_id,
            """state = 'running', restore_pending = false, error = NULL,
            running_since = now(), last_used_at = now() WHERE c.id = :id""",
        )

    async def _provision(self, computer: ComputerRef, run: RunRef | None) -> None:
        await self.client.provision(
            computer_id=computer.computer_id,
            agent_id=computer.agent_id,
            space_id=computer.space_id,
            run_id=run.run_id if run else None,
            fence=run.fence if run else None,
        )

    async def _recoveries(self, computer_id: str) -> int:
        """Count this failure among the last 24 hours' recoveries."""
        async with self.db.sessions.begin() as session:
            count = await session.scalar(
                text("""UPDATE ln_computers SET recoveries = (
                        SELECT COALESCE(jsonb_agg(r), '[]'::jsonb)
                        FROM jsonb_array_elements(COALESCE(recoveries, '[]'::jsonb)) r
                        WHERE (r #>> '{}')::timestamptz > now() - interval '24 hours'
                    ) || jsonb_build_array(now())
                    WHERE id = :id RETURNING jsonb_array_length(recoveries)"""),
                {"id": computer_id},
            )
        return int(count or 0)

    async def _quarantine(self, computer_id: str, reason: str) -> None:
        try:
            await self.client.stop(computer_id)
        except SupervisorError:
            pass
        await self._set(
            computer_id,
            "state = 'quarantined', quarantined_at = now(), error = :error WHERE c.id = :id",
            error=reason,
        )

    async def _held(self, computer: ComputerRef) -> bool:
        """A live execution lease or a background-work marker keeps the computer awake."""
        async with self.db.sessions() as session:
            leased = await session.scalar(
                text(f"SELECT {LIVE_LEASE} FROM ln_computers c WHERE c.id = :id"),
                {"id": computer.computer_id},
            )
        if leased:
            return True
        found = ""
        async for event in self.client.exec(
            computer.computer_id,
            ["sh", "-c", f"ls {BACKGROUND_MARKERS}* 2>/dev/null || true"],
            timeout_ms=10_000,
        ):
            if event.get("type") == "stdout":
                found += str(event.get("data", ""))
        return bool(found.strip())

    async def sleep_if_idle(self, computer_id: str) -> str:
        """Checkpoint the home and stop the computer unless something holds it: `suspended`,
        `held` or `skipped`."""
        async with self.db.sessions() as session:
            row = (
                await session.execute(
                    text("SELECT id, agent_id, space_id, state FROM ln_computers WHERE id = :id"),
                    {"id": computer_id},
                )
            ).first()
        if row is None or row[3] != "running":
            return "skipped"
        computer = ComputerRef(row[0], row[1], row[2])
        if await self._held(computer):
            return "held"
        claimed = await self._set(
            computer_id,
            f"""state = 'suspending', state_since = now()
            WHERE c.id = :id AND c.state = 'running' AND NOT {LIVE_LEASE}""",
        )
        if claimed is None:
            return "held"
        try:
            await self.homes.checkpoint(computer.agent_id)
            if await self._held(computer):
                await self._set(computer_id, "state = 'running' WHERE c.id = :id")
                return "held"
            await self.client.stop(computer_id)
        except BaseException:
            await self._set(
                computer_id, "state = 'running' WHERE c.id = :id AND c.state = 'suspending'"
            )
            raise
        await self._set(computer_id, "state = 'suspended', running_since = NULL WHERE c.id = :id")
        return "suspended"

    async def recover_stuck(self) -> list[str]:
        """Computers whose boot or sleep lost its process: a boot ends in error, so the next
        run boots again; a sleep ends stopped (the home stays on the host) after one more
        stop, so the container cannot outlive it."""
        stale = f"(state_since IS NULL OR state_since < now() - interval '{STUCK_AFTER}')"
        async with self.db.sessions.begin() as session:
            booting = await session.scalars(
                text(f"""UPDATE ln_computers SET state = 'error', error = 'boot_interrupted',
                        state_since = now() WHERE state = 'booting' AND {stale} RETURNING id""")
            )
            failed = list(booting)
            suspending = await session.scalars(
                text(f"""UPDATE ln_computers SET state = 'stopped', running_since = NULL,
                        state_since = now() WHERE state = 'suspending' AND {stale} RETURNING id""")
            )
            stopped = list(suspending)
        for computer_id in stopped:
            try:
                await self.client.stop(computer_id)
            except SupervisorError:
                pass  # a stopped computer boots again over its home either way
        return failed + stopped

    async def replace(self, computer_id: str, mode: Literal["recover", "reset"]) -> None:
        """The owner's way out of error or quarantine: a fresh computer that restores the
        last saved home (recover) or starts empty (reset)."""
        async with self.locks[computer_id]:
            async with self.db.sessions.begin() as session:
                agent_id = await session.scalar(
                    text("""UPDATE ln_computers SET state = 'stopped' WHERE id = :id
                        RETURNING agent_id"""),
                    {"id": computer_id},
                )
            if agent_id is None:
                raise ComputerUnavailable("computer_unavailable")
            await self.client.destroy(computer_id)
            if mode == "reset":
                await self.homes.discard(agent_id)
            await self._set(
                computer_id,
                """state = 'stopped', provider_ref = NULL, error = NULL, quarantined_at = NULL,
                recoveries = NULL, running_since = NULL, restore_pending = :restore
                WHERE c.id = :id""",
                restore=mode == "recover",
            )


class LazyComputer:
    """One run's computer: nothing starts until the run's first computer tool call, then
    the lease is taken and the computer runs. A failure stays for the rest of the run."""

    def __init__(self, service: ComputerService, agent_id: str, run: RunRef):
        self.service, self.agent_id, self.run = service, agent_id, run
        self.lock = asyncio.Lock()
        self.ready: ComputerRef | None = None
        self.failure: ComputerUnavailable | None = None

    async def get(self) -> ComputerRef:
        async with self.lock:
            if self.failure is not None:
                raise self.failure
            if self.ready is not None:
                return self.ready
            try:
                self.ready = await self._start()
            except ComputerUnavailable as error:
                self.failure = error
                raise
            return self.ready

    async def _start(self) -> ComputerRef:
        computer = await self.service.computer_for(self.agent_id)
        if computer is None:
            raise ComputerUnavailable("computer_unavailable")
        if not await acquire_lease(
            self.service.db,
            computer_id=computer.computer_id,
            agent_id=computer.agent_id,
            run_id=self.run.run_id,
            fence=self.run.fence,
            sleep=self.service.sleep,
        ):
            raise ComputerUnavailable("computer_busy")
        await self.service.ensure_running(computer, self.run)
        return computer
