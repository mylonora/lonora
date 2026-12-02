import shlex
from contextlib import aclosing
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request, Response
from lonora_agent.workspace_program import frames, provider_user
from lonora_auth.identity import OwnerIdentity
from lonora_contracts.domain import Contract, new_id, utcnow
from lonora_contracts.model_catalog import (
    ModelDescriptor,
    PlanUsageWindow,
    ProviderAccount,
    ProviderAccountCreate,
    ProviderCredential,
)
from lonora_contracts.model_routing import WORKSPACE_PROVIDERS, ProviderId
from lonora_contracts.owner_actions import OwnerActionProposal
from lonora_core.user_error import LonoraError
from lonora_db.lead import personal_agent_id
from lonora_db.model_credentials import connection_setting
from lonora_db.owner_actions import owner_action_data, propose
from lonora_db.provider_accounts import provider_account, provider_accounts, put_provider_account
from lonora_db.provider_usage import subscription_allowance
from lonora_db.schema import SecretRow, SettingRow
from lonora_db.threads import conversation_thread
from lonora_db.transactions import owned_agent
from lonora_db.usage import account_totals
from lonora_providers.catalog import catalog_key, put_catalog, read_catalog
from lonora_providers.chatgpt_sign_in import sign_in_enabled
from lonora_providers.credentials import ProviderCredentials
from lonora_providers.registry import OWNER_ENDPOINT, PROVIDERS, SIGN_IN
from lonora_workspace.client import WorkspaceClient
from lonora_workspace.provider_programs import PROGRAMS
from pydantic import Field, SecretStr, TypeAdapter, ValidationError

from ..middleware.auth import require_owner, runtime
from .model_router import answer_unconfigured

router = APIRouter(prefix="/providers")
WORKSPACE = WorkspaceClient()
CATALOG = TypeAdapter(list[ModelDescriptor])
WINDOWS = TypeAdapter(list[PlanUsageWindow])


class ProgramLogin(Contract):
    action: Literal["start", "status", "input", "sign-out"]
    attempt_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    code: SecretStr | None = Field(default=None, min_length=1, max_length=16384)


def settings_provider(provider: ProviderId) -> ProviderId:
    """The providers the settings screens knew. Those screens are removed (P5) and not
    extended (0.4): the owner's own endpoint is connected from chat, never here."""
    if provider in OWNER_ENDPOINT:
        raise LonoraError("provider_not_supported", 404)
    return provider


@router.get("")
async def providers(
    request: Request, owner: OwnerIdentity = Depends(require_owner)
) -> list[dict[str, object]]:
    rt = runtime(request)
    credentials = ProviderCredentials(rt.db, rt.services(owner.id).secrets)
    listed: list[dict[str, object]] = []
    async with rt.db.sessions() as session:
        accounts = await provider_accounts(session, owner.id)
    for provider in (*PROVIDERS, *sorted(WORKSPACE_PROVIDERS)):
        if provider in OWNER_ENDPOINT:
            continue
        named = [account for account in accounts if account.provider == provider]
        legacy = await credentials.configured(provider)
        item: dict[str, object] = {
            "id": provider,
            "configured": any(account.status == "connected" for account in named) or legacy,
            "legacy_configured": legacy,
            "accounts": [account.model_dump(mode="json") for account in named],
        }
        if provider in PROGRAMS:
            item["approved_version"] = PROGRAMS[provider].version
        if provider in SIGN_IN:
            # The signed-in ChatGPT account and whether its plan is in use (never a token).
            # With the sign-in turned off it is listed only while a sign-in holds tokens,
            # so the owner can still sign out.
            status = await credentials.sign_in().status()
            if not sign_in_enabled() and not status["signed_in"]:
                continue
            item["sign_in"] = status
        listed.append(item)
    return listed


@router.post("/{provider}/accounts", status_code=201)
async def add_account(
    request: Request,
    provider: ProviderId,
    body: ProviderAccountCreate,
    owner: OwnerIdentity = Depends(require_owner),
) -> ProviderAccount:
    offered = (
        {"subscription", "free"}
        if provider == "opencode"
        else {"subscription"}
        if provider in WORKSPACE_PROVIDERS or provider in SIGN_IN
        else {"api_key"}
    )
    if body.access not in offered:
        raise LonoraError("provider_access_unsupported", 422)
    account = ProviderAccount(
        id=new_id(), provider=provider, name=body.name.strip(), access=body.access
    )
    async with runtime(request).db.sessions() as session, session.begin():
        await put_provider_account(session, owner.id, account)
    return account


