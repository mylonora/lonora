"""What a configured model can do: copied capability descriptors plus the offering's
overrides (07 §4.3). No price is read from the catalog."""

import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any, Literal

from lonora_contracts.model_stream import AgentRunModel

from .config import BillingConfig, Offering
from .thinking import THINKING_LEVELS, ThinkingLevel, clamp_thinking_level

CacheCapability = Literal["short", "long"]
REASONING_MODEL_MAX_TOKENS = 32_768
DEFAULT_MAX_TOKENS = 4096
LONG_CACHE_MS = 3_600_000
SHORT_CACHE_MS = 300_000
_WIRE_CACHE: dict[str, tuple[CacheCapability, ...]] = {
    "anthropic-messages": ("short", "long"),
    "openai-responses": ("short", "long"),
    "openai-completions": ("short",),
}


@dataclass(frozen=True)
class ModelDescriptor:
    context_window: int
    max_tokens: int
    reasoning: bool
    accepts_images: bool
    max_images_per_prompt: int | None
    supported_thinking_levels: tuple[ThinkingLevel, ...]
    cache_capabilities: tuple[CacheCapability, ...]


@cache
def _catalog() -> dict[tuple[str, str], dict[str, Any]]:
    data = json.loads((Path(__file__).parent / "models_catalog.json").read_text())
    return {
        (provider, model["id"]): model
        for provider, models in data["providers"].items()
        for model in models
    }


def _base(offering: Offering) -> ModelDescriptor | None:
    model = _catalog().get((offering.provider, offering.model_id))
    if model is None:
        return None
    reasoning = bool(model["reasoning"])
    return ModelDescriptor(
        context_window=int(model["context_window"]),
        max_tokens=int(model["maximum_output_tokens"]),
        reasoning=reasoning,
        accepts_images="image" in model["input"],
        max_images_per_prompt=None,
        supported_thinking_levels=THINKING_LEVELS if reasoning else ("off",),
        cache_capabilities=_WIRE_CACHE[offering.wire_api],
    )


def descriptor(offering: Offering) -> ModelDescriptor | None:
    """The catalog entry with the offering's overrides; None when a field has no source."""
    overrides = offering.overrides
    given: dict[str, Any] = (
        {name: getattr(overrides, name) for name in overrides.model_fields_set} if overrides else {}
    )
    base = _base(offering)
    if base is None:
        given.setdefault("max_images_per_prompt", None)
        if set(given) != set(ModelDescriptor.__dataclass_fields__):
            return None
        return ModelDescriptor(**given)
    return ModelDescriptor(**{**base.__dict__, **given})


def descriptor_error(offering: Offering) -> str | None:
    found = descriptor(offering)
    if found is None:
        return "overrides"
    if offering.cache_retention == "long" and "long" not in found.cache_capabilities:
        return "cache_retention"
    return None


def build_run_model(config: BillingConfig, offering: Offering) -> AgentRunModel:
    found = descriptor(offering)
    if found is None:
        raise ValueError("offering has no descriptor")
    limit = REASONING_MODEL_MAX_TOKENS if found.reasoning else DEFAULT_MAX_TOKENS
    thinking = clamp_thinking_level(
        found.reasoning, found.supported_thinking_levels, offering.thinking_level
    )
    retention = {"long": LONG_CACHE_MS, "short": SHORT_CACHE_MS}.get(offering.cache_retention, 0)
    return AgentRunModel(
        id=offering.model_id,
        provider=offering.provider,
        api=offering.wire_api,
        input=("text", "image") if found.accepts_images else ("text",),
        base_url=offering.base_url,
        credential_ref=offering.credential_env,
        offering_id=offering.id,
        config_version=config.version,
        thinking_level=thinking,
        max_tokens=min(limit, found.max_tokens),
        context_window=found.context_window,
        max_images_per_prompt=found.max_images_per_prompt,
        reasoning=found.reasoning,
        cache_retention_ms=retention,
    )
