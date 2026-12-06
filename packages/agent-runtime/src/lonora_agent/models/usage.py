# Derived from Rakazo (Apache-2.0): packages/adapters/src/runtime/pi/usage/pi-usage.ts
"""A provider's usage frame as token buckets that tell "reported 0" from "not reported"
(07 §4.8)."""

from dataclasses import asdict, dataclass
from typing import Any, Literal, cast

from lonora_contracts.agent_messages import Usage

UsageSource = Literal["provider", "counted", "provider-rejection"]


@dataclass(frozen=True)
class NormalizedUsage:
    input_tokens: int | None = None
    output_tokens: int | None = None
    cache_read_tokens: int | None = None
    cache_write_tokens: int | None = None
    cache_write_1h_tokens: int | None = None
    reasoning_tokens: int | None = None
    total_tokens: int | None = None
    usage_source: UsageSource = "provider"

    def as_json(self) -> dict[str, Any]:
        return asdict(self)

    def known(self) -> bool:
        buckets = (
            self.input_tokens,
            self.output_tokens,
            self.cache_read_tokens,
            self.cache_write_tokens,
            self.cache_write_1h_tokens,
        )
        return any(bucket is not None for bucket in buckets)


REJECTED = NormalizedUsage(0, 0, 0, 0, 0, 0, 0, "provider-rejection")


def _int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _dict(value: object) -> dict[str, Any]:
    return cast(dict[str, Any], value) if isinstance(value, dict) else {}


def _less(total: int | None, *parts: int | None) -> int | None:
    return None if total is None else max(0, total - sum(p or 0 for p in parts))


def _anthropic(raw: dict[str, Any]) -> NormalizedUsage:
    split = _dict(raw.get("cache_creation"))
    if split:
        write, write_1h = (
            _int(split.get("ephemeral_5m_input_tokens")),
            _int(split.get("ephemeral_1h_input_tokens")),
        )
    else:
        write, write_1h = _int(raw.get("cache_creation_input_tokens")), None
    return NormalizedUsage(
        input_tokens=_int(raw.get("input_tokens")),
        output_tokens=_int(raw.get("output_tokens")),
        cache_read_tokens=_int(raw.get("cache_read_input_tokens")),
        cache_write_tokens=write,
        cache_write_1h_tokens=write_1h,
    )


def _openai(raw: dict[str, Any], prompt: str, completion: str) -> NormalizedUsage:
    prompt_details = _dict(raw.get(f"{prompt}_details"))
    cached = _int(prompt_details.get("cached_tokens"))
    if cached is None:
        cached = _int(raw.get("prompt_cache_hit_tokens"))
    return NormalizedUsage(
        input_tokens=_less(_int(raw.get(prompt)), cached),
        output_tokens=_int(raw.get(completion)),
        cache_read_tokens=cached,
        reasoning_tokens=_int(_dict(raw.get(f"{completion}_details")).get("reasoning_tokens")),
        total_tokens=_int(raw.get("total_tokens")),
    )


def normalize_usage(usage: Usage | None, api: str, *, rejected: bool = False) -> NormalizedUsage:
    if rejected:
        return REJECTED
    if usage is None:
        return NormalizedUsage(usage_source="counted")
    if usage.raw:
        if api == "anthropic-messages":
            return _anthropic(usage.raw)
        if api == "openai-responses":
            return _openai(usage.raw, "input_tokens", "output_tokens")
        return _openai(usage.raw, "prompt_tokens", "completion_tokens")
    return NormalizedUsage(
        usage.input, usage.output, usage.cache_read, usage.cache_write, usage_source="counted"
    )
