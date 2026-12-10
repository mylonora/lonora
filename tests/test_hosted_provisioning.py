"""Lonora Cloud's broker connections (VISION Amendment 3 item 10, docs/plans/lonora-plan.md 1.3).

The installation talks to a fake of the operator's provisioning service, which answers over the
existing fake MetaApi: the card asks the password only, the service's narrowed token is stored
where the owner's token lives and is renewed, the hosted refusals hold, and an installation that
holds a token its owner entered is left exactly as it was.
"""

import json
import logging
import os
import sys
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import asdict
from datetime import timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch
from uuid import uuid4

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT))
from test_broker_connect import (  # noqa: E402
    PASSWORD,
    SERVER,
    TOKEN,
    World,
    connect,
    key,
    login,
    no_value_anywhere,
    remove_token,
)
from test_supervision import database, owner_says, refused  # noqa: E402

from scripts.agent_eval.broker import (  # noqa: E402
    FakeMetaApiBroker,
    FakeMetaApiProvisioning,
    FakeProvisioningApi,
    installed,
)

INSTALLATION_KEY = "fixture." + uuid4().hex


class FakeService:
    """The operator's service (cloud/site/functions/api/broker.js) over the fake MetaApi."""

    def __init__(self, api: FakeProvisioningApi):
        self.metaapi = FakeMetaApiProvisioning(api, "company-token")
        self.ops: list[str] = []
        self.bodies: list[str] = []
        self.tokens = 0
        self.renew_fails = False

    def token(self) -> dict[str, str]:
        from lonora_contracts.domain import utcnow

        self.tokens += 1
        expires = utcnow() + timedelta(days=14)
        return {"value": f"narrowed-{self.tokens}", "expires_at": expires.isoformat()}

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        from lonora_core.user_error import LonoraError

        assert request.headers["authorization"] == "Bearer " + INSTALLATION_KEY
        self.bodies.append(request.content.decode())
        body = json.loads(request.content)
        op = body.pop("op")
        self.ops.append(op)
        try:
            out = await self.run(op, body)
        except LonoraError as failure:
            return httpx.Response(failure.status, json={"ok": False, "error": failure.code})
        return httpx.Response(200, json={"ok": True, **out})

    async def run(self, op: str, body: dict[str, Any]) -> dict[str, Any]:
        from lonora_core.user_error import LonoraError

        m = self.metaapi
        if op == "find":
            found = await m.find(body["login"], body["server"])
            return {"account": asdict(found) if found else None}
        if op == "create":
            account, created = await m.find_or_create(**body)
            return {"account": asdict(account), "created": created, "token": self.token()}
        if op == "state":
            return {"account": asdict(await m.state(body["account_id"]))}
        if op in {"deploy", "undeploy", "redeploy"}:
            account = await getattr(m, op)(body["account_id"])
            return {"account": asdict(account), "token": self.token()}
        if op == "password":
            account = await m.update_password(
                body["account_id"], body["password"], body["server"] or None
            )
            return {"account": asdict(account), "token": self.token()}
        if op == "remove":
            await m.remove(body["account_id"])
            return {"token": self.token()}
        if op == "renew":
            if self.renew_fails:
                raise LonoraError("broker_provisioning_unavailable", 502)
            return {"token": self.token()}
        if op == "audit":
            return {
                "rows": [
                    {"at": "2026-11-28T10:00:00Z", "op": o, "account_id": None, "result": "ok"}
                    for o in self.ops[:-1]
                ]
            }
        raise AssertionError(op)


@contextmanager
def hosted_mode(service: FakeService) -> Generator[None]:
    from lonora_adapters.brokers.hosted_provisioning import KEY, URL, HostedProvisioning

    with (
        patch.dict(os.environ, {URL: "https://site.test/api/broker", KEY: INSTALLATION_KEY}),
        patch.object(HostedProvisioning, "transport", httpx.MockTransport(service)),
    ):
        yield


