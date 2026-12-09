"""The system messages of a trading operation under the v2 engine (11 §3.5.1, §6.5).

A confirmed operation posts its receipt message once; an agent's uncertain operation raises one
Settle ask in its conversation; the owner's answer (on the ask or on the account screen) attests
it and settles the ask; the broker settling it first marks the ask answered. A new Settle ask
pushes once to the owner's phone, never on a replay. Without the v2
install (v1) no message is written. Scripted broker only; run on a fresh disposable *_test
database.
"""

import asyncio
from datetime import timedelta
from decimal import Decimal
from typing import Any, cast
from uuid import uuid4

import httpx
from alembic.config import Config
from alembic.script import ScriptDirectory
from check_streaming import Fixture, test_settings
from check_trading import ScriptedBroker, ScriptedManager
from lonora_adapters.brokers.base import BrokerManager
from lonora_agent.notifications.system_asks import install_system_messages
from lonora_api.app import create_app
from lonora_api.runtime import ApiRuntime
from lonora_contracts.domain import utcnow
from lonora_contracts.runs import Lease
from lonora_contracts.trading import ApprovalFacts, TradeAnnotation, TradeRequest
from lonora_db.broker_sessions import BrokerSessionRepository
from lonora_db.execution_receipts import install_receipt_writer
from lonora_db.schema import ExecutionReceiptRow, RunRow, TradingJournalRow
from lonora_trading.execution import ExecutionService
from lonora_trading.operation_events import install_operation_follower, operation_event
from lonora_trading.reconciliation import reconcile_ambiguous
from sqlalchemy import select, text

SYMBOL = "FIXTURE"


class V2Fixture(Fixture):
    def __init__(self) -> None:
        super().__init__()
        self.settings = test_settings().model_copy(update={"engine": "v2"})
        self.app = create_app(self.settings)
        self.runtime = cast(ApiRuntime, self.app.state.runtime)
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(self.app), base_url="https://v2-asks.test"
        )


