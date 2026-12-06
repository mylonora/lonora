# Derived from Rakazo (Apache-2.0): packages/core/src/skills/agent-skill.prompt.ts
"""The skills catalog line, the forced-skill message and the skill tools' texts (06 §7.4)."""

from .prompt_data import escape_prompt_data

SKILLS_CATALOG_LEAD = "Available skills (reusable how-to recipes, not account-specific routines):"
SKILLS_CATALOG_GUIDANCE = (
    "When a skill matches the user's request, call skill_read for that name and follow it "
    "immediately. Prefer matching skills over improvising multi-step recipes.\n"
    "Users can force a skill with /Name in the composer. Routines may mention a skill as @Name "
    "— that loads the skill at fire time.\n"
    "Create a skill with skill_create when a multi-step task is worth repeating (or when asked). "
    "After creating one, mention /Name so the user can open it.\n"
    "Only skill_update / skill_delete user-created skills (not builtin or plugin)."
)
FORCED_SKILL_LEAD = "Use skill: "

SKILL_NAME_TOO_LONG = "Skill name must be at most 80 characters."
SKILL_DESCRIPTION_TOO_LONG = "Skill description must be at most 2000 characters."
SKILL_CONTENT_TOO_LONG = "Skill content must be at most 100000 characters."
SKILL_FRONTMATTER_INVALID = (
    "A skill starts with --- frontmatter holding name and description, then its Markdown body."
)
SKILL_NEEDS_PARTS = "Give content (a whole SKILL.md) or name, description and body."
SKILL_BUILTIN_NAME = "A built-in skill already has that name."
SKILL_DUPLICATE_NAME = "You already have a skill with that name."
SKILL_READ_ONLY = "Builtin and plugin skills are read-only."
SKILL_NOT_FOUND = "No skill has that name."
SKILL_FILE_NOT_FOUND = "That skill has no such file. Its files are listed."
SKILL_CREATED_REMINDER = "Mention /{name} so the user can open it."


def format_skills_catalog_instruction(entries: list[tuple[str, str]]) -> str | None:
    if not entries:
        return None
    lines = [f"- {escape_prompt_data(name)}: {escape_prompt_data(d)}" for name, d in entries]
    return "\n".join([SKILLS_CATALOG_LEAD, *lines, SKILLS_CATALOG_GUIDANCE])


def format_forced_skill_prompt(name: str, content: str, rest: str) -> str:
    forced = f"{FORCED_SKILL_LEAD}{name}\n\n{content}"
    return f"{forced}\n\n{rest}" if rest else forced
