"""Moving a customer to the new Lonora: the old installation's cutover (docs/cloud/MIGRATION.md).

Done when ``lonora-api --cutover`` refuses while a send has no confirmed outcome or a broker
card is still provisioning, and then changes nothing; its dry run prints the plan and changes
nothing; the cutover pauses every agent, switches off every MetaApi connection (a simulation
one stays), deletes the broker values, marks the installation so it never asks Lonora Cloud's
provisioning service for a token again and records one ``broker.cutover`` event, without a
request to the service or a MetaApi client; and a second run finds nothing to do. It acts on the
whole installation, so it runs on its own database (run_foundation_checks.py).
"""

import asyncio
import contextlib
import io
import json
import os
from datetime import timedelta
from typing import Any
from unittest.mock import patch

import httpx
from check_streaming import Fixture
from lonora_adapters.brokers.hosted_provisioning import (
    KEY,
    URL,
    HostedProvisioning,
    hosted,
    hosted_in_session,
)
from lonora_adapters.brokers.metaapi import MetaApiBroker
from lonora_adapters.brokers.metaapi_provisioning import MetaApiProvisioning
from lonora_adapters.storage.broker_secrets import BrokerSecrets
from lonora_api.cutover import cutover
from lonora_contracts.domain import utcnow
from lonora_core.user_error import LonoraError
from lonora_db.broker_sessions import BrokerSessionRepository
from lonora_db.schema import (
    AgentRow,
    BrokerSessionRow,
    EventRow,
    OwnerActionRow,
    SecretRow,
    TradingJournalRow,
)
from lonora_db.secrets import METAAPI_CUTOVER, METAAPI_TOKEN, METAAPI_TOKEN_LEASE
from sqlalchemy import func, select

PROVISIONER = {URL: "https://site.test/api/broker", KEY: "fixture.installation-key"}


