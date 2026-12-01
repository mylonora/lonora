import shlex
from contextlib import aclosing

from fastapi import APIRouter, Depends, Request
from lonora_agent.workspace_program import frames, provider_user
from lonora_auth.identity import OwnerIdentity
from lonora_contracts.domain import new_id
from lonora_contracts.model_catalog import (
    ModelDescriptor,
    ProviderAccount,
    ProviderAccountCreate,
    ProviderCredential,
)
from lonora_contracts.model_routing import WORKSPACE_PROVIDERS, ProviderId
from lonora_contracts.owner_actions import OwnerActionProposal
from lonora_core.user_error import LonoraError
from lonora_db.lead import personal_agent_id
from lonora_db.owner_actions import owner_action_data, propose
from lonora_db.provider_accounts import provider_account, provider_accounts, put_provider_account
from lonora_db.threads import conversation_thread
from lonora_providers.catalog import put_catalog, read_catalog
from lonora_providers.chatgpt_sign_in import sign_in_enabled
from lonora_providers.credentials import ProviderCredentials
from lonora_providers.registry import OWNER_ENDPOINT, PROVIDERS, SIGN_IN
from lonora_workspace.client import WorkspaceClient
from lonora_workspace.provider_programs import PROGRAMS
from pydantic import TypeAdapter, ValidationError

from ..middleware.auth import require_owner, runtime
from .model_router import answer_unconfigured

router = APIRouter(prefix="/providers")
WORKSPACE = WorkspaceClient()
CATALOG = TypeAdapter(list[ModelDescriptor])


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
        item: dict[str, object] = {
            "id": provider,
            "configured": any(account.status == "connected" for account in named)
            or await credentials.configured(provider),
        }
        if named or provider in WORKSPACE_PROVIDERS:
            item["accounts"] = [account.model_dump(mode="json") for account in named]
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
    if not await WORKSPACE.ensure_running():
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
        updated = account.model_copy(update={"status": "connected", "program_version": version})
        await put_catalog(session, provider, catalog, account_id)
        await put_provider_account(session, owner.id, updated)
    await answer_unconfigured(request, owner)
    return updated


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
