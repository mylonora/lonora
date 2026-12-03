"""Lonora Cloud's broker connections (VISION Amendment 3 item 10).

The operator's provisioning service (``cloud/site/functions/api/broker.js``) alone holds the
company's MetaApi token. At this installation's request it creates, deploys, undeploys, updates
and removes this installation's MetaApi accounts, and after each change it hands back a token
narrowed to them. That token is stored where the owner's own token lives (``metaapi_token``),
so the broker adapter and the execution door do not change; ``metaapi_token_lease`` beside it
records its expiry and marks it as the service's.

On when ``LONORA_BROKER_PROVISIONER_URL`` and its key are set (customer.sh writes them), and only
for an installation that holds no token its owner entered: one that does keeps provisioning and
trading with it exactly as before, and renewal never replaces it. Off for good once the
installation moved to the new Lonora (``metaapi_cutover``, docs/cloud/MIGRATION.md). The calls
are those of ``MetaApiProvisioning``; a password passes through once and is never kept or logged
here.
"""

import json
import logging
import os
from typing import Any, cast

import httpx
from lonora_contracts.domain import utcnow
from lonora_core.user_error import LonoraError
from lonora_db.schema import SecretRow
from lonora_db.secrets import BROKER, METAAPI_CUTOVER, METAAPI_TOKEN, METAAPI_TOKEN_LEASE
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..storage.broker_secrets import BrokerSecrets
from .metaapi_provisioning import ProvisionedAccount

log = logging.getLogger("lonora.broker.hosted")
URL, KEY = "LONORA_BROKER_PROVISIONER_URL", "LONORA_BROKER_PROVISIONER_KEY"
# The service's answers that keep their meaning here; anything else is "unavailable".
CODES = frozenset(
    {
        "broker_password_rejected",
        "broker_server_not_found",
        "broker_provisioning_busy",
        "broker_provisioning_rejected",
        "broker_account_not_found",
        "broker_provisioning_conflict",
        "broker_rate_limited",
        "broker_provisioning_timeout",
        "broker_provisioning_unavailable",
        "broker_platform_required",
    }
)
# A create waits for MetaApi up to a minute on the service's side.
TIMEOUT = httpx.Timeout(90, connect=10)


def configured() -> tuple[str, str] | None:
    url, key = os.environ.get(URL, "").strip(), os.environ.get(KEY, "").strip()
    return (url, key) if url and key else None


async def hosted(secrets: BrokerSecrets) -> bool:
    """Whether this installation provisions through the service: it is configured, and the
    MetaApi token it holds, if any, came from the service."""
    if configured() is None or await secrets.named(METAAPI_CUTOVER) is not None:
        return False
    owner_token = await secrets.named(METAAPI_TOKEN) is not None
    return not owner_token or await secrets.named(METAAPI_TOKEN_LEASE) is not None


async def hosted_in_session(session: AsyncSession, owner_id: str) -> bool:
    """``hosted`` read by name only, for code that holds no broker store (the chat tools)."""
    if configured() is None:
        return False
    names = set(
        await session.scalars(
            select(SecretRow.name).where(
                SecretRow.owner_id == owner_id,
                SecretRow.scope == BROKER,
                SecretRow.name.in_((METAAPI_TOKEN, METAAPI_TOKEN_LEASE, METAAPI_CUTOVER)),
            )
        )
    )
    if METAAPI_CUTOVER in names:
        return False
    return METAAPI_TOKEN not in names or METAAPI_TOKEN_LEASE in names


async def hosted_for(secrets: BrokerSecrets) -> "HostedProvisioning | None":
    settings = configured()
    if settings is None or not await hosted(secrets):
        return None
    return HostedProvisioning(settings[0], settings[1], secrets)


async def token_lease(secrets: BrokerSecrets) -> dict[str, Any] | None:
    """The service token's expiry and when it was last renewed (or a renewal failed)."""
    found = await secrets.named(METAAPI_TOKEN_LEASE)
    return cast(dict[str, Any], json.loads(await secrets.read(found))) if found else None


