"""v2 routines (08 §3.10): schedule math, the tools' guards, one run per occurrence across
workers, coalescing, the routine run's notes and tools, completion, retry, failure pause and
the in-chat handover. The model is a scripted stream. Run on a fresh disposable *_test
database.
"""

import asyncio
import json
import os
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

from alembic.config import Config
from alembic.script import ScriptDirectory
from check_billing_sync import PURCHASE_ITEM, Site, config, page
from check_v2_chat import V2Fixture, finished, scalar
from lonora_agent.autonomy.completion import on_routine_run_complete
from lonora_agent.autonomy.routines import schedule_create, schedule_list, schedule_update
from lonora_agent.autonomy.schedule import Timing, next_wake
from lonora_agent.autonomy.wake import routine_timer_nonce, wake_routine
from lonora_agent.models.billing.config_sync import billing_sync
from lonora_agent.runs.assembly import _tools, routine_reach  # pyright: ignore[reportPrivateUsage]
from lonora_agent.runs.claim import claim_run, load_run
from lonora_agent.runs.host import create_run_host
from lonora_agent.runs.service import create_run
from lonora_agent.runtime.pi_runtime import PiAgentRuntime
from lonora_agent.tools.run import ToolRun
from lonora_bus.signals import PostgresSignals
from lonora_contracts.agent_messages import AssistantMessage, TextContent, Usage
from lonora_contracts.model_stream import LlmContext, ModelInfo, StreamDone, StreamOptions
from lonora_security.envelope import RecordCipher
from sqlalchemy import text


def check_schedule_math() -> None:
    berlin = Timing(cron="30 2 * * *", timezone="Europe/Berlin")
    before_dst = datetime(2026, 3, 28, 12, tzinfo=UTC)
    wake = next_wake(berlin, after=before_dst, anchor=before_dst, ends_at=None)
    # 02:30 does not exist on 2026-03-29 in Berlin; the run falls on the shifted hour.
    assert wake == datetime(2026, 3, 29, 1, tzinfo=UTC), wake
    assert wake is not None and wake.astimezone(ZoneInfo("Europe/Berlin")).hour == 3
    every = Timing(interval_seconds=3600)
    anchor = datetime(2026, 1, 1, tzinfo=UTC)
    down_until = anchor + timedelta(hours=5, minutes=10)
    # After downtime the next tick is the next one ahead, not a burst of missed ones.
    assert next_wake(every, after=down_until, anchor=anchor, ends_at=None) == anchor + timedelta(
        hours=6
    )
    assert next_wake(every, after=down_until, anchor=anchor, ends_at=down_until) is None
    once = Timing(run_at=anchor)
    assert next_wake(once, after=anchor, anchor=anchor, ends_at=None) is None


def check_history_reach() -> None:
    rows = [
        SimpleNamespace(
            id=f"m{i}", routine_id="r" if i in (1, 3, 5) else None, role="agent", content="x" * 10
        )
        for i in range(30)
    ]
    kept = [row.id for row in routine_reach(rows, "r")]
    assert kept == ["m3", "m5", *[f"m{i}" for i in range(20, 30)]], kept
    long = [
        SimpleNamespace(id=f"m{i}", routine_id=None, role="user", content="y" * 5000)
        for i in range(10)
    ]
    assert len(routine_reach(long, "r")) == 3


class Model:
    def __init__(self) -> None:
        self.contexts: list[LlmContext] = []

    async def stream(self, model: ModelInfo, context: LlmContext, _options: StreamOptions):
        self.contexts.append(context)
        yield StreamDone(
            "stop",
            AssistantMessage(
                provider=model.provider,
                api=model.api,
                model=model.id,
                usage=Usage(input=10, output=5, raw={"input_tokens": 10, "output_tokens": 5}),
                stop_reason="stop",
                content=[TextContent(text="Checked.")],
                timestamp=1,
            ),
        )


def body(result: Any) -> dict[str, Any]:
    return json.loads(result.content[0].text)


