"""Lonora Cloud's narrowed MetaApi token (VISION Amendment 3 item 10, D31).

The provisioning service hands back a fresh token after every change; this step renews it every
3 days (at half its life when the service grants less than 6 days), and the connections that use
it move their version so every cached adapter takes the new one. A renewal that fails leaves
trading on the current token and is tried again after ``RETRY_AFTER``; once under 7 days are
left, each connection on it has a broker health item (``broker_token_expiring``), withdrawn by
the next renewal that succeeds. Only a token the service issued (``metaapi_token_lease``) is ever
renewed: an owner's own token is never touched.
"""

import json
import logging
from datetime import datetime, timedelta

from lonora_adapters.brokers.hosted_provisioning import hosted_for, token_lease
from lonora_adapters.storage.broker_secrets import BrokerSecrets
from lonora_contracts.domain import utcnow
from lonora_core.user_error import LonoraError
from lonora_db.attention import raise_system_attention, settle_system_attention
from lonora_db.broker_sessions import BrokerSessionRepository
from lonora_db.client import Database
from lonora_db.secrets import METAAPI_TOKEN, METAAPI_TOKEN_LEASE

log = logging.getLogger("lonora.broker.hosted_token")
RENEW_EVERY = timedelta(days=3)
WARN_BEFORE = timedelta(days=7)
RETRY_AFTER = timedelta(minutes=15)
EXPIRING = "broker_token_expiring"


async def _connections(db: Database, owner_id: str, token_id: str) -> list[str]:
    async with db.sessions() as session:
        return sorted(
            row.id
            for row in await BrokerSessionRepository().all_connections(session, owner_id)
            if row.payload.get("provider") == "metaapi" and row.payload.get("secret_id") == token_id
        )


async def renew_hosted_token(
    db: Database, secrets: BrokerSecrets, owner_id: str, now: datetime | None = None
) -> None:
    lease = await token_lease(secrets)
    if lease is None:
        return
    now = now or utcnow()
    expires = datetime.fromisoformat(str(lease["expires_at"]))
    renewed = datetime.fromisoformat(str(lease["renewed_at"]))
    failed = lease.get("failed_at")
    due = now >= renewed + min(RENEW_EVERY, (expires - renewed) / 2)
    if not due or (failed and now < datetime.fromisoformat(str(failed)) + RETRY_AFTER):
        return
    service = await hosted_for(secrets)
    if service is None:
        return
    try:
        issued = await service.renew()
    except LonoraError as failure:
        log.warning("broker_token_renewal_failed code=%s", failure.code)
        await secrets.write(
            {METAAPI_TOKEN_LEASE: json.dumps({**lease, "failed_at": now.isoformat()})}
        )
        if expires - now < WARN_BEFORE:
            await _expiring(db, secrets, owner_id, str(lease["expires_at"]))
        return
    finally:
        await service.close()
    if not issued:
        # No account is left to narrow a token to: nothing to renew until one is connected.
        await secrets.write(
            {
                METAAPI_TOKEN_LEASE: json.dumps(
                    {"expires_at": str(lease["expires_at"]), "renewed_at": now.isoformat()}
                )
            }
        )
        return
    await _adopt(db, secrets, owner_id, str(lease["expires_at"]))


async def _expiring(db: Database, secrets: BrokerSecrets, owner_id: str, expires_at: str) -> None:
    token_id = await secrets.named(METAAPI_TOKEN)
    if token_id is None:
        return
    for connection_id in await _connections(db, owner_id, token_id):
        async with db.sessions() as session, session.begin():
            await raise_system_attention(
                session,
                owner_id,
                EXPIRING,
                connection_id + ":" + expires_at,
                {"account_id": connection_id, "reason_code": EXPIRING, "since": expires_at},
            )


async def _adopt(db: Database, secrets: BrokerSecrets, owner_id: str, expired_at: str) -> None:
    """Every connection on the token moves its version (adapters read the new token), and
    the warning about the previous token's expiry is withdrawn."""
    from .broker_manage import all_send_locked

    token_id = await secrets.named(METAAPI_TOKEN)
    if token_id is None:
        return
    repository = BrokerSessionRepository()
    connections = await _connections(db, owner_id, token_id)
    async with all_send_locked(db, owner_id, connections):
        for connection_id in connections:
            try:
                async with db.sessions() as session, session.begin():
                    await repository.credentials_changed(
                        session, owner_id, connection_id, secret_id=token_id
                    )
                    await settle_system_attention(
                        session, owner_id, EXPIRING, connection_id + ":" + expired_at
                    )
            except LonoraError as failure:
                # A connection with no verified identity yet keeps its version; its adapter
                # reads the token when it is first made.
                log.warning(
                    "broker_token_adopt_failed connection=%s code=%s", connection_id, failure.code
                )
