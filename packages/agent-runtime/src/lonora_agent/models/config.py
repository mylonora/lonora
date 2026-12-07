# Derived from Rakazo (Apache-2.0): packages/adapters/src/model-credits/offerings.ts
"""The billing config staff save in the admin panel, as each installation receives it (07 §4.2).

``billing-config.schema.json`` is a copy of the site's schema; both validators run the shared
fixtures in tests/fixtures/billing_config. Errors name the field path only, never a value.
"""

import json
import re
from collections import OrderedDict
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal, cast

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .errors import ModelNotConfigured
from .thinking import ThinkingLevel

Role = Literal["main", "approval", "computer"]
WireApi = Literal["anthropic-messages", "openai-completions", "openai-responses"]
CacheRetention = Literal["short", "long", "none"]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class CostRates(_Frozen):
    """The provider's prices, USD per 1M tokens, as staff enter them."""

    input: Decimal
    output: Decimal
    cache_read: Decimal
    cache_write: Decimal


class DescriptorOverrides(_Frozen):
    context_window: int | None = None
    max_tokens: int | None = None
    reasoning: bool | None = None
    accepts_images: bool | None = None
    max_images_per_prompt: int | None = None
    supported_thinking_levels: tuple[ThinkingLevel, ...] | None = None
    cache_capabilities: tuple[Literal["short", "long"], ...] | None = None


class Offering(_Frozen):
    id: str
    display_name: str
    provider: str
    wire_api: WireApi
    base_url: str
    model_id: str
    credential_env: str
    enabled: bool
    cost: CostRates
    margin_bps: int | None = None
    thinking_level: ThinkingLevel = "medium"
    cache_retention: CacheRetention = "short"
    overrides: DescriptorOverrides | None = None


class Topup(_Frozen):
    id: str
    price_usd: Decimal
    credit_usd: Decimal


class SubscriptionPrice(_Frozen):
    price_usd: Decimal


class VoiceConfig(_Frozen):
    base_url: str
    credential_env: str
    stt_model_id: str
    tts_model_id: str
    tts_voice: str = "alloy"
    stt_cost_per_minute_usd: Decimal
    tts_cost_per_million_chars_usd: Decimal
    margin_bps: int | None = None


class BillingConfig(_Frozen):
    version: int
    currency: Literal["usd"]
    margin_bps: int
    minimum_balance_micros: int
    subscription: SubscriptionPrice
    topups: tuple[Topup, ...]
    offerings: tuple[Offering, ...]
    default_offering_id: str
    fallback_offering_ids: tuple[str, ...] = ()
    roles: dict[Role, str] = {}
    voice: VoiceConfig | None = None

    def offering(self, offering_id: str | None) -> Offering | None:
        return next((o for o in self.offerings if o.id == offering_id), None)

    def effective_margin_bps(self, offering: Offering) -> int:
        return self.margin_bps if offering.margin_bps is None else offering.margin_bps

    def role_offering_id(self, role: Role) -> str:
        return self.roles.get(role, self.default_offering_id)


class BillingConfigError(ValueError):
    def __init__(self, path: str) -> None:
        super().__init__(f"billing_config_invalid: {path}")
        self.path = path


_SCHEMA: dict[str, Any] = json.loads(
    (Path(__file__).parent / "billing-config.schema.json").read_text()
)
Path_ = list[str | int]


def _anchored(pattern: str) -> str:
    """JavaScript's ``$`` ends the string; Python's also matches before a final newline."""
    return pattern[:-1] + r"\Z" if pattern.endswith("$") else pattern


def _type_of(value: object) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    return "object" if isinstance(value, dict) else "unknown"


def _check(schema: dict[str, Any], value: Any, path: Path_) -> Path_ | None:
    if "$ref" in schema:
        return _check(_SCHEMA["$defs"][schema["$ref"].split("/")[-1]], value, path)
    if "enum" in schema:
        return None if any(value == e and type(value) is type(e) for e in schema["enum"]) else path
    kind = _type_of(value)
    if "type" in schema:
        declared: Any = schema["type"]
        types = cast(list[str], declared if isinstance(declared, list) else [declared])
        if kind not in types and not (kind == "integer" and "number" in types):
            return path
        if kind == "null":
            return None
    if kind == "string":
        if not schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", len(value)):
            return path
        if "pattern" in schema and not re.search(_anchored(schema["pattern"]), value):
            return path
    if kind in ("integer", "number") and not (
        schema.get("minimum", value) <= value <= schema.get("maximum", value)
    ):
        return path
    if kind == "array":
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", len(value)):
            return path
        for index, item in enumerate(value):
            if bad := _check(schema["items"], item, [*path, index]):
                return bad
    if kind == "object":
        properties: dict[str, Any] = schema.get("properties", {})
        for key in value:
            if key not in properties and schema.get("additionalProperties") is False:
                return [*path, key]
        for key in schema.get("required", []):
            if key not in value:
                return [*path, key]
        for key, sub in properties.items():
            if key in value and (bad := _check(sub, value[key], [*path, key])):
                return bad
    return None


