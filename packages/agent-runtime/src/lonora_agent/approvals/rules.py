"""Approval modes, rules, call classification and taint, ported from Rakazo's action approval.

Derived from Rakazo (Apache-2.0): packages/core/src/runs/action-approval.ts
"""

import json
import logging
import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any, Literal, cast

from lonora_contracts.agent_runtime import ConnectorTool
from lonora_contracts.domain import new_id
from lonora_core.user_error import LonoraError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

log = logging.getLogger(__name__)

ApprovalMode = Literal["never", "auto", "ask"]
Effect = Literal["always_allow", "require_approval", "deny"]
MatchKind = Literal["tool", "connector", "category", "site", "connection_tool"]
Source = Literal["default", "always_allow", "require_approval", "deny", "stale_connection"]
Decision = Literal["allow", "ask", "deny"]


@dataclass(frozen=True)
class AutoReviewPreference:
    enabled: bool
    skip_approvals: bool


# No stored preference reads as auto.
DEFAULT_PREFERENCE = AutoReviewPreference(enabled=True, skip_approvals=False)


def mode_from_preference(preference: AutoReviewPreference) -> ApprovalMode:
    if preference.skip_approvals:
        return "never"
    return "auto" if preference.enabled else "ask"


def preference_from_mode(mode: ApprovalMode) -> AutoReviewPreference:
    return AutoReviewPreference(enabled=mode == "auto", skip_approvals=mode == "never")


@dataclass(frozen=True)
class Rule:
    effect: Effect
    match_kind: MatchKind
    match_value: str


@dataclass(frozen=True)
class Resolved:
    decision: Decision
    source: Source
    matching: tuple[Rule, ...]
    decisive: tuple[Rule, ...]


@dataclass(frozen=True)
class ApprovalAction:
    """One action a call performs; a batch call has several."""

    tool_name: str
    aliases: tuple[str, ...]
    connector: str
    category: str | None
    consequential: bool
    read_only: bool | None
    connection_id: str | None = None
    connection_revision: int | None = None


SPECIFICITY: dict[str, int] = {
    "site": 4,
    "connection_tool": 4,
    "tool": 3,
    "connector": 2,
    "category": 1,
}
CONNECTION_TOOL_PREFIX = "connection-tool:"
# Built-in connectors whose require/allow connector rules cover consequential tools only.
BUILTIN_CONNECTORS = frozenset({"builtin", "trading"})
# Tools of a connector that can call any of its other actions; a block reaches them too.
CODE_TOOLS: frozenset[str] = frozenset()

APPROVAL_EXEMPT_TOOLS = frozenset(
    {
        "computer_observe",
        "computer_act",
        "browser_navigate",
        "browser_snapshot",
        "browser_act",
        "list_files",
        "read_file",
        "read_history",
        "search_history",
        "write_file",
        "shell",
        "open_path",
        "launch_app",
        "remember",
        "request_takeover",
        "request_secret",
        "generate_secret",
        "run_subagent",
        "create_agent",
        "schedule_create",
        "schedule_list",
        "schedule_update",
        "schedule_cancel",
        "list_agents",
    }
)
OUTSIDE_RUN_SAFE_BUILTIN_TOOLS = frozenset(
    {
        "ask_user",
        "attach_file",
        "browser_snapshot",
        "computer_observe",
        "list_files",
        "list_agents",
        "list_secrets",
        "message_user",
        "read_file",
        "read_history",
        "recall_memory",
        "reflect_memory",
        "request_takeover",
        "run_subagent",
        "schedule_list",
        "scratchpad_list",
        "search_history",
        "skill_read",
        "web_fetch",
        "web_search",
    }
)
APPROVAL_REQUIRED_BUILTIN_TOOLS = frozenset(
    {
        "archive_agent",
        "secret_request",
        "forget_secret",
        "forget_memory",
        "delete_shared_memory",
        "skill_delete",
        "add_mcp_server",
        "remove_mcp_server",
        "feedback",
    }
)
EXPLICIT_APPROVAL_BUILTIN_TOOLS: frozenset[str] = frozenset()
MCP_CONTINUATION_TOOL = "resume"

