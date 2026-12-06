# Derived from Rakazo (Apache-2.0): packages/adapters/src/runs/assembly/prompt-version.ts
"""A short hash of every fixed prompt text, stored on each run (04 §5.6)."""

import hashlib
from functools import cache
from typing import get_args

from . import (
    approval_continuation_prompt,
    automated_prompt,
    computer_prompt,
    current_time_prompt,
    memory_prompt,
    reply_prompt,
    runtime_prompt,
    skills_prompt,
    turn_prompt,
)
from .prompt_data import prompt_json
from .run_instructions_prompt import Trigger, TurnInstructionContext
from .system_prompt import build, fallback_system_prompt

ALL_BUILTINS = frozenset(
    {
        "ask_user", "connect_app", "request_takeover", "request_secret", "generate_secret",
        "list_secrets", "secret_request", "forget_secret", "browser_navigate", "browser_snapshot",
        "browser_act", "shell", "web_search", "web_fetch", "search_history", "read_history",
        "remember", "create_agent", "update_agent", "list_agents", "run_subagent",
        "archive_agent", "skill_read", "render_plot", "save_page", "add_mcp_server",
        "scratchpad_add", "scratchpad_update", "scratchpad_complete", "schedule_create",
        "message_user",
    }
)  # fmt: skip


def prompt_version_of(parts: object) -> str:
    return hashlib.sha256(prompt_json(parts).encode()).hexdigest()[:12]


def _texts(module: object) -> dict[str, str]:
    return {
        name: value
        for name, value in sorted(vars(module).items())
        if name.isupper() and isinstance(value, str)
    }


def _sample(trigger: Trigger, builtins: frozenset[str]) -> str:
    return build(
        TurnInstructionContext(
            trigger=trigger,
            agent_name="Agent",
            agent_description="Description",
            agent_instructions="Instructions",
            offered_builtins=builtins,
            history_retrieval_enabled=True,
            history_my_chats=True,
            computer_instruction=computer_prompt.COMPUTER_USE_INSTRUCTION,
            page_browser_allowed=True,
            workspace_instruction=computer_prompt.PRIVATE_WORKSPACE_INSTRUCTION,
            offered_fleet_tools=frozenset({"create_group", "update_group", "create_child_routine"}),
            approval_fleet_tools=frozenset({"create_child_routine"}),
            skills_line="Skills",
            reply_guidance=reply_prompt.run_reply_guidance(trigger, "chat"),
            current_turn_data_in_prompt=trigger in ("user", "follow_up"),
            has_historical_context=True,
            follow_ups_offered=True,
            background_helpers_allowed=True,
        )
    )


def parts() -> dict[str, object]:
    from ..agents.tool_definitions import UPDATE_AGENT
    from ..memory import tool_definitions as memory_tools
    from ..skills.builtin import builtin_skills
    from ..skills.library import catalog_entries
    from ..skills.tool_definitions import SKILL_TOOLS
    from ..tools.builtin.trading import trading_tools

    triggers: tuple[Trigger, ...] = get_args(Trigger)
    without_message_user = ALL_BUILTINS - {"message_user"}
    return {
        "system": [_sample(t, ALL_BUILTINS) for t in triggers],
        "system_without_message_user": [_sample(t, without_message_user) for t in triggers],
        "approval": approval_continuation_prompt.approval_continuation([("tool", {"a": 1})]),
        "fallback": [fallback_system_prompt(True), fallback_system_prompt(False)],
        "texts": {
            module.__name__: _texts(module)
            for module in (
                approval_continuation_prompt,
                automated_prompt,
                computer_prompt,
                current_time_prompt,
                memory_prompt,
                reply_prompt,
                runtime_prompt,
                skills_prompt,
                turn_prompt,
            )
        },
        "skills": skills_prompt.format_skills_catalog_instruction(
            catalog_entries(list(builtin_skills().values()))
        ),
        "builtin_skills": [skill.content for skill in builtin_skills().values()],
        "tools": [
            tool.model_dump(include={"name", "description", "parameters"})
            for tool in [
                *trading_tools(),
                UPDATE_AGENT,
                memory_tools.remember_tool(),
                memory_tools.DELETE_SHARED_MEMORY,
                *memory_tools.SEMANTIC_MEMORY_TOOLS,
                memory_tools.search_history_tool(True),
                memory_tools.READ_HISTORY,
                *SKILL_TOOLS,
            ]
        ],
    }


@cache
def prompt_version() -> str:
    return prompt_version_of(parts())
