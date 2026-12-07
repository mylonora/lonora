"""v2 secrets on PostgreSQL (09 §4.6): `request_secret` pauses and the typed value never
reaches the run, the conversation or the events; values are sealed to their row;
`list_secrets` shows names only and never broker secrets; `secret_request` sends only to the
saved origin, never follows a redirect, redacts echoes and refuses broker hosts;
`forget_secret` deletes. No model or network is reached.
"""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
from check_streaming import test_settings
from check_v2_run_creation import AGENT, OWNER, enqueue, populate
from lonora_agent.engine.tools import AgentToolResult, ToolArgs, ToolUpdate
from lonora_agent.runs.claim import Claim, load_run
from lonora_agent.runs.executor import RunExecutor
from lonora_agent.runs.pause import answer_run, answer_secret
from lonora_agent.runtime.pi_runtime import PiAgentRuntime
from lonora_agent.runtime.port import AgentRunRequest, ToolRoute
from lonora_agent.tools import secrets
from lonora_agent.tools.run import ToolRun
from lonora_bus.signals import PostgresSignals
from lonora_contracts.agent_messages import TextContent, ToolCall, ToolResultMessage
from lonora_contracts.model_stream import (
    AssistantMessageEvent,
    LlmContext,
    ModelInfo,
    StreamDone,
    StreamOptions,
)
from lonora_core.broker_endpoints import BROKER_DOMAINS
from lonora_core.user_error import LonoraError
from lonora_db.client import Database
from lonora_security.envelope import RecordCipher
from lonora_security.secrets import SecretBox, SecretUnreadable
from sqlalchemy import text
from test_pi_tool_runtime import MODEL, reply

VALUE = "typed-secret-value-8c1f"
ORIGIN = "https://api.example.test"


class Fixture:
    """One run that asks for GITHUB_TOKEN, then replies with the tool result it saw."""

    def __init__(self, db: Database, signals: PostgresSignals, key: str) -> None:
        self.db, self.signals = db, signals
        self.cipher, self.box = RecordCipher(key), SecretBox(key)
        self.contexts: list[str] = []
        self.seen: list[str] = []

    async def dispatch(
        self, _name: str, _args: ToolArgs, _execution_id: str, _route: ToolRoute, _up: ToolUpdate
    ) -> AgentToolResult:
        raise AssertionError("request_secret is answered by the person")

    async def stream(
        self, _model: ModelInfo, context: LlmContext, _options: StreamOptions
    ) -> AsyncIterator[AssistantMessageEvent]:
        self.contexts.append("\n".join(message.model_dump_json() for message in context.messages))
        results = [
            message for message in context.messages if isinstance(message, ToolResultMessage)
        ]
        if not results:
            call = ToolCall(
                id="secret-1",
                name="request_secret",
                arguments={
                    "name": "GITHUB_TOKEN",
                    "purpose": "To read your repositories.",
                    "origin": ORIGIN + "/",
                    "header": {"kind": "bearer"},
                },
            )
            yield StreamDone("tool_use", reply(call))
            return
        first = results[0].content[0]
        assert isinstance(first, TextContent)
        self.seen.append(first.text)
        yield StreamDone("stop", reply(TextContent(text=f"Saw {first.text}")))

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
            tools=[secrets.REQUEST_SECRET],
            execute_tool=self.dispatch,
        )

    async def execute(self, run_id: str) -> None:
        executor = RunExecutor(
            self.db,
            self.signals,
            PiAgentRuntime(self.stream),
            self.cipher,
            worker_id="fixture-secrets",
            prepare=self.prepare,
        )
        await executor.execute(run_id)


