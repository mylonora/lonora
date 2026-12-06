# Derived from Rakazo (Apache-2.0): packages/core/src/skills/agent-skill.ts
"""SKILL.md: YAML frontmatter with name and description, then the Markdown body (06 §7.1)."""

import json
import re
from dataclasses import dataclass
from typing import Any, cast

import yaml

from ..prompts.skills_prompt import (
    SKILL_CONTENT_TOO_LONG,
    SKILL_DESCRIPTION_TOO_LONG,
    SKILL_FRONTMATTER_INVALID,
    SKILL_NAME_TOO_LONG,
)

MAX_SKILL_NAME_CHARS = 80
MAX_SKILL_DESCRIPTION_CHARS = 2000
MAX_SKILL_CONTENT_CHARS = 100_000
MAX_SKILL_FILES = 50
MAX_SKILL_FILE_CHARS = 100_000
MAX_FRONTMATTER_DEPTH = 32
_FRONTMATTER = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|$)", re.S)


@dataclass(frozen=True)
class SkillMd:
    name: str
    description: str
    body: str


@dataclass(frozen=True)
class SkillError:
    message: str


def _depth(value: object) -> int:
    if isinstance(value, dict):
        children = cast(dict[Any, Any], value).values()
    elif isinstance(value, list):
        children = cast(list[Any], value)
    else:
        return 0
    return 1 + max((_depth(child) for child in children), default=0)


def check_fields(name: str, description: str) -> SkillError | None:
    if len(name) > MAX_SKILL_NAME_CHARS:
        return SkillError(SKILL_NAME_TOO_LONG)
    if len(description) > MAX_SKILL_DESCRIPTION_CHARS:
        return SkillError(SKILL_DESCRIPTION_TOO_LONG)
    return None


def parse_skill_md(content: str) -> SkillMd | SkillError:
    if len(content) > MAX_SKILL_CONTENT_CHARS:
        return SkillError(SKILL_CONTENT_TOO_LONG)
    match = _FRONTMATTER.match(content)
    if match is None:
        return SkillError(SKILL_FRONTMATTER_INVALID)
    try:
        data = yaml.safe_load(match[1])
    except (yaml.YAMLError, RecursionError):
        return SkillError(SKILL_FRONTMATTER_INVALID)
    if not isinstance(data, dict) or _depth(cast(object, data)) > MAX_FRONTMATTER_DEPTH:
        return SkillError(SKILL_FRONTMATTER_INVALID)
    fields = cast(dict[str, Any], data)
    name, description = fields.get("name"), fields.get("description")
    if not isinstance(name, str) or not name.strip() or not isinstance(description, str):
        return SkillError(SKILL_FRONTMATTER_INVALID)
    name, description = name.strip(), description.strip()
    return check_fields(name, description) or SkillMd(
        name, description, content[match.end() :].strip()
    )


def build_skill_md(name: str, description: str, body: str) -> str:
    name, description = (json.dumps(v, ensure_ascii=False) for v in (name, description))
    return f"---\nname: {name}\ndescription: {description}\n---\n\n{body.strip()}\n"
