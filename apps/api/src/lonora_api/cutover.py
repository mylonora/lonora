"""Moving a customer to the new Lonora (docs/cloud/MIGRATION.md): this installation stops
trading on the customer's accounts.

``lonora-api --cutover`` pauses every agent, switches off every MetaApi connection (a process
drops the adapter that holds the token on its next use) and deletes the installation's broker
values: the MetaApi token, its lease, waiting tokens and saved passwords. ``metaapi_cutover``
takes their place, so the installation never asks Lonora Cloud's provisioning service for a
token again (``hosted_provisioning.hosted``). Nothing is sent to MetaApi or the broker: the
accounts stay as they are for the new Lonora. ``--dry-run`` prints the same plan and changes
nothing; a second run finds nothing to do. The change is recorded as a ``broker.cutover``
event.
"""

from dataclasses import dataclass

from lonora_adapters.storage.broker_secrets import BrokerSecrets
from lonora_contracts.domain import utcnow
from lonora_core.user_error import LonoraError
from lonora_db.agent_creation import pause_agent
from lonora_db.agents import list_agents
from lonora_db.broker_sessions import BrokerSessionRepository
from lonora_db.client import Database
from lonora_db.events import emit
from lonora_db.obligations import unsettled_obligation
from lonora_db.owner import get_owner
from lonora_db.schema import OwnerActionRow, SecretRow
from lonora_db.secrets import BROKER, METAAPI_CUTOVER, METAAPI_TOKEN_LEASE
from lonora_trading.broker_manage import set_enabled
from lonora_trading.broker_provisioning import ACTIVE, lock_provisioning
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from .agent_export import account_label
from .env import get_settings


@dataclass
class Plan:
    agents: dict[str, str]
    connections: dict[str, str]
    values: list[str]
    marked: bool
    blockers: list[str]

    def empty(self) -> bool:
        return not (self.agents or self.connections or self.values) and self.marked


async def blockers(session: AsyncSession, owner_id: str) -> list[str]:
    """What must settle first: the broker work that needs this installation's token."""
    found: list[str] = []
    for row in await BrokerSessionRepository().all_connections(session, owner_id):
        if row.payload.get("provider") == "metaapi" and await unsettled_obligation(
            session, owner_id, account_id=row.id
        ):
            found.append(f"{account_label(row)}: an operation has no confirmed outcome yet")
    cards = await session.scalars(
        select(OwnerActionRow).where(
            OwnerActionRow.owner_id == owner_id, OwnerActionRow.kind == "secret"
        )
    )
    for card in cards:
        if (
            card.status == "confirmed"
            and card.payload.get("destination") == BROKER
            and card.result.get("provisioning") in ACTIVE
        ):
            found.append(f"card {card.id}: an account is still being connected")
        if card.result.get("metaapi_cleanup") == "pending":
            found.append(f"card {card.id}: an account is still being removed at MetaApi")
    return found


async def broker_values(session: AsyncSession, owner_id: str) -> list[SecretRow]:
    return list(
        await session.scalars(
            select(SecretRow)
            .where(SecretRow.owner_id == owner_id, SecretRow.scope == BROKER)
            .order_by(SecretRow.name)
        )
    )


async def read_plan(session: AsyncSession, owner_id: str) -> Plan:
    values = await broker_values(session, owner_id)
    return Plan(
        agents={
            agent.id: agent.name
            for agent in await list_agents(session, owner_id)
            if not agent.paused
        },
        connections={
            row.id: account_label(row)
            for row in await BrokerSessionRepository().all_connections(session, owner_id)
            if row.payload.get("provider") == "metaapi" and row.payload.get("enabled")
        },
        values=[row.name for row in values if row.name != METAAPI_CUTOVER],
        marked=any(row.name == METAAPI_CUTOVER for row in values),
        blockers=await blockers(session, owner_id),
    )


def show(plan: Plan) -> None:
    for agent_id, name in plan.agents.items():
        print(f"  pause agent {name} ({agent_id})")
    for connection_id, label in plan.connections.items():
        print(f"  switch off account {label} ({connection_id})")
    for name in plan.values:
        print(f"  delete broker value {name}")
    if METAAPI_TOKEN_LEASE in plan.values:
        print("  (its MetaApi token was issued by Lonora Cloud)")
    if not plan.marked:
        print(f"  mark the installation as moved ({METAAPI_CUTOVER})")


async def apply(db: Database, key: str, owner_id: str, plan: Plan) -> None:
    for agent_id in plan.agents:
        async with db.sessions() as session, session.begin():
            await pause_agent(session, owner_id, agent_id)
    for connection_id in plan.connections:
        await set_enabled(db, None, owner_id, connection_id, False)
    async with db.sessions() as session, session.begin():
        # The provisioning lock: no card starts using a value between this check and the end.
        await lock_provisioning(session, owner_id)
        if found := await blockers(session, owner_id):
            raise SystemExit(
                "Paused and switched off, but the broker values stay until these settle;"
                " then run it again:\n  " + "\n  ".join(found)
            )
        deleted: list[str] = []
        for row in await broker_values(session, owner_id):
            if row.name != METAAPI_CUTOVER:
                deleted.append(row.name)
                await session.delete(row)
        if not plan.marked:
            secrets = BrokerSecrets(db, key, owner_id)
            await secrets.write_in_session(session, METAAPI_CUTOVER, utcnow().isoformat())
        emit(
            session,
            owner_id,
            "broker.cutover",
            payload={
                "paused_agents": list(plan.agents),
                "switched_off": list(plan.connections),
                "deleted": deleted,
            },
        )


async def cutover(dry_run: bool) -> None:
    settings = get_settings()
    db = Database.connect(settings.database_url)
    try:
        async with db.sessions() as session:
            await session.execute(text("SET TRANSACTION READ ONLY"))
            owner = await get_owner(session)
            if owner is None:
                raise SystemExit("This installation has no owner.")
            plan = await read_plan(session, owner.id)
        if plan.empty():
            print("Nothing to do: this installation has moved already.")
            return
        print("Would do:" if dry_run else "Doing:")
        show(plan)
        if plan.blockers:
            raise SystemExit(
                "Refused, nothing changed. Settle these first:\n  " + "\n  ".join(plan.blockers)
            )
        if dry_run:
            return
        try:
            await apply(db, settings.encryption_key.get_secret_value(), owner.id, plan)
        except LonoraError as failure:
            raise SystemExit(
                f"Stopped: {failure.code}. Run it again once that is settled."
            ) from None
        print("Done: this installation no longer trades on these accounts.")
    finally:
        await db.close()
