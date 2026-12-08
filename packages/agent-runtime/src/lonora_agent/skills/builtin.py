"""Built-in skills: knowledge shipped as resources/skills/<id>/SKILL.md, read-only (06 §7.2)."""

import re
import sys
from collections.abc import Set
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

from .skill_md import SkillError, parse_skill_md

# compat-shim(after v0.3.0): the v1 memory skill stays for v1 runs; v2 memory is prompt clauses.
V1_ONLY = frozenset({"memory"})
_SNAKE = re.compile(r"\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b")


@dataclass(frozen=True)
class SkillRecord:
    id: str
    name: str
    description: str
    content: str
    source: str
    files: dict[str, str] = field(default_factory=dict[str, str])
    space_id: str | None = None

    def body(self) -> str:
        parsed = parse_skill_md(self.content)
        return self.content if isinstance(parsed, SkillError) else parsed.body


def skills_root() -> Path:
    source = Path(__file__).resolve().parents[3] / "resources" / "skills"
    return source if source.is_dir() else Path(sys.prefix) / "share/lonora/skills"


@cache
def builtin_skills() -> dict[str, SkillRecord]:
    skills: dict[str, SkillRecord] = {}
    for path in sorted(skills_root().glob("*/SKILL.md")):
        identity = path.parent.name
        if identity in V1_ONLY:
            continue
        content = path.read_text()
        parsed = parse_skill_md(content)
        if isinstance(parsed, SkillError) or parsed.name != identity:
            raise ValueError(f"built-in skill {identity} has invalid frontmatter")
        files = {
            str(reference.relative_to(path.parent)): reference.read_text()
            for reference in sorted(path.parent.glob("references/*.md"))
        }
        skills[identity] = SkillRecord(
            f"builtin:{identity}", identity, parsed.description, content, "builtin", files
        )
    return skills


def validate_builtin_skills(v2_tools: Set[str], v1_tools: Set[str]) -> None:
    """Fail the build when a built-in skill names a v1 tool that v2 does not have."""
    retired = v1_tools - v2_tools
    for skill in builtin_skills().values():
        text = "\n".join([skill.content, *skill.files.values()])
        named = sorted(set(_SNAKE.findall(text)) & retired)
        if named:
            raise ValueError(f"built-in skill {skill.name} names retired tools: {', '.join(named)}")
