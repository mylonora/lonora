"""Group chats of 2 to 10 agents, mentions and handoffs (08 §13.4)."""

import re
from collections.abc import Sequence
from typing import Any

from lonora_bus.v2_events import publish_change
from lonora_contracts.domain import new_id
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..engine.tools import AgentToolResult, ToolArgs
from ..prompts import agents_prompt as prompt_text
from ..runs.messages import create_message
from ..runs.service import RUN_READY_CHANNEL, RunRecord, create_run
from ..runs.steering import admit_message
from ..tools.run import ToolRun, tool_error, tool_result
from .instructions import space_member_ids

GROUP_MIN = 2
GROUP_MAX = 10


def resolve_mentions(content: str, members: Sequence[tuple[str, str]]) -> list[str]:
    """`@Name`, matched whole and case-insensitively, as member ids in mention order."""
    found: list[tuple[int, str]] = []
    taken: list[tuple[int, int]] = []
    for agent_id, name in sorted(members, key=lambda member: -len(member[1])):
        pattern = re.compile(rf"(?<![\w@])@{re.escape(name)}(?!\w)", re.IGNORECASE)
        for match in pattern.finditer(content):
            span = match.span()
            if any(start < span[1] and span[0] < end for start, end in taken):
                continue
            taken.append(span)
            found.append((span[0], agent_id))
    ordered: list[str] = []
    for _, agent_id in sorted(found):
        if agent_id not in ordered:
            ordered.append(agent_id)
    return ordered


async def group_members(session: AsyncSession, group_id: str) -> list[Any]:
    return list(
        (
            await session.execute(
                text("""SELECT a.id, a.name, a.description FROM ln_chat_group_members m
                    JOIN ln_agents a ON a.id = m.agent_id
                    WHERE m.group_id = :group AND a.archived_at IS NULL ORDER BY a.created_at"""),
                {"group": group_id},
            )
        ).all()
    )


async def member_groups(session: AsyncSession, agent_id: str) -> list[Any]:
    return list(
        (
            await session.execute(
                text("""SELECT g.id, g.name FROM ln_chat_groups g
                    JOIN ln_chat_group_members m ON m.group_id = g.id AND m.agent_id = :agent
                    WHERE g.archived_at IS NULL ORDER BY g.created_at"""),
                {"agent": agent_id},
            )
        ).all()
    )


async def group_thread(session: AsyncSession, group_id: str) -> str | None:
    return await session.scalar(
        text("SELECT id FROM ln_threads WHERE group_id = :group AND kind = 'group' LIMIT 1"),
        {"group": group_id},
    )


async def _find_group(session: AsyncSession, run: ToolRun, args: ToolArgs) -> Any:
    return (
        await session.execute(
            text("""SELECT id, name FROM ln_chat_groups
                WHERE space_id = :space AND archived_at IS NULL
                  AND (id = :id OR lower(name) = lower(:name))
                ORDER BY id = :id DESC LIMIT 1 FOR UPDATE"""),
            {
                "space": run.space_id,
                "id": str(args.get("group_id") or ""),
                "name": str(args.get("group_name") or ""),
            },
        )
    ).one_or_none()


async def _agents(session: AsyncSession, run: ToolRun, ids: Sequence[str], names: Sequence[str]):
    rows = (
        await session.execute(
            text("""SELECT id FROM ln_agents WHERE space_id = :space AND archived_at IS NULL
                AND (id = ANY(CAST(:ids AS text[])) OR lower(name) = ANY(CAST(:names AS text[])))"""),
            {"space": run.space_id, "ids": list(ids), "names": [name.lower() for name in names]},
        )
    ).all()
    return [row.id for row in rows]


