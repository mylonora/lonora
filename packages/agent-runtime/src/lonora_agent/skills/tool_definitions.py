# Derived from Rakazo (Apache-2.0): packages/adapters/src/tools/builtin-fleet.tool-definition.ts
"""Skill tools: names, descriptions and argument schemas (06 §7.4); all four are deferred."""

from typing import Any

from lonora_contracts.agent_runtime import ConnectorTool

from .skill_md import MAX_SKILL_CONTENT_CHARS, MAX_SKILL_DESCRIPTION_CHARS, MAX_SKILL_NAME_CHARS

_NAME = {"type": "string", "minLength": 1, "maxLength": MAX_SKILL_NAME_CHARS}
_DESCRIPTION = {"type": "string", "maxLength": MAX_SKILL_DESCRIPTION_CHARS}
_TEXT = {"type": "string", "maxLength": MAX_SKILL_CONTENT_CHARS}
_CONTENT = {**_TEXT, "description": "The whole SKILL.md: frontmatter, then the body."}


def _tool(
    name: str,
    label: str,
    description: str,
    properties: dict[str, Any],
    required: list[str],
    *,
    consequential: bool = False,
) -> ConnectorTool:
    return ConnectorTool(
        name=name,
        label=label,
        connector="builtin",
        category="skills",
        execution_mode="sequential",
        consequential=consequential,
        mutates_money=False,
        description=description,
        parameters={
            "type": "object",
            "additionalProperties": False,
            "properties": properties,
            "required": required,
        },
    )


SKILL_READ = _tool(
    "skill_read",
    "Read skill",
    "Load a skill (a reusable how-to recipe) by exact name. Call this when a catalog skill "
    "matches the user's request, then follow it immediately. When the result lists files, read "
    "one by calling again with its path in file.",
    {"name": _NAME, "file": {"type": "string", "minLength": 1}},
    ["name"],
)
SKILL_CREATE = _tool(
    "skill_create",
    "Create skill",
    "Create a skill: a reusable, generic how-to recipe. Use when a multi-step task is worth "
    "repeating or the user asks to save a skill. Do not include account names, channels, or "
    "inboxes — those belong in a routine.",
    {"name": _NAME, "description": _DESCRIPTION, "body": _TEXT, "content": _CONTENT},
    [],
)
SKILL_UPDATE = _tool(
    "skill_update",
    "Update skill",
    "Update a user-created skill by name or id. Builtin and plugin skills are read-only.",
    {
        "name": _NAME,
        "skill_id": {"type": "string", "minLength": 1},
        "new_name": _NAME,
        "description": _DESCRIPTION,
        "body": _TEXT,
        "content": _CONTENT,
    },
    [],
)
SKILL_DELETE = _tool(
    "skill_delete",
    "Delete skill",
    "Delete a user-created skill by name or id. Builtin and plugin skills cannot be deleted.",
    {"name": _NAME, "skill_id": {"type": "string", "minLength": 1}},
    [],
    consequential=True,
)
SKILL_TOOLS = (SKILL_READ, SKILL_CREATE, SKILL_UPDATE, SKILL_DELETE)
