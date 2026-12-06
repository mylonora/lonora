# Derived from Rakazo (Apache-2.0): packages/db/src/bots/bot-instructions.ts
"""Write an agent's instructions and keep its newest 20 versions (06 §8.1)."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import uuid4

from lonora_bus.v2_events import publish_change
from lonora_core.user_error import LonoraError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .tool_definitions import INSTRUCTIONS_CHANGED, RESTORE_NEEDS_REVIEW, VERSION_UNAVAILABLE

AGENT_INSTRUCTIONS_MAX_LENGTH = 20_000
INSTRUCTION_VERSIONS_KEPT = 20
Author = Literal["user", "agent"]


class InstructionConflict(LonoraError):
    def __init__(self, message: str) -> None:
        super().__init__("instructions_changed", 409, diagnostic_message=message)
        self.message = message


@dataclass(frozen=True)
class InstructionVersion:
    id: str
    version: int
    instructions: str
    author: Author
    reason: str | None
    created_at: datetime


async def space_member_ids(session: AsyncSession, agent_id: str) -> list[str]:
    return list(
        await session.scalars(
            text("""SELECT m.user_id FROM ln_space_members m
                JOIN ln_agents a ON a.space_id = m.space_id WHERE a.id = :agent"""),
            {"agent": agent_id},
        )
    )


async def write_agent_instructions(
    session: AsyncSession,
    *,
    agent_id: str,
    instructions: str | None,
    reason: str,
    author: Author,
    expected_instructions: str | None = None,
    version_id: str | None = None,
    undo: bool = False,
) -> str | None:
    """Replace the instructions, keeping the text they replace; None when nothing changed."""
    current = await session.scalar(
        text("SELECT instructions FROM ln_agents WHERE id = :agent FOR UPDATE"),
        {"agent": agent_id},
    )
    if current is None:
        raise LonoraError("agent_not_found", 404)
    if version_id is not None and expected_instructions is None:
        raise InstructionConflict(RESTORE_NEEDS_REVIEW)
    if expected_instructions is not None and expected_instructions != current:
        raise InstructionConflict(INSTRUCTIONS_CHANGED)
    if undo:
        newest = await session.scalar(
            text("""SELECT id::text FROM ln_agent_instruction_versions WHERE agent_id = :agent
                ORDER BY version DESC LIMIT 1"""),
            {"agent": agent_id},
        )
        if newest != version_id:
            raise InstructionConflict(INSTRUCTIONS_CHANGED)
    target = instructions
    if version_id is not None:
        target = await session.scalar(
            text("""SELECT instructions FROM ln_agent_instruction_versions
                WHERE agent_id = :agent AND id::text = :version"""),
            {"agent": agent_id, "version": version_id},
        )
    if target is None or len(target) > AGENT_INSTRUCTIONS_MAX_LENGTH:
        raise InstructionConflict(VERSION_UNAVAILABLE)
    if target == current:
        return None
    new_id = str(uuid4())
    await session.execute(
        text("""INSERT INTO ln_agent_instruction_versions
            (id, agent_id, version, instructions, author, reason, created_at)
            SELECT CAST(:id AS uuid), CAST(:agent AS varchar), coalesce(max(version), 0) + 1, :old, :author,
                :reason, now()
            FROM ln_agent_instruction_versions WHERE agent_id = :agent"""),
        dict(id=new_id, agent=agent_id, old=current, author=author, reason=reason[:200]),
    )
    await session.execute(
        text("UPDATE ln_agents SET instructions = :text WHERE id = :agent"),
        {"text": target, "agent": agent_id},
    )
    await session.execute(
        text("""DELETE FROM ln_agent_instruction_versions WHERE agent_id = :agent AND id NOT IN (
            SELECT id FROM ln_agent_instruction_versions WHERE agent_id = :agent
            ORDER BY version DESC LIMIT :kept)"""),
        {"agent": agent_id, "kept": INSTRUCTION_VERSIONS_KEPT},
    )
    await publish_change(session, await space_member_ids(session, agent_id), "preferences")
    return new_id


async def instruction_versions(session: AsyncSession, agent_id: str) -> list[InstructionVersion]:
    rows = await session.execute(
        text("""SELECT id::text AS id, version, instructions, author, reason, created_at
            FROM ln_agent_instruction_versions WHERE agent_id = :agent ORDER BY version DESC"""),
        {"agent": agent_id},
    )
    return [InstructionVersion(**row) for row in rows.mappings()]
