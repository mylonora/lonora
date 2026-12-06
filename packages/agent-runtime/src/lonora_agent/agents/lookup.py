"""Find a space's active agents and their chat threads."""

from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def agent_chat_thread(session: AsyncSession, agent_id: str) -> str | None:
    return await session.scalar(
        text("""SELECT id FROM ln_threads WHERE agent_id = :agent AND kind = 'chat'
            ORDER BY created_at LIMIT 1"""),
        {"agent": agent_id},
    )


async def active_agent(session: AsyncSession, space_id: str, agent_id: str) -> Any:
    return (
        await session.execute(
            text("""SELECT id, name, description FROM ln_agents
                WHERE id = :id AND space_id = :space AND archived_at IS NULL"""),
            {"id": agent_id, "space": space_id},
        )
    ).one_or_none()


async def agent_is_active(session: AsyncSession, agent_id: str) -> bool:
    return bool(
        await session.scalar(
            text("SELECT 1 FROM ln_agents WHERE id = :id AND archived_at IS NULL"), {"id": agent_id}
        )
    )
