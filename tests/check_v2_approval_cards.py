"""Approval cards on PostgreSQL: pause on a gated call, answer allow/always/deny, expire (05 §10)."""

import asyncio
from collections.abc import AsyncIterator
from typing import Any

from check_streaming import test_settings
from check_v2_run_creation import OWNER, enqueue, populate
from lonora_agent.engine.tools import AgentToolResult, ToolArgs, ToolUpdate
from lonora_agent.prompts.runtime_prompt import APPROVAL_EXPIRED_RESULT, DENIED_ACTION_ERROR
from lonora_agent.runs.claim import Claim, load_run
from lonora_agent.runs.executor import RunExecutor
from lonora_agent.runs.host import approval_gate
from lonora_agent.runs.jobs import JOB_PREFIX
from lonora_agent.runs.pause import answer_run, expire_approval_card
from lonora_agent.runs.service import RunTrigger
from lonora_agent.runtime.pi_runtime import PiAgentRuntime
from lonora_agent.runtime.port import AgentRunRequest, ToolRoute
from lonora_bus.signals import PostgresSignals
from lonora_contracts.agent_messages import TextContent, ToolCall, ToolResultMessage
from lonora_contracts.agent_runtime import ConnectorTool
from lonora_contracts.model_stream import (
    AssistantMessageEvent,
    LlmContext,
    ModelInfo,
    StreamDone,
    StreamOptions,
)
from lonora_core.user_error import LonoraError
from lonora_db.client import Database
from lonora_security.envelope import RecordCipher
from sqlalchemy import text
from test_pi_tool_runtime import MODEL, reply

SEND = ConnectorTool(
    name="send_note",
    label="Send note",
    connector="fixture",
    category="tests",
    execution_mode="sequential",
    parameters={"type": "object", "properties": {"to": {"type": "string"}}},
    description="Send a note",
    consequential=True,
    mutates_money=False,
)


class Fixture:
    """One run that calls send_note once, then replies with the tool result it saw."""

    def __init__(self, db: Database, signals: PostgresSignals, cipher: RecordCipher) -> None:
        self.db, self.signals, self.cipher = db, signals, cipher
        self.sent: list[ToolArgs] = []
        self.seen: list[str] = []

    async def dispatch(
        self, _name: str, args: ToolArgs, _execution_id: str, _route: ToolRoute, _up: ToolUpdate
    ) -> AgentToolResult:
        self.sent.append(args)
        return AgentToolResult([TextContent(text=f"sent to {args['to']}")])

    async def stream(
        self, _model: ModelInfo, context: LlmContext, _options: StreamOptions
    ) -> AsyncIterator[AssistantMessageEvent]:
        results = [
            message for message in context.messages if isinstance(message, ToolResultMessage)
        ]
        if not results:
            call = ToolCall(id="send-1", name="send_note", arguments={"to": "dana"})
            yield StreamDone("tool_use", reply(call))
            return
        first = results[0].content[0]
        assert isinstance(first, TextContent)
        self.seen.append(first.text)
        yield StreamDone("stop", reply(TextContent(text="Done.")))

    async def prepare(self, claimed: Claim) -> AgentRunRequest:
        run = claimed.run
        return AgentRunRequest(
            space_id=run.space_id,
            thread_id=run.thread_id,
            agent_id=run.agent_id,
            run_id=run.id,
            prompt=run.prompt,
            instructions="Fixture instructions.",
            model=MODEL,
            tools=[SEND],
            execute_tool=self.dispatch,
        )

    async def execute(self, run_id: str) -> None:
        executor = RunExecutor(
            self.db,
            self.signals,
            PiAgentRuntime(self.stream),
            self.cipher,
            worker_id="fixture-approvals",
            prepare=self.prepare,
            authorize=approval_gate(self.db),
        )
        await executor.execute(run_id)

    async def start(
        self, nonce: str, trigger: RunTrigger = "user"
    ) -> tuple[str, str, dict[str, Any]]:
        """Run until the card; returns the run, the card's message and its block."""
        async with self.db.sessions.begin() as session:
            run = await enqueue(session, nonce, trigger=trigger)
        await self.execute(run.id)
        async with self.db.sessions.begin() as session:
            paused = await load_run(session, run.id)
            assert paused is not None and paused.status == "waiting_input", paused
            card = (
                await session.execute(
                    text("""SELECT id, blocks FROM ln_messages
                            WHERE run_id = :id AND blocks->0->>'kind' = 'ask'"""),
                    {"id": run.id},
                )
            ).one()
        return run.id, card.id, card.blocks[0]

    async def answer(self, run_id: str, message_id: str, answer: str) -> None:
        async with self.db.sessions.begin() as session:
            run = await load_run(session, run_id)
            assert run is not None
            await answer_run(
                session,
                thread_id=run.thread_id,
                run_id=run_id,
                message_id=message_id,
                user_id=OWNER,
                answer=answer,
                cipher=self.cipher,
            )

    async def finish(self, run_id: str) -> None:
        await self.execute(run_id)
        async with self.db.sessions.begin() as session:
            run = await load_run(session, run_id)
            assert run is not None and run.status == "completed", run

    async def effect(self, effect_id: str) -> tuple[str, str | None]:
        async with self.db.sessions() as session:
            row = (
                await session.execute(
                    text("""SELECT state, approval_source FROM ln_external_effects
                            WHERE id = :id"""),
                    {"id": effect_id},
                )
            ).one()
        return row.state, row.approval_source