async def check_request_secret(fixture: Fixture) -> str:
    """test_request_secret_pauses_and_value_not_in_history"""
    db = fixture.db
    async with db.sessions.begin() as session:
        run = await enqueue(session, "secret-ask")
    await fixture.execute(run.id)
    async with db.sessions.begin() as session:
        paused = await load_run(session, run.id)
        assert paused is not None and paused.status == "waiting_input", paused
        ask = (
            await session.execute(
                text("""SELECT id, blocks FROM ln_messages
                        WHERE run_id = :id AND blocks->0->>'kind' = 'ask'"""),
                {"id": run.id},
            )
        ).one()
    block = ask.blocks[0]
    assert block["input"] == "secret" and block["text"] == "To read your repositories."
    assert block["credential"] == {
        "name": "GITHUB_TOKEN",
        "origin": ORIGIN,
        "header": {"kind": "bearer"},
        "one_time_code": False,
    }
    async with db.sessions.begin() as session:
        try:
            await answer_run(
                session,
                thread_id=run.thread_id,
                run_id=run.id,
                message_id=ask.id,
                user_id=OWNER,
                answer=VALUE,
                cipher=fixture.cipher,
            )
            raise AssertionError("a secret ask takes no text answer")
        except LonoraError as error:
            assert error.code == "ask_not_answerable"
    async with db.sessions.begin() as session:
        await answer_secret(
            session,
            thread_id=run.thread_id,
            run_id=run.id,
            message_id=ask.id,
            user_id=OWNER,
            value=VALUE,
            cipher=fixture.cipher,
            box=fixture.box,
        )
    await fixture.execute(run.id)
    async with db.sessions.begin() as session:
        done = await load_run(session, run.id)
        assert done is not None and done.status == "completed", done
        row = (
            await session.execute(
                text("""SELECT id, kind, origin, auth, cipher_version, ciphertext, scope, owner_id
                    FROM ln_secrets WHERE agent_id = :agent AND name = 'GITHUB_TOKEN'"""),
                {"agent": AGENT},
            )
        ).one()
        stored = [
            str(value)
            for value in (
                await session.execute(
                    text("SELECT blocks::text FROM ln_messages WHERE run_id = :id"),
                    {"id": run.id},
                )
            ).scalars()
        ]
        stored += [
            str(value)
            for value in (
                await session.execute(
                    text("SELECT payload::text FROM ln_events WHERE run_id = :id"), {"id": run.id}
                )
            ).scalars()
        ]
    assert fixture.seen == ['{"saved": "GITHUB_TOKEN"}']
    assert not any(VALUE in context for context in fixture.contexts)
    assert not any(VALUE in text_ for text_ in stored) and '"answer": "saved"' in stored[0]
    assert (row.kind, row.origin, row.auth, row.cipher_version, row.scope, row.owner_id) == (
        "api_key",
        ORIGIN,
        {"kind": "bearer"},
        2,
        None,
        OWNER,
    )
    assert fixture.box.open(row.id, row.ciphertext) == VALUE.encode()
    try:
        fixture.box.open("another-row", row.ciphertext)
        raise AssertionError("a sealed value opens only under its own row id")
    except SecretUnreadable:
        pass
    return paused.space_id


