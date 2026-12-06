# Derived from Rakazo (Apache-2.0): packages/adapters/src/models/model-roles.ts
"""Which offering a run calls: its pin, else its role's offering, else the default (07 §4.4).
The engine's fallback stream checks a fallback's fit (runtime/stream/fallback.py)."""

from lonora_contracts.model_stream import AgentRunModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .catalog import build_run_model
from .config import BillingConfig, Offering, Role, config_at, load_current_config
from .errors import ModelNotConfigured, ModelUnpriced


async def resolve_run_model(
    session: AsyncSession, run_id: str, role: Role = "main"
) -> AgentRunModel:
    """The run's model. The first resolution pins the offering and the config version on the
    run, so resume, retry and pause keep that model at that version while staff keep the
    offering enabled; a disabled or removed pin moves to the role's offering (R1, R2, P6)."""
    config = await load_current_config(session)
    if config is None:
        raise ModelNotConfigured
    pin = (
        await session.execute(
            text(
                "SELECT offering_id, model_config_version FROM ln_runs WHERE id = :run FOR UPDATE"
            ),
            {"run": run_id},
        )
    ).one()
    current = config.offering(pin.offering_id)
    if current is not None and current.enabled:
        pinned_config = config
        if pin.model_config_version is not None:
            pinned_config = await config_at(session, pin.model_config_version) or config
        pinned = pinned_config.offering(pin.offering_id) or current
        return build_run_model(pinned_config, pinned)
    offering, model = role_model(config, role)
    await session.execute(
        text(
            """UPDATE ln_runs SET offering_id = :offering, model_provider = :provider,
                model_id = :model, thinking_level = :thinking,
                model_config_version = CAST(:version AS integer)
            WHERE id = :run"""
        ),
        {
            "run": run_id,
            "offering": offering.id,
            "provider": model.provider,
            "model": model.id,
            "thinking": model.thinking_level,
            "version": config.version,
        },
    )
    return model


def resolve_offering(config: BillingConfig, offering_id: str) -> AgentRunModel | None:
    offering = config.offering(offering_id)
    return build_run_model(config, offering) if offering and offering.enabled else None


def role_model(config: BillingConfig, role: Role) -> tuple[Offering, AgentRunModel]:
    """The role's offering and model in the current configuration."""
    offering = config.offering(config.role_offering_id(role))
    if offering is None or not offering.enabled:
        raise ModelUnpriced
    return offering, build_run_model(config, offering)
