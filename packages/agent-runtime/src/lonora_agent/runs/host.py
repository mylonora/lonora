"""Assemble the v2 run executor one process serves: the API starts its own committed runs,
the Worker also scans the lanes and recovers what any process left behind (02 §2.1)."""

import asyncio
from dataclasses import dataclass
from datetime import datetime

from lonora_bus.signals import PostgresSignals
from lonora_contracts.agent_errors import AccountModelError
from lonora_db.client import Database
from lonora_security.envelope import RecordCipher

from ..models.providers.registry import ProviderRegistry
from ..runtime.pi_runtime import PiAgentRuntime
from ..runtime.port import AgentRunRequest, AgentRuntime
from .claim import Claim
from .executor import PrepareRun, RunExecutor
from .recovery import RunStarter, reconcile_runs, watch_ready_runs


async def model_not_configured(claim: Claim) -> AgentRunRequest:
    # Run assembly arrives with the system prompt (5.1) and the billing config (5.x).
    raise AccountModelError("No model is configured for this installation")


@dataclass
class RunHost:
    db: Database
    starter: RunStarter
    registry: ProviderRegistry

    async def start_local(self, run_id: str, wake_at: datetime | None = None) -> bool:
        return await self.starter.start(run_id, wake_at)

    async def serve(self, signals: PostgresSignals, stop: asyncio.Event) -> None:
        """Worker only: pick up runs no API process started and recover abandoned ones."""
        await asyncio.gather(
            watch_ready_runs(self.db, signals, self.starter, stop),
            reconcile_runs(self.db, self.starter, stop),
        )

    async def close(self) -> None:
        await self.starter.close()
        await self.registry.close()


def create_run_host(
    db: Database,
    signals: PostgresSignals,
    cipher: RecordCipher,
    *,
    worker_id: str,
    prepare: PrepareRun = model_not_configured,
    runtime: AgentRuntime | None = None,
) -> RunHost:
    registry = ProviderRegistry()
    starter: RunStarter | None = None

    async def start_local(run_id: str, wake_at: datetime | None) -> bool:
        assert starter is not None
        return await starter.start(run_id, wake_at)

    executor = RunExecutor(
        db,
        signals,
        runtime or PiAgentRuntime(registry.stream),
        cipher,
        worker_id=worker_id,
        prepare=prepare,
        start_local=start_local,
    )
    starter = RunStarter(db, executor.execute)
    return RunHost(db, starter, registry)