async def checks() -> None:
    fixture = await V2Fixture().open()
    db = fixture.runtime.db
    broker = ScriptedBroker()
    manager = cast(BrokerManager, ScriptedManager(broker))
    service = ExecutionService(db, manager)
    agent = await fixture.agent("Asks")
    thread_id = (await fixture.conversation(agent))["id"]
    migrations = ScriptDirectory.from_config(Config("packages/db/alembic.ini"))
    async with db.engine.begin() as connection:
        # The cut-over backfills give the v1-created agent and thread their space, and the
        # owner notification preferences.
        for revision in ("0203_users_spaces", "0212_push"):
            script = migrations.get_revision(revision)
            assert script is not None
            await connection.run_sync(script.module.backfill)
    registered = await fixture.client.put(
        "/api/push/devices/phone-0123456789abcdef",
        json={
            "provider": "fcm",
            "token": "f" * 40 + ":" + "A" * 120,
            "platform": "android",
            "presentation": "android_sender",
            "app_version": "2.0.0",
        },
    )
    assert registered.status_code == 200, registered.text
    async with db.sessions() as session, session.begin():
        account = await BrokerSessionRepository().create(
            session,
            fixture.owner,
            {"provider": "simulation", "account_id": "asks-" + uuid4().hex, "enabled": True},
        )
        account_id = account.id
        run = RunRow(
            thread_id=thread_id,
            agent_id=agent["id"],
            status="running",
            lease_owner="v2-asks",
            lease_fence=1,
            lease_expires_at=utcnow() + timedelta(minutes=30),
        )
        session.add(run)
        await session.flush()
        lease = Lease(run_id=run.id, owner="v2-asks", fence=1)

    def buy() -> TradeRequest:
        return TradeRequest(
            account_id=account_id,
            operation_id="asks-" + uuid4().hex,
            action="buy",
            symbol=SYMBOL,
            volume=Decimal("0.1"),
            stop_loss=Decimal("95"),
        )

    async def posted(nonce: str) -> list[Any]:
        async with db.sessions() as session:
            return list(
                (
                    await session.execute(
                        text("""SELECT id, role, automated, blocks FROM ln_messages
                                WHERE thread_id = :thread AND client_nonce = :nonce"""),
                        dict(thread=thread_id, nonce=nonce),
                    )
                ).all()
            )

    async def pushes(operation_id: str) -> list[dict[str, str]]:
        async with db.sessions() as session:
            rows = await session.scalars(
                text("SELECT result FROM ln_effect_receipts WHERE key LIKE :key"),
                dict(key=f"job:push:settle:{operation_id}:%"),
            )
            return [row["payload"]["message"]["data"] for row in rows]

    async def updates(message_id: str) -> int:
        async with db.sessions() as session:
            return int(
                await session.scalar(
                    text("""SELECT count(*) FROM ln_events
                            WHERE kind = 'thread.message.updated'
                              AND payload ->> 'message_id' = :id"""),
                    dict(id=message_id),
                )
                or 0
            )

    async def status(operation_id: str) -> str:
        async with db.sessions() as session:
            row = await session.get(TradingJournalRow, operation_id)
            assert row is not None
            return row.status

    def agent_send(request: TradeRequest, key: str = "", **kwargs: Any) -> Any:
        # The v2 door: the gate decided, so no v1 permission is read.
        return service.execute(
            fixture.owner,
            request,
            lease,
            approval=ApprovalFacts(source="rule"),
            effect_key=key or "asks-" + uuid4().hex,
            **kwargs,
        )

    async def uncertain(agent: bool = True) -> str:
        broker.mode = "timeout"
        request = buy()
        result = await (agent_send(request) if agent else service.execute(fixture.owner, request))
        broker.mode = "confirmed"
        assert result.status == "ambiguous", result
        broker.receipts.pop(request.operation_id)
        return request.operation_id

    async def answer(message_id: str, choice: str) -> httpx.Response:
        return await fixture.client.post(
            f"/api/threads/{thread_id}/answer", json={"message_id": message_id, "answer": choice}
        )

    reason = TradeAnnotation(reason="Breakout above 100 on the London open")
    install_system_messages()
    try:
        # 1. A confirmed order posts one receipt message in its conversation; a replay none.
        request = buy()
        done = await agent_send(request, "asks-receipt", annotation=reason)
        assert done.status == "confirmed", done
        (receipt,) = await posted("receipt:" + request.operation_id)
        block = receipt.blocks[0]
        assert (receipt.role, receipt.automated, block["kind"]) == ("system", True, "trade_receipt")
        assert block["operation_id"] == request.operation_id and block["simulation"] is True
        assert (block["symbol"], block["action"]) == (SYMBOL, "buy")
        await agent_send(request, "asks-receipt", annotation=reason)
        assert len(await posted("receipt:" + request.operation_id)) == 1
        print("PASS a confirmed operation posts its receipt message once")

        # 2. An agent's uncertain operation raises one Settle ask, still one after more
        # transitions, and no run waits for it.
        operation_id = await uncertain()
        (ask,) = await posted("settle:" + operation_id)
        block = ask.blocks[0]
        assert (ask.role, ask.automated, block["kind"], block["status"]) == (
            "system",
            True,
            "ask",
            "pending",
        )
        assert block["settle_operation"]["operation_id"] == operation_id
        assert [action["id"] for action in block["actions"]] == [
            "executed",
            "not_executed",
            "unknown",
        ]
        (push,) = await pushes(operation_id)
        assert (push["kind"], push["key"], push["thread_id"]) == ("help", "help.settle", thread_id)
        assert "run_id" not in push and push["body"].startswith("Did this order go through?")
        async with db.sessions() as session, session.begin():
            await session.execute(
                text("DELETE FROM ln_effect_receipts WHERE key LIKE :key"),
                dict(key=f"job:push:settle:{operation_id}:%"),
            )
        async with db.sessions() as session, session.begin():
            row = await session.get(TradingJournalRow, operation_id)
            assert row is not None
            await operation_event(session, row)
        assert len(await posted("settle:" + operation_id)) == 1
        assert not await pushes(operation_id)
        async with db.sessions() as session:
            run_status = await session.scalar(
                select(RunRow.status).where(RunRow.id == lease.run_id)
            )
        assert run_status == "running"
        print("PASS an uncertain operation raises one Settle ask and one push, no run waits")

        # 3. Answering it attests: Unknown keeps both open; Executed settles both; it is
        # answerable once. Nothing is resent.
        sent = broker.sent
        assert (await answer(ask.id, "maybe")).status_code == 400
        assert (await answer(ask.id, "unknown")).status_code == 200
        assert await status(operation_id) == "ambiguous"
        assert (await posted("settle:" + operation_id))[0].blocks[0]["status"] == "pending"
        assert (await answer(ask.id, "executed")).status_code == 200
        assert await status(operation_id) == "resolved"
        settled = (await posted("settle:" + operation_id))[0].blocks[0]
        assert (settled["status"], settled["answer"]) == ("answered", "executed")
        assert await updates(ask.id) == 1
        assert (await answer(ask.id, "executed")).status_code == 409
        assert broker.sent == sent
        print("PASS answering the Settle ask attests the operation and settles the ask")

        # 4. The account screen's attestation settles the open ask in its transaction; Unknown
        # there leaves it open.
        operation_id = await uncertain()
        (ask,) = await posted("settle:" + operation_id)
        attest = f"/api/trading/operations/{operation_id}/attest"
        assert (await fixture.client.post(attest, json={"outcome": "unknown"})).is_success
        assert (await posted("settle:" + operation_id))[0].blocks[0]["status"] == "pending"
        assert (await fixture.client.post(attest, json={"outcome": "not_executed"})).is_success
        settled = (await posted("settle:" + operation_id))[0].blocks[0]
        assert (settled["status"], settled["answer"]) == ("answered", "not_executed")
        print("PASS the thread-less attestation settles the open Settle ask")

        # 5. The broker settling it first marks the ask answered, and posts the receipt.
        request = buy()
        broker.mode = "timeout"
        assert (await agent_send(request)).status == "ambiguous"
        broker.mode = "confirmed"
        (ask,) = await posted("settle:" + request.operation_id)
        assert await reconcile_ambiguous(db, manager) == 1
        settled = (await posted("settle:" + request.operation_id))[0].blocks[0]
        assert (settled["status"], settled["answer"]) == ("answered", "settled_by_broker")
        assert len(await posted("receipt:" + request.operation_id)) == 1
        assert (await answer(ask.id, "executed")).status_code == 409
        print("PASS the broker settling an operation first answers its Settle ask")

        # 6. The owner's own uncertain order has no thread: no Settle ask, only the account
        # screen settles it.
        operation_id = await uncertain(agent=False)
        async with db.sessions() as session:
            assert not await session.scalar(
                text("SELECT 1 FROM ln_messages WHERE client_nonce = :nonce"),
                dict(nonce="settle:" + operation_id),
            )
        attest = f"/api/trading/operations/{operation_id}/attest"
        assert (await fixture.client.post(attest, json={"outcome": "not_executed"})).is_success
        print("PASS the owner's own uncertain order raises no Settle ask")
    finally:
        install_receipt_writer(None)
        install_operation_follower(None)

    # 7. Without the v2 install (v1) the receipt stays a row and an event, and an uncertain
    # operation raises no ask.
    request = buy()
    assert (await agent_send(request)).status == "confirmed"
    async with db.sessions() as session:
        assert await session.get(ExecutionReceiptRow, request.operation_id) is not None
    assert not await posted("receipt:" + request.operation_id)
    operation_id = await uncertain()
    assert not await posted("settle:" + operation_id)
    print("PASS without the v2 install no message is written")
    print("PASS v2 system asks")


if __name__ == "__main__":
    asyncio.run(checks())
