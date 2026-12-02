"""One model choice per Agent, stored without a schema change.

Like the per-Agent approval preference, the record lives in ``ln_settings`` under an
owner-scoped key. It only orders the model candidates the router tries; it never grants
authority or changes what the Agent may do, and changing it never repeats a tool call,
a trade or any other effect: the next model turn simply asks another model.

Only the owner assigns a model (VISION 12.3): from an agent's settings, or in chat, where
an agent applies it when the owner's own message names the model. Any listed model of a
connected provider is assignable (``lonora_providers.catalog``). A new agent starts on the
owner's default or inherits its creator's model until the owner assigns another.
"""

from collections.abc import Iterable
from hashlib import sha256
from typing import Any, Literal

from lonora_contracts.domain import utcnow
from lonora_contracts.model_routing import (
    AgentModelChange,
    AgentModelPreference,
    AgentModelRecord,
    Capability,
    ModelSelection,
    RoutingPolicy,
)
from lonora_core.model_routing import model_match_score, select_model
from lonora_core.user_error import LonoraError
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .events import emit
from .schema import RunRow, SettingRow
from .transactions import SettingsRepository, owned_agent

RUN_MODEL_PROFILE = "agent_model_profile"
RUN_PROGRAM_SESSIONS = "workspace_program_sessions"


def agent_model_key(owner_id: str, agent_id: str) -> str:
    return "agent-model:" + sha256((owner_id + ":" + agent_id).encode()).hexdigest()


async def stored_agent_model(
    session: AsyncSession, owner_id: str, agent_id: str
) -> AgentModelRecord:
    """The record for an Agent the caller already scoped; empty when unset."""
    row = await session.get(SettingRow, agent_model_key(owner_id, agent_id))
    if row is None:
        return AgentModelRecord(owner_id=owner_id, agent_id=agent_id)
    try:
        value = AgentModelRecord.model_validate(row.payload)
    except ValidationError:
        raise LonoraError("agent_model_state_invalid", 409) from None
    if value.owner_id != owner_id or value.agent_id != agent_id:
        raise LonoraError("agent_model_scope_mismatch", 409)
    return value


async def agent_model_record(
    session: AsyncSession, owner_id: str, agent_id: str
) -> AgentModelRecord:
    await owned_agent(session, owner_id, agent_id)
    return await stored_agent_model(session, owner_id, agent_id)


async def agent_model_preference(
    session: AsyncSession, owner_id: str, agent_id: str
) -> AgentModelRecord | None:
    """The router's read: an unreadable record degrades to the global routes."""
    try:
        return await stored_agent_model(session, owner_id, agent_id)
    except LonoraError:
        return None


async def model_candidates(
    session: AsyncSession,
    capability: Capability,
    *,
    owner_id: str | None = None,
    agent_id: str | None = None,
    run_choice: ModelSelection | None = None,
    run_preference: AgentModelPreference | None = None,
) -> tuple[list[ModelSelection], AgentModelRecord | None]:
    """The run choice and profile, then the selected backup chain."""
    settings = SettingsRepository()
    routing = RoutingPolicy.model_validate(await settings.get(session, "model_routing"))
    try:
        primary: ModelSelection | None = select_model(routing, capability)
    except LonoraError as error:
        if error.code != "model_not_configured":
            raise
        primary = None
    backups = await settings.get(session, "model_backups")
    record = (
        await agent_model_preference(session, owner_id, agent_id) if owner_id and agent_id else None
    )
    preference = (
        run_preference if run_preference is not None else (record.preference if record else None)
    )
    if preference and preference.backup_mode == "ordered":
        return [
            item
            for item in [run_choice, preference.primary or primary, *preference.fallbacks]
            if item
        ], record
    ordered = [
        *([run_choice] if run_choice else []),
        *([preference.primary] if preference and preference.primary else []),
        *([primary] if primary else []),
        *(preference.fallbacks if preference else []),
        *(ModelSelection.model_validate(item) for item in backups.get("choices", [])),
    ]
    return ordered, record


# Distinct candidates one request may try, primary included.
MAXIMUM_CANDIDATES = 6


def tried_candidates(ordered: Iterable[ModelSelection]) -> list[ModelSelection]:
    """The models the router tries for text work, of ``model_candidates``' list: each one
    once, in order, at most ``MAXIMUM_CANDIDATES``."""
    seen: set[tuple[str, str, str | None]] = set()
    tried: list[ModelSelection] = []
    for item in ordered:
        if item.identity() not in seen:
            seen.add(item.identity())
            tried.append(item)
    return tried[:MAXIMUM_CANDIDATES]


def same_choice(record: AgentModelRecord, preference: AgentModelPreference) -> bool:
    return record.preference == preference


