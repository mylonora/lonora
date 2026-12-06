# Derived from Rakazo (Apache-2.0): packages/adapters/src/approvals/auto-review.ts
"""The model that decides whether an action in Auto mode runs without asking (05 §7)."""

import asyncio
import json
import os
import re
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal, Protocol, cast

from lonora_contracts.agent_errors import AccountModelError, ModelError

from ..prompts.approval_checker_prompt import (
    auto_review_instructions,
    build_auto_review_prompt,
    truncate_review_text,
)
from ..prompts.prompt_data import prompt_json
from .rules import Rule

REVIEW_TIMEOUT_DEFAULT_MS = 10_000
REVIEW_TIMEOUT_MIN_MS, REVIEW_TIMEOUT_MAX_MS = 200, 30_000
MAX_REVIEW_ARGS_CHARS = 8_000
MAX_REASON_CHARS = 160
TOO_LONG_TO_REVIEW = "Too long to review."
UNREADABLE_OUTPUT = "Checker returned unreadable output."
SENSITIVE_REVIEW_ARG_KEY = re.compile(
    r"password|secret|token|api[_-]?key|authorization|cookie|credential", re.IGNORECASE
)
REDACTED = "[redacted]"

VerdictDecision = Literal["pass", "ask", "error"]
# (system, user) -> the model's text. The caller's metered model call; a refused
# reservation raises BillingHold, which the checker lets through (05 §7.4).
Complete = Callable[[str, str], Awaitable[str]]


@dataclass(frozen=True)
class AutoReviewRequest:
    tool_name: str
    connector_kind: str
    args: dict[str, Any]  # already redacted
    user_task: str
    owner_messages: Sequence[str] = ()  # oldest first, excluding user_task
    outside_only_targets: Sequence[str] = ()
    agent_description: str = ""
    matching_rules: Sequence[Rule] = field(default_factory=tuple)
    new_site: bool = False
    saved_context_write: bool = False
    own_computer_action: bool = False


@dataclass(frozen=True)
class Verdict:
    decision: VerdictDecision
    reason: str
    model: str | None


class ApprovalChecker(Protocol):
    async def review(self, request: AutoReviewRequest) -> Verdict: ...


def review_timeout_s(env: dict[str, str] | None = None) -> float:
    raw = (os.environ if env is None else env).get("LONORA_AUTO_REVIEW_TIMEOUT_MS", "").strip()
    try:
        value = float(raw)
    except ValueError:
        return REVIEW_TIMEOUT_DEFAULT_MS / 1000
    if not REVIEW_TIMEOUT_MIN_MS <= value <= REVIEW_TIMEOUT_MAX_MS:
        return REVIEW_TIMEOUT_DEFAULT_MS / 1000
    return int(value) / 1000


def review_args_too_long(request: AutoReviewRequest) -> bool:
    """A cut would hide later actions in a batch call, so these always ask."""
    return not request.new_site and len(prompt_json(request.args)) > MAX_REVIEW_ARGS_CHARS


def sanitize_reason(reason: str) -> str:
    cleaned = " ".join(reason.replace("—", "-").replace("–", "-").split())
    return truncate_review_text(cleaned, MAX_REASON_CHARS)


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [key for key, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("repeated key")
    return dict(pairs)


def parse_verdict(text: str, model: str | None = None) -> Verdict | None:
    """Only a whole reply that is one JSON object counts; a code fence, prose or a repeated
    key makes it unreadable, so nothing but a clean verdict can pass an action."""
    try:
        parsed: object = json.loads(text.strip(), object_pairs_hook=_unique_object)
    except ValueError:
        return None
    if not isinstance(parsed, dict):
        return None
    verdict = cast(dict[str, Any], parsed)
    decision = verdict.get("decision")
    if decision not in ("pass", "ask"):
        return None
    reason = verdict.get("reason")
    return Verdict(decision, sanitize_reason(reason) if isinstance(reason, str) else "", model)


def _redacted_ranges(value: str, secrets: Sequence[str]) -> list[tuple[int, int]]:
    spans = sorted(
        (start, start + len(secret))
        for secret in secrets
        for start in (match.start() for match in re.finditer(f"(?={re.escape(secret)})", value))
    )
    merged: list[tuple[int, int]] = []
    for start, end in spans:
        if merged and start < merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def redact_secrets(value: str, secrets: Sequence[str]) -> str:
    pieces: list[str] = []
    offset = 0
    for start, end in _redacted_ranges(value, secrets):
        pieces += [value[offset:start], REDACTED]
        offset = end
    return "".join(pieces) + value[offset:]


def _redact_nested(value: Any, secrets: Sequence[str]) -> Any:
    if isinstance(value, str):
        return redact_secrets(value, secrets)
    if isinstance(value, list):
        return [_redact_nested(item, secrets) for item in cast(list[Any], value)]
    if isinstance(value, dict):
        return {
            redact_secrets(key, secrets): REDACTED
            if SENSITIVE_REVIEW_ARG_KEY.search(key)
            else _redact_nested(item, secrets)
            for key, item in cast(dict[str, Any], value).items()
        }
    return value


def redact_review_args(args: dict[str, Any], secrets: Iterable[str] = ()) -> dict[str, Any]:
    """What the checker may see: credential-named fields and the run's secret values hidden."""
    values = [secret for secret in dict.fromkeys(secrets) if secret]
    redacted: dict[str, Any] = {}
    for key, value in args.items():
        shown = redact_secrets(key, values)
        if SENSITIVE_REVIEW_ARG_KEY.search(key):
            redacted[shown] = REDACTED
            continue
        try:
            plain = json.loads(json.dumps(value, allow_nan=False))
        except (TypeError, ValueError):
            redacted[shown] = "[unserializable]"
            continue
        redacted[shown] = _redact_nested(plain, values)
    return redacted


class LlmApprovalChecker:
    """Asks the model in billing config roles.approval (07), through the caller's metered call
    (operation_kind='review', OWNER DECISION D.2). A refused reservation raises BillingHold:
    it is never turned into a verdict, so the gate never reads "could not pay" as ask or pass."""

    def __init__(self, complete: Complete, model: str | None) -> None:
        self._complete = complete
        self.model = model

    async def review(self, request: AutoReviewRequest) -> Verdict:
        if review_args_too_long(request):
            return Verdict("ask", TOO_LONG_TO_REVIEW, None)
        system = auto_review_instructions(datetime.now(UTC))
        user = build_auto_review_prompt(request)
        for _ in range(2):  # an unreadable verdict gets one more try
            try:
                text = await asyncio.wait_for(
                    self._complete(system, user), timeout=review_timeout_s()
                )
            except AccountModelError:
                raise
            except (TimeoutError, ModelError) as error:
                return Verdict("error", f"Checker failed: {error.__class__.__name__}", self.model)
            verdict = parse_verdict(text, self.model)
            if verdict:
                return verdict
        return Verdict("error", UNREADABLE_OUTPUT, self.model)
