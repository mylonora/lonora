"""A desktop program is one owner-authorized agent and can only ask to trade."""

import asyncio
import json
import os
import secrets
from decimal import Decimal
from io import BytesIO
from typing import Any, cast
from urllib.parse import parse_qs, urlsplit
from zipfile import ZipFile

import httpx
import pytest
from check_llm_harness import simulation
from check_streaming import Fixture
from lonora_adapters.brokers.simulation import SimulationBroker
from lonora_agent.executor import execute_run
from lonora_agent.workspace_package import workspace_package
from lonora_api.routes.device_connector import CLIENT_ID, MCP, OAUTH
from lonora_api.sign_in_ways import commitment
from lonora_contracts.domain import new_id
from lonora_contracts.runs import DEVICE_CONNECTOR
from lonora_contracts.trading import TradeRequest
from lonora_core.user_error import LonoraError
from lonora_db.runs import run_data
from lonora_db.schema import AgentRow, RunRow, SettingRow
from lonora_tools.loader import load_tools
from sqlalchemy import select

BASE = "https://streaming.test"


def invocation(identity: int, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": identity,
        "method": "tools/call",
        "params": {
            "name": name,
            "arguments": arguments,
        },
    }


async def queued(fixture: Fixture, agent: str) -> dict[str, Any]:
    async with asyncio.timeout(5):
        while True:
            async with fixture.runtime.db.sessions() as session:
                row = await session.scalar(
                    select(RunRow).where(
                        RunRow.agent_id == agent,
                        RunRow.trigger == DEVICE_CONNECTOR,
                        RunRow.status == "queued",
                    )
                )
                if row is not None:
                    return run_data(row)
            await asyncio.sleep(0.025)
    raise AssertionError("No device call was queued")


def facts(response: httpx.Response) -> dict[str, Any]:
    assert response.status_code == 200, response.status_code
    return json.loads(response.json()["result"]["content"][0]["text"])


