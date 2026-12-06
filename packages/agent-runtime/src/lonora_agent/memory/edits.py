# Derived from Rakazo (Apache-2.0): packages/adapters/src/memory/memory-tools.ts
"""Apply a remember call's operations to one memory document, all or none (06 §6.3)."""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

from ..prompts.memory_prompt import (
    ADD_NEEDS_CONTENT,
    AMBIGUOUS_OLD_TEXT,
    MEMORY_FULL,
    NEEDS_OLD_TEXT,
    NO_MATCHING_ENTRY,
    NOTHING_SAVED,
    OPERATION_FAILED,
    REPLACE_NEEDS_CONTENT,
)
from ..prompts.prompt_data import unescape_prompt_data
from .expiry import without_saved_date

Action = Literal["add", "replace", "remove"]
_CHARACTERS = str.maketrans(
    {
        "‘": "'",
        "’": "'",
        "‚": "'",
        "‛": "'",
        "′": "'",
        "“": '"',
        "”": '"',
        "„": '"',
        "‟": '"',
        "″": '"',
        "‐": "-",
        "‑": "-",
        "‒": "-",
        "–": "-",
        "—": "-",
        "―": "-",
        "−": "-",
    }
)
_WORD = re.compile(r"\w+")
CLOSEST_ENTRIES = 3


@dataclass(frozen=True)
class MemoryOperation:
    action: Action
    content: str = ""
    old_text: str = ""


@dataclass(frozen=True)
class EditOk:
    content: str
    already_saved: list[str] = field(default_factory=list[str])


@dataclass(frozen=True)
class EditError:
    error: str
    entries: list[str] = field(default_factory=list[str])


MemoryEdit = EditOk | EditError
Span = tuple[int, int]


def _clean(value: str) -> str:
    return unescape_prompt_data(value).replace("\r\n", "\n").strip()


def _normalized(value: str) -> tuple[str, list[int], list[int]]:
    """Curly quotes and dashes made plain, whitespace collapsed, with each character's span."""
    out: list[str] = []
    starts: list[int] = []
    ends: list[int] = []
    for index, char in enumerate(value.translate(_CHARACTERS)):
        if char.isspace():
            if out and out[-1] == " ":
                ends[-1] = index + 1
                continue
            char = " "
        out.append(char)
        starts.append(index)
        ends.append(index + 1)
    return "".join(out), starts, ends


def _occurrences(haystack: str, needle: str) -> list[Span]:
    spans: list[Span] = []
    start = haystack.find(needle)
    while needle and start >= 0:
        spans.append((start, start + len(needle)))
        start = haystack.find(needle, start + len(needle))
    return spans


def entries_of(content: str) -> list[str]:
    return [line.strip() for line in content.split("\n") if line.strip()]


def _whole_lines(content: str, needle: str) -> list[Span]:
    spans: list[Span] = []
    offset = 0
    for line in content.split("\n"):
        if line.strip() == needle:
            spans.append((offset, offset + len(line)))
        offset += len(line) + 1
    return spans


def _normalized_spans(content: str, needle: str) -> list[Span]:
    text, starts, ends = _normalized(content)
    target = _normalized(needle)[0].strip()
    return [(starts[a], ends[b - 1]) for a, b in _occurrences(text, target)]


def _entry_at(content: str, span: Span) -> str:
    """The whole lines a match sits in: copies of one entry change together."""
    start = content.rfind("\n", 0, span[0]) + 1
    end = content.find("\n", span[1])
    return content[start : len(content) if end < 0 else end].strip()


def find_entries(content: str, old_text: str) -> list[Span] | EditError:
    """Whole lines first, then an exact quote, then a quote ignoring quotes, dashes and spaces."""
    for tier in (_whole_lines, _occurrences, _normalized_spans):
        spans = tier(content, old_text)
        if not spans:
            continue
        entries = list(dict.fromkeys(_entry_at(content, span) for span in spans))
        if len(entries) > 1:
            return EditError(AMBIGUOUS_OLD_TEXT, entries)
        return spans
    return EditError(NO_MATCHING_ENTRY, closest_entries(content, old_text))


def closest_entries(content: str, old_text: str) -> list[str]:
    words = set(_WORD.findall(old_text.lower()))
    scored = [
        (len(words & set(_WORD.findall(entry.lower()))), index, entry)
        for index, entry in enumerate(entries_of(content))
    ]
    ranked = sorted((item for item in scored if item[0] > 0), key=lambda item: (-item[0], item[1]))
    return [entry for _, _, entry in ranked[:CLOSEST_ENTRIES]]


def _cut(content: str, span: Span) -> str:
    """Drop a span; a span that was a whole line takes its line break with it."""
    start, end = span
    line_start = content.rfind("\n", 0, start) + 1
    line_end = content.find("\n", end)
    line_end = len(content) if line_end < 0 else line_end
    if content[line_start:start].strip() or content[end:line_end].strip():
        return content[:start] + content[end:]
    if line_end < len(content):
        return content[:line_start] + content[line_end + 1 :]
    return content[: max(line_start - 1, 0)]


def append_memory_fact(existing: str, fact: str) -> tuple[str, bool]:
    lines = [line.strip() for line in existing.split("\n")]
    single = "\n" not in fact
    if (single and fact in lines) or (not single and fact in existing):
        return existing, True
    if single and without_saved_date(fact) in {without_saved_date(line) for line in lines}:
        return existing, True
    if not existing:
        return f"{fact}\n", False
    return f"{existing if existing.endswith(chr(10)) else existing + chr(10)}{fact}\n", False


def apply_operation(content: str, operation: MemoryOperation) -> tuple[str, str | None] | EditError:
    new_text = _clean(operation.content)
    if operation.action == "add":
        if not new_text:
            return EditError(ADD_NEEDS_CONTENT)
        updated, already = append_memory_fact(content, new_text)
        return updated, new_text if already else None
    if operation.action == "replace" and not new_text:
        return EditError(REPLACE_NEEDS_CONTENT)
    old_text = _clean(operation.old_text)
    if not old_text:
        return EditError(NEEDS_OLD_TEXT.format(action=operation.action))
    spans = find_entries(content, old_text)
    if isinstance(spans, EditError):
        return spans
    for span in reversed(spans[1:]):
        content = _cut(content, span)
    first = spans[0]
    if operation.action == "replace":
        return content[: first[0]] + new_text + content[first[1] :], None
    return _cut(content, first), None


def edit_memory(existing: str, operations: Sequence[MemoryOperation], max_bytes: int) -> MemoryEdit:
    content = existing
    already_saved: list[str] = []
    for index, operation in enumerate(operations, start=1):
        applied = apply_operation(content, operation)
        if isinstance(applied, EditError):
            error = (
                OPERATION_FAILED.format(index=index, error=applied.error)
                if len(operations) > 1
                else NOTHING_SAVED.format(error=applied.error)
            )
            return EditError(error, applied.entries)
        content, already = applied
        if already is not None:
            already_saved.append(already)
    size = len(content.encode())
    if size > max_bytes and size > len(existing.encode()):
        return EditError(MEMORY_FULL.format(over=size - max_bytes, max_bytes=max_bytes))
    return EditOk(content, already_saved)