_READ_ONLY_CONNECTOR = re.compile(r"(^|[_-])(get|list|search|find|read)([_-]|$)", re.IGNORECASE)
_MUTATING_CONNECTOR = re.compile(
    r"(^|[_-])(accept|add|approve|archive|assign|buy|cancel|charge|checkout|close|commit|copy"
    r"|create|delete|deploy|disable|enable|execute|forward|grant|invite|link|mark|merge|modify"
    r"|move|patch|pay|post|publish|purchase|put|register|reject|remove|rename|replace|reply"
    r"|reset|revoke|run|schedule|send|set|share|start|stop|submit|subscribe|trigger|unassign"
    r"|unlink|unsubscribe|update|upload|upsert|write)([_-]|$)",
    re.IGNORECASE,
)
_COMPOUND_CONNECTOR_ACTION = re.compile(r"[_-](and|or|then)[_-]", re.IGNORECASE)


def connector_tool_requires_approval(name: str, read_only: bool | None) -> bool:
    """A declared read never relaxes a mutating-looking name."""
    if read_only is False:
        return True
    if _MUTATING_CONNECTOR.search(name) or _COMPOUND_CONNECTOR_ACTION.search(name):
        return True
    return not _READ_ONLY_CONNECTOR.search(name)


def tool_requires_approval(name: str, *, via_connector: bool, read_only: bool | None) -> bool:
    if name in APPROVAL_EXEMPT_TOOLS:
        return False
    if name in EXPLICIT_APPROVAL_BUILTIN_TOOLS or name in APPROVAL_REQUIRED_BUILTIN_TOOLS:
        return True
    return connector_tool_requires_approval(name, read_only) if via_connector else False


def outside_run_tool_requires_approval(trigger: str, name: str) -> bool:
    return trigger in ("webhook", "broker_event") and name not in OUTSIDE_RUN_SAFE_BUILTIN_TOOLS


def _connector_tool_name(tool: ConnectorTool) -> str:
    # MCP tools are offered as mcp__<server>__<tool>; the server's own name is judged.
    return tool.name.rsplit("__", 1)[-1]


def requires_explicit_approval(tool: ConnectorTool) -> bool:
    if tool.connector == "builtin":
        return tool.name in EXPLICIT_APPROVAL_BUILTIN_TOOLS
    return tool.connector not in BUILTIN_CONNECTORS and (
        _connector_tool_name(tool) == MCP_CONTINUATION_TOOL
    )


def unattended_watch(name: str, args: Mapping[str, Any]) -> bool:
    """Creating or changing a command or http watch always needs a person (08 §4.2)."""
    watch = args.get("watch")
    return (
        name in ("schedule_create", "schedule_update")
        and isinstance(watch, Mapping)
        and cast(Mapping[str, Any], watch).get("kind") in ("command", "http")
    )


def tool_allows_standing_approval(name: str) -> bool:
    return name not in EXPLICIT_APPROVAL_BUILTIN_TOOLS and not name.endswith(
        "__" + MCP_CONTINUATION_TOOL
    )


def classify(
    tool: ConnectorTool,
    *,
    read_only: bool | None = None,
    connection_id: str | None = None,
    connection_revision: int | None = None,
) -> ApprovalAction:
    """Built-ins by the ported sets, trading by its own declaration, others by name."""
    if tool.connector == "builtin":
        consequential = tool_requires_approval(tool.name, via_connector=False, read_only=None)
    elif tool.connector == "trading":
        consequential = tool.consequential
    else:
        # The connector's own declaration (MCP: its readOnlyHint) can only tighten the name.
        consequential = tool.consequential or tool_requires_approval(
            _connector_tool_name(tool), via_connector=True, read_only=read_only
        )
    return ApprovalAction(
        tool_name=tool.name,
        aliases=(),
        connector=tool.connector,
        category=tool.category,
        consequential=consequential,
        read_only=read_only,
        connection_id=connection_id,
        connection_revision=connection_revision,
    )


def _connection_tool(value: str) -> dict[str, object] | None:
    if not value.startswith(CONNECTION_TOOL_PREFIX):
        return None
    try:
        identity: object = json.loads(value[len(CONNECTION_TOOL_PREFIX) :])
    except ValueError:
        return None
    return cast(dict[str, object], identity) if isinstance(identity, dict) else None