async def apply_agent_model(
    session: AsyncSession,
    owner_id: str,
    agent_id: str,
    preference: AgentModelPreference,
    *,
    chosen_by: Literal["owner", "inherited"],
    by_agent_id: str | None = None,
    run_id: str | None = None,
    expected_revision: int | None = None,
    via: str = "owner_settings",
    source_message_id: str | None = None,
) -> tuple[AgentModelRecord, bool]:
    """Store one Agent's model choice; returns the record and whether it changed.

    The same choice again changes nothing (no revision, no event), so a replayed or
    repeated request is harmless. The choice it replaces is kept as ``previous``.
    """
    await owned_agent(session, owner_id, agent_id, lock=True)
    key = agent_model_key(owner_id, agent_id)
    row = await session.get(SettingRow, key, with_for_update=True, populate_existing=True)
    current = await stored_agent_model(session, owner_id, agent_id)
    if expected_revision is not None and expected_revision != current.revision:
        raise LonoraError("version_conflict", 409)
    if same_choice(current, preference):
        return current, False
    record = AgentModelRecord(
        owner_id=owner_id,
        agent_id=agent_id,
        revision=current.revision + 1,
        preference=preference,
        chosen_by=chosen_by,
        chosen_by_agent_id=by_agent_id,
        previous=current.preference,
        changed_at=utcnow(),
    )
    payload = record.model_dump(mode="json")
    if row is None:
        session.add(SettingRow(key=key, payload=payload))
    else:
        row.payload = payload
        row.updated_at = utcnow()
    if chosen_by == "owner":
        held = await session.scalars(
            select(RunRow)
            .where(
                RunRow.agent_id == agent_id,
                RunRow.status == "queued",
                RunRow.execution_state["environment"]["retry"]["provider_hold"]["account_id"]
                .as_string()
                .is_not(None),
            )
            .with_for_update()
        )
        for run in held:
            environment = dict(run.execution_state["environment"])
            environment.pop("retry", None)
            run.execution_state = {**run.execution_state, "environment": environment}
            run.model_metadata = {
                **run.model_metadata,
                RUN_MODEL_PROFILE: preference.model_dump(mode="json"),
            }
    await session.flush()
    primary = preference.primary
    emit(
        session,
        owner_id,
        "agent.model.updated",
        agent_id=agent_id,
        run_id=run_id,
        payload={
            "agent_id": agent_id,
            "revision": record.revision,
            "chosen_by": chosen_by,
            "by_agent_id": by_agent_id,
            "via": via,
            # The owner's message an agent applied, when an agent applied one.
            "source_message_id": source_message_id,
            "provider": primary.provider if primary else None,
            "model": primary.model if primary else None,
        },
    )
    return record, True


async def change_agent_model(
    session: AsyncSession, owner_id: str, agent_id: str, change: AgentModelChange
) -> AgentModelRecord:
    """The owner's choice from an agent's settings."""
    current = await stored_agent_model(session, owner_id, agent_id)
    mode = (
        change.backup_mode
        if "backup_mode" in change.model_fields_set
        else current.preference.backup_mode
    )
    fallbacks = change.fallbacks
    if "fallbacks" not in change.model_fields_set and mode != "automatic":
        # A choice that names no fallbacks keeps the agent's own, behind its new primary.
        fallbacks = [
            item
            for item in current.preference.fallbacks
            if change.primary is None or item.identity() != change.primary.identity()
        ]
    record, _ = await apply_agent_model(
        session,
        owner_id,
        agent_id,
        AgentModelPreference(primary=change.primary, fallbacks=fallbacks, backup_mode=mode),
        chosen_by="owner",
        expected_revision=change.expected_revision,
    )
    return record


async def inherit_creator_model(
    session: AsyncSession, owner_id: str, agent_id: str, creator_id: str
) -> None:
    """Snapshot the creator's choice. A creator using the owner default passes on that default."""
    preference = (await stored_agent_model(session, owner_id, creator_id)).preference
    if preference.primary is None:
        return
    await apply_agent_model(
        session,
        owner_id,
        agent_id,
        preference,
        chosen_by="inherited",
        by_agent_id=creator_id,
        via="inherited_from_creator",
    )


def closest_models(
    query: str, entries: list[dict[str, Any]], limit: int = 6
) -> list[dict[str, Any]]:
    """Catalog entries that best match a model name or a guessed id ("Opus" finds the
    exact Opus ids), in catalog order among equals."""
    scored = [
        (score, index, entry)
        for index, entry in enumerate(entries)
        if (score := model_match_score(query, entry["provider"], entry["model"], entry["name"]))
    ]
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [entry for _, _, entry in scored[:limit]]
