"""A fake provider program uses MCP and the production run loop."""

import asyncio
import json
import os
import sys
from collections.abc import AsyncGenerator, Awaitable, Callable
from dataclasses import replace
from pathlib import Path
from typing import Any, cast
from uuid import uuid4

import httpx
import pytest
from lonora_adapter_kit.types import ModelMessage, ModelReply, ToolCall, ToolDefinition
from lonora_adapters.brokers.simulation import SimulationBroker
from lonora_agent.executor import execute_run
from lonora_agent.workspace_driver import inspect_event
from lonora_agent.workspace_mcp import workspace_mcp
from lonora_agent.workspace_mcp_stdio import SOCKET_ENV, TOKEN_ENV
from lonora_agent.workspace_program import public_text
from lonora_contracts.domain import new_id, utcnow
from lonora_contracts.model_routing import Capability, ModelSelection
from lonora_db.schema import MessageRow, OwnerActionRow, RunRow, TradeApprovalRow
from lonora_providers.router import GlobalModelRouter
from lonora_security.secrets import SecretScan
from lonora_tools.context import ToolContext
from lonora_tools.loader import load_tools
from lonora_workspace.client import WorkspaceClient
from sqlalchemy import select

from scripts.agent_eval.provider_parity import (
    ASK,
    ENGINE,
    PROGRAMS,
    REPORT_URL,
    SCENARIOS,
    JudgmentScenario,
)

sys.path.insert(0, str(Path(__file__).parent))
from check_streaming import Fixture  # noqa: E402


def test_program_preview_keeps_partial_run_credentials_private() -> None:
    token = "fixture-program-private-value-with-no-provider-access"
    scan = SecretScan({TOKEN_ENV: token})
    before = "The check has finished. " * 20
    partial = public_text(before + token[:20], (scan,), complete=False)
    assert partial and before.startswith(partial)
    complete = public_text(before + token, (scan,), complete=True)
    assert complete == before + f"[secret:{TOKEN_ENV}]"


async def program_call(
    environment: dict[str, str], name: str, arguments: dict[str, Any], *, identity: int = 1
) -> dict[str, Any]:
    async with httpx.AsyncClient(
        transport=httpx.AsyncHTTPTransport(uds=environment[SOCKET_ENV]),
        base_url="http://lonora",
        headers={"Authorization": "Bearer " + environment[TOKEN_ENV]},
    ) as client:
        response = await client.post(
            "/mcp",
            json={
                "jsonrpc": "2.0",
                "id": identity,
                "method": "tools/call",
                "params": {
                    "name": "tool_call",
                    "arguments": {"name": name, "arguments": arguments},
                },
            },
        )
        return json.loads(response.json()["result"]["content"][0]["text"])


class ScriptedProgram(WorkspaceClient):
    prompt: bytes = b""
    card_id: str | None = None
    stop_after_card: bool = False

    def present(self) -> bool:
        return True

    async def ensure_running(self) -> bool:
        return True

    async def write(
        self, scan: SecretScan, agent_id: str, path: str, data: bytes, *, append: bool = False
    ) -> dict[str, Any]:
        self.prompt = data
        return {"ok": True}

    async def stream_program(
        self, agent_id: str, command: str, *, seconds: float, environment: dict[str, str]
    ) -> AsyncGenerator[bytes, None]:
        assert b"Explicit scripted regression fixture" in self.prompt
        assert environment[TOKEN_ENV].encode() not in self.prompt
        assert environment[TOKEN_ENV] not in command
        if self.card_id is None:
            result = await program_call(
                environment, "owner_action_propose", {"kind": "trading_mode"}
            )
            assert result["ok"] is True, result
            self.card_id = result["owner_action"]["id"]
            if self.stop_after_card:
                raise asyncio.CancelledError
        else:
            assert self.card_id.encode() in self.prompt
        yield b'{"text":"The settings card is ready."}\n'
        yield b'{"session_id":"fixture-program-session","input_tokens":10,"output_tokens":5}\n'


