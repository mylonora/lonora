"""Agent identity: default first agent, instruction history and `update_agent` (04 §6, 06 §8).

Run on a fresh disposable *_test database.
"""

import asyncio
import json

from alembic.config import Config
from alembic.script import ScriptDirectory
from check_trading import database
from lonora_agent.agents.defaults import DEFAULT_INSTRUCTIONS, apply_default_identity
from lonora_agent.agents.instructions import (
    INSTRUCTION_VERSIONS_KEPT,
    InstructionConflict,
    instruction_versions,
    write_agent_instructions,
)
from lonora_agent.agents.settings_tool import update_agent
from lonora_agent.agents.tool_definitions import (
    INSTRUCTIONS_HAVE_CREDENTIALS,
    INSTRUCTIONS_NOT_A_MEMBER,
    INSTRUCTIONS_NOT_FROM_HELPER,
    INSTRUCTIONS_OWN_CALL,
    INSTRUCTIONS_PAGE,
    READ_INSTRUCTIONS_FIRST,
)
from lonora_agent.engine.tools import AgentToolResult
from lonora_agent.tools.run import ToolRun
from lonora_db.personal_agent import ensure_personal_agent
from lonora_db.schema import OwnerRow, RunRow
from lonora_db.threads import conversation_thread
from sqlalchemy import text


def body(result: AgentToolResult) -> dict[str, object]:
    return json.loads(result.content[0].text)  # type: ignore[union-attr]


