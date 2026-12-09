"""End-to-end v2 chat: a message over HTTP starts a run the Worker host assembles, the agent
writes memory, replies, and every model call is charged against a site stub (14 Phase 5 exit).

The model is a scripted stream. Run on a fresh disposable *_test database.
"""

import asyncio
import os
from collections.abc import AsyncIterator
from typing import Any, cast

import httpx
from alembic.config import Config
from alembic.script import ScriptDirectory
from check_billing_sync import PURCHASE_ITEM, Site, config, page
from check_streaming import Fixture, test_settings
from lonora_agent.models.billing.config_sync import billing_sync
from lonora_agent.runs.host import create_run_host
from lonora_agent.runtime.pi_runtime import PiAgentRuntime
from lonora_api.app import create_app
from lonora_api.runtime import ApiRuntime
from lonora_bus.signals import PostgresSignals
from lonora_contracts.agent_messages import (
    AssistantMessage,
    TextContent,
    ToolCall,
    ToolResultMessage,
    Usage,
)
from lonora_contracts.model_stream import (
    AssistantMessageEvent,
    LlmContext,
    ModelInfo,
    StreamDone,
    StreamOptions,
)
from lonora_security.envelope import RecordCipher
from sqlalchemy import text

FACT = "Prefers tea over coffee"


class Model:
    """Remembers a fact on the first turn, then answers; sees the first turn on the second."""

    def __init__(self) -> None:
        self.contexts: list[LlmContext] = []

    async def stream(
        self, model: ModelInfo, context: LlmContext, _options: StreamOptions
    ) -> AsyncIterator[AssistantMessageEvent]:
        self.contexts.append(context)
        turns = len([m for m in context.messages if m.role == "user"])
        results = [m for m in context.messages if isinstance(m, ToolResultMessage)]
        if turns == 1 and not results:
            call = ToolCall(
                id="remember-1",
                name="remember",
                arguments={"operations": [{"action": "add", "content": FACT}]},
            )
            yield StreamDone("tool_use", self.reply(model, call))
            return
        answer = "Noted, tea it is." if turns == 1 else "You prefer tea."
        yield StreamDone("stop", self.reply(model, TextContent(text=answer)))

    def reply(self, model: ModelInfo, *content: Any) -> AssistantMessage:
        return AssistantMessage(
            provider=model.provider,
            api=model.api,
            model=model.id,
            usage=Usage(input=1000, output=100, raw={"input_tokens": 1000, "output_tokens": 100}),
            stop_reason="stop",
            content=list(content),
            timestamp=1,
        )


class V2Fixture(Fixture):
    def __init__(self) -> None:
        super().__init__()
        self.settings = test_settings().model_copy(update={"engine": "v2"})
        self.app = create_app(self.settings)
        self.runtime = cast(ApiRuntime, self.app.state.runtime)
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(self.app), base_url="https://v2-chat.test"
        )


async def finished(fixture: Fixture, run_id: str) -> tuple[str, str | None]:
    async with asyncio.timeout(20):
        while True:
            async with fixture.runtime.db.sessions() as session:
                row = (
                    await session.execute(
                        text("SELECT status, error_code FROM ln_runs WHERE id = :id"),
                        {"id": run_id},
                    )
                ).one()
            if row.status in ("completed", "failed", "cancelled"):
                return row.status, row.error_code
            await asyncio.sleep(0.05)


async def scalar(fixture: Fixture, sql: str, **params: Any) -> Any:
    async with fixture.runtime.db.sessions() as session:
        return await session.scalar(text(sql), params)


async def main() -> None:
    os.environ["LONORA_PROVIDER_KEY_ANTHROPIC"] = "scripted-model-has-no-key"
    fixture = await V2Fixture().open()
    db = fixture.runtime.db
    signals = PostgresSignals(db.engine.url)
    cipher = RecordCipher(fixture.settings.encryption_key.get_secret_value())
    model = Model()
    host = create_run_host(
        db, signals, cipher, worker_id="v2-chat", runtime=PiAgentRuntime(model.stream)
    )
    stop = asyncio.Event()
    serving = asyncio.create_task(host.serve(signals, stop))
    try:
        site = Site([page(config=config(1), purchases=[PURCHASE_ITEM], cursor="c1")])
        assert (await billing_sync(db, trigger="start", holds=True, post=site)).ok
        before = await scalar(fixture, "SELECT balance_micros FROM ln_credit_accounts")
        thread = await fixture.conversation(await fixture.agent("Chat"))
        tenancy = ScriptDirectory.from_config(Config("packages/db/alembic.ini")).get_revision(
            "0203_users_spaces"
        )
        assert tenancy is not None
        async with db.engine.begin() as connection:
            # The cut-over backfill gives the v1-created agent and thread their space.
            await connection.run_sync(tenancy.module.backfill)

        phone = await fixture.client.put(
            "/api/push/devices/chat-phone-0123456789",
            json={"provider": "fcm", "token": "c" * 160, "platform": "android"},
        )
        assert phone.status_code == 200, phone.text
        sent = await fixture.request(
            "POST",
            f"/threads/{thread['id']}/messages",
            {"content": "I like tea.", "client_nonce": "n1"},
        )
        (first,) = sent["run_ids"]
        outcome = await finished(fixture, first)
        assert outcome == ("completed", None), outcome
        # The reply is announced once to the phone (11 §8).
        assert (
            await scalar(
                fixture,
                "SELECT count(*) FROM ln_effect_receipts WHERE key LIKE :key",
                key=f"job:push:completion:{first}:%",
            )
            == 1
        )
        memory = await scalar(fixture, "SELECT string_agg(content, '') FROM ln_memory_documents")
        assert FACT in memory, memory
        assert (
            await scalar(
                fixture,
                "SELECT content FROM ln_messages WHERE run_id = :id AND role = 'agent'",
                id=first,
            )
            == "Noted, tea it is."
        )
        # Both model calls of the turn were reserved and settled against the balance.
        calls = await scalar(
            fixture,
            "SELECT count(*) FROM ln_credit_entries WHERE run_id = :id AND NOT pending",
            id=first,
        )
        assert calls == 2, calls
        assert await scalar(fixture, "SELECT balance_micros FROM ln_credit_accounts") < before

        sent = await fixture.request(
            "POST",
            f"/threads/{thread['id']}/messages",
            {"content": "What do I drink?", "client_nonce": "n2"},
        )
        (second,) = sent["run_ids"]
        assert await finished(fixture, second) == ("completed", None)
        seen = str(model.contexts[-1].messages)
        assert "Noted, tea it is." in seen and FACT in seen
    finally:
        stop.set()
        await serving
        await host.close()
        await signals.close()
        await fixture.client.aclose()
        await fixture.runtime.close()
    print("PASS v2 chat: HTTP message, assembled run, memory write, metered calls, history")


if __name__ == "__main__":
    asyncio.run(main())