def _stale(rule: Rule, action: ApprovalAction) -> bool:
    identity = _connection_tool(rule.match_value) or {}
    return (
        rule.match_kind == "connection_tool"
        and rule.effect == "always_allow"
        and identity.get("connection_revision") != action.connection_revision
    )


def rule_matches(rule: Rule, action: ApprovalAction, site: str | None = None) -> bool:
    value = rule.match_value.lower()
    if rule.effect == "deny" and rule.match_kind != "site" and action.tool_name in CODE_TOOLS:
        return True
    if rule.match_kind == "tool":
        return value in {name.lower() for name in (action.tool_name, *action.aliases)}
    if rule.match_kind == "connector":
        if action.connector.lower() != value:
            return False
        # UNRESOLVED(05#1): on a built-in connector, require/allow cover consequential tools.
        return (
            action.connector not in BUILTIN_CONNECTORS
            or rule.effect == "deny"
            or action.consequential
        )
    if rule.match_kind == "category":
        return action.category is not None and action.category.lower() == value
    if rule.match_kind == "site":
        return site is not None and site.lower() == value
    identity = _connection_tool(rule.match_value)
    return (
        identity is not None
        and action.connection_id is not None
        and identity.get("connection_id") == action.connection_id
        and identity.get("tool") == action.tool_name
    )


def resolve(rules: Sequence[Rule], action: ApprovalAction, site: str | None = None) -> Resolved:
    matching = tuple(
        rule
        for rule in rules
        if rule_matches(rule, action, site)
        and not (
            action.connection_id is not None
            and rule.effect == "always_allow"
            and rule.match_kind != "connection_tool"
        )
    )
    if not matching:
        return Resolved("allow", "default", (), ())
    denies = tuple(rule for rule in matching if rule.effect == "deny")
    if denies:
        top = max(SPECIFICITY[rule.match_kind] for rule in denies)
        decisive = tuple(rule for rule in denies if SPECIFICITY[rule.match_kind] == top)
        return Resolved("deny", "deny", matching, decisive)
    stale = tuple(rule for rule in matching if _stale(rule, action))
    if stale:
        return Resolved("ask", "stale_connection", matching, stale)
    top = max(SPECIFICITY[rule.match_kind] for rule in matching)
    decisive = tuple(rule for rule in matching if SPECIFICITY[rule.match_kind] == top)
    required = tuple(rule for rule in decisive if rule.effect == "require_approval")
    if required:
        return Resolved("ask", "require_approval", matching, required)
    return Resolved("allow", "always_allow", matching, ())


def resolve_actions(
    rules: Sequence[Rule], actions: Sequence[ApprovalAction], site: str | None = None
) -> Resolved:
    """The strictest action decides; a batch is allowed by rule only when every action is."""
    parts = [resolve(rules, action, site) for action in actions]
    matching = tuple(dict.fromkeys(rule for part in parts for rule in part.matching))
    for strictest in (
        next((part for part in parts if part.decision == "deny"), None),
        next((part for part in parts if part.source == "stale_connection"), None),
        next((part for part in parts if part.decision == "ask"), None),
    ):
        if strictest is not None:
            return replace(strictest, matching=matching)
    all_allowed = bool(parts) and all(part.source == "always_allow" for part in parts)
    return Resolved("allow", "always_allow" if all_allowed else "default", matching, ())


def rules_for_mode(rules: Sequence[Rule], mode: ApprovalMode) -> list[Rule]:
    return [rule for rule in rules if mode != "never" or rule.effect == "deny"]


def target_key(rule: Rule) -> str:
    return f"{rule.match_kind}:{rule.match_value.lower()}"


