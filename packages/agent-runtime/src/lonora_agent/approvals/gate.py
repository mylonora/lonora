"""Plan one tool call's approval: deny, allow, ask a person, or let the checker judge.

Derived from Rakazo (Apache-2.0): packages/core/src/runs/action-approval.ts
"""

from typing import Literal

from .rules import ApprovalMode, Resolved

GatePlan = Literal["deny", "allow", "judge", "ask"]


def plan_action_gate(
    *,
    resolved: Resolved,
    mode: ApprovalMode,
    consequential: bool,
    checker_configured: bool,
    mandatory: bool = False,
    steerable: bool = False,
    review_only: bool = False,
    new_destination: bool = False,
    purchase: bool = False,
) -> GatePlan:
    """No trading tool is mandatory: trading follows the user's own mode and rules (OD-2)."""
    if resolved.decision == "deny":
        return "deny"
    if mode == "never":
        return "deny" if steerable or resolved.source == "stale_connection" else "allow"
    if purchase or mandatory:
        return "ask"
    if resolved.decision == "ask":
        return "ask"
    review: GatePlan = "judge" if mode == "auto" and checker_configured else "ask"
    if new_destination:
        return review
    if resolved.source == "always_allow":
        return "allow"
    if consequential:
        return review
    return "judge" if review_only and review == "judge" else "allow"


def apply_judge_decision(
    decision: Literal["pass", "ask", "error"], consequential: bool
) -> Literal["allow", "ask"]:
    if decision == "pass":
        return "allow"
    if decision == "ask":
        return "ask"
    return "ask" if consequential else "allow"
