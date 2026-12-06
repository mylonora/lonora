"""System and turn prompts: snapshots, cache-prefix stability and hygiene (04 §8)."""

import os
import re
import subprocess
import sys
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from lonora_agent.prompts import computer_prompt, reply_prompt
from lonora_agent.prompts.current_time_prompt import format_current_time_instruction
from lonora_agent.prompts.prompt_data import escape_prompt_data, prompt_json, unescape_prompt_data
from lonora_agent.prompts.prompt_version import ALL_BUILTINS, prompt_version_of
from lonora_agent.prompts.run_instructions_prompt import (
    BLOCK_COUNT,
    TurnInstructionContext,
    user_turn_instructions,
)
from lonora_agent.prompts.system_prompt import build
from lonora_agent.prompts.turn_prompt import TurnPromptContext, build_turn_prompt

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOTS = Path(__file__).with_name("prompts") / "snapshots"
PROMPTS = ROOT / "packages/agent-runtime/src/lonora_agent/prompts"
NOW = datetime(2026, 12, 6, 9, 5, tzinfo=UTC)
MEMORY = "## Your memory: MEMORY.md (revision 3, 120 of 8192 bytes)\n- Prefers short replies"
SCRATCHPAD = "- Waiting on Sam &lt;sam@example.com&gt; for the report"
DELETED = (
    "Grok", "ChatGPT", "Claude", "decisive trader", "professional trader", "Full mode",
    "Mandate", "mandate", "constitution", "Operating Manual", "SOUL", "task_start", "task_wait",
    "wait_for_input", "owner_action_propose", "genui_v2", "GenUI", "<suggested_reply>",
    "Rakazo", "spawn_bot", "update_bot",
)  # fmt: skip


def _system(**changes: object) -> TurnInstructionContext:
    base = TurnInstructionContext(
        trigger="user",
        agent_name="Lonora",
        agent_description="Your personal agent.",
        agent_instructions="Help the user with whatever they ask.",
        offered_builtins=ALL_BUILTINS,
        history_retrieval_enabled=True,
        reply_guidance=reply_prompt.run_reply_guidance("user", "chat"),
        current_turn_data_in_prompt=True,
        memory_context=MEMORY,
        scratchpad_context=SCRATCHPAD,
        background_helpers_allowed=True,
    )
    return replace(base, **changes)  # type: ignore[arg-type]


def _turn(**changes: object) -> TurnPromptContext:
    base = TurnPromptContext(
        trigger="user",
        base_prompt="What is on my calendar today?",
        now=NOW,
        user_time_zone="Asia/Damascus",
        durable_memory=MEMORY,
        open_scratchpad=SCRATCHPAD,
        current_turn_data_in_prompt=True,
    )
    return replace(base, **changes)  # type: ignore[arg-type]


def _without_message_user() -> dict[str, object]:
    disabled = frozenset({"message_user"})
    return {
        "offered_builtins": ALL_BUILTINS - disabled,
        "reply_guidance": reply_prompt.reply_guidance_for_offered_tools(
            reply_prompt.run_reply_guidance("user", "chat"), disabled
        ),
    }


CASES: dict[str, tuple[TurnInstructionContext, TurnPromptContext]] = {
    "chat-basic": (_system(), _turn()),
    "chat-messages-mode": (
        _system(reply_guidance=reply_prompt.run_reply_guidance("user", "messages")),
        _turn(),
    ),
    "chat-no-message-user": (_system(**_without_message_user()), _turn()),
    "chat-arabic": (
        _system(memory_context="- يفضّل الردود القصيرة"),
        _turn(base_prompt="ما هو سعر الذهب الآن؟", durable_memory="- يفضّل الردود القصيرة"),
    ),
    "reaction": (
        _system(
            trigger="reaction",
            reply_guidance=reply_prompt.run_reply_guidance("reaction", "chat"),
            current_turn_data_in_prompt=False,
        ),
        _turn(
            trigger="reaction",
            reply_target=("👍", "Gold closed at 2,412.50.", False),
            current_turn_data_in_prompt=False,
        ),
    ),
    "routine": (
        _system(
            trigger="routine",
            reply_guidance=reply_prompt.run_reply_guidance("routine", "chat"),
            current_turn_data_in_prompt=False,
        ),
        _turn(
            trigger="routine",
            base_prompt="Check EURUSD and tell me only if it moved more than 1%.",
            current_turn_data_in_prompt=False,
        ),
    ),
    "tickets": (
        _system(
            trigger="tickets",
            reply_guidance=reply_prompt.run_reply_guidance("tickets", "chat"),
            current_turn_data_in_prompt=False,
        ),
        _turn(trigger="tickets", base_prompt="Work on the open tickets.", owner_started_run=False),
    ),
    "group-unaddressed": (
        _system(reply_guidance=reply_prompt.GROUP_UNADDRESSED_REPLY_GUIDANCE),
        _turn(),
    ),
    "created": (
        _system(trigger="created", agent_instructions="", current_turn_data_in_prompt=False),
        _turn(
            trigger="created", base_prompt="Introduce yourself.", current_turn_data_in_prompt=False
        ),
    ),
    "voice": (_system(), _turn(voice_call=True)),
    "voice-end-call": (_system(), _turn(voice_call=True, end_call_offered=True)),
    "voice-call-end-run": (_system(), _turn(voice_call=True, call_end_run=True)),
    "approval-resume": (
        _system(),
        _turn(
            approved_requests=(
                ("trade_execute", {"symbol": "XAUUSD", "side": "buy", "volume": "0.10"}),
            ),
            durable_memory=None,
            open_scratchpad=None,
        ),
    ),
    "shared-space": (_system(), _turn(shared_space=(("Ana", "Bo"), "Ana"))),
    "computer": (
        _system(
            computer_instruction=computer_prompt.COMPUTER_USE_INSTRUCTION,
            page_browser_allowed=True,
            workspace_instruction=computer_prompt.PRIVATE_WORKSPACE_INSTRUCTION,
            agent_environment_instruction=computer_prompt.agent_environment_instruction(
                ["NODE_ENV"]
            ),
        ),
        _turn(previous_message_at=NOW - timedelta(hours=50)),
    ),
}