# Taint: any result except the agent's own state is outside content.
OWN_STATE_RESULT_TOOLS = frozenset(
    {
        "ask_user",
        "attach_file",
        "call_user",
        "end_call",
        "feedback",
        "generate_secret",
        "list_agents",
        "list_secrets",
        "message_user",
        "read_history",
        "recall_memory",
        "reflect_memory",
        "remember",
        "render_plot",
        "request_secret",
        "save_memory",
        "delete_shared_memory",
        "schedule_cancel",
        "schedule_create",
        "schedule_list",
        "schedule_update",
        "scratchpad_add",
        "scratchpad_complete",
        "scratchpad_list",
        "scratchpad_remove",
        "scratchpad_update",
        "search_history",
        "skill_create",
        "skill_delete",
        "skill_read",
        "skill_update",
        "update_preferences",
        "write_file",
        "trade_record_history",
        "trade_record_read",
        "list_accounts",
        "market_position_size",
        "chart_list",
        "save_page",
        "connect_app",
    }
)
SITE_SENDING_TOOLS = frozenset({"web_fetch", "browser_navigate", "open_path"})
MAX_FETCH_URL_LENGTH = 2048
# Broker and market-watch payloads are third-party data from the first turn (05 §4.3 (a)).
MARKET_WATCH_NONCE_PREFIX = "market-watch:"
# A page's ask sends text the page's code chose, which may embed third-party data (05 §4.3 (d)).
PAGE_ASK_NONCE_PREFIX = "page-ask:"


def tool_result_taints_run(name: str) -> bool:
    return name not in OWN_STATE_RESULT_TOOLS


def run_starts_tainted(trigger: str, client_nonce: str | None) -> bool:
    return trigger == "broker_event" or (client_nonce or "").startswith(
        (MARKET_WATCH_NONCE_PREFIX, PAGE_ASK_NONCE_PREFIX)
    )


@dataclass
class RunTaint:
    marked: bool = False
    attempt_number: int = 1
    outside_steering: bool = False

    def tainted(self) -> bool:
        return self.marked or self.attempt_number > 1 or self.outside_steering


def connector_read_requires_approval(*, tainted: bool, connector_trusted: bool) -> bool:
    return tainted and not connector_trusted


MEMORY_WRITE_TOOLS = frozenset({"remember", "save_memory"})
SKILL_WRITE_TOOLS = frozenset({"skill_create", "skill_update"})


def argument_given(value: object) -> bool:
    """Providers send omitted optional fields as null or blank; only anything else counts."""
    if value is None:
        return False
    return not isinstance(value, str) or bool(value.strip())


def _text_edits_given(value: object) -> bool:
    if isinstance(value, list):
        return len(cast(list[object], value)) > 0
    return argument_given(value)


def writes_routine_prompt(args: dict[str, Any]) -> bool:
    return argument_given(args.get("prompt")) or _text_edits_given(args.get("promptEdits"))


async def saved_context_write_needs_review(
    name: str, tainted: Callable[[], Awaitable[bool]]
) -> bool:
    """A memory or skill save outlives the run, so after outside content the checker sees it."""
    return (name in MEMORY_WRITE_TOOLS or name in SKILL_WRITE_TOOLS) and await tainted()


LastingWrite = Literal["memory", "routine", "instructions"]


def lasting_write_kind(
    name: str,
    args: dict[str, Any],
    *,
    new_site: bool = False,
    saved_context_write: bool = False,
    own_computer_action: bool = False,
) -> LastingWrite | None:
    if new_site or own_computer_action:
        return None
    if saved_context_write:
        return "memory"
    if name in ("schedule_create", "create_child_routine"):
        return "routine"
    if name == "schedule_update" and (
        writes_routine_prompt(args) or argument_given(args.get("on"))
    ):
        return "routine"
    # A blank value leaves the instructions as they are, and a paged read only returns settings.
    if (
        name == "update_agent"
        and argument_given(args.get("instructions"))
        and not argument_given(args.get("instructions_offset", args.get("instructionsOffset")))
    ):
        return "instructions"
    return None


def site_always_allowed(rules: Sequence[Rule], site: str) -> bool:
    return any(
        rule.effect == "always_allow"
        and rule.match_kind == "site"
        and rule.match_value.lower() == site.lower()
        for rule in rules
    )


def outbound_site_gate(
    *, site: str, trusted: bool, rules: Sequence[Rule]
) -> Literal["allow", "new"]:
    return "allow" if trusted or site_always_allowed(rules, site) else "new"


# Persistence: the user's settings apply unless a shared space customized its own.


@dataclass(frozen=True)
class ApprovalTarget:
    scope: Literal["user", "space"]
    user_id: str | None
    space_id: str | None


