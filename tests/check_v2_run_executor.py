"""Run the v2 engine through real PostgreSQL pause, answer and finalization boundaries."""

import asyncio
import json
from collections.abc import AsyncIterator

from check_streaming import test_settings
from check_v2_run_creation import AGENT, OWNER, SPACE, THREAD, enqueue, populate
from lonora_agent.engine.tools import AgentToolResult, ToolArgs, ToolUpdate
from lonora_agent.memory.store import MemoryOwner, MemoryStore
from lonora_agent.runs.checkpoints import load_checkpoint
from lonora_agent.runs.claim import Claim, claim_run, load_run
from lonora_agent.runs.details import stopped_details
from lonora_agent.runs.executor import RunExecutor, finalize_run
from lonora_agent.runs.pause import answer_run
from lonora_agent.runs.steering import claim_steering, enqueue_steering
from lonora_agent.runs.thread_reads import message_page, stop_thread
from lonora_agent.runtime.pi_runtime import PiAgentRuntime
from lonora_agent.runtime.port import AgentRunRequest, ToolRoute
from lonora_agent.tools.conversation import message_user, reaction_handler
from lonora_agent.tools.run import ToolRun
from lonora_bus.event_store import append_event
from lonora_bus.signals import PostgresSignals
from lonora_bus.v2_events import EVENT_CHANNEL, current_v2_cursor, thread_events
from lonora_contracts.agent_errors import RunHistoryWriteError
from lonora_contracts.agent_messages import TextContent, ToolCall, ToolResultMessage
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
from test_pi_tool_runtime import MODEL, reply, tool

QUESTION = "Which report?"


async def test_pause_resume(db: Database, signals: PostgresSignals, cipher: RecordCipher) -> None:
    model_calls: list[LlmContext] = []

    async def stream(
        _model: ModelInfo, context: LlmContext, _options: StreamOptions
    ) -> AsyncIterator[AssistantMessageEvent]:
        model_calls.append(context)
        if len(model_calls) == 1:
            yield StreamDone(
                "tool_use",
                reply(
                    ToolCall(
                        id="ask-1",
                        name="ask_user",
                        arguments={"question": QUESTION, "options": ["Morning", "Evening"]},
                    )
                ),
            )
            return
        results = [
            message for message in context.messages if isinstance(message, ToolResultMessage)
        ]
        assert len(results) == 1 and results[0].tool_call_id == "ask-1"
        assert results[0].content == [TextContent(text="Evening")]
        yield StreamDone("stop", reply(TextContent(text="I selected the evening report.")))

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
            tools=[tool("ask_user", connector="builtin")],
        )

    async with db.sessions.begin() as session:
        run = await enqueue(session, "test-ask-resume", source="source-1")
    runtime = PiAgentRuntime(stream)
    worker = RunExecutor(db, signals, runtime, cipher, worker_id="fixture-first", prepare=prepare)
    await worker.execute(run.id)
    async with db.sessions.begin() as session:
        paused = await load_run(session, run.id)
        assert paused is not None and paused.status == "waiting_input"
        saved = await load_checkpoint(session, run.id, cipher)
        assert saved is not None and saved.checkpoint.pending_tool_call_id == "ask-1"
        assert [item.name for item in saved.tools] == ["ask_user"]
        ask = (
            await session.execute(
                text(
                    "SELECT id, blocks FROM ln_messages WHERE run_id = :id AND blocks->0->>'kind' = 'ask'"
                ),
                {"id": run.id},
            )
        ).one()
        assert ask.blocks[0]["text"] == QUESTION and ask.blocks[0]["status"] == "pending"
        try:
            await answer_run(
                session,
                thread_id=run.thread_id,
                run_id=run.id,
                message_id=ask.id,
                user_id="nonmember",
                answer="choice-2",
                cipher=cipher,
            )
        except LonoraError as error:
            assert error.code == "run_answer_forbidden"
        else:
            raise AssertionError("Another user answered an agent's ask")
        await answer_run(
            session,
            thread_id=run.thread_id,
            run_id=run.id,
            message_id=ask.id,
            user_id=OWNER,
            answer="choice-2",
            cipher=cipher,
        )
    replacement = RunExecutor(
        db, signals, PiAgentRuntime(stream), cipher, worker_id="fixture-second", prepare=prepare
    )
    await replacement.execute(run.id)
    await replacement.execute(run.id)
    assert len(model_calls) == 2
    async with db.sessions.begin() as session:
        finished = await load_run(session, run.id)
        assert finished is not None and finished.status == "completed"
        result = (
            await session.execute(
                text("""SELECT id, blocks, tool_history FROM ln_messages
                WHERE run_id = :id AND blocks->1->>'kind' = 'text'"""),
                {"id": run.id},
            )
        ).one()
        # The reply folds the run's steps above it, the ask from the first attempt included.
        folded, reply_text = result.blocks
        assert folded["kind"] == "steps" and folded["duration_ms"] >= 0, folded
        assert folded["steps"] == [{"name": "ask_user", "status": "ok"}], folded
        assert reply_text == {"kind": "text", "text": "I selected the evening report."}
        private = json.loads(cipher.open(json.loads(result.tool_history), result.id))
        assert [item["name"] for item in private["tools"]] == ["ask_user"]
        assert (
            await session.scalar(
                text("SELECT count(*) FROM ln_events WHERE run_id = :id AND transient"),
                {"id": run.id},
            )
            == 0
        )
        assert await load_checkpoint(session, run.id, cipher) is None
        attempts = await session.scalars(
            text("SELECT outcome FROM ln_attempts WHERE run_id = :run ORDER BY number"),
            {"run": run.id},
        )
        assert list(attempts) == ["paused", "completed"]
        assert not await session.scalar(
            text("""SELECT count(*) FROM ln_events
                    WHERE run_id = :id AND payload::text LIKE '%\"arguments\"%'"""),
            {"id": run.id},
        )