async def check_cards(fixture: Fixture) -> None:
    db = fixture.db
    # Allow once: the card names the call, the paused call re-enters and runs exactly once.
    run_id, message_id, block = await fixture.start("approval-allow")
    effect_id = block["approval_effect_id"]
    assert block["text"] == "Allow Send note (fixture)?" and '"dana"' in block["detail"]
    assert [action["id"] for action in block["actions"]] == ["allow", "always", "deny"]
    assert fixture.sent == [] and await fixture.effect(effect_id) == ("intended", None)
    try:
        await fixture.answer(run_id, message_id, "choice-1")
    except LonoraError as error:
        assert error.code == "action_not_offered"
    else:
        raise AssertionError("A card accepted an action it never offered")
    await fixture.answer(run_id, message_id, "allow")
    await fixture.finish(run_id)
    assert fixture.sent == [{"to": "dana"}] and fixture.seen == ["sent to dana"]
    assert await fixture.effect(effect_id) == ("completed", "person")
    try:
        await fixture.answer(run_id, message_id, "allow")
    except LonoraError as error:
        assert error.code == "run_not_waiting"
    else:
        raise AssertionError("An answered card was answered twice")

    # Deny: nothing is sent and the model is told not to retry.
    run_id, message_id, block = await fixture.start("approval-deny")
    await fixture.answer(run_id, message_id, "deny")
    await fixture.finish(run_id)
    assert len(fixture.sent) == 1 and fixture.seen[-1] == DENIED_ACTION_ERROR
    assert await fixture.effect(block["approval_effect_id"]) == ("denied", None)

    # Unattended: the card expires into a denial the model reads; attended cards never expire.
    async with db.sessions() as session:
        jobs = await session.scalar(
            text("SELECT count(*) FROM ln_effect_receipts WHERE key LIKE 'job:approval_expire:%'")
        )
        assert jobs == 0
    run_id, message_id, block = await fixture.start("approval-expire", trigger="routine")
    effect_id = block["approval_effect_id"]
    async with db.sessions.begin() as session:
        job = await session.scalar(
            text("SELECT result->>'kind' FROM ln_effect_receipts WHERE key = :key"),
            {"key": f"{JOB_PREFIX}approval_expire:{effect_id}"},
        )
        assert job == "approval_expire"
        woken = await expire_approval_card(
            session, run_id=run_id, message_id=message_id, effect_id=effect_id
        )
        assert woken == run_id
        blocks = await session.scalar(
            text("SELECT blocks FROM ln_messages WHERE id = :id"), {"id": message_id}
        )
        assert blocks[0]["status"] == "answered" and blocks[0]["expired"] is True
    async with db.sessions.begin() as session:
        # The job is at-least-once: a second delivery changes nothing.
        assert (
            await expire_approval_card(
                session, run_id=run_id, message_id=message_id, effect_id=effect_id
            )
            is None
        )
    await fixture.finish(run_id)
    assert len(fixture.sent) == 1 and fixture.seen[-1] == APPROVAL_EXPIRED_RESULT

    # Always: the rule is saved, and the next run sends without a card.
    run_id, message_id, block = await fixture.start("approval-always")
    await fixture.answer(run_id, message_id, "always")
    await fixture.finish(run_id)
    async with db.sessions() as session:
        rule = (
            await session.execute(
                text("""SELECT effect, match_kind, match_value FROM ln_action_approval_rules
                        WHERE user_id = :user"""),
                {"user": OWNER},
            )
        ).one()
        assert tuple(rule) == ("always_allow", "tool", "send_note")
    async with db.sessions.begin() as session:
        run = await enqueue(session, "approval-ruled")
    await fixture.finish(run.id)
    assert len(fixture.sent) == 3 and fixture.seen[-1] == "sent to dana"
    async with db.sessions() as session:
        source = await session.scalar(
            text("SELECT approval_source FROM ln_external_effects WHERE run_id = :run"),
            {"run": run.id},
        )
        assert source == "rule"


async def main() -> None:
    settings = test_settings()
    db = Database.connect(settings.database_url)
    signals = PostgresSignals(db.engine.url)
    cipher = RecordCipher(settings.encryption_key.get_secret_value())
    try:
        await populate(db)
        await check_cards(Fixture(db, signals, cipher))
        print("PASS v2 approval cards: allow, deny, unattended expiry, always rule")
    finally:
        await signals.close()
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
