"""Approval modes, rule resolution, classification and the gate table (05 §14 A-1 to A-5)."""

from dataclasses import dataclass, replace

import pytest
from lonora_agent.approvals.gate import GatePlan, apply_judge_decision, plan_action_gate
from lonora_agent.approvals.rules import (
    DEFAULT_PREFERENCE,
    ApprovalAction,
    ApprovalMode,
    AutoReviewPreference,
    Resolved,
    Rule,
    classify,
    connector_tool_requires_approval,
    lasting_write_kind,
    mode_from_preference,
    outside_run_tool_requires_approval,
    preference_from_mode,
    resolve,
    resolve_actions,
    rules_for_mode,
    run_starts_tainted,
)
from lonora_contracts.agent_runtime import ConnectorTool


def tool(name: str, connector: str, *, consequential: bool, category: str = "trading"):
    return ConnectorTool(
        name=name,
        description=name,
        parameters={"type": "object"},
        label=name,
        execution_mode="sequential",
        connector=connector,
        category=category,
        consequential=consequential,
        mutates_money=consequential,
    )


TRADE_EXECUTE = classify(tool("trade_execute", "trading", consequential=True))
MARKET_QUOTE = classify(tool("market_quote", "trading", consequential=False))


def test_modes_round_trip_and_missing_row_reads_auto() -> None:
    assert mode_from_preference(DEFAULT_PREFERENCE) == "auto"
    for mode in ("never", "auto", "ask"):
        assert mode_from_preference(preference_from_mode(mode)) == mode
    assert preference_from_mode("never") == AutoReviewPreference(False, True)
    assert preference_from_mode("ask") == AutoReviewPreference(False, False)


ALLOW_DEFAULT = Resolved("allow", "default", (), ())
ALLOW_ALWAYS = Resolved("allow", "always_allow", (), ())
ASK_REQUIRED = Resolved("ask", "require_approval", (), ())
ASK_STALE = Resolved("ask", "stale_connection", (), ())
DENY = Resolved("deny", "deny", (), ())


@dataclass(frozen=True)
class Case:
    row: int
    resolved: Resolved
    mode: ApprovalMode
    plan: GatePlan
    mandatory: bool = False
    new_destination: bool = False
    consequential: bool = False
    review_only: bool = False
    checker: bool = True
    steerable: bool = False


GATE_TABLE = [
    Case(1, DENY, "never", "deny"),
    Case(1, DENY, "auto", "deny", True, True, True, True),
    Case(2, ASK_STALE, "never", "deny", consequential=True),
    Case(3, ALLOW_DEFAULT, "never", "deny", checker=False, steerable=True),
    Case(4, ALLOW_DEFAULT, "never", "allow", True, True, True, True),
    Case(4, ASK_REQUIRED, "never", "allow", consequential=True),
    Case(5, ALLOW_ALWAYS, "auto", "ask", mandatory=True),
    Case(5, ALLOW_DEFAULT, "ask", "ask", mandatory=True, checker=False),
    Case(6, ASK_REQUIRED, "auto", "ask", consequential=True),
    Case(6, ASK_STALE, "ask", "ask", consequential=True, checker=False),
    Case(7, ALLOW_ALWAYS, "auto", "judge", new_destination=True),
    Case(8, ALLOW_DEFAULT, "auto", "ask", new_destination=True, checker=False),
    Case(8, ALLOW_ALWAYS, "ask", "ask", new_destination=True),
    Case(9, ALLOW_ALWAYS, "auto", "allow", consequential=True),
    Case(9, ALLOW_ALWAYS, "ask", "allow", consequential=True, checker=False),
    Case(10, ALLOW_DEFAULT, "auto", "judge", consequential=True),
    Case(11, ALLOW_DEFAULT, "auto", "ask", consequential=True, checker=False),
    Case(11, ALLOW_DEFAULT, "ask", "ask", consequential=True),
    Case(12, ALLOW_DEFAULT, "auto", "judge", review_only=True),
    Case(13, ALLOW_DEFAULT, "ask", "allow", review_only=True),
    Case(13, ALLOW_DEFAULT, "auto", "allow"),
    Case(13, ALLOW_DEFAULT, "auto", "allow", review_only=True, checker=False),
]


@pytest.mark.parametrize("case", GATE_TABLE)
def test_gate_table(case: Case) -> None:
    plan = plan_action_gate(
        resolved=case.resolved,
        mode=case.mode,
        mandatory=case.mandatory,
        new_destination=case.new_destination,
        consequential=case.consequential,
        review_only=case.review_only,
        checker_configured=case.checker,
        steerable=case.steerable,
    )
    assert plan == case.plan, f"row {case.row}"


def test_judge_decision() -> None:
    assert apply_judge_decision("pass", True) == "allow"
    assert apply_judge_decision("ask", False) == "ask"
    assert apply_judge_decision("error", True) == "ask"
    assert apply_judge_decision("error", False) == "allow"


