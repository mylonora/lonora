"""The shipped API-key catalog and the models offered by a connected account."""

from collections.abc import Iterable
from functools import cache
from typing import Any, cast

from lonora_contracts.model_catalog import ModelDescriptor, ProviderAccount
from lonora_contracts.model_routing import WORKSPACE_PROVIDERS, ModelSelection
from lonora_core.model_list import list_package, listed_entries
from lonora_core.user_error import LonoraError, ToolRefusal
from lonora_db.client import Database
from lonora_db.transactions import SettingsRepository
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from .registry import OWNER_ENDPOINT, SIGN_IN

# The signed-in ChatGPT account's models: ``offered`` (the slugs its model list shows, or
# None before it was read) and ``refused`` (models ChatGPT refused for it at run time),
# with the account's ``subject``; reset by each sign-in and by sign-out.
PLAN_MODELS = "chatgpt_models"

# The fixed catalog exposes only documented settings that these adapters can send.
_STANDARD = ("low", "medium", "high")
_EXTENDED = (*_STANDARD, "xhigh")
_MAXIMUM = (*_EXTENDED, "max")
_OPENAI_LEVELS = {
    **dict.fromkeys(("gpt-5", "gpt-5-mini", "gpt-5-nano"), ("minimal", *_STANDARD)),
    "gpt-5.1": ("none", *_STANDARD),
    **dict.fromkeys(("gpt-5.2", "gpt-5.4", "gpt-5.4-mini", "gpt-5.4-nano"), ("none", *_EXTENDED)),
    **dict.fromkeys(("gpt-5.2-pro", "gpt-5.4-pro", "gpt-5.5-pro"), ("medium", "high", "xhigh")),
    **dict.fromkeys(("gpt-5.3-codex", "gpt-5.5"), _EXTENDED),
    **dict.fromkeys(("o1", "o3", "o3-mini", "o4-mini"), _STANDARD),
    **dict.fromkeys(("gpt-5.6-luna", "gpt-6-luna", "gpt-6-astra"), _MAXIMUM),
    **dict.fromkeys(
        (
            "gpt-5.6-sol",
            "gpt-5.6-terra",
            "gpt-6-sol",
            "gpt-6.1-sol",
            "gpt-6.1-terra",
            "gpt-6.2-astra",
            "gpt-6.2-sol",
        ),
        (*_MAXIMUM, "ultra"),
    ),
}
_ANTHROPIC_LEVELS = {
    **dict.fromkeys(("claude-opus-4-5", "claude-opus-4-5-20251101"), _STANDARD),
    **dict.fromkeys(("claude-opus-4-6", "claude-sonnet-4-6"), (*_STANDARD, "max")),
    **dict.fromkeys(
        (
            "claude-fable-5",
            "claude-fable-5-1",
            "claude-fable-5-2",
            "claude-opus-4-7",
            "claude-opus-4-8",
            "claude-opus-5",
            "claude-opus-5-5",
            "claude-sonnet-5",
            "claude-sonnet-5-5",
            "claude-haiku-5-5",
        ),
        _MAXIMUM,
    ),
}


def _reasoning_levels(provider: str, model: str) -> list[str]:
    if provider in {"openai", "openai_chatgpt"}:
        return list(_OPENAI_LEVELS.get(model, ()))
    if provider == "anthropic":
        return list(_ANTHROPIC_LEVELS.get(model, ()))
    return []


def plan_models_key(account_id: str | None = None) -> str:
    return PLAN_MODELS + (":" + account_id if account_id else "")


def list_source() -> str:
    """The ``source`` of a listed model: ``lonora_model_list:pi-ai@1.6.0``."""
    return "lonora_model_list:" + list_package().rsplit("/", 1)[-1]


def listed_models(provider: str) -> list[ModelDescriptor]:
    """The shipped models of one provider, sorted by id; none for the owner's endpoint."""
    return list(_listed(provider))


@cache
def _listed(provider: str) -> tuple[ModelDescriptor, ...]:
    source = list_source()
    # Built without validation: the import and its test check the data.
    return tuple(
        ModelDescriptor.model_construct(
            id=entry["id"],
            provider=provider,
            name=entry["name"],
            capabilities=[
                "text",
                "tools",
                *(["vision"] if "image" in entry["input"] else []),
                *(["reasoning"] if entry["reasoning"] else []),
            ],
            verified=True,
            context_window=entry["context_window"],
            maximum_output_tokens=entry["maximum_output_tokens"],
            source=source,
            reasoning_levels=_reasoning_levels(provider, entry["id"]),
        )
        for entry in listed_entries(provider)
    )