async def checks() -> None:
    db = database()
    async with db.sessions() as session, session.begin():
        owner = OwnerRow(email="identity@example.test", password_hash="not-a-fixture-login")
        session.add(owner)
        await session.flush()
        agent = await ensure_personal_agent(session, owner.id)
        agent.instructions = ""
        thread = await conversation_thread(session, owner.id, agent.id)
        run = RunRow(thread_id=thread.id, agent_id=agent.id, trigger="user")
        session.add(run)
        await session.flush()
        owner_id, agent_id, run_id = owner.id, agent.id, run.id
    tenancy = ScriptDirectory.from_config(Config("packages/db/alembic.ini")).get_revision(
        "0203_users_spaces"
    )
    assert tenancy is not None
    async with db.engine.begin() as connection:
        await connection.run_sync(tenancy.module.backfill)
    async with db.sessions() as session:
        space_id = await session.scalar(
            text("SELECT space_id FROM ln_agents WHERE id = :a"), {"a": agent_id}
        )
    assert space_id is not None

    # The default agent gets its description, instructions and version 1, once.
    async with db.sessions() as session, session.begin():
        await apply_default_identity(session, agent_id, "ar")
        await apply_default_identity(session, agent_id, "ar")
    async with db.sessions() as session:
        row = (
            await session.execute(
                text("SELECT description, instructions, settings FROM ln_agents WHERE id = :a"),
                {"a": agent_id},
            )
        ).one()
        versions = await instruction_versions(session, agent_id)
    assert row.description == "وكيلك الشخصي." and row.instructions == DEFAULT_INSTRUCTIONS
    assert row.settings["reply_mode"] == "chat"
    assert [(v.version, v.author, v.reason) for v in versions] == [(1, "user", "default")]

    # A stale baseline is refused; a write keeps the text it replaces; unchanged is a no-op.
    async with db.sessions() as session, session.begin():
        try:
            await write_agent_instructions(
                session,
                agent_id=agent_id,
                instructions="New",
                reason="Edited by the user",
                author="user",
                expected_instructions="stale",
            )
            raise AssertionError("stale baseline accepted")
        except InstructionConflict:
            pass
    async with db.sessions() as session, session.begin():
        first = await write_agent_instructions(
            session,
            agent_id=agent_id,
            instructions="Reply in Arabic.",
            reason="Edited by the user",
            author="user",
            expected_instructions=DEFAULT_INSTRUCTIONS,
        )
        same = await write_agent_instructions(
            session, agent_id=agent_id, instructions="Reply in Arabic.", reason="x", author="user"
        )
    assert first is not None and same is None
    async with db.sessions() as session:
        newest = (await instruction_versions(session, agent_id))[0]
    assert newest.id == first and newest.instructions == DEFAULT_INSTRUCTIONS

    # Restore needs a baseline; undo only of the newest version; only the newest 20 stay.
    async with db.sessions() as session, session.begin():
        try:
            await write_agent_instructions(
                session, agent_id=agent_id, instructions=None, reason="r", author="user",
                version_id=first,
            )  # fmt: skip
            raise AssertionError("restore without a baseline accepted")
        except InstructionConflict:
            pass
        restored = await write_agent_instructions(
            session, agent_id=agent_id, instructions=None, reason="restored v2", author="user",
            expected_instructions="Reply in Arabic.", version_id=first, undo=True,
        )  # fmt: skip
    assert restored is not None
    async with db.sessions() as session, session.begin():
        current = DEFAULT_INSTRUCTIONS
        for number in range(INSTRUCTION_VERSIONS_KEPT + 3):
            await write_agent_instructions(
                session, agent_id=agent_id, instructions=f"Rule {number}", reason="r",
                author="user", expected_instructions=current,
            )  # fmt: skip
            current = f"Rule {number}"
    async with db.sessions() as session:
        assert len(await instruction_versions(session, agent_id)) == INSTRUCTION_VERSIONS_KEPT

    # update_agent: read first, instructions alone, members only, no helpers, no secrets.
    tool = ToolRun(db, run_id, agent_id, space_id, owner_id, helper=False,
                        secrets={"broker": "s3cr3t-fixture-value"})  # fmt: skip
    write = {"instructions": "Only trade EURUSD.", "reason": "The user asked"}
    assert body(await update_agent(tool, write))["error"] == READ_INSTRUCTIONS_FIRST
    read = body(await update_agent(tool, {}))
    assert read["instructions"] == current and read["name"] == "Lonora"
    mixed = await update_agent(tool, {**write, "name": "Atlas"})
    assert body(mixed)["error"] == INSTRUCTIONS_OWN_CALL
    helper = ToolRun(db, run_id, agent_id, space_id, owner_id, helper=True)
    assert body(await update_agent(helper, write))["error"] == INSTRUCTIONS_NOT_FROM_HELPER
    stranger = ToolRun(db, run_id, agent_id, space_id, "someone-else", helper=False)
    assert body(await update_agent(stranger, write))["error"] == INSTRUCTIONS_NOT_A_MEMBER
    secret = {"instructions": "Use key s3cr3t-fixture-value."}
    assert body(await update_agent(tool, secret))["error"] == INSTRUCTIONS_HAVE_CREDENTIALS
    assert body(await update_agent(tool, write)) == {"updated": ["instructions"], "changed": True}
    async with db.sessions() as session:
        newest = (await instruction_versions(session, agent_id))[0]
    assert (newest.author, newest.reason, newest.instructions) == (
        "agent",
        "The user asked",
        current,
    )

    # A change behind the run's back invalidates its baseline.
    async with db.sessions() as session, session.begin():
        await session.execute(
            text("UPDATE ln_agents SET instructions = 'Changed by the user' WHERE id = :a"),
            {"a": agent_id},
        )
    stale = await update_agent(tool, {"instructions": "Again"})
    assert "Instructions changed" in str(body(stale)["error"])

    # Long instructions come in pages, and only a full read is a baseline.
    long_text = "x" * (INSTRUCTIONS_PAGE + 10)
    async with db.sessions() as session, session.begin():
        await session.execute(
            text("UPDATE ln_agents SET instructions = :t WHERE id = :a"),
            {"t": long_text, "a": agent_id},
        )
        await session.execute(
            text("UPDATE ln_runs SET execution_state = '{}' WHERE id = :r"), {"r": run_id}
        )
    page = body(await update_agent(tool, {}))
    assert page["instructions_next_offset"] == INSTRUCTIONS_PAGE
    assert body(await update_agent(tool, {"instructions": "y"}))["error"] == READ_INSTRUCTIONS_FIRST
    rest = body(await update_agent(tool, {"instructions_offset": INSTRUCTIONS_PAGE}))
    assert rest["instructions"] == "x" * 10 and "instructions_next_offset" not in rest
    assert body(await update_agent(tool, {"instructions": "y"}))["changed"] is True

    # Settings: name and description are columns, the rest live in settings.
    changed = body(await update_agent(tool, {"name": "Atlas", "daily_check_ins": False}))
    assert changed == {"updated": ["daily_check_ins", "name"]}
    async with db.sessions() as session:
        row = (
            await session.execute(
                text("SELECT name, settings FROM ln_agents WHERE id = :a"), {"a": agent_id}
            )
        ).one()
    assert row.name == "Atlas" and row.settings["daily_check_ins"] is False
    print("agent identity checks passed")


if __name__ == "__main__":
    asyncio.run(checks())
