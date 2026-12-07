"""Agent skills: the space owner's library, renames into routines, read-only built-ins (06 §7).

Run on a fresh disposable *_test database.
"""

import asyncio
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from alembic.config import Config
from alembic.script import ScriptDirectory
from check_trading import database
from lonora_agent.engine.tools import AgentToolResult
from lonora_agent.prompts.skills_prompt import (
    SKILL_BUILTIN_NAME,
    SKILL_DUPLICATE_NAME,
    SKILL_FILE_NOT_FOUND,
    SKILL_NOT_FOUND,
    SKILL_READ_ONLY,
)
from lonora_agent.skills.library import visible_skills
from lonora_agent.skills.tools import skill_create, skill_delete, skill_read, skill_update
from lonora_agent.tools.run import ToolRun
from lonora_db.personal_agent import ensure_personal_agent
from lonora_db.schema import OwnerRow, RoutineRow
from lonora_db.threads import conversation_thread
from sqlalchemy import text


def body(result: AgentToolResult) -> dict[str, Any]:
    return json.loads(result.content[0].text)  # type: ignore[union-attr]


def skill(name: str, body_text: str = "Steps.") -> dict[str, object]:
    return {"name": name, "description": f"Use when {name}", "body": body_text}


async def checks() -> None:
    db = database()
    async with db.sessions() as session, session.begin():
        owner = OwnerRow(email="skills@example.test", password_hash="not-a-fixture-login")
        session.add(owner)
        await session.flush()
        agent = await ensure_personal_agent(session, owner.id)
        thread = await conversation_thread(session, owner.id, agent.id)
        routine = RoutineRow(
            owner_id=owner.id, agent_id=agent.id, thread_id=thread.id,
            prompt="Run @Weekly review, then @Weekly reviewer and email@Weekly review.",
            next_run_at=datetime(2026, 12, 7, tzinfo=UTC),
        )  # fmt: skip
        session.add(routine)
        await session.flush()
        agent_id, routine_id = agent.id, routine.id
    tenancy = ScriptDirectory.from_config(Config("packages/db/alembic.ini")).get_revision(
        "0203_users_spaces"
    )
    assert tenancy is not None
    async with db.engine.begin() as connection:
        await connection.run_sync(tenancy.module.backfill)
    async with db.sessions() as session, session.begin():
        space_id, user_id = (
            await session.execute(
                text("""SELECT s.id, s.owner_user_id FROM ln_agents a
                    JOIN ln_spaces s ON s.id = a.space_id WHERE a.id = :a"""),
                {"a": agent_id},
            )
        ).one()
        other_space = str(uuid.uuid4())
        await session.execute(
            text("""INSERT INTO ln_spaces (id, name, kind, owner_user_id, created_at)
                VALUES (:id, 'Team', 'shared', :user, now())"""),
            {"id": other_space, "user": user_id},
        )
    run = ToolRun(db, "run", agent_id, space_id, user_id, helper=False)
    team = ToolRun(db, "run", agent_id, other_space, user_id, helper=False)

    # Create: built-in names and the owner's own names in this space are taken.
    created = body(await skill_create(run, skill("Weekly review")))
    assert created["name"] == "Weekly review" and "/Weekly review" in created["note"]
    assert body(await skill_create(run, skill("weekly REVIEW")))["error"] == SKILL_DUPLICATE_NAME
    assert body(await skill_create(run, skill("Lonora")))["error"] == SKILL_BUILTIN_NAME
    assert "error" not in body(await skill_create(team, skill("Weekly review")))

    # Read: exact name, then case-insensitive; built-ins expose their files by path.
    read = body(await skill_read(run, {"name": "weekly review"}))
    assert read["source"] == "user" and read["content"].startswith("---\nname: ")
    lonora = body(await skill_read(run, {"name": "lonora"}))
    assert lonora["source"] == "builtin" and "Approvals" in lonora["content"]
    missing = body(await skill_read(run, {"name": "lonora", "file": "references/none.md"}))
    assert missing["error"] == SKILL_FILE_NOT_FOUND and missing["files"] == []
    assert body(await skill_read(run, {"name": "nothing"}))["error"] == SKILL_NOT_FOUND

    # Update: built-ins are read-only; a rename rewrites @mentions in this space's routines.
    assert body(await skill_update(run, {"name": "lonora", "body": "x"}))["error"] == (
        SKILL_READ_ONLY
    )
    renamed = body(await skill_update(run, {"name": "Weekly review", "new_name": "Friday wrap"}))
    assert renamed["name"] == "Friday wrap"
    async with db.sessions() as session:
        prompt = await session.scalar(
            text("SELECT prompt FROM ln_routines WHERE id = :id"), {"id": routine_id}
        )
    assert prompt == "Run @Friday wrap, then @Weekly reviewer and email@Weekly review."
    kept = body(await skill_read(run, {"name": "Friday wrap"}))
    assert 'description: "Use when Weekly review"' in kept["content"]
    assert "Steps." in kept["content"]

    # Visibility: a skill stays in its space unless it is for all of the owner's spaces.
    async with db.sessions() as session:
        names = {s.name for s in await visible_skills(session, space_id=other_space)}
    assert "Weekly review" in names and "Friday wrap" not in names and "lonora" in names
    async with db.sessions.begin() as session:
        await session.execute(
            text("UPDATE ln_agent_skills SET all_spaces = true WHERE name = 'Friday wrap'")
        )
    async with db.sessions() as session:
        names = {s.name for s in await visible_skills(session, space_id=other_space)}
    assert "Friday wrap" in names

    # Delete: user skills only.
    assert body(await skill_delete(run, {"name": "lonora"}))["error"] == SKILL_READ_ONLY
    assert body(await skill_delete(run, {"name": "Friday wrap"}))["deleted"] == "Friday wrap"
    assert body(await skill_read(run, {"name": "Friday wrap"}))["error"] == SKILL_NOT_FOUND
    print("agent skills checks passed")


if __name__ == "__main__":
    asyncio.run(checks())
