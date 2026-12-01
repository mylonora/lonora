"""The owner's model choice per Agent: any listed model of a connected provider.

It orders models and never grants authority; changing it repeats nothing.
"""

from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from lonora_auth.identity import OwnerIdentity
from lonora_contracts.domain import utcnow
from lonora_contracts.model_routing import (
    AgentModelChange,
    AgentModelPreference,
    AgentModelRecord,
    Capability,
)
from lonora_core.user_error import LonoraError, ToolRefusal
from lonora_db.agent_models import RUN_MODEL_PROFILE, agent_model_record, change_agent_model
from lonora_db.provider_accounts import provider_account, provider_accounts
from lonora_db.schema import RunRow
from lonora_db.usage import agent_usage
from lonora_providers.catalog import catalog_models, model_label, validate_model_options
from lonora_providers.credentials import ProviderCredentials
from lonora_providers.registry import PROVIDERS
from sqlalchemy import select

from ..middleware.auth import require_owner, runtime

router = APIRouter(prefix="/agents")
USAGE_DAYS = 30


@router.get("/{agent_id}/model")
async def read(
    request: Request, agent_id: str, owner: OwnerIdentity = Depends(require_owner)
) -> AgentModelRecord:
    async with runtime(request).db.sessions() as session:
        return await agent_model_record(session, owner.id, agent_id)


@router.put("/{agent_id}/model", response_model=AgentModelRecord)
async def update(
    request: Request,
    agent_id: str,
    body: AgentModelChange,
    owner: OwnerIdentity = Depends(require_owner),
) -> AgentModelRecord | JSONResponse:
    async with runtime(request).db.sessions() as session, session.begin():
        record = await agent_model_record(session, owner.id, agent_id)
        if "backup_mode" not in body.model_fields_set and "fallbacks" not in body.model_fields_set:
            body = body.model_copy(
                update={
                    "backup_mode": record.preference.backup_mode,
                    "fallbacks": [
                        choice
                        for choice in record.preference.fallbacks
                        if body.primary is None or choice.identity() != body.primary.identity()
                    ],
                }
            )
        choices = ([body.primary] if body.primary else []) + body.fallbacks
        for choice in choices:
            if choice.account_id is not None:
                account = await provider_account(session, owner.id, choice.account_id)
                if account.provider != choice.provider or account.status != "connected":
                    raise LonoraError("provider_account_not_connected", 409)
            try:
                await validate_model_options(session, choice)
            except ToolRefusal as error:
                return JSONResponse({"code": error.code, **error.details}, status_code=error.status)
        return await change_agent_model(session, owner.id, agent_id, body)


async def model_activity(request: Request, agent_id: str, owner: OwnerIdentity) -> dict[str, Any]:
    rt = runtime(request)
    services = rt.services(owner.id)
    running = None
    async with rt.db.sessions() as session:
        record = await agent_model_record(session, owner.id, agent_id)
        active = await session.scalar(
            select(RunRow)
            .where(
                RunRow.agent_id == agent_id,
                RunRow.status.in_(["leased", "running"]),
                RunRow.lease_expires_at > utcnow(),
            )
            .order_by(RunRow.updated_at.desc())
            .limit(1)
        )
        if active is not None and RUN_MODEL_PROFILE in active.model_metadata:
            running = AgentModelPreference.model_validate(active.model_metadata[RUN_MODEL_PROFILE])
    limit = None
    try:
        route = await services.router.route(
            Capability.CONVERSATION,
            owner_id=owner.id,
            agent_id=agent_id,
            run_preference=running,
        )
        primary = route.choices[0]
        current = next(
            (choice for choice in route.choices if choice.identity() not in route.holds), None
        )
        if hold := route.holds.get(primary.identity()):
            limit = {
                "provider": primary.provider,
                "account_id": primary.account_id,
                "model": primary.model,
                "reason": hold.reason,
                "reset_at": hold.reset_at.isoformat() if hold.reset_at else None,
                "using": current.model_dump(mode="json") if current else None,
            }
    except LonoraError as error:
        if error.code != "model_not_configured":
            raise
        current = None
    async with rt.db.sessions() as session:
        return {
            "current": await model_label(session, current),
            "provider_limit": limit,
            "applies_after_run": running is not None and running != record.preference,
        }


@router.get("/{agent_id}/model/summary")
async def summary(
    request: Request, agent_id: str, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    """The active and selected models, choices, and usage."""
    rt = runtime(request)
    activity = await model_activity(request, agent_id, owner)
    credentials = ProviderCredentials(rt.db, rt.services(owner.id).secrets)
    connected = [provider for provider in PROVIDERS if await credentials.configured(provider)]
    since = utcnow() - timedelta(days=USAGE_DAYS)
    async with rt.db.sessions() as session:
        record = await agent_model_record(session, owner.id, agent_id)
        accounts = await provider_accounts(session, owner.id)
        available = await catalog_models(session, connected, accounts)
        usage = await agent_usage(session, owner.id, since, agent_id)
        return {
            "record": record.model_dump(mode="json"),
            **activity,
            "available": available,
            "connected_providers": list(
                dict.fromkeys(
                    [
                        *connected,
                        *(
                            account.provider
                            for account in accounts
                            if account.status == "connected"
                        ),
                    ]
                )
            ),
            "accounts": [account.model_dump(mode="json") for account in accounts],
            "usage": {
                "days": USAGE_DAYS,
                "requests": usage[0]["requests"] if usage else 0,
                "input_tokens": usage[0]["input_tokens"] if usage else 0,
                "output_tokens": usage[0]["output_tokens"] if usage else 0,
                "cached_tokens": usage[0]["cached_tokens"] if usage else 0,
                "models": usage[0]["models"] if usage else [],
            },
        }
