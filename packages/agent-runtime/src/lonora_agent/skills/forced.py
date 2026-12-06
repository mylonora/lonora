# Derived from Rakazo (Apache-2.0): packages/core/src/skills/agent-skill.ts
"""A skill the user forces with /Name, or a routine mentions as @Name (06 §7.4)."""

import re
from collections.abc import Sequence

from ..prompts.skills_prompt import FORCED_SKILL_LEAD, format_forced_skill_prompt
from .builtin import SkillRecord
from .library import find_skill

_USE_SKILL = re.compile(rf"^[ \t]*{re.escape(FORCED_SKILL_LEAD.strip())}[ \t]*(.+?)[ \t]*$", re.M)


def _longest_prefix(
    text: str, skills: Sequence[SkillRecord], marker: str
) -> tuple[SkillRecord, int] | None:
    """The longest visible skill name that follows ``marker`` and ends at a word boundary."""
    best: tuple[SkillRecord, int] | None = None
    if not text.startswith(marker):
        return None
    for skill in skills:
        end = len(marker) + len(skill.name)
        if (
            text[len(marker) : end].casefold() == skill.name.casefold()
            and (end == len(text) or not (text[end].isalnum() or text[end] in "_-"))
            and (best is None or end > best[1])
        ):
            best = (skill, end)
    return best


def force_skill(message: str, skills: Sequence[SkillRecord]) -> str | None:
    """The user message rewritten to carry the forced skill, or None when it forces none."""
    stripped = message.lstrip()
    if stripped.startswith("/"):
        found = _longest_prefix(stripped, skills, "/")
        if found:
            skill, end = found
            return format_forced_skill_prompt(skill.name, skill.content, stripped[end:].strip())
    match = _USE_SKILL.search(message)
    skill = find_skill(skills, name=match[1]) if match else None
    if match and skill:
        rest = (message[: match.start()] + message[match.end() :]).strip()
        return format_forced_skill_prompt(skill.name, skill.content, rest)
    return None


def expand_skill_references_in_prompt(prompt: str, skills: Sequence[SkillRecord]) -> str:
    """Each @Name of a visible skill in a routine prompt becomes its forced-skill block."""
    out: list[str] = []
    index = 0
    while (at := prompt.find("@", index)) >= 0:
        boundary = at == 0 or not (prompt[at - 1].isalnum() or prompt[at - 1] in "_@")
        found = _longest_prefix(prompt[at:], skills, "@") if boundary else None
        if found is None:
            out.append(prompt[index : at + 1])
            index = at + 1
            continue
        skill, end = found
        out.append(prompt[index:at])
        out.append(format_forced_skill_prompt(skill.name, skill.content, ""))
        index = at + end
    out.append(prompt[index:])
    return "".join(out)