async def clean(fixture: Any) -> None:
    from lonora_db.schema import AttentionRow, SecretRow
    from lonora_db.secrets import METAAPI_TOKEN_LEASE
    from sqlalchemy import delete

    await remove_token(fixture)
    async with fixture.runtime.db.sessions() as session, session.begin():
        await session.execute(delete(SecretRow).where(SecretRow.name == METAAPI_TOKEN_LEASE))
        # The broker-token-expiring item lives in this file alone; a previous run can leave a
        # suppressed one that the next run's first look-up still sees.
        await session.execute(
            delete(AttentionRow).where(AttentionRow.code == "broker_token_expiring")
        )


async def broker_value(fixture: Any, name: str) -> str | None:
    from lonora_adapters.storage.broker_secrets import BrokerSecrets

    secrets = BrokerSecrets(fixture.runtime.db, key(fixture), fixture.owner)
    found = await secrets.named(name)
    return await secrets.read(found) if found else None


async def connected(world: World, fixture: Any, agent: dict[str, Any], account: str) -> Any:
    shown = await connect(fixture, agent, account)
    card_id = shown["owner_action"]["id"]
    saved = await world.save(card_id, {"PASSWORD": PASSWORD})
    assert saved.status_code == 200, saved.text
    await world.gateway()
    row = await world.card(card_id)
    assert row.result["provisioning"] == "connected", row.result
    return shown, row


@pytest.mark.asyncio
async def test_hosted_accounts_connect_and_list_past_the_old_directory_limit() -> None:
    database()
    from check_streaming import Fixture
    from lonora_db.schema import BrokerSessionRow
    from sqlalchemy import delete

    fixture = await Fixture().open()
    existing_ids = [str(uuid4()) for _ in range(200)]
    logins = [str(87654300 + index) for index in range(6)]
    api = FakeProvisioningApi(servers={SERVER: dict.fromkeys(logins, PASSWORD)})
    world = World(fixture, api)
    try:
        await clean(fixture)
        # Emulate an installation with enough older connections to fill the former list.
        async with fixture.runtime.db.sessions() as session, session.begin():
            session.add_all(
                BrokerSessionRow(
                    id=identifier,
                    owner_id=fixture.owner,
                    payload={"provider": "simulation", "account_id": identifier, "enabled": True},
                )
                for identifier in existing_ids
            )
        hosted_ids: set[str] = set()
        agent = await fixture.agent("Cloud")
        with installed(), hosted_mode(FakeService(api)):
            for account in logins:
                _, card = await connected(world, fixture, agent, account)
                hosted_ids.add(card.result["connection_id"])
            assert len(hosted_ids) == 6
            listed = await fixture.client.get("/api/trading/connections")
            assert listed.is_success
            assert set(existing_ids) | hosted_ids <= {row["id"] for row in listed.json()}
    finally:
        FakeMetaApiBroker.terminals.clear()
        async with fixture.runtime.db.sessions() as session, session.begin():
            await session.execute(
                delete(BrokerSessionRow).where(BrokerSessionRow.id.in_(existing_ids))
            )
        await clean(fixture)
        await fixture.close()