async def test_crash_in_read(db: Database, signals: PostgresSignals, cipher: RecordCipher) -> None:
    reading = asyncio.Event()
    invocations: list[tuple[str, ToolArgs, str]] = []
    model_calls: list[LlmContext] = []

    async def dispatch(
        name: str, args: ToolArgs, execution_id: str, _route: ToolRoute, _update: ToolUpdate
    ) -> AgentToolResult:
        invocations.append((name, args, execution_id))
        if len(invocations) == 1:
            reading.set()
            await asyncio.Event().wait()
        return AgentToolResult([TextContent(text="Fixture market result")])

    async def stream(
        _model: ModelInfo, context: LlmContext, _options: StreamOptions
    ) -> AsyncIterator[AssistantMessageEvent]:
        model_calls.append(context)
        if len(model_calls) == 1:
            yield StreamDone(
                "tool_use",
                reply(ToolCall(id="read-once", name="fixture_read", arguments={"symbol": "TEST"})),
            )
            return
        calls = [message for message in context.messages if isinstance(message, ToolResultMessage)]
        assert len(calls) == 1 and calls[0].tool_call_id == "read-once"
        yield StreamDone("stop", reply(TextContent(text="The recovered read completed.")))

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
            tools=[tool("fixture_read")],
            execute_tool=dispatch,
        )

    async with db.sessions.begin() as session:
        run = await enqueue(session, "crash-mid-read", source="source-1")
    first = RunExecutor(
        db, signals, PiAgentRuntime(stream), cipher, worker_id="interrupted", prepare=prepare
    )
    worker = asyncio.create_task(first.execute(run.id))
    try:
        await asyncio.wait_for(reading.wait(), 4)
        async with db.sessions.begin() as session:
            assert await load_checkpoint(session, run.id, cipher) is None
    finally:
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
    async with db.sessions.begin() as session:
        handed_back = await load_run(session, run.id)
        assert handed_back is not None and handed_back.status == "queued"
        saved = await load_checkpoint(session, run.id, cipher)
        assert saved is not None and saved.checkpoint.pending_tool_call_id == "read-once"
    next_worker = RunExecutor(
        db, signals, PiAgentRuntime(stream), cipher, worker_id="replacement", prepare=prepare
    )
    await next_worker.execute(run.id)
    assert len(model_calls) == 2 and len(invocations) == 2 and invocations[0] == invocations[1]
    async with db.sessions.begin() as session:
        result = await session.scalar(
            text("SELECT content FROM ln_messages WHERE run_id = :id"), {"id": run.id}
        )
        assert result == "The recovered read completed."


async def test_steering_and_fence(db: Database, cipher: RecordCipher) -> None:
    async with db.sessions.begin() as session:
        run = await enqueue(session, "test-steering", source="source-2")
    claimed = await claim_run(db, run.id, "steering-worker")
    assert claimed is not None
    async with db.sessions.begin() as session:
        await enqueue_steering(
            session,
            thread_id=run.thread_id,
            agent_id=run.agent_id,
            user_id=OWNER,
            message_id="source-3",
            run_id=run.id,
        )
    async with db.sessions.begin() as session:
        messages = await claim_steering(session, claimed, frozenset())
        assert len(messages) == 1 and messages[0].origin == "user"
        assert await claim_steering(session, claimed, frozenset({messages[0].id})) == ()
    async with db.sessions.begin() as session:
        await session.execute(
            text(
                "UPDATE ln_runs SET lease_expires_at = now() - interval '1 second' WHERE id = :id"
            ),
            {"id": run.id},
        )
    next_claim = await claim_run(db, run.id, "recovered-worker")
    assert next_claim is not None
    async with db.sessions.begin() as session:
        assert (
            await finalize_run(session, claim=claimed, cipher=cipher, reply="Stale reply") is None
        )
        reclaimed = await claim_steering(session, next_claim, frozenset())
        assert reclaimed == messages
    async with db.sessions.begin() as session:
        follow_up = await finalize_run(
            session, claim=next_claim, cipher=cipher, reply="Current reply", error_code="tool"
        )
        assert follow_up is not None and follow_up.trigger == "follow_up"
    async with db.sessions.begin() as session:
        result = await session.scalar(
            text("SELECT content FROM ln_messages WHERE run_id = :id"), {"id": run.id}
        )
        assert result == "Current reply"