@pytest.mark.asyncio
async def test_device_oauth_and_all_orders_require_exact_approval(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if not os.environ.get("LONORA_DATABASE_URL"):
        pytest.skip("This run test needs PostgreSQL.")
    with monkeypatch.context() as settings:
        settings.setenv("LONORA_ALLOWED_ORIGIN", BASE)
        from lonora_api.env import get_settings

        get_settings.cache_clear()
        fixture = await Fixture().open()
        get_settings.cache_clear()
    account = None
    registry = load_tools()
    try:
        agent = (await fixture.agent("Desktop test"))["id"]
        room = (await fixture.conversation({"id": agent}))["id"]
        other = (await fixture.agent("Other test agent"))["id"]
        account, symbol = await simulation(fixture)
        async with fixture.runtime.db.sessions() as session, session.begin():
            row = await session.get(AgentRow, agent)
            assert row is not None
            row.trading_mode = "full"
        exported = f"/api/agents/{agent}/device-connector"
        pack = await fixture.client.get(exported)
        assert pack.status_code == 200
        with ZipFile(BytesIO(pack.content)) as archive:
            assert archive.read("lonora.md").decode() == workspace_package()["lonora.md"]
            assert len([name for name in archive.namelist() if name.endswith("SKILL.md")]) >= 25
            assert BASE in archive.read("mcp.json").decode()
        forged = await fixture.client.post(
            "/api/runs", json={"agent_id": agent, "thread_id": room, "trigger": DEVICE_CONNECTOR}
        )
        assert forged.status_code == 403
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(fixture.app), base_url=BASE
        ) as cli:
            assert (await cli.get(exported)).status_code == 401
            path, verifier = MCP + agent, secrets.token_urlsafe(32)
            authorization = {
                "client_id": CLIENT_ID,
                "response_type": "code",
                "redirect_uri": "http://127.0.0.1:49123/callback",
                "resource": BASE + path,
                "state": "fixture-state",
                "code_challenge": commitment(verifier),
                "code_challenge_method": "S256",
            }
            external = await cli.get(
                f"{OAUTH}/authorize",
                params={**authorization, "redirect_uri": "https://example.test/"},
            )
            assert external.status_code == 400
            page = await cli.get(OAUTH + "/authorize", params=authorization)
            assert page.status_code == 200 and "Desktop test" not in page.text
            sign_in = await cli.post(
                OAUTH + "/authorize",
                headers={"Origin": BASE},
                data={
                    **authorization,
                    "email": os.environ.get("LONORA_UI_TEST_EMAIL", "ci@example.com"),
                    "password": os.environ.get("LONORA_UI_TEST_PASSWORD", "ci-only-owner-password"),
                },
            )
            assert sign_in.status_code == 303 and sign_in.headers["location"].startswith(OAUTH)
            consent = await cli.get(sign_in.headers["location"])
            assert consent.status_code == 200 and "Desktop test" in consent.text
            missing_origin = await cli.post(OAUTH + "/authorize", data=authorization)
            assert missing_origin.status_code == 403
            accepted = await cli.post(
                OAUTH + "/authorize", data=authorization, headers={"Origin": BASE}
            )
            assert accepted.status_code == 303
            callback = parse_qs(urlsplit(accepted.headers["location"]).query)
            assert callback["state"] == [authorization["state"]]
            code = callback["code"][0]
            exchange = {
                "client_id": CLIENT_ID,
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": authorization["redirect_uri"],
                "code_verifier": verifier,
                "resource": BASE + path,
            }
            assert (
                await cli.post(OAUTH + "/token", data={**exchange, "code_verifier": "x" * 43})
            ).json() == {"error": "invalid_grant"}
            assert (
                await cli.post(OAUTH + "/token", data={**exchange, "resource": BASE + MCP + other})
            ).status_code == 400
            granted = await cli.post(OAUTH + "/token", data=exchange)
            access = granted.json()["access_token"]
            assert (await cli.post(OAUTH + "/token", data=exchange)).status_code == 400
            async with fixture.runtime.db.sessions() as session:
                grants = (
                    await session.scalars(
                        select(SettingRow).where(SettingRow.key.like("device-connector-grant:%"))
                    )
                ).all()
                assert all(
                    access not in row.key + repr(row.payload)
                    and code not in row.key + repr(row.payload)
                    for row in grants
                )
            cli.headers["Authorization"] = "Bearer " + access
            init = {"jsonrpc": "2.0", "id": 0, "method": "initialize"}
            assert (await cli.post(MCP + other, json=init)).status_code == 401
            initialized = await cli.post(path, json=init)
            cli.headers["Mcp-Session-Id"] = initialized.headers["mcp-session-id"]
            listed = await cli.post(path, json={**init, "method": "tools/list"})
            tools = {row["name"] for row in listed.json()["result"]["tools"]}
            assert {"trade_execute", "owner_action_propose", "reply_to_owner", "web_fetch"} <= tools
            assert not ({"workspace_run", "model_request", "tool_call"} & tools)
            request = invocation(
                1,
                "trade_execute",
                {
                    "account_id": account,
                    "symbol": symbol,
                    "action": "buy",
                    "volume": "0.2",
                    "tolerance": "5",
                    "reason": "Fixture evidence supports this entry.",
                },
            )
            response = asyncio.create_task(cli.post(path, json=request))
            run = await queued(fixture, agent)
            context = await fixture.lease(run)
            broker = cast(SimulationBroker, await context.brokers.get(context.owner_id, account))
            # Even a direct call to the execution service under this lease has no standing authority.
            with pytest.raises(LonoraError, match="trade_approval_required"):
                await context.trading.execute(
                    context.owner_id,
                    TradeRequest(
                        operation_id=new_id(),
                        account_id=account,
                        symbol=symbol,
                        action="buy",
                        volume=Decimal("0.2"),
                    ),
                    context.lease,
                )
            await execute_run(context, registry, 120, 10)
            waiting = facts(await response)
            assert waiting["status"] == "waiting_for_owner" and waiting["approval_id"]
            assert not await broker.positions()
            await fixture.request(
                "POST",
                f"/trading/approvals/{waiting['approval_id']}/decision",
                {"decision": "approve"},
            )
            assert not await broker.positions()
            await execute_run(await fixture.lease(run), registry, 120, 10)
            positions = await broker.positions()
            assert len(positions) == 1
            assert facts(await cli.post(path, json=request))["status"] == "confirmed"
            assert len(await broker.positions()) == 1
            closing = asyncio.create_task(
                cli.post(
                    path,
                    json=invocation(
                        2,
                        "trade_execute",
                        {
                            "account_id": account,
                            "symbol": symbol,
                            "action": "close_position",
                            "position_id": positions[0].id,
                        },
                    ),
                )
            )
            close_run = await queued(fixture, agent)
            await execute_run(await fixture.lease(close_run), registry, 120, 10)
            assert facts(await closing)["status"] == "waiting_for_owner"
            assert len(await broker.positions()) == 1
            assert (await fixture.client.delete(exported)).status_code == 204
            assert (await cli.post(path, json=init)).status_code == 401
    finally:
        if account:
            await fixture.request("DELETE", f"/trading/connections/{account}")
        await fixture.close()