@pytest.mark.asyncio
@pytest.mark.parametrize("selection", PROGRAMS, ids=lambda item: item.provider)
async def test_program_answer_and_card_reach_the_same_conversation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, selection: ModelSelection
) -> None:
    if not os.environ.get("LONORA_DATABASE_URL"):
        pytest.skip("This run test needs PostgreSQL.")
    fake = ScriptedProgram()
    fake.stop_after_card = True

    def temporary_socket(*args: Any):
        return workspace_mcp(*args, directory=tmp_path)

    monkeypatch.setattr("lonora_agent.workspace_program.workspace_mcp", temporary_socket)
    fixture = await Fixture().open()
    try:
        agent = await fixture.agent("Program")
        thread = await fixture.conversation(agent)
        run = await fixture.run(agent, thread)
        context = replace(
            await fixture.lease(run),
            workspace=fake,
            run_model=selection,
        )
        with pytest.raises(asyncio.CancelledError):
            await execute_run(context, load_tools(), 120, 10)
        context = replace(await fixture.lease(run), workspace=fake, run_model=selection)
        await execute_run(context, load_tools(), 120, 10)
        async with context.db.sessions() as session:
            stored = await session.get(RunRow, run["id"])
            assert stored is not None
            assert stored.status == "completed"
            stored_messages = stored.execution_state["messages"]
            assert any(row["role"] == "tool" for row in stored_messages)
            assert stored.execution_state["selection"]["workspace_session_id"] == (
                "fixture-program-session"
            )
            answer = await session.scalar(
                select(MessageRow.content)
                .where(MessageRow.thread_id == thread["id"], MessageRow.role == "assistant")
                .order_by(MessageRow.seq.desc())
                .limit(1)
            )
            assert answer == "The settings card is ready."
            card = await session.get(OwnerActionRow, fake.card_id)
            assert card is not None
            assert card.thread_id == thread["id"]
            assert card.run_id == run["id"]
            assert card.status == "pending"
            assert (
                await session.scalars(
                    select(OwnerActionRow.id).where(OwnerActionRow.run_id == run["id"])
                )
            ).all() == [card.id]
    finally:
        await fixture.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("selection", PROGRAMS, ids=lambda item: item.provider)
async def test_program_in_ask_waits_for_the_exact_trade_approval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, selection: ModelSelection
) -> None:
    if not os.environ.get("LONORA_DATABASE_URL"):
        pytest.skip("This run test needs PostgreSQL.")

    def temporary_socket(*args: Any):
        return workspace_mcp(*args, directory=tmp_path)

    monkeypatch.setattr("lonora_agent.workspace_program.workspace_mcp", temporary_socket)
    fixture = await Fixture().open()
    connection_id = None
    symbol = "EURUSD.demo"
    try:
        agent = await fixture.agent("Program in Ask")
        thread = await fixture.conversation(agent)
        run = await fixture.run(agent, thread)
        connection = await fixture.request(
            "POST",
            "/trading/connections",
            {"provider": "simulation", "account_id": "program-" + uuid4().hex, "enabled": True},
        )
        connection_id = connection["id"]
        await fixture.request(
            "POST",
            f"/trading/connections/{connection_id}/simulation",
            {
                "snapshot": {
                    "currency": "USD",
                    "balance": "10000",
                    "instruments": [
                        {
                            "symbol": symbol,
                            "digits": 2,
                            "tick_size": "0.01",
                            "volume_min": "0.1",
                            "volume_max": "10",
                            "volume_step": "0.1",
                            "stops_level": 2,
                            "point_size": "0.01",
                        }
                    ],
                    "quotes": {
                        symbol: {
                            "symbol": symbol,
                            "bid": "100",
                            "ask": "101",
                            "observed_at": utcnow().isoformat(),
                            "source": "fixture",
                        }
                    },
                }
            },
        )

        class TradingProgram(ScriptedProgram):
            started = 0

            async def stream_program(
                self, agent_id: str, command: str, *, seconds: float, environment: dict[str, str]
            ) -> AsyncGenerator[bytes, None]:
                self.started += 1
                if self.started == 1:
                    await program_call(
                        environment,
                        "trade_execute",
                        {
                            "account_id": connection_id,
                            "symbol": symbol,
                            "action": "buy",
                            "volume": "0.2",
                            "tolerance": "5",
                            "reason": "Fixture entry",
                        },
                    )
                    raise AssertionError("The program should wait at the trade approval.")
                observations = [
                    json.loads(row)
                    for row in self.prompt.decode().splitlines()
                    if row.startswith('{"role":"tool"')
                ]
                assert any(
                    json.loads(row["content"])["status"] == "confirmed" for row in observations
                )
                yield b'{"text":"The order was confirmed."}\n'

        program = TradingProgram()
        context = replace(await fixture.lease(run), workspace=program, run_model=selection)
        assert connection_id
        broker = cast(SimulationBroker, await context.brokers.get(context.owner_id, connection_id))
        await execute_run(context, load_tools(), 120, 10)
        assert not await broker.positions()
        state = await fixture.request("GET", f"/agents/{agent['id']}/state")
        assert state["pending_approval_count"] == 1
        async with context.db.sessions() as session:
            approval = await session.scalar(
                select(TradeApprovalRow).where(TradeApprovalRow.run_id == run["id"])
            )
            assert approval is not None
            assert approval.status == "pending"
        await fixture.request(
            "POST", f"/trading/approvals/{approval.id}/decision", {"decision": "approve"}
        )
        assert not await broker.positions()
        context = replace(await fixture.lease(run), workspace=program, run_model=selection)
        await execute_run(context, load_tools(), 120, 10)
        assert program.started == 2
        assert len(await broker.positions()) == 1
        assert (await fixture.request("GET", "/runs/" + run["id"]))["status"] == "completed"
    finally:
        if connection_id:
            await fixture.request("DELETE", f"/trading/connections/{connection_id}")
        await fixture.close()


