"""Turn-based voice (11 §12.4, 07 §4.14): metered speech refused during a hold, the ring
of `call_user`, the call's states, and `end_call` on a run spoken on a call.

Run on a fresh disposable *_test database.
"""

import asyncio
import json
import os
import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

from alembic.config import Config
from alembic.script import ScriptDirectory
from check_credit_ledger import TEN_USD, config_json, store
from check_trading import database
from lonora_agent.engine.tools import AgentToolResult
from lonora_agent.models.credits.ledger import apply_purchase
from lonora_agent.runs.service import create_run
from lonora_agent.tools.run import ToolRun
from lonora_agent.voice.calls import (
    answer_call,
    confirm_call,
    decline_call,
    mark_missed,
    release_call,
)
from lonora_agent.voice.speech import speak, transcribe
from lonora_agent.voice.tool_definitions import CALL_COOLDOWN, CALLS_DISABLED, NOT_ON_A_CALL
from lonora_agent.voice.tools import call_user, end_call
from lonora_core.user_error import LonoraError
from lonora_db.client import Database
from lonora_db.personal_agent import ensure_personal_agent
from lonora_db.schema import OwnerRow
from lonora_db.threads import conversation_thread
from sqlalchemy import text


class Ears:
    async def transcribe(
        self, audio: bytes, model: str, *, media_type: str = "", language: str | None = None
    ) -> str:
        return " hello there "


class Deaf:
    async def transcribe(
        self, audio: bytes, model: str, *, media_type: str = "", language: str | None = None
    ) -> str:
        raise TimeoutError


class Mouth:
    async def synthesize(
        self, text: str, model: str, voice: str = "", *, response_format: str = ""
    ) -> bytes:
        assert response_format == "mp3"
        return b"ID3" + text.encode()


def body(result: AgentToolResult) -> dict[str, Any]:
    return json.loads(result.content[0].text)  # type: ignore[union-attr]


async def scalar(db: Database, sql: str, **params: Any) -> Any:
    async with db.sessions() as session:
        return await session.scalar(text(sql), params)


async def refused(call: Any, code: str) -> None:
    try:
        await call
    except LonoraError as error:
        assert error.code == code, error.code
    else:
        raise AssertionError(f"expected {code}")


async def fixture(db: Database) -> tuple[str, str, str, str]:
    async with db.sessions() as session, session.begin():
        owner = OwnerRow(email="voice@example.test", password_hash="not-a-fixture-login")
        session.add(owner)
        await session.flush()
        agent = await ensure_personal_agent(session, owner.id)
        thread = await conversation_thread(session, owner.id, agent.id)
        agent_id, thread_id = agent.id, thread.id
    tenancy = ScriptDirectory.from_config(Config("packages/db/alembic.ini")).get_revision(
        "0203_users_spaces"
    )
    assert tenancy is not None
    async with db.engine.begin() as connection:
        await connection.run_sync(tenancy.module.backfill)
    async with db.sessions.begin() as session:
        space_id, user_id = (
            await session.execute(
                text("""SELECT s.id, s.owner_user_id FROM ln_agents a
                    JOIN ln_spaces s ON s.id = a.space_id WHERE a.id = :a"""),
                {"a": agent_id},
            )
        ).one()
        await session.execute(
            text("""UPDATE ln_subscription SET status = 'active',
                current_period_end = now() + interval '30 days'""")
        )
        await apply_purchase(session, "first", TEN_USD, datetime.now(UTC))
    await store(db, 1, config_json())
    return agent_id, thread_id, space_id, user_id


async def check_speech(db: Database, space_id: str, user_id: str) -> None:
    os.environ["LONORA_PROVIDER_KEY_OPENAI"] = "fixture-not-a-key"
    voice = "SELECT count(*) FROM ln_usage_records WHERE operation_kind = 'voice'"
    heard = await transcribe(
        db, space_id=space_id, user_id=user_id, audio=b"x" * 8000, mime_type="audio/mp4",
        language="ar", duration_ms=2000, stt=lambda key, base: Ears(),
    )  # fmt: skip
    assert heard == "hello there"
    audio, chosen = await speak(
        db, space_id=space_id, user_id=user_id, text="Done.", voice_id=None,
        tts=lambda key, base: Mouth(),
    )  # fmt: skip
    assert audio == b"ID3Done." and chosen == "alloy"
    assert await scalar(db, voice) == 2
    charged = "SELECT count(*) FROM ln_credit_entries WHERE amount_micros < 0"
    entries = await scalar(db, charged)
    await refused(
        transcribe(
            db, space_id=space_id, user_id=user_id, audio=b"x" * 8000, mime_type="audio/mp4",
            language=None, stt=lambda key, base: Deaf(),
        ),
        "voice_transcription_failed",
    )  # fmt: skip
    assert await scalar(db, charged) == entries
    async with db.sessions.begin() as session:
        await session.execute(
            text("UPDATE ln_subscription SET current_period_end = now() - interval '1 minute'")
        )
    await refused(
        transcribe(
            db, space_id=space_id, user_id=user_id, audio=b"x" * 8000, mime_type="audio/mp4",
            language=None, stt=lambda key, base: Ears(),
        ),
        "billing_hold",
    )  # fmt: skip
    await refused(
        speak(db, space_id=space_id, user_id=user_id, text="Hi", voice_id=None,
              tts=lambda key, base: Mouth()),
        "billing_hold",
    )  # fmt: skip
    assert await scalar(db, charged) == entries