@router.post("/{provider}/accounts/{account_id}/key-card")
async def account_key_card(
    request: Request,
    provider: ProviderId,
    account_id: str,
    owner: OwnerIdentity = Depends(require_owner),
) -> dict[str, object]:
    async with runtime(request).db.sessions() as session, session.begin():
        account = await provider_account(session, owner.id, account_id)
        accepts_card = account.access == "api_key" or (
            provider in SIGN_IN and account.access == "subscription"
        )
        if account.provider != provider or not accepts_card:
            raise LonoraError("provider_account_not_found", 404)
        agent_id = await personal_agent_id(session, owner.id)
        if agent_id is None:
            raise LonoraError("agent_not_found", 404)
        thread = await conversation_thread(session, owner.id, agent_id)
        row, _ = await propose(
            session,
            owner.id,
            OwnerActionProposal(
                kind="secret",
                target="model_provider",
                name=provider,
                provider_account_id=account_id,
            ),
            card_id=new_id(),
            agent_id=agent_id,
            thread_id=thread.id,
            run_id=None,
            source="owner",
        )
        return await owner_action_data(session, row)


@router.post("/{provider}/accounts/{account_id}/refresh")
async def refresh_program(
    request: Request,
    provider: ProviderId,
    account_id: str,
    owner: OwnerIdentity = Depends(require_owner),
) -> ProviderAccount:
    db = runtime(request).db
    async with db.sessions() as session:
        account = await provider_account(session, owner.id, account_id)
    if account.provider != provider or provider not in PROGRAMS:
        raise LonoraError("provider_account_not_found", 404)
    return await refresh_account(request, owner, account, connecting=account.status != "connected")


async def refresh_account(
    request: Request,
    owner: OwnerIdentity,
    account: ProviderAccount,
    *,
    connecting: bool,
    login_id: str | None = None,
) -> ProviderAccount:
    db = runtime(request).db
    provider, account_id = account.provider, account.id
    if not await WORKSPACE.ensure_provider_running():
        raise LonoraError("workspace_unavailable", 503)
    version = await WORKSPACE.install_provider_program(provider)
    command = shlex.join(
        ("python3", "-m", "lonora_agent.workspace_catalog", provider, account.access)
    )
    program = WORKSPACE.stream_program(
        provider_user(owner.id, provider, account_id), command, seconds=90, environment={}
    )
    catalog: list[ModelDescriptor] = []
    async with aclosing(program), aclosing(frames(program)) as stream:
        async for message in stream:
            if message.get("catalog_error"):
                raise LonoraError("provider_catalog_unavailable", 502)
            try:
                catalog = CATALOG.validate_python(message.get("models"))
            except ValidationError:
                raise LonoraError("provider_catalog_unavailable", 502) from None
    if not catalog or any(item.provider != provider for item in catalog):
        raise LonoraError("provider_catalog_unavailable", 409)
    async with db.sessions() as session, session.begin():
        current = await provider_account(session, owner.id, account.id, lock=True)
        if login_id is not None and current.last_login_id == login_id:
            return current
        if current.connection_revision != account.connection_revision:
            raise LonoraError("provider_connection_changed", 409)
        updated = current.model_copy(
            update={
                "status": "connected",
                "program_version": version,
                "connection_revision": current.connection_revision + int(connecting),
                "last_login_id": login_id if connecting else current.last_login_id,
            }
        )
        await put_catalog(session, provider, catalog, account_id)
        await put_provider_account(session, owner.id, updated)
    await answer_unconfigured(request, owner)
    return updated