@pytest.mark.asyncio
async def test_on_lonora_cloud_the_card_asks_the_password_only_and_the_service_connects(
    caplog: pytest.LogCaptureFixture,
) -> None:
    database()
    from check_streaming import Fixture
    from lonora_db.schema import BrokerSessionRow
    from lonora_db.secrets import METAAPI_TOKEN, METAAPI_TOKEN_LEASE

    caplog.set_level(logging.DEBUG)
    fixture = await Fixture().open()
    account = login()
    api = FakeProvisioningApi(servers={SERVER: {account: PASSWORD}})
    service = FakeService(api)
    world = World(fixture, api)
    try:
        await clean(fixture)
        agent = await fixture.agent("Cloud")
        with installed(), hosted_mode(service):
            shown, row = await connected(world, fixture, agent, account)
            assert shown["asks_for"] == ["PASSWORD"]
            assert service.ops[:2] == ["find", "create"]
            assert api.calls.count("create_account") == 1
            token = await broker_value(fixture, METAAPI_TOKEN)
            assert token is not None and token.startswith("narrowed-")
            lease = json.loads(await broker_value(fixture, METAAPI_TOKEN_LEASE) or "{}")
            assert set(lease) == {"expires_at", "renewed_at"}
            async with fixture.runtime.db.sessions() as session:
                connection = await session.get(BrokerSessionRow, row.result["connection_id"])
                assert connection is not None
                assert connection.state["provisioned_by_lonora"] is True
            from lonora_adapters.storage.broker_secrets import BrokerSecrets

            secrets = BrokerSecrets(fixture.runtime.db, key(fixture), fixture.owner)
            assert connection.payload["secret_id"] == await secrets.named(METAAPI_TOKEN)
            # The password passed once, in the create.
            assert sum(PASSWORD in body for body in service.bodies) == 1
            # The owner's own record of every use.
            listed = await fixture.request("GET", "/trading/provisioning")
            assert listed["hosted"] is True
            assert [entry["op"] for entry in listed["audit"]][:2] == service.ops[:2]
        await no_value_anywhere(fixture, [PASSWORD, token], caplog.text)
    finally:
        FakeMetaApiBroker.terminals.clear()
        await clean(fixture)
        await fixture.close()


@pytest.mark.asyncio
async def test_the_service_token_is_renewed_and_a_failing_renewal_warns_before_expiry() -> None:
    database()
    from check_streaming import Fixture
    from lonora_adapters.storage.broker_secrets import BrokerSecrets
    from lonora_contracts.domain import utcnow
    from lonora_db.schema import AttentionRow, BrokerSessionRow
    from lonora_db.secrets import METAAPI_TOKEN, METAAPI_TOKEN_LEASE
    from lonora_trading.hosted_token import renew_hosted_token
    from sqlalchemy import select

    fixture = await Fixture().open()
    account = login()
    api = FakeProvisioningApi(servers={SERVER: {account: PASSWORD}})
    service = FakeService(api)
    world = World(fixture, api)
    db = fixture.runtime.db
    secrets = BrokerSecrets(db, key(fixture), fixture.owner)

    async def version(connection_id: str) -> int:
        async with db.sessions() as session:
            row = await session.get(BrokerSessionRow, connection_id)
            assert row is not None
            return row.version

    async def expiring() -> list[AttentionRow]:
        async with db.sessions() as session:
            return list(
                await session.scalars(
                    select(AttentionRow).where(
                        AttentionRow.owner_id == fixture.owner,
                        AttentionRow.code == "broker_token_expiring",
                    )
                )
            )

    try:
        await clean(fixture)
        agent = await fixture.agent("Renew")
        with installed(), hosted_mode(service):
            _, row = await connected(world, fixture, agent, account)
            connection_id = row.result["connection_id"]
            first = await broker_value(fixture, METAAPI_TOKEN)
            before = await version(connection_id)
            # Not due yet: nothing is asked.
            asked = len(service.ops)
            await renew_hosted_token(db, secrets, fixture.owner)
            assert len(service.ops) == asked
            # Three days on, the token is renewed and the connection takes it.
            now = utcnow() + timedelta(days=3, minutes=1)
            await renew_hosted_token(db, secrets, fixture.owner, now=now)
            assert service.ops[-1] == "renew"
            assert await broker_value(fixture, METAAPI_TOKEN) not in {None, first}
            assert await version(connection_id) == before + 1
            # A failing renewal with over 7 days left only waits; under 7 days it warns.
            service.renew_fails = True
            await renew_hosted_token(
                db, secrets, fixture.owner, now=now + timedelta(days=3, minutes=1)
            )
            assert await expiring() == []
            await renew_hosted_token(db, secrets, fixture.owner, now=now + timedelta(days=8))
            items = await expiring()
            assert [i.status for i in items] == ["ready"]
            assert items[0].parameters["account_id"] == connection_id
            # Trading goes on with the current token, and the next good renewal withdraws it.
            assert await version(connection_id) == before + 1
            service.renew_fails = False
            await renew_hosted_token(
                db, secrets, fixture.owner, now=now + timedelta(days=8, minutes=20)
            )
            assert [i.status for i in await expiring()] == ["suppressed"]
            assert await version(connection_id) == before + 2
            lease = json.loads(await broker_value(fixture, METAAPI_TOKEN_LEASE) or "{}")
            assert "failed_at" not in lease
    finally:
        FakeMetaApiBroker.terminals.clear()
        await clean(fixture)
        await fixture.close()