def mcp_action(name: str) -> ApprovalAction:
    return classify(tool(name, "github", consequential=False, category="code"))


def test_rule_resolution() -> None:
    action = mcp_action("mcp__github__create_issue")
    assert resolve([], action).source == "default"
    # Deny beats a narrower allow.
    assert (
        resolve(
            [Rule("always_allow", "tool", action.tool_name), Rule("deny", "category", "code")],
            action,
        ).decision
        == "deny"
    )
    # The most specific match decides: tool beats connector beats category.
    tool_allow = Rule("always_allow", "tool", action.tool_name)
    connector_ask = Rule("require_approval", "connector", "github")
    category_allow = Rule("always_allow", "category", "code")
    assert resolve([tool_allow, connector_ask], action).source == "always_allow"
    assert resolve([connector_ask, category_allow], action).source == "require_approval"
    # A site rule outranks a tool rule.
    site_ask = Rule("require_approval", "site", "example.com")
    assert resolve([tool_allow, site_ask], action, "example.com").source == "require_approval"
    # At the top specificity, require beats allow.
    tie = [Rule("always_allow", "tool", action.tool_name), Rule("require_approval", "tool", "X")]
    renamed = replace(action, aliases=("x",))
    assert resolve(tie, renamed).source == "require_approval"
    # An allow for an older revision of a connection asks.
    connected = replace(action, connection_id="c1", connection_revision=2)
    stale = Rule(
        "always_allow",
        "connection_tool",
        'connection-tool:{"connection_id":"c1","tool":"mcp__github__create_issue",'
        '"connection_revision":1}',
    )
    assert resolve([stale], connected).source == "stale_connection"
    fresh = Rule("always_allow", "connection_tool", stale.match_value.replace(":1}", ":2}"))
    assert resolve([fresh], connected).source == "always_allow"
    # A batch is as strict as its strictest action.
    read = mcp_action("mcp__github__list_issues")
    batch = resolve_actions([Rule("deny", "tool", read.tool_name)], [action, read])
    assert batch.decision == "deny"
    # One allowed action never carries the rest of a batch.
    allowed = resolve_actions([Rule("always_allow", "tool", read.tool_name)], [action, read])
    assert allowed.source == "default"
    # Only the most specific block is decisive.
    blocks = [Rule("deny", "connector", "github"), Rule("deny", "tool", action.tool_name)]
    assert resolve(blocks, action).decisive == (blocks[1],)
    # Never mode keeps only deny rules.
    assert rules_for_mode([tool_allow, Rule("deny", "tool", "x")], "never") == [
        Rule("deny", "tool", "x")
    ]


def test_builtin_connector_rules() -> None:
    require = [Rule("require_approval", "connector", "trading")]
    assert resolve(require, TRADE_EXECUTE).decision == "ask"
    assert resolve(require, MARKET_QUOTE).decision == "allow"
    assert resolve([Rule("deny", "connector", "trading")], MARKET_QUOTE).decision == "deny"


def test_classification() -> None:
    assert TRADE_EXECUTE.consequential and not MARKET_QUOTE.consequential
    assert classify(tool("forget_memory", "builtin", consequential=True)).consequential
    assert not classify(tool("web_search", "builtin", consequential=False)).consequential
    assert mcp_action("mcp__github__create_issue").consequential
    assert not mcp_action("mcp__github__list_issues").consequential
    # A mutating word or an unknown verb needs approval; a declared read never relaxes one.
    assert connector_tool_requires_approval("get_and_delete", None)
    assert connector_tool_requires_approval("frobnicate", None)
    assert connector_tool_requires_approval("delete_item", True)
    assert connector_tool_requires_approval("list_items", False)
    assert outside_run_tool_requires_approval("webhook", "forget_memory")
    assert not outside_run_tool_requires_approval("webhook", "web_search")
    assert not outside_run_tool_requires_approval("user", "forget_memory")


def test_broker_and_market_runs_start_tainted() -> None:
    assert run_starts_tainted("broker_event", None)
    assert run_starts_tainted("routine", "market-watch:r1")
    assert run_starts_tainted("user", "page-ask:p1:n1")
    assert not run_starts_tainted("routine", None)
    assert not run_starts_tainted("agent_message", "chat-1")


def test_lasting_writes() -> None:
    assert lasting_write_kind("save_memory", {}, saved_context_write=True) == "memory"
    assert lasting_write_kind("save_memory", {}, saved_context_write=True, new_site=True) is None
    assert lasting_write_kind("schedule_create", {}) == "routine"
    # Blank or omitted arguments change nothing that lasts.
    assert lasting_write_kind("schedule_update", {"prompt": " ", "on": None}) is None
    assert lasting_write_kind("schedule_update", {"promptEdits": [{"find": "a"}]}) == "routine"
    assert lasting_write_kind("update_agent", {"instructions": "Be brief."}) == "instructions"
    assert (
        lasting_write_kind("update_agent", {"instructions": "x", "instructions_offset": 2}) is None
    )