@router.post("/{provider}/accounts/{account_id}/login")
async def program_login(
    request: Request,
    response: Response,
    provider: ProviderId,
    account_id: str,
    body: ProgramLogin,
    owner: OwnerIdentity = Depends(require_owner),
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    db = runtime(request).db
    async with db.sessions() as session:
        account = await provider_account(session, owner.id, account_id)
    if account.provider != provider or provider not in PROGRAMS:
        raise LonoraError("provider_account_not_found", 404)
    agent_id = provider_user(owner.id, provider, account_id)
    if body.action == "start" and account.access == "free":
        connected = await refresh_account(
            request, owner, account, connecting=account.status != "connected"
        )
        return {"status": "connected", "account": connected.model_dump(mode="json")}
    if body.action in {"start", "sign-out"} and not await WORKSPACE.ensure_provider_running():
        raise LonoraError("workspace_unavailable", 503)
    if body.action == "start":
        await WORKSPACE.install_provider_program(provider)
    if body.action == "sign-out":
        async with db.sessions() as session, session.begin():
            current = await provider_account(session, owner.id, account_id, lock=True)
            updated = current.model_copy(
                update={
                    "status": "not_connected",
                    "connection_revision": current.connection_revision + 1,
                    "last_login_id": None,
                }
            )
            await put_provider_account(session, owner.id, updated)
            catalog = await session.get(SettingRow, "catalog:" + catalog_key(provider, account_id))
            if catalog is not None:
                await session.delete(catalog)
        return await WORKSPACE.provider_login(agent_id, provider, "sign-out")
    if body.action != "start" and body.attempt_id is None:
        raise LonoraError("provider_sign_in_expired", 404)
    if body.action == "status" and body.attempt_id == account.last_login_id:
        return {"status": "connected", "account": account.model_dump(mode="json")}
    result = await WORKSPACE.provider_login(
        agent_id,
        provider,
        body.action,
        attempt_id=body.attempt_id,
        code=body.code.get_secret_value() if body.code is not None else None,
    )
    if result.get("status") == "complete":
        connected = await refresh_account(
            request, owner, account, connecting=True, login_id=body.attempt_id
        )
        return {"status": "connected", "account": connected.model_dump(mode="json")}
    return result


@router.delete("/{provider}/accounts/{account_id}/credential")
async def disconnect_key(
    request: Request,
    provider: ProviderId,
    account_id: str,
    owner: OwnerIdentity = Depends(require_owner),
) -> ProviderAccount:
    async with runtime(request).db.sessions() as session, session.begin():
        account = await provider_account(session, owner.id, account_id, lock=True)
        if account.provider != provider or account.access != "api_key":
            raise LonoraError("provider_account_not_found", 404)
        record = await session.get(SettingRow, connection_setting(provider, account_id))
        if record is not None:
            secret_id = record.payload.get("secret_id")
            secret = await session.get(SecretRow, secret_id) if secret_id else None
            if secret is not None and secret.owner_id == owner.id:
                await session.delete(secret)
            await session.delete(record)
        updated = account.model_copy(
            update={
                "status": "not_connected",
                "connection_revision": account.connection_revision + 1,
            }
        )
        await put_provider_account(session, owner.id, updated)
    return updated


@router.get("/{provider}/accounts/{account_id}/usage")
async def account_usage(
    request: Request,
    provider: ProviderId,
    account_id: str,
    agent_id: str | None = None,
    owner: OwnerIdentity = Depends(require_owner),
) -> dict[str, Any]:
    db = runtime(request).db
    async with db.sessions() as session:
        if agent_id is not None:
            await owned_agent(session, owner.id, agent_id)
        if account_id == "legacy" and provider not in WORKSPACE_PROVIDERS:
            if provider in SIGN_IN:
                return {"kind": "subscription", "state": "unreported", "windows": []}
            return {
                "kind": "api_key",
                **await account_totals(session, owner.id, provider, None, utcnow(), agent_id),
            }
        account = await provider_account(session, owner.id, account_id)
        if account.provider != provider:
            raise LonoraError("provider_account_not_found", 404)
        if account.access == "api_key":
            return {
                "kind": "api_key",
                **await account_totals(session, owner.id, provider, account_id, utcnow(), agent_id),
            }

    async def read_plan() -> list[PlanUsageWindow] | None:
        if not await WORKSPACE.ensure_provider_running():
            raise LonoraError("workspace_unavailable", 503)
        command = shlex.join(("python3", "-m", "lonora_agent.workspace_usage", provider))
        program = WORKSPACE.stream_program(
            provider_user(owner.id, provider, account_id), command, seconds=45, environment={}
        )
        windows: list[PlanUsageWindow] = []
        async with aclosing(program), aclosing(frames(program)) as stream:
            async for message in stream:
                if message.get("usage_error"):
                    raise LonoraError("provider_usage_unavailable", 502)
                try:
                    windows = WINDOWS.validate_python(message.get("windows"))
                except ValidationError:
                    raise LonoraError("provider_usage_unavailable", 502) from None
        return windows or None

    supports_read = provider in ("gemini_subscription", "grok_subscription") or (
        provider == "opencode" and account.access == "subscription"
    )
    reading = await subscription_allowance(
        db, owner.id, account, read_plan if supports_read else None
    )
    return {"kind": "subscription", **reading.public()}


@router.put("/{provider}/credential")
async def save_credential(
    request: Request,
    body: ProviderCredential,
    provider: ProviderId = Depends(settings_provider),
    owner: OwnerIdentity = Depends(require_owner),
) -> dict[str, bool]:
    if provider in SIGN_IN or provider in WORKSPACE_PROVIDERS:
        # The ChatGPT plan takes no key: the owner signs in on its Secret card.
        raise LonoraError("chatgpt_sign_in_required", 409)
    await runtime(request).services(owner.id).secrets.write(provider, body.api_key, "provider")
    # With a key the router can choose a model: what failed for lack of one is retried.
    await answer_unconfigured(request, owner)
    return {"configured": True}


@router.get("/{provider}/models")
async def models(
    request: Request,
    provider: ProviderId = Depends(settings_provider),
    owner: OwnerIdentity = Depends(require_owner),
    account_id: str | None = None,
) -> list[dict[str, object]]:
    """The catalog for this provider or named account."""
    db = runtime(request).db
    if account_id is not None:
        async with db.sessions() as session:
            account = await provider_account(session, owner.id, account_id)
            if account.provider != provider:
                raise LonoraError("provider_account_not_found", 404)
    return [model.model_dump(mode="json") for model in await read_catalog(db, provider, account_id)]
