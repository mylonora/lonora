"""Memory entries: dating, expiry, edits and the rendered block (06 §6.3, §6.4)."""

from datetime import UTC, datetime, timedelta

import pytest
from lonora_agent.memory.context import build_agent_memory_prompt
from lonora_agent.memory.edits import EditError, EditOk, MemoryOperation, edit_memory
from lonora_agent.memory.expiry import (
    latest_ended_date,
    split_ended_entries,
    stamp_entry,
    user_memory_date,
)
from lonora_agent.memory.paths import MemoryPathError, agent_memory_prompt_bytes, validate_path
from lonora_agent.memory.semantic import select_memory_tools
from lonora_agent.memory.store import Scope, StoredDocument
from lonora_agent.memory.tool_definitions import SEMANTIC_MEMORY_TOOLS, remember_tool
from lonora_agent.prompts.memory_prompt import CLOSING, NEARLY_FULL, PREAMBLE

NOW = datetime(2026, 12, 6, 23, 30, tzinfo=UTC)


def add(content: str) -> MemoryOperation:
    return MemoryOperation("add", content)


def doc(path: str, content: str, version: int = 1, age: int = 0) -> StoredDocument:
    return StoredDocument(path, path, content, version, NOW - timedelta(minutes=age))


def test_stamps_and_dates() -> None:
    assert stamp_entry("Likes tea", "2026-12-06") == "Likes tea (saved 2026-12-06)"
    assert stamp_entry("Away\nfor now", "2026-12-06", "until 2026-12-18") == (
        "Away for now (saved 2026-12-06, ends 2026-12-18)"
    )
    assert stamp_entry("Pause (saved 2026-01-01)", "2026-12-06", "(when Sam is back)") == (
        "Pause (saved 2026-12-06, ends when Sam is back)"
    )
    assert user_memory_date("Asia/Damascus", NOW) == "2026-12-07"
    assert user_memory_date("Not/AZone", NOW) == "2026-12-06"
    assert latest_ended_date(NOW) == "2026-12-06"


def test_only_dated_ends_before_today_expire() -> None:
    content = "\n".join(
        [
            "# Agent",
            "Old (saved 2026-12-01, ends 2026-12-05)",
            "Today (saved 2026-12-01, ends 2026-12-06)",
            "Event (saved 2026-12-01, ends when the trip ends)",
        ]
    )
    kept, ended = split_ended_entries(content, "2026-12-06")
    assert ended == ["Old (saved 2026-12-01, ends 2026-12-05)"]
    assert "Today" in kept and "Event" in kept and "Old" not in kept


def test_add_dedupes_ignoring_the_saved_date() -> None:
    existing = "# Agent\n\nLikes tea (saved 2026-12-01)\n"
    edit = edit_memory(existing, [add("Likes tea (saved 2026-12-06)"), add("Lives in Homs")], 4096)
    assert isinstance(edit, EditOk)
    assert edit.already_saved == ["Likes tea (saved 2026-12-06)"]
    assert edit.content == existing + "Lives in Homs\n"


def test_replace_and_remove_find_entries_in_tiers() -> None:
    existing = "- Prefers “short” replies — always\n- Trades gold\n- Trades gold\n"
    replaced = edit_memory(
        existing, [MemoryOperation("replace", "- Trades silver", "- Trades gold")], 4096
    )
    assert isinstance(replaced, EditOk)
    assert replaced.content == "- Prefers “short” replies — always\n- Trades silver\n"
    normalized = edit_memory(
        existing, [MemoryOperation("remove", old_text='"short" replies -')], 4096
    )
    assert isinstance(normalized, EditOk) and normalized.content.startswith("- Prefers  always")
    escaped = edit_memory("a < b\n", [MemoryOperation("remove", old_text="a &lt; b")], 4096)
    assert isinstance(escaped, EditOk)


def test_failures_save_nothing() -> None:
    existing = "Trades gold\nTrades silver\n"
    ambiguous = edit_memory(existing, [MemoryOperation("remove", old_text="Trades")], 4096)
    assert isinstance(ambiguous, EditError)
    assert ambiguous.error.endswith("Nothing was saved.") and len(ambiguous.entries) == 2
    missing = edit_memory(
        existing, [add("x"), MemoryOperation("remove", old_text="gold bars")], 4096
    )
    assert isinstance(missing, EditError) and missing.error.startswith("Operation 2:")
    assert missing.entries == ["Trades gold"]
    empty = edit_memory(existing, [MemoryOperation("replace", "", "Trades gold")], 4096)
    assert isinstance(empty, EditError) and "Use remove" in empty.error


def test_cap_counts_only_a_growing_result() -> None:
    full = edit_memory("", [add("x" * 100)], 50)
    assert isinstance(full, EditError) and "51 bytes over the 50-byte limit" in full.error
    shrink = edit_memory("y" * 100 + "\n", [MemoryOperation("replace", "y" * 60, "y" * 100)], 50)
    assert isinstance(shrink, EditOk)


def test_rendering_orders_truncates_and_reports() -> None:
    documents: list[tuple[Scope, StoredDocument]] = [
        ("shared", doc("MEMORY.md", "team <rule>", 3)),
        ("bot", doc("topics/notes.md", "older note", 2, age=5)),
        ("bot", doc("MEMORY.md", "x" * 3800, 7)),
        ("bot", doc("ARCHIVE.md", "never shown")),
    ]
    text, plan = build_agent_memory_prompt(documents, agent_memory_prompt_bytes(), "2026-12-06")
    assert text is not None and text.startswith(PREAMBLE) and text.endswith(CLOSING)
    assert [use.path for use in plan.documents] == ["MEMORY.md", "topics/notes.md", "MEMORY.md"]
    assert "## Your memory: MEMORY.md (revision 7, 3800 of 4096 bytes, " + NEARLY_FULL in text
    assert "team &lt;rule&gt;" in text and "never shown" not in text
    small, cut = build_agent_memory_prompt(documents, 4100, "2026-12-06")
    assert small is not None and cut.documents[0].truncated
    assert [use.path for use in cut.omitted] == ["topics/notes.md", "MEMORY.md"]
    assert build_agent_memory_prompt([], 4096, "2026-12-06") == (None, cut.__class__(4096))


def test_paths_and_tools() -> None:
    assert validate_path("topics/trading/gold.md") == "topics/trading/gold.md"
    for bad in ("../MEMORY.md", "/MEMORY.md", "notes.md", "topics/Upper.md"):
        with pytest.raises(MemoryPathError):
            validate_path(bad)
    assert select_memory_tools(SEMANTIC_MEMORY_TOOLS, False, True, True) == []
    names = [t.name for t in select_memory_tools(SEMANTIC_MEMORY_TOOLS, True, False, True)]
    assert names == ["save_memory", "recall_memory", "reflect_memory"]


def test_remember_names_the_current_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LONORA_AGENT_MEMORY_MAX_KB", "8")
    assert "the 8 KB limit" in remember_tool().description
