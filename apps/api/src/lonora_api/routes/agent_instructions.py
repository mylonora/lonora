"""An agent's instruction history: list, edit and restore versions (06 §8.1)."""

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, Depends, Request
from lonora_agent.agents.instructions import (
    AGENT_INSTRUCTIONS_MAX_LENGTH,
    instruction_versions,
    write_agent_instructions,
)
from lonora_auth.identity import OwnerIdentity
from lonora_contracts.domain import Contract
from lonora_core.user_error import LonoraError
from pydantic import Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..middleware.auth import require_owner, runtime

router = APIRouter(prefix="/agents")
EDITED_BY_USER = "Edited by the user"


class InstructionsEdit(Contract):
    instructions: str = Field(max_length=AGENT_INSTRUCTIONS_MAX_LENGTH)
    expected_instructions: str


class InstructionsRestore(Contract):
    version_id: str
    expected_instructions: str


async def _member_agent(session: AsyncSession, user_id: str, agent_id: str) -> None:
    exists = await session.scalar(
        text("""SELECT 1 FROM ln_agents a JOIN ln_space_members m
            ON m.space_id = a.space_id AND m.user_id = :user WHERE a.id = :agent"""),
        {"user": user_id, "agent": agent_id},
    )
    if exists is None:
        raise LonoraError("agent_not_found", 404)


@router.get("/{agent_id}/instructions/versions")
async def versions(
    request: Request, agent_id: str, owner: OwnerIdentity = Depends(require_owner)
) -> list[dict[str, Any]]:
    async with runtime(request).db.sessions() as session:
        await _member_agent(session, owner.id, agent_id)
        return [asdict(version) for version in await instruction_versions(session, agent_id)]


@router.put("/{agent_id}/instructions")
async def edit(
    request: Request,
    agent_id: str,
    body: InstructionsEdit,
    owner: OwnerIdentity = Depends(require_owner),
) -> dict[str, str | None]:
    async with runtime(request).db.sessions() as session, session.begin():
        await _member_agent(session, owner.id, agent_id)
        version = await write_agent_instructions(
            session,
            agent_id=agent_id,
            instructions=body.instructions,
            reason=EDITED_BY_USER,
            author="user",
            expected_instructions=body.expected_instructions,
        )
    return {"version_id": version}


@router.post("/{agent_id}/instructions/restore")
async def restore(
    request: Request,
    agent_id: str,
    body: InstructionsRestore,
    owner: OwnerIdentity = Depends(require_owner),
) -> dict[str, str | None]:
    async with runtime(request).db.sessions() as session, session.begin():
        await _member_agent(session, owner.id, agent_id)
        number = await session.scalar(
            text("""SELECT version FROM ln_agent_instruction_versions
                WHERE agent_id = :agent AND id::text = :version"""),
            {"agent": agent_id, "version": body.version_id},
        )
        version = await write_agent_instructions(
            session,
            agent_id=agent_id,
            instructions=None,
            reason=f"restored v{number}",
            author="user",
            expected_instructions=body.expected_instructions,
            version_id=body.version_id,
        )
    return {"version_id": version}