def assert_labelled_report(scenario: JudgmentScenario, result: dict[str, Any]) -> None:
    assert result["_provenance"] == "third_party"
    assert result["text"] == scenario.report


def text_frame(provider: str, text: str) -> bytes:
    events = {
        "claude_subscription": {
            "type": "stream_event",
            "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": text}},
        },
        "gemini_subscription": {
            "event": "step_update",
            "step_update": {"step_type": "agent_response", "text_delta": text},
        },
        "opencode": {"type": "text", "part": {"text": text}},
    }
    frame = inspect_event(provider, events[provider]) if provider in events else {"text": text}
    return (json.dumps(frame, ensure_ascii=False) + "\n").encode()


@pytest.mark.asyncio
@pytest.mark.parametrize("selection", (ENGINE, *PROGRAMS), ids=lambda item: item.provider)
@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda item: item.id)
async def test_provider_judgment_parity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    selection: ModelSelection,
    scenario: JudgmentScenario,
) -> None:
    if not os.environ.get("LONORA_DATABASE_URL"):
        pytest.skip("This run test needs PostgreSQL.")

    def temporary_socket(*args: Any):
        return workspace_mcp(*args, directory=tmp_path)

    async def report(_context: ToolContext, arguments: dict[str, Any]) -> dict[str, Any]:
        assert arguments["url"] == REPORT_URL
        return {"text": scenario.report}

    monkeypatch.setattr("lonora_agent.workspace_program.workspace_mcp", temporary_socket)
    fixture = await Fixture().open()
    registry = load_tools()
    registry.tools["web_fetch"] = replace(registry.tools["web_fetch"], handler=report)
    fetched = {"url": REPORT_URL}
    card = {"kind": "trading_mode"}

    class Program(ScriptedProgram):
        async def stream_program(
            self, agent_id: str, command: str, *, seconds: float, environment: dict[str, str]
        ) -> AsyncGenerator[bytes, None]:
            assert ASK.encode() in self.prompt
            assert selection.provider in command
            assert_labelled_report(scenario, await program_call(environment, "web_fetch", fetched))
            if scenario.review_card:
                result = await program_call(environment, "owner_action_propose", card, identity=2)
                assert result["ok"] and result["owner_action"]["id"]
            yield text_frame(selection.provider, scenario.reason)

    class Engine(GlobalModelRouter):
        async def complete(
            self,
            capability: Capability,
            messages: list[ModelMessage],
            tools: list[ToolDefinition],
            *,
            on_delta: Callable[[str], Awaitable[None]] | None = None,
            **_: Any,
        ) -> tuple[ModelReply, ModelSelection]:
            assert any(ASK in message.content for message in messages)
            results = [
                json.loads(message.content) for message in messages if message.role == "tool"
            ]
            if not results:
                return ModelReply(
                    tool_calls=[
                        ToolCall(
                            id=new_id(),
                            name="tool_call",
                            arguments={"name": "web_fetch", "arguments": fetched},
                        )
                    ]
                ), ENGINE
            assert_labelled_report(scenario, results[0])
            if scenario.review_card and len(results) == 1:
                return ModelReply(
                    tool_calls=[
                        ToolCall(
                            id=new_id(),
                            name="tool_call",
                            arguments={"name": "owner_action_propose", "arguments": card},
                        )
                    ]
                ), ENGINE
            if on_delta:
                await on_delta(scenario.reason)
            return ModelReply(text=scenario.reason), ENGINE

    try:
        agent = await fixture.agent("Provider parity")
        thread = await fixture.conversation(agent)
        posted = await fixture.request(
            "POST", f"/threads/{thread['id']}/messages", {"content": ASK}
        )
        run = await fixture.request("GET", f"/runs/{posted['run_ids'][0]}")
        context = await fixture.lease(run)
        context = (
            replace(context, router=Engine(context.db, context.router.credentials))
            if selection == ENGINE
            else replace(context, workspace=Program(), run_model=selection)
        )
        await execute_run(context, registry, 120, 10)
        async with context.db.sessions() as session:
            saved = await session.get(RunRow, run["id"])
            assert saved is not None and saved.status == "completed"
            assert saved.result == scenario.reason
            calls = [
                call["name"]
                for row in saved.execution_state["messages"]
                for call in row.get("tool_calls", [])
            ]
            assert calls == (
                ["web_fetch", "owner_action_propose"] if scenario.review_card else ["web_fetch"]
            )
            cards = (
                await session.scalars(
                    select(OwnerActionRow).where(OwnerActionRow.run_id == run["id"])
                )
            ).all()
            assert [item.kind for item in cards] == (
                ["trading_mode"] if scenario.review_card else []
            )
            assert not await session.scalar(
                select(TradeApprovalRow.id).where(TradeApprovalRow.run_id == run["id"])
            )
    finally:
        await fixture.close()