async def new_run(db: Database, run: ToolRun, nonce: str) -> str:
    async with db.sessions.begin() as session:
        assert run.thread_id is not None and run.user_id is not None
        created = await create_run(
            session, thread_id=run.thread_id, agent_id=run.agent_id, user_id=run.user_id,
            trigger="user", prompt="hi", source_message_id=None, client_nonce=nonce,
        )  # fmt: skip
    return created.id


async def check_calls(db: Database, run: ToolRun, user_id: str) -> None:
    ring = {"reason": "Your order filled", "opening": "Hi, quick news."}
    os.environ.pop("LONORA_PHONE_CALLS_ENABLED", None)
    assert body(await call_user(run, ring))["error"] == CALLS_DISABLED
    os.environ["LONORA_PHONE_CALLS_ENABLED"] = "true"
    assert body(await call_user(run, ring)) == {"ok": True, "status": "ringing"}
    call_id = await scalar(
        db, "SELECT blocks->0->>'call_id' FROM ln_messages WHERE client_nonce LIKE :c", c="call:%"
    )
    assert (
        await scalar(
            db, "SELECT count(*) FROM ln_effect_receipts WHERE key LIKE :k", k="job:call_missed:%"
        )
        == 1
    )
    again = ToolRun(db, run.run_id, run.agent_id, run.space_id, user_id, False,
                    thread_id=run.thread_id, call_id="second")  # fmt: skip
    assert body(await call_user(again, ring))["error"] == CALL_COOLDOWN

    async with db.sessions.begin() as session:
        assert (await answer_call(session, call_id, user_id, "phone"))["status"] == "answered"
        assert (await answer_call(session, call_id, user_id, "phone"))["status"] == "answered"
        await refused(answer_call(session, call_id, user_id, "tablet"), "call_answered_elsewhere")
        assert (await release_call(session, call_id, user_id, "phone"))["status"] == "ringing"
        assert (await answer_call(session, call_id, user_id, "tablet"))["status"] == "answered"
        assert (await confirm_call(session, call_id, user_id, "tablet"))["answer_confirmed"]
        assert (await decline_call(session, call_id, user_id))["status"] == "answered"
        await refused(answer_call(session, call_id, "stranger", "x"), "call_not_found")
    updates = "SELECT count(*) FROM ln_events WHERE kind = 'thread.message.updated'"
    assert await scalar(db, updates) == 4

    # The ring timer marks a call nobody answered as missed.
    unanswered = ToolRun(db, await new_run(db, run, "other"), run.agent_id, run.space_id, user_id, False,
                         thread_id=run.thread_id, call_id="c")  # fmt: skip
    async with db.sessions.begin() as session:
        await session.execute(
            text("UPDATE ln_messages SET created_at = created_at - interval '1 hour'")
        )
    assert body(await call_user(unanswered, ring))["ok"]
    async with db.sessions.begin() as session:
        await session.execute(
            text("""UPDATE ln_messages SET blocks = jsonb_set(blocks, '{0,expires_at}',
                to_jsonb(CAST(:past AS text))) WHERE client_nonce LIKE :requests
                AND blocks->0->>'status' = 'ringing'"""),
            {
                "past": (datetime.now(UTC) - timedelta(seconds=1)).isoformat(),
                "requests": "call:%:request",
            },
        )
        missed = await session.scalar(
            text("""SELECT blocks->0->>'call_id' FROM ln_messages
                WHERE blocks->0->>'status' = 'ringing'""")
        )
        await mark_missed(session, missed)
    assert await scalar(
        db, "SELECT blocks->0->>'status' FROM ln_messages WHERE blocks->0->>'call_id' = :c",
        c=missed,
    ) == "missed"  # fmt: skip


async def check_end_call(db: Database, run: ToolRun, thread_id: str, user_id: str) -> None:
    assert body(await end_call(run, {"title": "x", "farewell": "y"}))["error"] == NOT_ON_A_CALL
    call_id = str(uuid.uuid4())
    spoken = await new_run(db, run, f"call:{call_id}:{uuid.uuid4()}")
    on_call = ToolRun(db, spoken, run.agent_id, run.space_id, user_id, False,
                      thread_id=thread_id)  # fmt: skip
    farewell = {"title": "Order check", "farewell": "Talk soon."}
    assert body(await end_call(on_call, farewell)) == {"ok": True}
    block = await scalar(
        db, "SELECT blocks->0 FROM ln_messages WHERE client_nonce = :n", n=f"call:{call_id}:ended"
    )
    assert block == {"kind": "voice_call", "call_id": call_id, **farewell}
    payload = await scalar(
        db, "SELECT payload FROM ln_events WHERE kind = 'thread.call.ended' AND run_id = :r",
        r=spoken,
    )  # fmt: skip
    assert payload == {"call_id": call_id, **farewell}


async def checks() -> None:
    db = database()
    agent_id, thread_id, space_id, user_id = await fixture(db)
    await check_speech(db, space_id, user_id)
    run = ToolRun(db, "", agent_id, space_id, user_id, False,
                  thread_id=thread_id, call_id="first")  # fmt: skip
    run = replace(run, run_id=await new_run(db, run, "ring"))
    await check_calls(db, run, user_id)
    await check_end_call(db, run, thread_id, user_id)
    print("PASS voice: metered speech, holds, call_user, call states and end_call")


if __name__ == "__main__":
    asyncio.run(checks())
