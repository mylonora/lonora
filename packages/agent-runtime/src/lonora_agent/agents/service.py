"""Create, archive and list the agents of a space (08 §2.4)."""

from lonora_bus.v2_events import publish_change
from lonora_contracts.domain import new_id
from lonora_security.secrets import SecretScan
from pydantic import BaseModel, ConfigDict
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from ..engine.tools import AgentToolResult, ToolArgs
from ..prompts import agents_prompt as prompt_text
from ..runs.claim import cancel_run_locked, load_run
from ..runs.messages import create_message
from ..runs.service import RUN_READY_CHANNEL, create_run
from ..tools.run import ToolRun, tool_error, tool_result
from .instructions import space_member_ids, write_agent_instructions
from .lookup import agent_chat_thread
from .tool_definitions import AGENT_NAME_MAX_LENGTH, INSTRUCTIONS_HAVE_CREDENTIALS

# v1 columns every row still carries until their deferred drop.
DEFAULT_AVATAR = "orb"
DEFAULT_COLOR = "#7c83fd"


class AgentSettings(BaseModel):
    model_config = ConfigDict(extra="allow")
    daily_check_ins: bool = True
    notify_on_finish: bool = True
    fleet_management: bool = True
    disabled_tools: list[str] = []


async def _created(session: AsyncSession, agent_id: str) -> AgentToolResult:
    row = (
        await session.execute(
            text("SELECT id, name FROM ln_agents WHERE id = :id"), {"id": agent_id}
        )
    ).one()
    return tool_result(
        {
            "agent_id": row.id,
            "name": row.name,
            "thread_id": await agent_chat_thread(session, row.id),
        }
    )


