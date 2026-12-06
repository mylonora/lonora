"""Plan one tool call's approval: deny, allow, ask a person, or let the checker judge.

Derived from Rakazo (Apache-2.0): packages/core/src/runs/action-approval.ts
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from lonora_contracts.agent_messages import TextContent
from lonora_contracts.agent_runtime import ConnectorTool

from ..engine.tools import AgentToolResult, ToolArgs
from ..prompts.runtime_prompt import DENIED_BY_RULE, DENIED_IN_NEVER_MODE
from .checker import ApprovalChecker, AutoReviewRequest, redact_review_args
from .effects import ApprovalSource
from .rules import (
    SITE_SENDING_TOOLS,
    ApprovalMode,
    Resolved,
    Rule,
    RunTaint,
    classify,
    lasting_write_kind,
    outbound_site_gate,
    outside_run_tool_requires_approval,
    requires_explicit_approval,
    resolve_actions,
    rules_for_mode,
    tool_allows_standing_approval,
    unattended_watch,
)
from .sites import SiteTrust, site_host, site_of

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


@dataclass(frozen=True)
class AskApproval:
    """The gate's plan `ask`: the ledger records the effect, then shows its card."""

    once_only: bool
    review_reason: str | None = None


@dataclass
class RunApproval:
    """What the gate needs to know about one run, loaded when the run is claimed."""

    mode: ApprovalMode
    rules: Sequence[Rule]
    trigger: str
    taint: RunTaint
    user_task: str = ""
    agent_description: str = ""
    secrets: Sequence[str] = ()
    checker: ApprovalChecker | None = None
    sites: SiteTrust = SiteTrust()


def new_site(approval: RunApproval, tool: ConnectorTool, args: ToolArgs) -> bool:
    """A site-sending call to a site the run has no reason to trust (05 §5)."""
    if tool.connector != "builtin" or tool.name not in SITE_SENDING_TOOLS:
        return False
    url = site_of(tool.name, args)
    host = None if url is None else site_host(url)
    if url is None or host is None:
        return False
    trusted = approval.sites.trusts(url)
    return outbound_site_gate(site=host, trusted=trusted, rules=approval.rules) == "new"


GateDecision = ApprovalSource | AgentToolResult | AskApproval


def _deny(message: str) -> AgentToolResult:
    body = {"error": "approval_denied", "message": message}
    return AgentToolResult([TextContent(text=json.dumps(body))], is_error=True)


async def gate_tool_call(
    approval: RunApproval, tool: ConnectorTool, args: ToolArgs
) -> GateDecision:
    """Port of gateToolCall for one action; sites, batches and routine flags join with 7.x/6.x."""
    action = classify(tool)
    # A change to the agent's own instructions is a lasting write held for the user (06 §8.2).
    consequential = (
        action.consequential
        or outside_run_tool_requires_approval(approval.trigger, tool.name)
        or (
            tool.connector == "builtin"
            and lasting_write_kind(tool.name, dict(args)) == "instructions"
        )
    )
    resolved = resolve_actions(rules_for_mode(approval.rules, approval.mode), [action])
    mandatory = requires_explicit_approval(tool) or (
        tool.connector == "builtin" and unattended_watch(tool.name, args)
    )
    new_destination = new_site(approval, tool, args)
    plan = plan_action_gate(
        resolved=resolved,
        mode=approval.mode,
        consequential=consequential,
        checker_configured=approval.mode == "auto"
        and approval.checker is not None
        and not mandatory,
        mandatory=mandatory,
        steerable=approval.taint.tainted() and consequential,
        new_destination=new_destination,
    )
    once_only = mandatory or not tool_allows_standing_approval(tool.name)
    if plan == "deny":
        return _deny(DENIED_BY_RULE if resolved.decision == "deny" else DENIED_IN_NEVER_MODE)
    if plan == "allow":
        return "rule" if resolved.source == "always_allow" else "mode"
    if plan == "ask" or approval.checker is None:
        return AskApproval(once_only)
    verdict = await approval.checker.review(
        AutoReviewRequest(
            tool_name=tool.name,
            connector_kind=tool.connector,
            args=redact_review_args(args, approval.secrets),
            user_task=approval.user_task,
            agent_description=approval.agent_description,
            matching_rules=resolved.matching,
            new_site=new_destination,
        )
    )
    if apply_judge_decision(verdict.decision, consequential) == "allow":
        return "checker"
    return AskApproval(once_only, verdict.reason)