_SECRETS = (
    re.compile(r"(^|[^A-Za-z0-9])sk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"bearer\s", re.I),
    re.compile(r"eyJ[\w-]{5,}\.[\w-]{5,}\.[\w-]{5,}"),
)
_BASE64_RUN = re.compile(r"[A-Za-z0-9+/]{32,}")


def _secret_path(value: Any, path: Path_) -> Path_ | None:
    if isinstance(value, str):
        url = bool(path) and path[-1] == "base_url"
        found = any(p.search(value) for p in _SECRETS) or (not url and _BASE64_RUN.search(value))
        return path if found else None
    items = (
        enumerate(cast(list[Any], value))
        if isinstance(value, list)
        else cast(dict[str, Any], value).items()
        if isinstance(value, dict)
        else ()
    )
    for key, item in items:
        if bad := _secret_path(item, [*path, key]):
            return bad
    return None


def _positive(usd: str) -> bool:
    return re.search(r"[1-9]", usd) is not None


def _cross_path(c: dict[str, Any]) -> Path_ | None:
    enabled: set[str] = set()
    seen: set[str] = set()
    for i, o in enumerate(c["offerings"]):
        if o["id"] in seen:
            return ["offerings", i, "id"]
        seen.add(o["id"])
        if o["enabled"]:
            enabled.add(o["id"])
        if not _positive(o["cost"]["input"]):
            return ["offerings", i, "cost", "input"]
    topups: set[str] = set()
    for i, t in enumerate(c["topups"]):
        if t["id"] in topups:
            return ["topups", i, "id"]
        topups.add(t["id"])
        for field in ("price_usd", "credit_usd"):
            if not _positive(t[field]):
                return ["topups", i, field]
    if not _positive(c["subscription"]["price_usd"]):
        return ["subscription", "price_usd"]
    if c["default_offering_id"] not in enabled:
        return ["default_offering_id"]
    fallbacks: set[str] = set()
    for i, oid in enumerate(c.get("fallback_offering_ids") or []):
        if oid not in enabled or oid == c["default_offering_id"] or oid in fallbacks:
            return ["fallback_offering_ids", i]
        fallbacks.add(oid)
    roles: dict[str, str] = c.get("roles") or {}
    for role, oid in roles.items():
        if oid not in enabled:
            return ["roles", role]
    voice = c.get("voice")
    if voice:
        for field in ("stt_cost_per_minute_usd", "tts_cost_per_million_chars_usd"):
            if not _positive(voice[field]):
                return ["voice", field]
    return None


def billing_config_error(raw: object) -> str | None:
    """None when valid, else the dotted path of the first bad field."""
    bad = _check(_SCHEMA, raw, []) or _secret_path(raw, [])
    if bad is None:
        bad = _cross_path(cast(dict[str, Any], raw))
    return None if bad is None else ".".join(str(part) for part in bad) or "config"


def validate_billing_config(raw: object, version: int | None = None) -> BillingConfig:
    if (path := billing_config_error(raw)) is not None:
        raise BillingConfigError(path)
    data = dict(cast(dict[str, Any], raw))
    if version is not None:
        data["version"] = version
    if "version" not in data:
        raise BillingConfigError("version")
    from .catalog import descriptor_error  # the catalog reads config types

    config = BillingConfig.model_validate(data)
    for index, offering in enumerate(config.offerings):
        if (field := descriptor_error(offering)) is not None:
            raise BillingConfigError(f"offerings.{index}.{field}")
    return config


class _Configs:
    """The current config and the last 16 stored versions, per process."""

    def __init__(self) -> None:
        self.versions: OrderedDict[int, BillingConfig] = OrderedDict()
        self.current: BillingConfig | None = None

    def remember(self, config: BillingConfig) -> BillingConfig:
        self.versions[config.version] = config
        self.versions.move_to_end(config.version)
        while len(self.versions) > 16:
            self.versions.popitem(last=False)
        return config


CONFIGS = _Configs()


async def load_current_config(session: AsyncSession) -> BillingConfig | None:
    row = (
        await session.execute(
            text("SELECT version, config FROM ln_billing_config ORDER BY version DESC LIMIT 1")
        )
    ).first()
    if row is None:
        CONFIGS.current = None
        return None
    if CONFIGS.current is None or CONFIGS.current.version != row.version:
        CONFIGS.current = CONFIGS.remember(validate_billing_config(row.config, row.version))
    return CONFIGS.current


def current_config() -> BillingConfig:
    if CONFIGS.current is None:
        raise ModelNotConfigured
    return CONFIGS.current


async def config_at(session: AsyncSession, version: int) -> BillingConfig | None:
    if (found := CONFIGS.versions.get(version)) is not None:
        return found
    raw = await session.scalar(
        text("SELECT config FROM ln_billing_config WHERE version = :v"), {"v": version}
    )
    return None if raw is None else CONFIGS.remember(validate_billing_config(raw, version))