async def create_group(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    if run.user_id is None:
        return tool_error(prompt_text.GROUP_SIZE)
    asked = [*args.get("agent_ids", []), *args.get("agent_names", [])]
    async with run.db.sessions.begin() as session:
        members = await _agents(
            session, run, args.get("agent_ids", []), args.get("agent_names", [])
        )
        if len(members) != len(set(asked)) or not GROUP_MIN <= len(members) <= GROUP_MAX:
            return tool_error(prompt_text.GROUP_SIZE)
        group_id, thread_id = new_id(), new_id()
        await session.execute(
            text("""INSERT INTO ln_chat_groups (id, space_id, user_id, name, created_at)
                VALUES (:id, :space, :user, :name, now())"""),
            {"id": group_id, "space": run.space_id, "user": run.user_id, "name": args["name"]},
        )
        await session.execute(
            text("""INSERT INTO ln_chat_group_members (group_id, agent_id)
                SELECT :group, unnest(CAST(:members AS text[]))"""),
            {"group": group_id, "members": members},
        )
        await session.execute(
            text("""INSERT INTO ln_threads (id, owner_id, group_id, title, next_seq, created_at,
                    context_summary, summary_seq, space_id, kind)
                SELECT :thread, owner_id, :group, :name, 1, now(), '', 0, space_id, 'group'
                FROM ln_agents WHERE id = :agent"""),
            {"thread": thread_id, "group": group_id, "name": args["name"], "agent": run.agent_id},
        )
        await publish_change(session, await space_member_ids(session, run.agent_id), "preferences")
    return tool_result(
        {"group_id": group_id, "thread_id": thread_id, "name": args["name"], "agent_ids": members}
    )


async def update_group(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    add, remove = list(args.get("add_agent_ids", [])), list(args.get("remove_agent_ids", []))
    if not (args.get("name") or add or remove):
        return tool_error(prompt_text.GROUP_NOTHING)
    async with run.db.sessions.begin() as session:
        group = await _find_group(session, run, args)
        if group is None:
            return tool_error(prompt_text.GROUP_NOT_FOUND)
        current = {row.id for row in await group_members(session, group.id)}
        adding = await _agents(session, run, add, [])
        if len(adding) != len(set(add)):
            return tool_error(prompt_text.AGENT_NOT_FOUND)
        after = (current | set(adding)) - set(remove)
        if not GROUP_MIN <= len(after) <= GROUP_MAX:
            return tool_error(prompt_text.GROUP_SIZE)
        await session.execute(
            text("""DELETE FROM ln_chat_group_members WHERE group_id = :group
                AND agent_id = ANY(CAST(:remove AS text[]))"""),
            {"group": group.id, "remove": remove},
        )
        await session.execute(
            text("""INSERT INTO ln_chat_group_members (group_id, agent_id)
                SELECT :group, unnest(CAST(:add AS text[])) ON CONFLICT DO NOTHING"""),
            {"group": group.id, "add": adding},
        )
        name = str(args.get("name") or group.name)
        await session.execute(
            text("UPDATE ln_chat_groups SET name = :name WHERE id = :id"),
            {"name": name, "id": group.id},
        )
        await session.execute(
            text("UPDATE ln_threads SET title = :name WHERE group_id = :id AND kind = 'group'"),
            {"name": name, "id": group.id},
        )
        await publish_change(session, await space_member_ids(session, run.agent_id), "preferences")
    return tool_result({"group_id": group.id, "name": name, "agent_ids": sorted(after)})


async def post_to_group(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    async with run.db.sessions.begin() as session:
        group = await _find_group(session, run, args)
        if group is None:
            return tool_error(prompt_text.GROUP_NOT_FOUND)
        if run.agent_id not in {row.id for row in await group_members(session, group.id)}:
            return tool_error(prompt_text.GROUP_NOT_MEMBER)
        thread = await group_thread(session, group.id)
        if thread is None:
            return tool_error(prompt_text.GROUP_NOT_FOUND)
        message_id = await create_message(
            session,
            thread_id=thread,
            agent_id=run.agent_id,
            role="agent",
            blocks=[{"kind": "text", "text": str(args["message"])}],
            client_nonce=f"group-post:{run.run_id}:{run.call_id}",
            run_id=run.run_id,
            automated=True,
        )
    return tool_result({"posted": True, "group_id": group.id, "message_id": message_id})


async def handoff_to_agent(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    if run.user_id is None or run.thread_id is None:
        return tool_error(prompt_text.HANDOFF_NO_GROUP)
    if args["agent_id"] == run.agent_id:
        return tool_error(prompt_text.AGENT_MESSAGE_TO_SELF)
    async with run.db.sessions.begin() as session:
        group_id = args.get("group_id") or await session.scalar(
            text("SELECT group_id FROM ln_threads WHERE id = :id AND kind = 'group'"),
            {"id": run.thread_id},
        )
        thread = await group_thread(session, str(group_id)) if group_id else None
        if thread is None:
            return tool_error(prompt_text.HANDOFF_NO_GROUP)
        members = {row.id: row.name for row in await group_members(session, str(group_id))}
        if args["agent_id"] not in members:
            return tool_error(prompt_text.HANDOFF_NOT_MEMBER)
        if args["confirm_name"] != members[args["agent_id"]]:
            return tool_error(prompt_text.AGENT_NAME_MISMATCH)
        sender = await session.scalar(
            text("SELECT name FROM ln_agents WHERE id = :id"), {"id": run.agent_id}
        )
        nonce = f"handoff:{run.run_id}:{run.call_id}"
        message_id = await create_message(
            session,
            thread_id=thread,
            agent_id=run.agent_id,
            role="agent",
            blocks=[
                {
                    "kind": "handoff",
                    "to_agent_id": args["agent_id"],
                    "to_name": members[args["agent_id"]],
                    "text": str(args["message"]),
                }
            ],
            client_nonce=nonce,
            run_id=run.run_id,
            automated=True,
        )
        started = await create_run(
            session,
            thread_id=thread,
            agent_id=str(args["agent_id"]),
            user_id=run.user_id,
            trigger="user",
            prompt=prompt_text.handoff_prompt(str(sender), str(args["message"])),
            source_message_id=message_id,
            client_nonce=nonce,
        )
        await session.execute(
            text("SELECT pg_notify(:channel, :id)"),
            {"channel": RUN_READY_CHANNEL, "id": started.id},
        )
    return tool_result({"handed_off": True, "agent_id": args["agent_id"], "group_id": group_id})


async def admit_group_message(
    session: AsyncSession, *, thread_id: str, user_id: str, message_id: str, content: str
) -> list[RunRecord]:
    """Mentioned members, or every member when nobody is named, take a person's message."""
    group_id = await session.scalar(
        text("SELECT group_id FROM ln_threads WHERE id = :id AND kind = 'group'"),
        {"id": thread_id},
    )
    if group_id is None:
        return []
    members = await group_members(session, group_id)
    named = resolve_mentions(content, [(row.id, row.name) for row in members])
    started: list[RunRecord] = []
    for agent_id in named or [row.id for row in members]:
        run = await admit_message(
            session,
            thread_id=thread_id,
            agent_id=agent_id,
            user_id=user_id,
            message_id=message_id,
            prompt=content,
            client_nonce=f"message:{message_id}:{agent_id}",
        )
        if run is not None:
            started.append(run)
    return started


async def unaddressed(session: AsyncSession, thread_id: str, source_message_id: str | None) -> bool:
    """A person's group message that names nobody went to every member."""
    if source_message_id is None:
        return False
    row = (
        await session.execute(
            text("""SELECT m.content, m.role, t.group_id FROM ln_messages m
                JOIN ln_threads t ON t.id = m.thread_id
                WHERE m.id = :id AND t.id = :thread AND t.kind = 'group'"""),
            {"id": source_message_id, "thread": thread_id},
        )
    ).one_or_none()
    if row is None or row.role != "user":
        return False
    members = await group_members(session, row.group_id)
    return not resolve_mentions(row.content, [(member.id, member.name) for member in members])