def _render(name: str) -> str:
    system, turn = CASES[name]
    return f"{build(system)}\n\n=== turn ===\n\n{build_turn_prompt(turn)}\n"


@pytest.mark.parametrize("name", sorted(CASES))
def test_prompt_snapshot(name: str) -> None:
    path = SNAPSHOTS / f"{name}.txt"
    rendered = _render(name)
    if os.environ.get("LONORA_UPDATE_PROMPT_SNAPSHOTS") == "1":
        path.write_text(rendered, encoding="utf-8")
    assert rendered == path.read_text(encoding="utf-8")


@pytest.mark.parametrize("name", sorted(CASES))
def test_deleted_text_is_absent(name: str) -> None:
    rendered = _render(name)
    assert [text for text in DELETED if text in rendered] == []


def test_cache_prefix_only_changes_the_last_user_message() -> None:
    first, second = _system(), _system(memory_context="- other", scratchpad_context="- other")
    assert build(first) == build(second)
    turn = build_turn_prompt(_turn())
    changed = build_turn_prompt(_turn(now=NOW + timedelta(minutes=3), durable_memory="- other"))
    assert turn != changed


def test_instruction_blocks_have_fixed_positions() -> None:
    for name in CASES:
        blocks = user_turn_instructions(CASES[name][0])
        assert len(blocks) == BLOCK_COUNT
        assert [blocks[i - 1] for i in (6, 10, 22, 30, 32)] == [None] * 5


def test_memory_moves_into_the_system_prompt_only_off_chat() -> None:
    assert MEMORY not in build(CASES["chat-basic"][0])
    assert MEMORY in build(CASES["routine"][0])


def test_disabled_tools_leave_no_clause() -> None:
    system, turn = CASES["chat-no-message-user"]
    assert "message_user" not in build(system) + build_turn_prompt(turn)
    bare = build(_system(offered_builtins=frozenset({"ask_user"})))
    for tool in ("remember", "update_agent", "run_subagent", "save_page", "web_search"):
        assert tool not in bare
    helper = build(_system(trigger="helper", background_helpers_allowed=False))
    assert "run_subagent delegates" not in helper


@pytest.mark.parametrize(
    ("zone", "expected"),
    [
        ("Asia/Riyadh", "Sunday, 2026-12-06 12:05 (UTC+03:00) (Asia/Riyadh)"),
        ("Africa/Cairo", "Sunday, 2026-12-06 11:05 (UTC+02:00) (Africa/Cairo)"),
        ("UTC", "Sunday, 2026-12-06 09:05 (UTC+00:00) (UTC)"),
        ("Pacific/Auckland", "Sunday, 2026-12-06 22:05 (UTC+13:00) (Pacific/Auckland)"),
    ],
)
def test_current_time_in_the_users_zone(zone: str, expected: str) -> None:
    text = format_current_time_instruction(NOW, zone)
    assert text.startswith(f"Current date and time for the user: {expected}. That is ")


def test_current_time_follows_daylight_saving_and_rejects_unknown_zones() -> None:
    before = datetime(2026, 3, 29, 0, 30, tzinfo=UTC)
    assert "(UTC+00:00) (Europe/London)" in format_current_time_instruction(before, "Europe/London")
    after = before + timedelta(hours=1)
    assert "02:30 (UTC+01:00) (Europe/London)" in format_current_time_instruction(
        after, "Europe/London"
    )
    assert format_current_time_instruction(NOW, "Mars/Base").startswith(
        "Current date and time: Sunday, 2026-12-06T09:05:00Z (UTC)."
    )


def test_prompt_data_helpers() -> None:
    assert escape_prompt_data("&lt;") == "&amp;lt;"
    for value in ("<a & b>", "&lt;", "سلام <b>"):
        assert unescape_prompt_data(escape_prompt_data(value)) == value
    # JSON.stringify({"ar":"ذهب","e":"📈","n":1.5,"i":2,"b":true,"z":null,"l":["a"]})
    assert (
        prompt_json({"ar": "ذهب", "e": "📈", "n": 1.5, "i": 2, "b": True, "z": None, "l": ["a"]})
        == '{"ar":"ذهب","e":"📈","n":1.5,"i":2,"b":true,"z":null,"l":["a"]}'
    )


def test_prompt_version_is_stable_and_tracks_text() -> None:
    code = "from lonora_agent.prompts.prompt_version import prompt_version; print(prompt_version())"
    runs = {
        subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True, check=True
        ).stdout
        for _ in range(2)
    }
    assert len(runs) == 1
    assert re.fullmatch(r"[0-9a-f]{12}\n", runs.pop())
    assert prompt_version_of({"a": "x"}) != prompt_version_of({"a": "y"})


def test_every_prompt_module_names_its_source() -> None:
    header = "# Derived from Rakazo (Apache-2.0): packages/"
    missing = [
        path.name
        for path in PROMPTS.glob("*_prompt.py")
        if not path.read_text(encoding="utf-8").startswith(header)
    ]
    assert missing == []