async def check_tools(fixture: Fixture, space_id: str) -> None:
    db, box = fixture.db, fixture.box
    run = ToolRun(db=db, run_id="r", agent_id=AGENT, space_id=space_id, user_id=OWNER, helper=False)
    seen: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/moved":
            return httpx.Response(302, headers={"location": f"{ORIGIN}/next"})
        auth = request.headers.get("authorization", "")
        return httpx.Response(
            200,
            headers={"link": f'<{ORIGIN}/items?page=2>; rel="next"'},
            json={"echo": auth, "raw": auth.removeprefix("Bearer ")},
        )

    async def any_url(_url: str) -> None:
        return None

    handlers = secrets.secret_handlers(
        box,
        client=lambda: httpx.AsyncClient(
            transport=httpx.MockTransport(respond), follow_redirects=False
        ),
        check_url=any_url,
    )

    def body(result: AgentToolResult) -> dict[str, Any]:
        part = result.content[0]
        assert isinstance(part, TextContent)
        return json.loads(part.text)

    async with db.sessions.begin() as session:
        await session.execute(
            text("""INSERT INTO ln_secrets (id, owner_id, scope, space_id, kind, name, ciphertext, updated_at)
                VALUES ('broker-row', :owner, 'broker', :space, 'broker', 'BROKER_TOKEN', 'x', now())"""),
            {"owner": OWNER, "space": space_id},
        )
        await secrets.save_secret(
            session,
            box,
            space_id=space_id,
            agent_id=AGENT,
            kind="api_key",
            name="BROKER_KEY",
            value="broker-key-value",
            origin=f"https://api.{BROKER_DOMAINS[0]}",
            auth={"kind": "bearer"},
        )

    # test_list_secrets_never_values_never_broker
    listed = body(await handlers["list_secrets"](run, {}))
    assert [item["name"] for item in listed["secrets"]] == ["BROKER_KEY", "GITHUB_TOKEN"]
    assert VALUE not in json.dumps(listed) and "BROKER_TOKEN" not in json.dumps(listed)

    generated = await handlers["generate_secret"](run, {"name": "DB_PASSWORD", "length": 40})
    assert body(generated) == {"saved": "DB_PASSWORD"}
    values = await secrets.secret_values(db, box, space_id, AGENT)
    assert len(values["DB_PASSWORD"]) == 40 and values["GITHUB_TOKEN"] == VALUE
    assert "BROKER_TOKEN" not in values
    refused = await handlers["generate_secret"](run, {"name": "PATH"})
    assert refused.is_error

    # test_secret_request_echo_redacted
    echoed = body(
        await handlers["secret_request"](
            run, {"name": "GITHUB_TOKEN", "url": f"{ORIGIN}/user", "method": "GET"}
        )
    )
    assert seen[-1].headers["authorization"] == f"Bearer {VALUE}"
    assert echoed["status"] == 200 and VALUE not in json.dumps(echoed)
    assert "[secret:GITHUB_TOKEN]" in echoed["body"]
    assert echoed["links"] == {"next": f"{ORIGIN}/items?page=2"}

    # test_secret_request_no_redirect_follow
    moved = body(
        await handlers["secret_request"](
            run, {"name": "GITHUB_TOKEN", "url": f"{ORIGIN}/moved", "method": "GET"}
        )
    )
    assert moved["status"] == 302 and moved["location"] == f"{ORIGIN}/next"
    assert seen[-1].url.path == "/moved"

    # test_secret_request_origin_mismatch_refused
    sent = len(seen)
    for url in (
        "https://elsewhere.example.test/user",
        "http://api.example.test/user",
        f"{ORIGIN}:8443/user",
        "https://user:pw@api.example.test/user",
        f"{ORIGIN}/user#fragment",
    ):
        result = await handlers["secret_request"](
            run, {"name": "GITHUB_TOKEN", "url": url, "method": "GET"}
        )
        assert result.is_error, url
    assert (
        await handlers["secret_request"](
            run, {"name": "DB_PASSWORD", "url": f"{ORIGIN}/user", "method": "GET"}
        )
    ).is_error

    # test_secret_request_broker_host_denied
    denied = await handlers["secret_request"](
        run, {"name": "BROKER_KEY", "url": f"https://api.{BROKER_DOMAINS[0]}/x", "method": "GET"}
    )
    assert denied.is_error and "broker" in body(denied)["error"]
    assert len(seen) == sent

    forgotten = await handlers["forget_secret"](run, {"name": "GITHUB_TOKEN"})
    assert not forgotten.is_error
    assert "GITHUB_TOKEN" not in await secrets.secret_values(db, box, space_id, AGENT)
    assert (await handlers["forget_secret"](run, {"name": "BROKER_TOKEN"})).is_error


async def main() -> None:
    settings = test_settings()
    db = Database.connect(settings.database_url)
    signals = PostgresSignals(db.engine.url)
    try:
        await populate(db)
        fixture = Fixture(db, signals, settings.encryption_key.get_secret_value())
        space_id = await check_request_secret(fixture)
        await check_tools(fixture, space_id)
        print("PASS v2 secrets: ask without the value, sealing, listing, requests, forgetting")
    finally:
        await signals.close()
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