async def effective_target(session: AsyncSession, *, user_id: str, space_id: str) -> ApprovalTarget:
    customized = await session.scalar(
        text("""SELECT kind = 'shared' AND approval_auto IS NOT NULL FROM ln_spaces
            WHERE id = :space"""),
        {"space": space_id},
    )
    if customized:
        return ApprovalTarget("space", None, space_id)
    return ApprovalTarget("user", user_id, None)


async def load_preference(session: AsyncSession, target: ApprovalTarget) -> AutoReviewPreference:
    if target.scope == "space":
        row = (
            await session.execute(
                text("SELECT approval_auto, approval_never FROM ln_spaces WHERE id = :space"),
                {"space": target.space_id},
            )
        ).one_or_none()
        if row is None or row.approval_auto is None:
            return DEFAULT_PREFERENCE
        return AutoReviewPreference(bool(row.approval_auto), bool(row.approval_never))
    row = (
        await session.execute(
            text("""SELECT enabled, skip_approvals FROM ln_action_auto_review_prefs
                WHERE scope = 'user' AND user_id = :user"""),
            {"user": target.user_id},
        )
    ).one_or_none()
    return DEFAULT_PREFERENCE if row is None else AutoReviewPreference(*row)


def _scope_filter(target: ApprovalTarget) -> tuple[str, dict[str, Any]]:
    if target.scope == "space":
        return "scope = 'space' AND space_id = :scope_id", {"scope_id": target.space_id}
    return "scope = 'user' AND user_id = :scope_id", {"scope_id": target.user_id}


async def effective_rules(session: AsyncSession, target: ApprovalTarget) -> list[Rule]:
    where, values = _scope_filter(target)
    rows = await session.execute(
        text(f"SELECT effect, match_kind, match_value FROM ln_action_approval_rules WHERE {where}"),
        values,
    )
    return [Rule(row.effect, row.match_kind, row.match_value) for row in rows]


def _require_target(target: ApprovalTarget, expected: ApprovalTarget | None) -> None:
    if expected is not None and expected != target:
        raise LonoraError("approval_target_changed", 409)


async def save_rule(
    session: AsyncSession,
    target: ApprovalTarget,
    rule: Rule,
    *,
    created_by: str,
    expected_target: ApprovalTarget | None = None,
) -> None:
    """One rule per target and scope: a new effect replaces the old one."""
    _require_target(target, expected_target)
    if (
        rule.effect == "always_allow"
        and rule.match_kind == "tool"
        and not tool_allows_standing_approval(rule.match_value)
    ):
        raise LonoraError("approval_rule_not_allowed", 422)
    scope_id = target.space_id if target.scope == "space" else target.user_id
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"approval-rule:{scope_id}:{target_key(rule)}"},
    )
    await session.execute(
        text("""INSERT INTO ln_action_approval_rules
                (id, scope, user_id, space_id, effect, match_kind, match_value, created_by)
            VALUES (:id, :scope, :user_id, :space_id, :effect, :kind, :value, :created_by)
            ON CONFLICT (scope, coalesce(user_id, space_id), match_kind, lower(match_value))
            DO UPDATE SET effect = EXCLUDED.effect, match_value = EXCLUDED.match_value,
                created_by = EXCLUDED.created_by, created_at = now()"""),
        dict(
            id=new_id(),
            scope=target.scope,
            user_id=target.user_id,
            space_id=target.space_id,
            effect=rule.effect,
            kind=rule.match_kind,
            value=rule.match_value,
            created_by=created_by,
        ),
    )
    log.info(
        "approval.policy.changed scope=%s rule=%s effect=%s",
        target.scope,
        target_key(rule),
        rule.effect,
    )


async def remove_rule(
    session: AsyncSession,
    target: ApprovalTarget,
    rule_id: str,
    *,
    expected_target: ApprovalTarget | None = None,
) -> None:
    _require_target(target, expected_target)
    where, values = _scope_filter(target)
    removed = await session.scalar(
        text(f"DELETE FROM ln_action_approval_rules WHERE id = :id AND {where} RETURNING id"),
        {"id": rule_id, **values},
    )
    if removed is None:
        raise LonoraError("approval_rule_not_found", 404)
    log.info("approval.policy.changed scope=%s removed=%s", target.scope, rule_id)
