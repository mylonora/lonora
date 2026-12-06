# Derived from Rakazo (Apache-2.0): packages/adapters/src/runs/tools/run-tools-skills.ts
"""Handlers of the skill tools (06 §7.4). Skills grant nothing: no tool, approval or limit."""

from sqlalchemy.exc import IntegrityError

from ..engine.tools import AgentToolResult, ToolArgs
from ..prompts.skills_prompt import (
    SKILL_BUILTIN_NAME,
    SKILL_CREATED_REMINDER,
    SKILL_DUPLICATE_NAME,
    SKILL_FILE_NOT_FOUND,
    SKILL_NEEDS_PARTS,
    SKILL_NOT_FOUND,
    SKILL_READ_ONLY,
)
from ..tools.run import ToolRun, tool_error, tool_result
from .library import (
    create_skill,
    delete_skill,
    find_skill,
    is_builtin_name,
    owns_name,
    update_skill,
    visible_skills,
)
from .skill_md import SkillError, SkillMd, build_skill_md, parse_skill_md


def _text(args: ToolArgs, key: str) -> str | None:
    value = args.get(key)
    return value if isinstance(value, str) and value.strip() else None


async def skill_read(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    async with run.db.sessions() as session:
        skill = find_skill(await visible_skills(session, space_id=run.space_id), name=args["name"])
    if skill is None:
        return tool_error(SKILL_NOT_FOUND)
    if (path := _text(args, "file")) is not None:
        if path not in skill.files:
            return tool_error(SKILL_FILE_NOT_FOUND, files=sorted(skill.files))
        return tool_result({"name": skill.name, "file": path, "content": skill.files[path]})
    return tool_result(
        {
            "name": skill.name,
            "description": skill.description,
            "source": skill.source,
            "content": skill.content,
            "files": sorted(skill.files),
        }
    )


async def skill_create(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    if (content := _text(args, "content")) is None:
        name, description, body = (
            _text(args, "name"),
            _text(args, "description"),
            _text(args, "body"),
        )
        if name is None or description is None or body is None:
            return tool_error(SKILL_NEEDS_PARTS)
        content = build_skill_md(name, description, body)
    parsed = parse_skill_md(content)
    if isinstance(parsed, SkillError):
        return tool_error(parsed.message)
    if is_builtin_name(parsed.name):
        return tool_error(SKILL_BUILTIN_NAME)
    try:
        async with run.db.sessions.begin() as session:
            if await owns_name(session, space_id=run.space_id, name=parsed.name):
                return tool_error(SKILL_DUPLICATE_NAME)
            skill = await create_skill(
                session,
                space_id=run.space_id,
                name=parsed.name,
                description=parsed.description,
                content=content,
            )
    except IntegrityError:
        return tool_error(SKILL_DUPLICATE_NAME)
    return tool_result(
        {"id": skill.id, "name": skill.name, "note": SKILL_CREATED_REMINDER.format(name=skill.name)}
    )


async def skill_update(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    try:
        async with run.db.sessions.begin() as session:
            skills = await visible_skills(session, space_id=run.space_id)
            skill = find_skill(skills, name=_text(args, "name"), skill_id=_text(args, "skill_id"))
            if skill is None:
                return tool_error(SKILL_NOT_FOUND)
            if skill.source != "user":
                return tool_error(SKILL_READ_ONLY)
            if (content := _text(args, "content")) is None:
                current = parse_skill_md(skill.content)
                if isinstance(current, SkillError):
                    current = SkillMd(skill.name, skill.description, skill.content)
                content = build_skill_md(
                    _text(args, "new_name") or current.name,
                    _text(args, "description") or current.description,
                    _text(args, "body") or current.body,
                )
            parsed = parse_skill_md(content)
            if isinstance(parsed, SkillError):
                return tool_error(parsed.message)
            if parsed.name.casefold() != skill.name.casefold():
                if is_builtin_name(parsed.name):
                    return tool_error(SKILL_BUILTIN_NAME)
                if skill.space_id and await owns_name(
                    session, space_id=skill.space_id, name=parsed.name, except_id=skill.id
                ):
                    return tool_error(SKILL_DUPLICATE_NAME)
            updated = await update_skill(
                session,
                skill,
                name=parsed.name,
                description=parsed.description,
                content=content,
            )
    except IntegrityError:
        return tool_error(SKILL_DUPLICATE_NAME)
    return tool_result({"id": updated.id, "name": updated.name})


async def skill_delete(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    async with run.db.sessions.begin() as session:
        skills = await visible_skills(session, space_id=run.space_id)
        skill = find_skill(skills, name=_text(args, "name"), skill_id=_text(args, "skill_id"))
        if skill is None:
            return tool_error(SKILL_NOT_FOUND)
        if skill.source != "user":
            return tool_error(SKILL_READ_ONLY)
        await delete_skill(session, skill)
    return tool_result({"deleted": skill.name})