def _account(data: dict[str, Any]) -> ProvisionedAccount:
    return ProvisionedAccount(
        account_id=str(data["account_id"]),
        login=data.get("login"),
        server=data.get("server"),
        platform=data.get("platform"),
        region=data.get("region"),
        state=data.get("state"),
        connection_status=data.get("connection_status"),
    )


class HostedProvisioning:
    """MetaApiProvisioning's calls, answered by the operator's service."""

    # Tests answer the service's requests here; None is the network.
    transport: httpx.AsyncBaseTransport | None = None

    def __init__(self, url: str, key: str, secrets: BrokerSecrets):
        self._url, self._vault = url, secrets
        self._client = httpx.AsyncClient(
            timeout=TIMEOUT, headers={"authorization": "Bearer " + key}, transport=self.transport
        )

    async def _call(self, op: str, **body: Any) -> dict[str, Any]:
        try:
            response = await self._client.post(self._url, json={"op": op, **body})
        except httpx.TimeoutException:
            raise LonoraError("broker_provisioning_timeout", 504) from None
        except httpx.HTTPError:
            raise LonoraError("broker_provisioning_unavailable", 502) from None
        try:
            data: Any = response.json()
        except ValueError:
            data = None
        if not isinstance(data, dict) or cast(dict[str, Any], data).get("ok") is not True:
            code = cast(dict[str, Any], data).get("error") if isinstance(data, dict) else None
            log.warning(
                "broker_service_%s_failed status=%s code=%s", op, response.status_code, code
            )
            if code in CODES:
                raise LonoraError(str(code), response.status_code)
            raise LonoraError("broker_provisioning_unavailable", 502)
        answer = cast(dict[str, Any], data)
        token = answer.get("token")
        if isinstance(token, dict) and cast(dict[str, Any], token).get("value"):
            await self._keep(cast(dict[str, Any], token))
        return answer

    async def _keep(self, token: dict[str, Any]) -> None:
        lease = {"expires_at": str(token["expires_at"]), "renewed_at": utcnow().isoformat()}
        await self._vault.write(
            {METAAPI_TOKEN: str(token["value"]), METAAPI_TOKEN_LEASE: json.dumps(lease)}
        )

    async def accounts(self) -> list[ProvisionedAccount]:
        return [_account(account) for account in (await self._call("accounts"))["accounts"]]

    async def find(self, login: str, server: str) -> ProvisionedAccount | None:
        found = (await self._call("find", login=login.strip(), server=server.strip()))["account"]
        return _account(found) if found else None

    async def find_or_create(
        self, *, login: str, server: str, platform: str, password: str, request_key: str
    ) -> tuple[ProvisionedAccount, bool]:
        if platform not in {"mt4", "mt5"}:
            raise LonoraError("broker_platform_required", 422)
        answer = await self._call(
            "create",
            login=login.strip(),
            server=server.strip(),
            platform=platform,
            password=password,
            request_key=request_key,
        )
        return _account(answer["account"]), answer.get("created") is True

    async def state(self, account_id: str) -> ProvisionedAccount:
        return _account((await self._call("state", account_id=account_id))["account"])

    async def deploy(self, account_id: str) -> ProvisionedAccount:
        return _account((await self._call("deploy", account_id=account_id))["account"])

    async def undeploy(self, account_id: str) -> ProvisionedAccount:
        return _account((await self._call("undeploy", account_id=account_id))["account"])

    async def redeploy(self, account_id: str) -> ProvisionedAccount:
        return _account((await self._call("redeploy", account_id=account_id))["account"])

    async def update_password(
        self, account_id: str, password: str, server: str | None = None
    ) -> ProvisionedAccount:
        answer = await self._call(
            "password", account_id=account_id, password=password, server=server or ""
        )
        return _account(answer["account"])

    async def remove(self, account_id: str) -> None:
        await self._call("remove", account_id=account_id)

    async def renew(self) -> bool:
        """A fresh token for this installation's accounts; False when it has none."""
        return isinstance((await self._call("renew")).get("token"), dict)

    async def audit(self) -> list[dict[str, Any]]:
        rows = (await self._call("audit")).get("rows")
        return cast(list[dict[str, Any]], rows) if isinstance(rows, list) else []

    async def close(self) -> None:
        await self._client.aclose()