async def main() -> None:
    check_schedule_math()
    check_history_reach()
    os.environ["LONORA_PROVIDER_KEY_ANTHROPIC"] = "scripted-model-has-no-key"
    fixture = await V2Fixture().open()
    db = fixture.runtime.db
    signals = PostgresSignals(db.engine.url)
    cipher = RecordCipher(fixture.settings.encryption_key.get_secret_value())
    model = Model()
    host = create_run_host(
        db, signals, cipher, worker_id="v2-routines", runtime=PiAgentRuntime(model.stream)
    )
    stop = asyncio.Event()
    serving = asyncio.create_task(host.serve(signals, stop))
    try:
        site = Site([page(config=config(1), purchases=[PURCHASE_ITEM], cursor="c1")])
        assert (await billing_sync(db, trigger="start", holds=True, post=site)).ok
        agent = await fixture.agent("Routines")
        thread = await fixture.conversation(agent)
        tenancy = ScriptDirectory.from_config(Config("packages/db/alembic.ini")).get_revision(
            "0203_users_spaces"
        )
        assert tenancy is not None
        async with db.engine.begin() as connection:
            await connection.run_sync(tenancy.module.backfill)
            await connection.execute(
                text("UPDATE ln_threads SET kind = 'chat' WHERE id = :id"), {"id": thread["id"]}
            )
        async with db.sessions() as session:
            ids = (
                await session.execute(
                    text("""SELECT a.space_id, m.user_id FROM ln_agents a
                        JOIN ln_space_members m ON m.space_id = a.space_id WHERE a.id = :id"""),
                    {"id": agent["id"]},
                )
            ).one()
        tool_run = ToolRun(
            db=db,
            run_id="none",
            agent_id=agent["id"],
            space_id=ids.space_id,
            user_id=ids.user_id,
            helper=False,
            thread_id=thread["id"],
        )

        # Guards: unsupported triggers, the duplicate name, a timing that is required.
        refused = body(
            await schedule_create(
                tool_run,
                {
                    "name": "x",
                    "prompt": "p",
                    "inChat": True,
                    "cron": "0 9 * * *",
                    "on": {"git": True},
                },
            )
        )
        assert refused["error"] == "Only the webhook trigger is supported.", refused
        made = body(
            await schedule_create(
                tool_run,
                {"name": "Daily", "prompt": "Report.", "inChat": False, "every": 1, "unit": "days"},
            )
        )
        again = body(
            await schedule_create(
                tool_run,
                {"name": "daily", "prompt": "Report.", "inChat": False, "cron": "0 9 * * *"},
            )
        )
        assert again["error"] == (
            f'An active routine named "daily" ({made["routineId"]}) is already scheduled. Do not '
            "create it again; update or cancel it to change it."
        ), again
        ended = body(
            await schedule_create(
                tool_run,
                {
                    "name": "Once",
                    "prompt": "p",
                    "inChat": False,
                    "delayMinutes": 5,
                    "endAt": "2030-01-01T00:00:00Z",
                },
            )
        )
        assert ended["error"] == "A one-time routine ends once it runs.", ended
        edited = body(
            await schedule_update(
                tool_run,
                {
                    "routineId": made["routineId"],
                    "promptEdits": [{"find": "Report", "replace": "Summarize"}],
                },
            )
        )
        assert edited["changes"] == [{"field": "prompt", "length": len("Summarize.")}], edited
        listed = body(await schedule_list(tool_run, {}))["routines"]
        assert [r["name"] for r in listed] == ["Daily"], listed

        # One occurrence fires once across two concurrent workers, late, with its notes.
        due = datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=20)
        async with db.sessions.begin() as session:
            await session.execute(
                text("UPDATE ln_routines SET next_wake_at = :due WHERE id = :id"),
                {"due": due, "id": made["routineId"]},
            )
        outcomes = await asyncio.gather(
            wake_routine(db, made["routineId"], due), wake_routine(db, made["routineId"], due)
        )
        assert sorted(outcomes) == ["fired", "stale"], outcomes
        nonce = routine_timer_nonce(made["routineId"], due)
        run_id = await scalar(fixture, "SELECT id FROM ln_runs WHERE client_nonce = :n", n=nonce)
        outcome = await finished(fixture, run_id)
        assert outcome == ("completed", None), outcome
        prompt = str(model.contexts[-1].messages[-1])
        assert 'This is one scheduled run of your routine "Daily"' in prompt, prompt
        assert "It runs alongside the chat" in prompt and "started late" in prompt, prompt
        offered = _tools(False, routine=True, fleet=False)
        assert "schedule_update" not in offered and "schedule_create" in offered
        assert "schedule_update" in _tools(False, routine=False, fleet=False)
        next_wake_at = await scalar(
            fixture, "SELECT next_wake_at FROM ln_routines WHERE id = :id", id=made["routineId"]
        )
        assert next_wake_at > datetime.now(UTC), next_wake_at

        # Coalescing: an untouched queued tick is kept and the next occurrence is skipped.
        async with db.sessions.begin() as session:
            pristine = await create_run(
                session,
                thread_id=thread["id"],
                agent_id=agent["id"],
                user_id=ids.user_id,
                trigger="routine",
                prompt="p",
                source_message_id=None,
                client_nonce="routine-timer:pristine",
                routine_id=made["routineId"],
                wake_at=datetime.now(UTC) + timedelta(days=1),
            )
            second = datetime.now(UTC).replace(microsecond=0) - timedelta(seconds=1)
            await session.execute(
                text("UPDATE ln_routines SET next_wake_at = :due WHERE id = :id"),
                {"due": second, "id": made["routineId"]},
            )
        assert await wake_routine(db, made["routineId"], second) == "skipped"
        assert (
            await scalar(fixture, "SELECT status FROM ln_runs WHERE id = :id", id=pristine.id)
            == "queued"
        )
        async with db.sessions.begin() as session:
            await session.execute(text("DELETE FROM ln_runs WHERE id = :id"), {"id": pristine.id})

        # A spent one-shot is deleted after it completes.
        once = body(
            await schedule_create(
                tool_run, {"name": "Ping", "prompt": "Ping.", "inChat": False, "delaySeconds": 0}
            )
        )
        wake = await scalar(
            fixture, "SELECT next_wake_at FROM ln_routines WHERE id = :id", id=once["routineId"]
        )
        assert await wake_routine(db, once["routineId"], wake) == "fired"
        once_run = await scalar(
            fixture, "SELECT id FROM ln_runs WHERE routine_id = :id", id=once["routineId"]
        )
        assert await finished(fixture, once_run) == ("completed", None)
        assert (
            await scalar(
                fixture, "SELECT count(*) FROM ln_routines WHERE id = :id", id=once["routineId"]
            )
            == 0
        )

        # Retry once without a tool call or effect; pause after five same-cause failures.
        async with db.sessions.begin() as session:
            failed = await load_run(session, run_id)
            assert failed is not None
            await session.execute(
                text(
                    "UPDATE ln_routines SET next_wake_at = now() + interval '2 hours' WHERE id = :id"
                ),
                {"id": made["routineId"]},
            )
            await on_routine_run_complete(
                session, failed, error_code="model_transient", did_work=False
            )
        assert (
            await scalar(
                fixture, "SELECT count(*) FROM ln_runs WHERE retry_of_run_id = :id", id=run_id
            )
            == 1
        )
        async with db.sessions.begin() as session:
            for _ in range(5):
                await on_routine_run_complete(session, failed, error_code="model", did_work=True)
        paused = await scalar(
            fixture,
            "SELECT failure_paused AND NOT active FROM ln_routines WHERE id = :id",
            id=made["routineId"],
        )
        assert paused is True
        async with db.sessions.begin() as session:
            await session.execute(
                text("UPDATE ln_runs SET status = 'cancelled' WHERE retry_of_run_id = :id"),
                {"id": run_id},
            )

        # An in-chat routine that waits out a busy chat goes to it as steering.
        chat = body(
            await schedule_create(
                tool_run,
                {"name": "Check", "prompt": "Look.", "inChat": True, "every": 1, "unit": "hours"},
            )
        )
        async with db.sessions.begin() as session:
            busy = await create_run(
                session,
                thread_id=thread["id"],
                agent_id=agent["id"],
                user_id=ids.user_id,
                trigger="user",
                prompt="hi",
                source_message_id=None,
                client_nonce="busy",
                wake_at=datetime.now(UTC) + timedelta(days=1),
            )
            waiting = await create_run(
                session,
                thread_id=thread["id"],
                agent_id=agent["id"],
                user_id=ids.user_id,
                trigger="routine",
                prompt="Look.",
                source_message_id=None,
                client_nonce="routine-timer:waiting",
                routine_id=chat["routineId"],
            )
            await session.execute(
                text("UPDATE ln_runs SET created_at = now() - interval '6 minutes' WHERE id = :id"),
                {"id": waiting.id},
            )
        assert await claim_run(db, waiting.id, "worker") is None
        assert (
            await scalar(fixture, "SELECT error_code FROM ln_runs WHERE id = :id", id=waiting.id)
            == "handed_over"
        )
        steered = await scalar(
            fixture,
            """SELECT m.content FROM ln_steering s JOIN ln_messages m ON m.id = s.message_id
               WHERE s.run_id = :id""",
            id=busy.id,
        )
        assert steered == 'Your scheduled task "Check" came due. Do it now:\n\nLook.', steered
    finally:
        stop.set()
        await serving
        await host.close()
        await signals.close()
        await fixture.client.aclose()
        await fixture.runtime.close()
    print(
        "PASS v2 routines: schedule math, guards, one fire per occurrence, coalescing, notes, "
        "completion, retry, failure pause, in-chat handover"
    )


if __name__ == "__main__":
    asyncio.run(main())
