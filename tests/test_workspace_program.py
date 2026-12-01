"""A fake provider program uses MCP and the production run loop."""

import json
import os
import sys
from collections.abc import AsyncGenerator
from dataclasses import replace
from pathlib import Path
from typing import Any, cast
from uuid import uuid4

import httpx
import pytest
from lonora_adapters.brokers.simulation import SimulationBroker
from lonora_agent.executor import execute_run
from lonora_agent.workspace_mcp import workspace_mcp
from lonora_agent.workspace_mcp_stdio import SOCKET_ENV, TOKEN_ENV
from lonora_agent.workspace_program import public_text
from lonora_contracts.domain import utcnow
from lonora_contracts.model_routing import ModelSelection
from lonora_db.schema import MessageRow, OwnerActionRow, RunRow, TradeApprovalRow
from lonora_security.secrets import SecretScan
from lonora_tools.loader import load_tools
from lonora_workspace.client import WorkspaceClient
from sqlalchemy import select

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
    environment: dict[str, str], name: str, arguments: dict[str, Any]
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
                "id": 1,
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
        result = await program_call(environment, "owner_action_propose", {"kind": "trading_mode"})
        assert result["ok"] is True, result
        self.card_id = result["owner_action"]["id"]
        yield b'{"text":"The settings card is ready."}\n'
        yield b'{"session_id":"fixture-program-session","input_tokens":10,"output_tokens":5}\n'


@pytest.mark.asyncio
async def test_program_answer_and_card_reach_the_same_conversation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if not os.environ.get("LONORA_DATABASE_URL"):
        pytest.skip("This run test needs PostgreSQL.")
    fake = ScriptedProgram()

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
            run_model=ModelSelection(provider="opencode", model="opencode/fixture-free"),
        )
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
    finally:
        await fixture.close()


@pytest.mark.asyncio
async def test_program_in_ask_waits_for_the_exact_trade_approval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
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
        selection = ModelSelection(provider="opencode", model="opencode/fixture-free")
        context = replace(await fixture.lease(run), workspace=program, run_model=selection)
        assert connection_id
        broker = cast(SimulationBroker, await context.brokers.get(context.owner_id, connection_id))
        await execute_run(context, load_tools(), 120, 10)
        assert not await broker.positions()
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