async def create_agent(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    """Rakazo `spawn_bot`: the call id makes a retried call return the same agent."""
    name = " ".join(str(args["name"]).split())
    if not 1 <= len(name) <= AGENT_NAME_MAX_LENGTH:
        return tool_error(prompt_text.AGENT_NAME_INVALID)
    if SecretScan(run.secrets).spans(str(args.get("instructions") or "")):
        return tool_error(INSTRUCTIONS_HAVE_CREDENTIALS)
    spawn_key = run.call_id or run.run_id
    async with run.db.sessions.begin() as session:
        agent_id = await session.scalar(
            text("""INSERT INTO ln_agents (id, owner_id, name, avatar, color, instructions, paused,
                    created_at, description, space_id, settings, spawn_key)
                SELECT :id, owner_id, :name, :avatar, :color, '', false, now(), :description,
                    space_id, :settings, :key
                FROM ln_agents WHERE id = :creator
                ON CONFLICT (space_id, spawn_key) WHERE spawn_key IS NOT NULL DO NOTHING
                RETURNING id""").bindparams(bindparam("settings", type_=JSONB)),
            {
                "id": new_id(),
                "name": name,
                "avatar": DEFAULT_AVATAR,
                "color": DEFAULT_COLOR,
                "description": str(args.get("description") or ""),
                "settings": {**AgentSettings().model_dump(), "created_by": run.agent_id},
                "key": spawn_key,
                "creator": run.agent_id,
            },
        )
        if agent_id is None:
            existing = await session.scalar(
                text("SELECT id FROM ln_agents WHERE space_id = :space AND spawn_key = :key"),
                {"space": run.space_id, "key": spawn_key},
            )
            return await _created(session, str(existing))
        thread_id = new_id()
        await session.execute(
            text("""INSERT INTO ln_threads (id, owner_id, agent_id, title, next_seq, created_at,
                    context_summary, summary_seq, space_id, kind)
                SELECT :thread, owner_id, id, '', 1, now(), '', 0, space_id, 'chat'
                FROM ln_agents WHERE id = :agent"""),
            {"thread": thread_id, "agent": agent_id},
        )
        await session.execute(
            text("""INSERT INTO ln_computers (id, space_id, agent_id, kind)
                VALUES (:id, :space, :agent, 'docker')"""),
            {"id": new_id(), "space": run.space_id, "agent": agent_id},
        )
        if run.user_id is not None:
            await session.execute(
                text("""INSERT INTO ln_agent_homes (space_id, agent_id, user_id, storage_id)
                    VALUES (:space, :agent, :user, :storage)"""),
                {
                    "space": run.space_id,
                    "agent": agent_id,
                    "user": run.user_id,
                    "storage": new_id(),
                },
            )
        if args.get("instructions"):
            await write_agent_instructions(
                session,
                agent_id=agent_id,
                instructions=str(args["instructions"]),
                reason="created",
                author="agent",
            )
        first = str(args.get("prompt") or "").strip()
        if first and run.user_id is not None:
            nonce = f"spawn:{spawn_key}"
            message_id = await create_message(
                session,
                thread_id=thread_id,
                agent_id=agent_id,
                role="user",
                blocks=[{"kind": "text", "text": first}],
                client_nonce=nonce,
                user_id=run.user_id,
            )
            started = await create_run(
                session,
                thread_id=thread_id,
                agent_id=agent_id,
                user_id=run.user_id,
                trigger="created",
                prompt=first,
                source_message_id=message_id,
                client_nonce=nonce,
            )
            await session.execute(
                text("SELECT pg_notify(:channel, :id)"),
                {"channel": RUN_READY_CHANNEL, "id": started.id},
            )
        await publish_change(session, await space_member_ids(session, agent_id), "preferences")
        return await _created(session, agent_id)


async def archive_agent(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    target = str(args.get("agent_id") or run.agent_id)
    async with run.db.sessions.begin() as session:
        agent = (
            await session.execute(
                text("""SELECT id, name FROM ln_agents
                    WHERE id = :id AND space_id = :space AND archived_at IS NULL FOR UPDATE"""),
                {"id": target, "space": run.space_id},
            )
        ).one_or_none()
        if agent is None:
            return tool_error(prompt_text.AGENT_NOT_FOUND)
        if args["confirm_name"] != agent.name:
            return tool_error(prompt_text.ARCHIVE_NAME_MISMATCH)
        members = await space_member_ids(session, agent.id)
        await session.execute(
            text("UPDATE ln_agents SET archived_at = now() WHERE id = :id"), {"id": agent.id}
        )
        await session.execute(
            text("""UPDATE ln_routines SET active = false, resume_on_restore = true
                WHERE agent_id = :id AND active"""),
            {"id": agent.id},
        )
        active = await session.scalars(
            text("""SELECT id FROM ln_runs WHERE agent_id = :id AND id <> :own
                AND status IN ('queued','leased','running','waiting_input','waiting_takeover')"""),
            {"id": agent.id, "own": run.run_id},
        )
        for run_id in list(active):
            record = await load_run(session, run_id)
            if record is not None:
                await cancel_run_locked(session, run=record, reason="agent_archived")
        await publish_change(session, members, "preferences")
    return tool_result({"archived": True, "agent_id": agent.id, "name": agent.name})


async def list_agents(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    async with run.db.sessions() as session:
        if args.get("agent_id"):
            row = (
                await session.execute(
                    text("""SELECT a.id, a.name, a.description, a.instructions, a.settings,
                            a.archived_at,
                            (SELECT max(version) FROM ln_agent_instruction_versions v
                             WHERE v.agent_id = a.id) AS version
                        FROM ln_agents a WHERE a.id = :id AND a.space_id = :space"""),
                    {"id": args["agent_id"], "space": run.space_id},
                )
            ).one_or_none()
            if row is None:
                return tool_error(prompt_text.AGENT_NOT_FOUND)
            return tool_result(
                {
                    "agent_id": row.id,
                    "name": row.name,
                    "description": row.description,
                    "instructions": row.instructions,
                    "instructions_version": row.version,
                    "settings": AgentSettings.model_validate(row.settings or {}).model_dump(),
                    "archived": row.archived_at is not None,
                }
            )
        agents = (
            await session.execute(
                text("""SELECT id, name, description, archived_at IS NOT NULL AS archived,
                        settings ->> 'created_by' AS created_by
                    FROM ln_agents WHERE space_id = :space ORDER BY created_at"""),
                {"space": run.space_id},
            )
        ).all()
        groups = (
            await session.execute(
                text("""SELECT g.id, g.name, array_agg(m.agent_id ORDER BY m.agent_id) AS members
                    FROM ln_chat_groups g
                    JOIN ln_chat_group_members m ON m.group_id = g.id
                    WHERE g.space_id = :space AND g.archived_at IS NULL
                    GROUP BY g.id, g.name, g.created_at ORDER BY g.created_at"""),
                {"space": run.space_id},
            )
        ).all()
    return tool_result(
        {
            "agents": [
                {
                    "agent_id": row.id,
                    "name": row.name,
                    "description": row.description,
                    "archived": row.archived,
                    "createdByMe": row.created_by == run.agent_id,
                    "you": row.id == run.agent_id,
                }
                for row in agents
            ],
            "groups": [
                {"group_id": row.id, "name": row.name, "agent_ids": list(row.members)}
                for row in groups
            ],
        }
    )