def catalog_key(provider: str, account_id: str | None = None) -> str:
    return provider + (":" + account_id if account_id else "")


async def provider_catalog(
    session: AsyncSession, provider: str, account_id: str | None = None
) -> list[ModelDescriptor]:
    """The models of one provider: the shipped list, the owner endpoint's stored one, or
    for the ChatGPT plan the shipped list as the signed-in account offers it."""
    if provider in SIGN_IN:
        plan = await SettingsRepository().get(session, plan_models_key(account_id))
        offered, refused = plan.get("offered"), set(plan.get("refused", []))
        return [
            item
            for item in listed_models(provider)
            if (offered is None or item.id in offered) and item.id not in refused
        ]
    if provider not in OWNER_ENDPOINT and provider not in WORKSPACE_PROVIDERS:
        return listed_models(provider)
    payload = await SettingsRepository().get(
        session, "catalog:" + catalog_key(provider, account_id)
    )
    models: list[ModelDescriptor] = []
    for item in cast(list[Any], payload.get("models", [])):
        try:
            models.append(ModelDescriptor.model_validate(item))
        except ValidationError:
            continue
    return models


async def read_catalog(
    db: Database, provider: str, account_id: str | None = None
) -> list[ModelDescriptor]:
    async with db.sessions() as session:
        return await provider_catalog(session, provider, account_id)


async def store_catalog(
    db: Database, provider: str, models: list[ModelDescriptor], account_id: str | None = None
) -> None:
    """Save the models the owner's endpoint or subscription program lists."""
    async with db.sessions() as session, session.begin():
        await put_catalog(session, provider, models, account_id)


async def put_catalog(
    session: AsyncSession, provider: str, models: list[ModelDescriptor], account_id: str | None
) -> None:
    if provider not in OWNER_ENDPOINT and not (provider in WORKSPACE_PROVIDERS and account_id):
        raise LonoraError("provider_not_supported", 404)
    await SettingsRepository().put(
        session,
        "catalog:" + catalog_key(provider, account_id),
        {"models": [item.model_dump(mode="json") for item in models]},
    )


async def catalog_models(
    session: AsyncSession, providers: Iterable[str], accounts: Iterable[ProviderAccount] = ()
) -> list[dict[str, Any]]:
    """Text models available from the legacy connections and the connected named accounts."""
    found: list[dict[str, Any]] = []
    sources: list[tuple[str, ProviderAccount | None]] = [(provider, None) for provider in providers]
    sources.extend(
        (account.provider, account) for account in accounts if account.status == "connected"
    )
    for provider, account in sources:
        for descriptor in await provider_catalog(
            session, provider, account.id if account else None
        ):
            # A model the catalog verifies without text is not an agent's model.
            if descriptor.verified and "text" not in descriptor.capabilities:
                continue
            item: dict[str, Any] = {
                "provider": provider,
                "model": descriptor.id,
                "name": descriptor.name,
            }
            if account:
                item.update(account_id=account.id, account_name=account.name)
            if descriptor.reasoning_levels:
                item["reasoning_levels"] = descriptor.reasoning_levels
            if descriptor.options:
                item["options"] = descriptor.options
            found.append(item)
    return found


async def catalog_has(session: AsyncSession, selection: ModelSelection) -> bool:
    """Whether the provider's catalog lists this model."""
    return any(
        item.id == selection.model
        for item in await provider_catalog(session, selection.provider, selection.account_id)
    )


async def validate_model_options(session: AsyncSession, choice: ModelSelection) -> None:
    models = await provider_catalog(session, choice.provider, choice.account_id)
    descriptor = next((model for model in models if model.id == choice.model), None)
    if descriptor is None:
        raise ToolRefusal(
            "model_not_listed", details={"valid_models": [model.id for model in models]}
        )
    if choice.reasoning_effort and choice.reasoning_effort not in descriptor.reasoning_levels:
        raise ToolRefusal(
            "model_reasoning_unsupported", details={"valid_levels": descriptor.reasoning_levels}
        )
    for key, value in choice.provider_options.items():
        if value not in descriptor.options.get(key, []):
            raise ToolRefusal(
                "model_option_unsupported", details={"valid_options": descriptor.options}
            )


async def model_label(session: AsyncSession, selection: ModelSelection | None) -> dict[str, Any]:
    """The model as the owner recognizes it: its catalog name when known."""
    if selection is None:
        return {"provider": None, "model": None, "name": None}
    name = next(
        (
            item.name
            for item in await provider_catalog(session, selection.provider, selection.account_id)
            if item.id == selection.model
        ),
        None,
    )
    return {
        **selection.model_dump(mode="json"),
        "name": name if name and name != selection.model else None,
    }