@pytest.mark.asyncio
async def test_on_lonora_cloud_the_token_cannot_be_replaced_or_entered() -> None:
    database()
    from check_streaming import Fixture

    fixture = await Fixture().open()
    account = login()
    api = FakeProvisioningApi(servers={SERVER: {account: PASSWORD}})
    service = FakeService(api)
    world = World(fixture, api)
    try:
        await clean(fixture)
        agent = await fixture.agent("Refuse")
        with installed(), hosted_mode(service):
            _, row = await connected(world, fixture, agent, account)
            thread = await fixture.conversation(agent)
            context = await owner_says(fixture, agent, thread, "replace the MetaApi token")
            assert (
                await refused(
                    context,
                    "broker_manage",
                    account_id=row.result["connection_id"],
                    action="replace_token",
                )
                == "broker_token_hosted"
            )
            linked = await fixture.client.post(
                "/api/trading/connections",
                json={"provider": "metaapi", "account_id": "acc-x", "api_key": "k-" + uuid4().hex},
            )
            assert linked.status_code == 409 and linked.json()["code"] == "broker_token_hosted"
    finally:
        FakeMetaApiBroker.terminals.clear()
        await clean(fixture)
        await fixture.close()


@pytest.mark.asyncio
async def test_an_owner_entered_token_is_left_untouched_on_lonora_cloud() -> None:
    database()
    from check_streaming import Fixture
    from lonora_adapters.storage.broker_secrets import BrokerSecrets
    from lonora_contracts.domain import utcnow
    from lonora_db.secrets import METAAPI_TOKEN, METAAPI_TOKEN_LEASE
    from lonora_trading.hosted_token import renew_hosted_token

    fixture = await Fixture().open()
    first, second = login(), login()
    api = FakeProvisioningApi(servers={SERVER: {first: PASSWORD, second: PASSWORD}})
    service = FakeService(api)
    world = World(fixture, api)
    try:
        await clean(fixture)
        agent = await fixture.agent("Owner token")
        with installed():
            # Connected as today, with the owner's own token.
            shown = await connect(fixture, agent, first)
            card_id = shown["owner_action"]["id"]
            await world.save(card_id, {"PASSWORD": PASSWORD, "METAAPI_TOKEN": TOKEN})
            await world.gateway()
            assert (await world.card(card_id)).result["provisioning"] == "connected"
        with installed(), hosted_mode(service):
            # The hosted settings arrive (customer.sh update): nothing switches.
            again = await connect(fixture, agent, second)
            assert again["asks_for"] == ["PASSWORD"]
            await world.save(again["owner_action"]["id"], {"PASSWORD": PASSWORD})
            await world.gateway()
            assert (await world.card(again["owner_action"]["id"])).result[
                "provisioning"
            ] == "connected"
            secrets = BrokerSecrets(fixture.runtime.db, key(fixture), fixture.owner)
            await renew_hosted_token(
                fixture.runtime.db, secrets, fixture.owner, now=utcnow() + timedelta(days=30)
            )
            assert service.ops == []
            assert await broker_value(fixture, METAAPI_TOKEN) == TOKEN
            assert await broker_value(fixture, METAAPI_TOKEN_LEASE) is None
            assert (await fixture.request("GET", "/trading/provisioning")) == {
                "hosted": False,
                "audit": [],
            }
    finally:
        FakeMetaApiBroker.terminals.clear()
        await clean(fixture)
        await fixture.close()