async def test_reply_details(db: Database, signals: PostgresSignals, cipher: RecordCipher) -> None:
    store = MemoryStore()
    owner = MemoryOwner(SPACE, "bot", AGENT)
    async with db.sessions() as session:
        cursor = await current_v2_cursor(session, OWNER)
    async with db.sessions.begin() as session:
        run = await enqueue(session, "reply-details", source="source-1")
        doc = await store.commit(
            session, owner, "MEMORY.md", "An old entry", 0,
            source_run_id=None, source_thread_id=None,
        )  # fmt: skip
    claim = await claim_run(db, run.id, "details-worker")
    assert claim is not None
    tool_run = ToolRun(
        db, run.id, AGENT, SPACE, OWNER, False, thread_id=THREAD, call_id="public-update"
    )
    react = reaction_handler(claim, "source-1")
    async with signals.subscribe(EVENT_CHANNEL) as notices:
        assert not (await react(tool_run, {"emoji": "🎉"})).is_error
        notice = await asyncio.wait_for(notices.get(), 3)
        assert notice is not None and json.loads(notice)["topic"] == f"space:{SPACE}"
        assert not (await react(tool_run, {"emoji": "😂"})).is_error
        assert notices.empty()
    await message_user(tool_run, {"message": "I have the report."})
    async with db.sessions.begin() as session:
        await store.commit(
            session, owner, "MEMORY.md", "An old entry\nA new entry", doc.version,
            source_run_id=run.id, source_thread_id=THREAD,
        )  # fmt: skip
        await finalize_run(
            session,
            claim=claim,
            cipher=cipher,
            reply="Here is the report.",
            steps=[{"name": "message_user", "status": "ok", "execution_id": "public-update"}],
        )
    async with db.sessions() as session:
        page = await message_page(session, THREAD, floor=0)
        source = next(m for m in page.messages if m.id == "source-1")
        assert [(r["reactor"], r["emoji"]) for r in source.reactions] == [(AGENT, "🎉")]
        answer = next(
            m
            for m in page.messages
            if m.run_id == run.id and m.blocks and m.blocks[0]["kind"] == "steps"
        )
        assert answer.blocks[0]["steps"] == [
            {"name": "message_user", "status": "ok", "note": "I have the report."}
        ]
        assert [m.model_dump() for m in answer.memories_saved] == [
            {"key": "MEMORY.md", "text": "A new entry"}
        ]
        assert all(not m.memories_saved for m in page.messages if m.id != answer.id)
        replay = await thread_events(session, OWNER, THREAD, cursor, 100)
        changes = [
            e["payload"] for e in replay["events"] if e["kind"] == "thread.reactions.changed"
        ]
        assert changes == [{"message_seq": 1}]
    try:
        await react(tool_run, {"emoji": "👍"})
    except RunHistoryWriteError:
        pass
    else:
        raise AssertionError("A stale run reacted after completion")
    async with db.sessions.begin() as session:
        stopped = await enqueue(session, "stopped-details", source="source-2")
        await append_event(
            session,
            thread_id=THREAD,
            run_id=stopped.id,
            kind="agent.tool.called",
            payload={"name": "web_search", "execution_id": "unconfirmed-step"},
        )
        assert stopped.id in await stop_thread(session, THREAD)
        details = await stopped_details(session, THREAD, [stopped.id])
        assert details[stopped.id]["steps"] == [{"name": "web_search", "status": "called"}]


async def main() -> None:
    settings = test_settings()
    db = Database.connect(settings.database_url)
    signals = PostgresSignals(db.engine.url)
    cipher = RecordCipher(settings.encryption_key.get_secret_value())
    try:
        await populate(db)
        await test_pause_resume(db, signals, cipher)
        await test_crash_in_read(db, signals, cipher)
        await test_steering_and_fence(db, cipher)
        await test_reply_details(db, signals, cipher)
        print("PASS v2 ask resume, sealed tool history, steering recovery and fenced finalization")
        print("PASS v2 public reply details, memory attribution, reaction and stopped steps")
    finally:
        await signals.close()
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
