"""Handler of `update_agent`: read and change the agent's own settings (06 §8.2)."""

from typing import Any, cast

from lonora_bus.v2_events import publish_change
from lonora_core.user_error import LonoraError
from lonora_security.secrets import SecretScan
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from ..engine.tools import AgentToolResult, ToolArgs
from ..tools.run import ToolRun, tool_error, tool_result
from .instructions import (
    AGENT_INSTRUCTIONS_MAX_LENGTH,
    InstructionConflict,
    space_member_ids,
    write_agent_instructions,
)
from .tool_definitions import (
    INSTRUCTIONS_HAVE_CREDENTIALS,
    INSTRUCTIONS_NOT_A_MEMBER,
    INSTRUCTIONS_NOT_FROM_HELPER,
    INSTRUCTIONS_OWN_CALL,
    INSTRUCTIONS_PAGE,
    INSTRUCTIONS_TOO_LONG,
    READ_INSTRUCTIONS_FIRST,
    UPDATE_AGENT,
    UPDATED_BY_AGENT,
)

SETTING_FIELDS = {
    "daily_check_ins": "daily_check_ins",
    "notify_on_finish": "notify_on_finish",
    "read_aloud": "read_aloud",
    "voice": "voice",
    "disable_tools": "disabled_builtin_tools",
}
BASELINE_KEY = "instructions_baseline"


async def _baseline(session: AsyncSession, run_id: str) -> str | None:
    value = await session.scalar(
        text("SELECT execution_state::jsonb ->> CAST(:key AS text) FROM ln_runs WHERE id = :run"),
        {"key": BASELINE_KEY, "run": run_id},
    )
    return cast(str | None, value)


async def _remember_read(session: AsyncSession, run_id: str, instructions: str) -> None:
    await session.execute(
        text("""UPDATE ln_runs SET execution_state =
            (coalesce(execution_state::jsonb, '{}'::jsonb)
                || jsonb_build_object(CAST(:key AS text), CAST(:text AS text)))::json
            WHERE id = :run"""),
        {"key": BASELINE_KEY, "text": instructions, "run": run_id},
    )


async def _read(run: ToolRun, offset: int) -> AgentToolResult:
    async with run.db.sessions.begin() as session:
        row = (
            await session.execute(
                text("""SELECT name, description, color, instructions, settings
                    FROM ln_agents WHERE id = :agent"""),
                {"agent": run.agent_id},
            )
        ).one_or_none()
        if row is None:
            raise LonoraError("agent_not_found", 404)
        if offset == 0 and len(row.instructions) <= INSTRUCTIONS_PAGE:
            await _remember_read(session, run.run_id, row.instructions)
    settings = cast(dict[str, Any], row.settings or {})
    page = row.instructions[offset : offset + INSTRUCTIONS_PAGE]
    body: dict[str, Any] = {
        "name": row.name,
        "description": row.description,
        "color": row.color,
        "model": run.model_name,
        **{key: settings.get(stored) for key, stored in SETTING_FIELDS.items()},
        "instructions": page,
    }
    end = offset + len(page)
    if end < len(row.instructions):
        body["instructions_next_offset"] = end
    elif offset > 0:
        async with run.db.sessions.begin() as session:
            await _remember_read(session, run.run_id, row.instructions)
    return tool_result(body)


async def _write_instructions(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    new_text = str(args["instructions"])
    if run.helper:
        return tool_error(INSTRUCTIONS_NOT_FROM_HELPER)
    if len(new_text) > AGENT_INSTRUCTIONS_MAX_LENGTH:
        return tool_error(INSTRUCTIONS_TOO_LONG)
    if SecretScan(run.secrets).spans(new_text):
        return tool_error(INSTRUCTIONS_HAVE_CREDENTIALS)
    async with run.db.sessions.begin() as session:
        member = run.user_id is not None and await session.scalar(
            text("SELECT 1 FROM ln_space_members WHERE space_id = :space AND user_id = :user"),
            {"space": run.space_id, "user": run.user_id},
        )
        if not member:
            return tool_error(INSTRUCTIONS_NOT_A_MEMBER)
        baseline = await _baseline(session, run.run_id)
        if baseline is None:
            return tool_error(READ_INSTRUCTIONS_FIRST)
        reason = str(args.get("reason") or "").strip() or UPDATED_BY_AGENT
        try:
            version = await write_agent_instructions(
                session,
                agent_id=run.agent_id,
                instructions=new_text,
                reason=reason,
                author="agent",
                expected_instructions=baseline,
            )
        except InstructionConflict as conflict:
            return tool_error(conflict.message)
        await _remember_read(session, run.run_id, new_text)
    return tool_result({"updated": ["instructions"], "changed": version is not None})


async def _write_settings(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    columns = {key: args[key] for key in ("name", "description", "color") if key in args}
    settings = {stored: args[key] for key, stored in SETTING_FIELDS.items() if key in args}
    async with run.db.sessions.begin() as session:
        if columns:
            assignments = ", ".join(f"{key} = :{key}" for key in columns)
            await session.execute(
                text(f"UPDATE ln_agents SET {assignments} WHERE id = :agent"),
                {**columns, "agent": run.agent_id},
            )
        if settings:
            await session.execute(
                text("""UPDATE ln_agents SET settings = settings || :settings
                    WHERE id = :agent""").bindparams(bindparam("settings", type_=JSONB)),
                {"settings": settings, "agent": run.agent_id},
            )
        await publish_change(session, await space_member_ids(session, run.agent_id), "preferences")
    return tool_result({"updated": sorted([*columns, *(k for k in SETTING_FIELDS if k in args)])})


async def update_agent(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    if args.get("instructions_offset") is not None:
        return await _read(run, int(cast(int, args["instructions_offset"])))
    fields = {key for key, value in args.items() if value is not None and key != "reason"}
    if not fields:
        return await _read(run, 0)
    if "instructions" in fields:
        if fields != {"instructions"}:
            return tool_error(INSTRUCTIONS_OWN_CALL)
        return await _write_instructions(run, args)
    return await _write_settings(run, args)


__all__ = ["UPDATE_AGENT", "update_agent"]
