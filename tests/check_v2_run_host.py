"""Serve v2 runs from the Worker's run host beside the v1 claim path."""

import asyncio
import os
from collections.abc import AsyncIterator

from check_streaming import test_settings
from check_v2_run_creation import enqueue, populate
from lonora_agent.runs.claim import Claim
from lonora_agent.runs.host import create_run_host
from lonora_agent.runs.service import start_after_commit
from lonora_agent.runtime.pi_runtime import PiAgentRuntime
from lonora_agent.runtime.port import AgentRunRequest
from lonora_bus.signals import PostgresSignals
from lonora_contracts.agent_messages import TextContent
from lonora_contracts.model_stream import (
    AssistantMessageEvent,
    LlmContext,
    ModelInfo,
    StreamDone,
    StreamOptions,
)
from lonora_db.client import Database
from lonora_db.runs import claim_next
from lonora_security.envelope import RecordCipher
from sqlalchemy import text
from test_pi_tool_runtime import MODEL, reply


async def outcome(db: Database, run_id: str) -> tuple[str, str | None]:
    async with asyncio.timeout(10):
        while True:
            async with db.sessions() as session:
                row = (
                    await session.execute(
                        text("SELECT status, error_code FROM ln_runs WHERE id = :id"),
                        {"id": run_id},
                    )
                ).one()
            if row.status in ("completed", "failed"):
                return row.status, row.error_code
            await asyncio.sleep(0.05)


async def check_worker_lanes(db: Database, signals: PostgresSignals, cipher: RecordCipher) -> None:
    async with db.sessions.begin() as session:
        run = await enqueue(session, "host-worker", source="source-1")
    async with db.sessions() as session:
        # No API process took it: the commit only signals the Worker.
        await start_after_commit(session, run.id)
    async with db.sessions.begin() as session:
        assert await claim_next(session, "v1-gateway", 300) is None, "v1 claimed a v2 run"
    host = create_run_host(db, signals, cipher, worker_id="host-worker")
    stop = asyncio.Event()
    serving = asyncio.create_task(host.serve(signals, stop))
    try:
        # Before the first billing config, admission fails a run without a model call.
        assert await outcome(db, run.id) == ("failed", "model_not_configured")
    finally:
        stop.set()
        await serving
        await host.close()


async def check_local_start(db: Database, signals: PostgresSignals, cipher: RecordCipher) -> None:
    async def stream(
        _model: ModelInfo, _context: LlmContext, _options: StreamOptions
    ) -> AsyncIterator[AssistantMessageEvent]:
        yield StreamDone("stop", reply(TextContent(text="Hello from v2.")))

    async def prepare(claimed: Claim) -> AgentRunRequest:
        run = claimed.run
        return AgentRunRequest(
            space_id=run.space_id,
            thread_id=run.thread_id,
            agent_id=run.agent_id,
            run_id=run.id,
            prompt=run.prompt,
            instructions="Fixture instructions.",
            model=MODEL,
        )

    os.environ["LONORA_BILLING"] = "dev-unmetered"  # admit without a billing config
    host = create_run_host(
        db, signals, cipher, worker_id="host-api", prepare=prepare, runtime=PiAgentRuntime(stream)
    )
    try:
        async with db.sessions.begin() as session:
            run = await enqueue(session, "host-local", source="source-2")
        async with db.sessions() as session:
            await start_after_commit(session, run.id, start_local=host.start_local)
        assert await outcome(db, run.id) == ("completed", None)
        async with db.sessions() as session:
            content = await session.scalar(
                text("SELECT content FROM ln_messages WHERE run_id = :id"), {"id": run.id}
            )
        assert content == "Hello from v2."
    finally:
        del os.environ["LONORA_BILLING"]
        await host.close()


async def main() -> None:
    settings = test_settings()
    db = Database.connect(settings.database_url)
    signals = PostgresSignals(db.engine.url)
    cipher = RecordCipher(settings.encryption_key.get_secret_value())
    try:
        await populate(db)
        await check_worker_lanes(db, signals, cipher)
        await check_local_start(db, signals, cipher)
        print("PASS v2 run host: Worker lanes, in-process start, v1 claims leave v2 runs alone")
    finally:
        await signals.close()
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
