"""Approval cards: the ask a person answers before a gated call runs.

Derived from Rakazo (Apache-2.0): packages/adapters/src/approvals/approval-ask.ts
"""

import json
import os

from lonora_contracts.agent_runtime import AskChoice, AskEvent, ConnectorTool

from ..engine.tools import ToolArgs
from ..runtime.port import CardSummary
from .checker import redact_review_args
from .gate import AskApproval

MAX_APPROVAL_SUMMARY_LENGTH = 500
MAX_APPROVAL_DETAIL_LENGTH = 4_000
# Runs nobody watches; the owner's own chat, follow-ups and calls are attended.
UNATTENDED_TRIGGERS = frozenset(
    {"routine", "webhook", "agent_message", "spawn", "tickets", "broker_event"}
)
UNATTENDED_EXPIRE_DEFAULT_MS = 30 * 60 * 1000
UNATTENDED_EXPIRE_MIN_MS, UNATTENDED_EXPIRE_MAX_MS = 60_000, 30 * 24 * 3600 * 1000
APPROVAL_ACTIONS = frozenset({"allow", "always", "deny"})


def card_expires(trigger: str) -> bool:
    return trigger in UNATTENDED_TRIGGERS


def unattended_expire_after_ms(raw: str | None = None) -> int:
    value = os.environ.get("UNATTENDED_APPROVAL_EXPIRE_AFTER_MS") if raw is None else raw
    try:
        parsed = int(value or "")
    except ValueError:
        return UNATTENDED_EXPIRE_DEFAULT_MS
    if UNATTENDED_EXPIRE_MIN_MS <= parsed <= UNATTENDED_EXPIRE_MAX_MS:
        return parsed
    return UNATTENDED_EXPIRE_DEFAULT_MS


def _clip(value: str, limit: int) -> str:
    return value if len(value) <= limit else value[: limit - 1] + "…"


def approval_ask(
    execution_id: str,
    effect_id: str,
    tool: ConnectorTool,
    args: ToolArgs,
    decision: AskApproval,
    card: CardSummary | None = None,
) -> AskEvent:
    """The run's secret values are redacted again by the tool host before the card is shown.

    A connector's ``card`` replaces the generic title and argument dump."""
    summary = _clip(f"{tool.label} ({tool.connector})", MAX_APPROVAL_SUMMARY_LENGTH - 8)
    detail = json.dumps(redact_review_args(args), ensure_ascii=False, indent=2, sort_keys=True)
    if card is not None:
        detail = "\n".join(card.lines)
    if decision.review_reason:
        detail = "\n\n".join(part for part in (decision.review_reason, detail) if part)
    actions = [AskChoice(id="allow", label="Allow once")]
    if not decision.once_only:
        actions.append(AskChoice(id="always", label="Always allow this tool"))
    actions.append(AskChoice(id="deny", label="Deny"))
    return AskEvent(
        execution_id=execution_id,
        text=_clip(card.title, MAX_APPROVAL_SUMMARY_LENGTH) if card else f"Allow {summary}?",
        detail=_clip(detail, MAX_APPROVAL_DETAIL_LENGTH) or None,
        actions=actions,
        approval_effect_id=effect_id,
        trade_order=card.order if card else None,
    )