async def run(dry_run: bool) -> tuple[str, str | None]:
    """What the command prints, and the message it stopped with (None when it finished)."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        try:
            await cutover(dry_run)
        except SystemExit as stopped:
            return out.getvalue(), str(stopped.code)
    return out.getvalue(), None


async def snapshot(f: Fixture) -> dict[str, Any]:
    async with f.runtime.db.sessions() as session:
        return {
            "paused": {
                agent_id: paused
                for agent_id, paused in await session.execute(select(AgentRow.id, AgentRow.paused))
            },
            "connections": {
                row.id: (row.payload, row.version)
                for row in await session.scalars(select(BrokerSessionRow))
            },
            "broker_values": set(
                await session.scalars(select(SecretRow.name).where(SecretRow.scope == "broker"))
            ),
            "events": await session.scalar(select(func.count()).select_from(EventRow)),
        }


async def main() -> None:
    f = await Fixture().open()
    requests: list[httpx.Request] = []

    def service(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(503, json={"ok": False, "error": "broker_provisioning_unavailable"})

    try:
        first, second = await f.agent("Gold"), await f.agent("Indices")
        secrets = BrokerSecrets(f.runtime.db, f.settings.encryption_key.get_secret_value(), f.owner)
        lease = {"expires_at": (utcnow() + timedelta(days=14)).isoformat()}
        lease["renewed_at"] = utcnow().isoformat()
        ids = await secrets.write(
            {
                METAAPI_TOKEN: "fixture-narrowed-token",
                METAAPI_TOKEN_LEASE: json.dumps(lease),
                "metaapi_password:fixture-card": "fixture-broker-password",
            }
        )
        repository = BrokerSessionRepository()
        async with f.runtime.db.sessions() as session, session.begin():
            metaapi = await repository.create(
                session,
                f.owner,
                {
                    "provider": "metaapi",
                    "account_id": "fixture-metaapi-account",
                    "secret_id": ids[METAAPI_TOKEN],
                    "enabled": True,
                },
                broker_identity={"login": "51234567", "server": "Demo-Server", "platform": "mt5"},
            )
            simulation = await repository.create(
                session,
                f.owner,
                {"provider": "simulation", "account_id": "fixture-simulation", "enabled": True},
            )
            operation = TradingJournalRow(
                operation_id="cutover-" + metaapi.id,
                owner_id=f.owner,
                account_id=metaapi.id,
                request_hash="0" * 64,
                request={"action": "buy", "symbol": "XAUUSD", "volume": "0.10"},
                status="submitted",
            )
            card = OwnerActionRow(
                owner_id=f.owner,
                agent_id=first["id"],
                source="agent",
                kind="secret",
                subject="broker:fixture",
                payload={"destination": "broker"},
                payload_hash="0" * 64,
                status="confirmed",
                result={"provisioning": "deploying"},
                expires_at=utcnow() + timedelta(hours=1),
            )
            session.add_all([operation, card])
        metaapi_id, simulation_id = metaapi.id, simulation.id

        with (
            patch.dict(os.environ, PROVISIONER),
            patch.object(HostedProvisioning, "transport", httpx.MockTransport(service)),
            patch.object(MetaApiBroker, "__init__", side_effect=AssertionError("MetaApi")),
            patch.object(MetaApiProvisioning, "__init__", side_effect=AssertionError("MetaApi")),
        ):
            assert await hosted(secrets)
            before = await snapshot(f)
            assert before["broker_values"] >= {METAAPI_TOKEN, METAAPI_TOKEN_LEASE}

            # Refused while the account's send has no outcome and a card still provisions.
            for dry_run in (True, False):
                printed, stopped = await run(dry_run)
                assert stopped and stopped.startswith("Refused, nothing changed"), stopped
                assert "51234567 @ Demo-Server: an operation has no confirmed outcome" in stopped
                assert f"card {card.id}: an account is still being connected" in stopped
                assert await snapshot(f) == before
            async with f.runtime.db.sessions() as session, session.begin():
                settled = await session.get(TradingJournalRow, operation.operation_id)
                provisioned = await session.get(OwnerActionRow, card.id)
                assert settled is not None and provisioned is not None
                settled.status = "confirmed"
                provisioned.result = {"provisioning": "connected"}
            before = await snapshot(f)

            printed, stopped = await run(dry_run=True)
            assert stopped is None and printed.startswith("Would do:"), printed
            for line in (
                f"pause agent {first['name']} ({first['id']})",
                f"pause agent {second['name']} ({second['id']})",
                f"switch off account 51234567 @ Demo-Server ({metaapi_id})",
                f"delete broker value {METAAPI_TOKEN}",
                f"delete broker value {METAAPI_TOKEN_LEASE}",
                "delete broker value metaapi_password:fixture-card",
                f"mark the installation as moved ({METAAPI_CUTOVER})",
            ):
                assert line in printed, (line, printed)
            assert simulation_id not in printed
            assert await snapshot(f) == before

            printed, stopped = await run(dry_run=False)
            assert stopped is None and printed.startswith("Doing:"), (printed, stopped)
            after = await snapshot(f)
            assert set(after["paused"].values()) == {True}
            assert after["connections"][metaapi_id][0]["enabled"] is False
            assert after["connections"][metaapi_id][1] == before["connections"][metaapi_id][1] + 1
            assert after["connections"][simulation_id] == before["connections"][simulation_id]
            assert after["broker_values"] == {METAAPI_CUTOVER}
            # The installation no longer provisions through the service, and the account it
            # had is refused at the broker layer from here on.
            assert not await hosted(secrets)
            async with f.runtime.db.sessions() as session:
                assert not await hosted_in_session(session, f.owner)
                [event] = await session.scalars(
                    select(EventRow).where(EventRow.kind == "broker.cutover")
                )
            assert sorted(event.payload["paused_agents"]) == sorted(before["paused"])
            assert event.payload["switched_off"] == [metaapi_id]
            assert sorted(event.payload["deleted"]) == sorted(before["broker_values"])
            try:
                await f.gateway().brokers.get(f.owner, metaapi_id)
                raise AssertionError("a switched-off account connected")
            except LonoraError as refused:
                assert refused.code == "broker_disabled", refused.code

            printed, stopped = await run(dry_run=False)
            assert stopped is None and printed.startswith("Nothing to do"), printed
            assert await snapshot(f) == after
            printed, stopped = await run(dry_run=True)
            assert stopped is None and printed.startswith("Nothing to do"), printed
            assert requests == []
    finally:
        await f.close(cleanup=False)


if __name__ == "__main__":
    asyncio.run(main())
