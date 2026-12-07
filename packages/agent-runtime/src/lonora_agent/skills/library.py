# Derived from Rakazo (Apache-2.0): packages/core/src/skills/agent-skill.ts
"""The skills an agent can see: built-ins plus the space owner's own (06 §7.3)."""

import json
import re
import uuid
from collections.abc import Sequence
from typing import Any, cast

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .builtin import SkillRecord, builtin_skills

_COLUMNS = "id, space_id, name, description, content, files, source"


def _record(row: Any) -> SkillRecord:
    files = cast(dict[str, str], row.files or {})
    return SkillRecord(
        row.id, row.name, row.description, row.content, row.source, files, row.space_id
    )


async def visible_skills(session: AsyncSession, *, space_id: str) -> list[SkillRecord]:
    rows = await session.execute(
        text(
            f"""SELECT {_COLUMNS} FROM ln_agent_skills
            WHERE user_id = (SELECT owner_user_id FROM ln_spaces WHERE id = :space)
              AND (space_id = :space OR all_spaces)
            ORDER BY name, id"""
        ),
        {"space": space_id},
    )
    return [*builtin_skills().values(), *(_record(row) for row in rows)]


def find_skill(
    skills: Sequence[SkillRecord], *, name: str | None = None, skill_id: str | None = None
) -> SkillRecord | None:
    """Exact name first, then case-insensitive; built-ins come first, so they win."""
    if skill_id:
        return next((skill for skill in skills if skill.id == skill_id), None)
    if not name:
        return None
    exact = next((skill for skill in skills if skill.name == name), None)
    folded = name.casefold()
    return exact or next((s for s in skills if s.name.casefold() == folded), None)


def is_builtin_name(name: str) -> bool:
    return any(skill.name.casefold() == name.casefold() for skill in builtin_skills().values())


async def owns_name(
    session: AsyncSession, *, space_id: str, name: str, except_id: str | None = None
) -> bool:
    found = await session.scalar(
        text(
            """SELECT 1 FROM ln_agent_skills
            WHERE user_id = (SELECT owner_user_id FROM ln_spaces WHERE id = :space)
              AND space_id = :space AND lower(name) = lower(:name) AND id <> :except"""
        ),
        {"space": space_id, "name": name, "except": except_id or ""},
    )
    return found is not None


async def create_skill(
    session: AsyncSession,
    *,
    space_id: str,
    name: str,
    description: str,
    content: str,
    files: dict[str, str] | None = None,
) -> SkillRecord:
    row = (
        await session.execute(
            text(
                f"""INSERT INTO ln_agent_skills
                    (id, user_id, space_id, name, description, content, files, source)
                SELECT :id, owner_user_id, id, :name, :description, :content,
                       CAST(:files AS jsonb), 'user'
                FROM ln_spaces WHERE id = :space
                RETURNING {_COLUMNS}"""
            ),
            {
                "id": str(uuid.uuid4()),
                "space": space_id,
                "name": name,
                "description": description,
                "content": content,
                "files": json.dumps(files) if files else None,
            },
        )
    ).one()
    return _record(row)


def rename_mentions(prompt: str, old: str, new: str) -> str:
    return re.sub(rf"(?<![\w@])@{re.escape(old)}(?![\w-])", lambda _: f"@{new}", prompt)


async def update_skill(
    session: AsyncSession, skill: SkillRecord, *, name: str, description: str, content: str
) -> SkillRecord:
    row = (
        await session.execute(
            text(
                f"""UPDATE ln_agent_skills
                SET name = :name, description = :description, content = :content,
                    updated_at = now()
                WHERE id = :id RETURNING {_COLUMNS}"""
            ),
            {"id": skill.id, "name": name, "description": description, "content": content},
        )
    ).one()
    if name != skill.name and skill.space_id:
        routines = await session.execute(
            text("SELECT id, prompt FROM ln_routines WHERE space_id = :space FOR UPDATE"),
            {"space": skill.space_id},
        )
        for routine in routines:
            prompt = rename_mentions(routine.prompt, skill.name, name)
            if prompt != routine.prompt:
                await session.execute(
                    text("UPDATE ln_routines SET prompt = :prompt WHERE id = :id"),
                    {"id": routine.id, "prompt": prompt},
                )
    return _record(row)


async def delete_skill(session: AsyncSession, skill: SkillRecord) -> None:
    await session.execute(text("DELETE FROM ln_agent_skills WHERE id = :id"), {"id": skill.id})


def catalog_entries(skills: Sequence[SkillRecord]) -> list[tuple[str, str]]:
    ordered = sorted(skills, key=lambda skill: (skill.source != "builtin", skill.name))
    return [(skill.name, skill.description) for skill in ordered]
