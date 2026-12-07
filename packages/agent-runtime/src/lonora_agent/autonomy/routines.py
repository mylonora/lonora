# Derived from Rakazo (Apache-2.0): packages/adapters/src/runs/tools/schedule-tools.ts
"""Handlers of the routine tools: create, update, cancel and list (08 §3.4)."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from lonora_bus.v2_events import publish_change
from lonora_contracts.domain import new_id
from sqlalchemy import text
from sqlalchemy.engine import Row
from sqlalchemy.ext.asyncio import AsyncSession

from ..agents.instructions import space_member_ids
from ..engine.tools import AgentToolResult, ToolArgs
from ..prompts import autonomy_prompt as messages
from ..tools.run import ToolRun, tool_error, tool_result
from .schedule import ScheduleError, Timing, end_error, first_wake, parse_time, parse_timing

MAX_ACTIVE_ROUTINES_PER_AGENT = 50
ROUTINE_FIELDS = """id, agent_id, thread_id, prompt, title, run_at, interval_seconds, cron,
    timezone, kind, in_chat, active, ends_at, next_wake_at, last_run_at, webhook_enabled,
    failure_paused, missed_at"""


@dataclass(frozen=True)
class Target:
    agent_id: str
    owner_id: str
    own: bool


def timing_of(row: Row[Any]) -> Timing:
    return Timing(
        cron=row.cron,
        interval_seconds=row.interval_seconds,
        run_at=row.run_at,
        timezone=row.timezone,
    )


async def fleet_management(session: AsyncSession, agent_id: str) -> bool:
    return bool(
        await session.scalar(
            text("SELECT (settings ->> 'fleet_management')::boolean FROM ln_agents WHERE id = :a"),
            {"a": agent_id},
        )
    )


async def resolve_target(session: AsyncSession, run: ToolRun, args: ToolArgs) -> Target:
    agent_id, name = args.get("agent_id"), args.get("agent_name")
    own = (agent_id is None and name is None) or agent_id == run.agent_id
    if not own and not await fleet_management(session, run.agent_id):
        raise ScheduleError(messages.AGENT_NOT_FOUND)
    row = (
        await session.execute(
            text("""SELECT id, owner_id FROM ln_agents
                WHERE space_id = :space AND archived_at IS NULL
                  AND (CAST(:id AS varchar) IS NULL OR id = :id)
                  AND (CAST(:name AS varchar) IS NULL OR name = :name)
                ORDER BY id LIMIT 2"""),
            {"space": run.space_id, "id": run.agent_id if own else agent_id, "name": name},
        )
    ).all()
    if len(row) != 1:
        raise ScheduleError(messages.AGENT_NOT_FOUND)
    return Target(agent_id=row[0].id, owner_id=row[0].owner_id, own=row[0].id == run.agent_id)


async def active_routine_conflict(
    session: AsyncSession, agent_id: str, thread_id: str | None, name: str
) -> str | None:
    duplicate = await session.scalar(
        text("""SELECT id FROM ln_routines WHERE agent_id = :agent AND active
            AND thread_id IS NOT DISTINCT FROM :thread AND lower(title) = lower(:name) LIMIT 1"""),
        {"agent": agent_id, "thread": thread_id, "name": name},
    )
    if duplicate is not None:
        return messages.DUPLICATE_ROUTINE.format(name=name, id=duplicate)
    count = await session.scalar(
        text("SELECT count(*) FROM ln_routines WHERE agent_id = :agent AND active"),
        {"agent": agent_id},
    )
    return messages.ROUTINE_CAP if (count or 0) >= MAX_ACTIVE_ROUTINES_PER_AGENT else None


def _events(args: ToolArgs) -> bool | None:
    on = args.get("on")
    if on is None:
        return None
    if set(on) - {"webhook"}:
        raise ScheduleError(messages.UNSUPPORTED_EVENT)
    return bool(on.get("webhook"))


async def _create(run: ToolRun, args: ToolArgs, *, child: bool) -> AgentToolResult:
    now = datetime.now(UTC)
    name, prompt = str(args["name"]).strip(), str(args["prompt"])
    async with run.db.sessions.begin() as session:
        try:
            target = await resolve_target(session, run, args if child else {})
            webhook = bool(_events(args))
            timing = parse_timing(args, zone=run.time_zone, now=now, base=None)
            if not timing.repeating and timing.run_at is None and not webhook:
                raise ScheduleError(messages.ONE_TIMING)
            if args.get("inChat") is None:
                raise ScheduleError(messages.IN_CHAT_REQUIRED)
            ends_at = parse_time(args["endAt"]) if args.get("endAt") else None
            end_error(timing, ends_at=ends_at, watch=False, webhook=webhook)
        except ScheduleError as refused:
            return tool_error(str(refused))
        in_chat = bool(args["inChat"])
        thread_id = run.thread_id if in_chat and target.own else None
        conflict = await active_routine_conflict(session, target.agent_id, thread_id, name)
        if conflict is not None:
            return tool_error(conflict)
        wake = first_wake(timing, now=now, ends_at=ends_at)
        if wake is None and not webhook:
            return tool_error(messages.END_BEFORE_START)
        routine_id = new_id()
        await session.execute(
            text("""INSERT INTO ln_routines (id, owner_id, space_id, agent_id, thread_id, prompt,
                    title, run_at, interval_seconds, cron, timezone, enabled, next_run_at,
                    skipped_occurrences, kind, in_chat, active, ends_at, next_wake_at, created_by,
                    created_by_user_id, webhook_enabled)
                VALUES (:id, :owner, :space, :agent, :thread, :prompt, :name, :run_at, :interval,
                    :cron, :zone, false, coalesce(:wake, now()), 0, 'prompt', :in_chat, true,
                    :ends_at, :wake, 'agent', :user, :webhook)"""),
            {
                "id": routine_id,
                "owner": target.owner_id,
                "space": run.space_id,
                "agent": target.agent_id,
                "thread": thread_id,
                "prompt": prompt,
                "name": name,
                "run_at": timing.run_at,
                "interval": timing.interval_seconds,
                "cron": timing.cron,
                "zone": timing.timezone,
                "in_chat": in_chat,
                "ends_at": ends_at,
                "wake": wake,
                "user": run.user_id,
                "webhook": webhook,
            },
        )
        await publish_change(session, await space_member_ids(session, run.agent_id), "routines")
    return tool_result(
        {
            "routineId": routine_id,
            "name": name,
            "active": True,
            "nextWakeAt": wake.isoformat() if wake else None,
        }
    )


async def schedule_create(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    return await _create(run, args, child=False)


async def create_child_routine(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    return await _create(run, args, child=True)


async def _find(
    session: AsyncSession, agent_id: str, routine_id: str | None, name: str | None
) -> Row[Any] | None:
    rows = (
        await session.execute(
            text(f"""SELECT {ROUTINE_FIELDS} FROM ln_routines WHERE agent_id = :agent
                AND (CAST(:id AS varchar) IS NULL OR id = :id)
                AND (CAST(:name AS varchar) IS NULL OR title = :name)
                ORDER BY id LIMIT 2 FOR UPDATE"""),
            {"agent": agent_id, "id": routine_id, "name": name},
        )
    ).all()
    return rows[0] if len(rows) == 1 and (routine_id or name) else None


def _edit_prompt(prompt: str, edits: list[dict[str, str]]) -> str:
    for edit in edits:
        count = prompt.count(edit["find"])
        if count == 0:
            raise ScheduleError(messages.PROMPT_EDIT_NOT_FOUND.format(find=edit["find"]))
        if count > 1:
            raise ScheduleError(messages.PROMPT_EDIT_AMBIGUOUS.format(find=edit["find"]))
        prompt = prompt.replace(edit["find"], edit["replace"])
    return prompt


def _iso(value: Any) -> Any:
    return value.isoformat() if isinstance(value, datetime) else value


async def schedule_update(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    now = datetime.now(UTC)
    async with run.db.sessions.begin() as session:
        try:
            target = await resolve_target(session, run, args)
            row = await _find(session, target.agent_id, args.get("routineId"), None)
            if row is None:
                raise ScheduleError(messages.ROUTINE_NOT_FOUND)
            webhook = _events(args)
            if args.get("everyMinutes") is not None:
                args = {**args, "every": args["everyMinutes"], "unit": "minutes"}
            timed = any(args.get(key) is not None for key in ("cron", "every", "runAt"))
            timed = timed or any(args.get(k) is not None for k in ("delayMinutes", "delaySeconds"))
            base = timing_of(row)
            timing = parse_timing(args, zone=row.timezone, now=now, base=base)
            ends_at = row.ends_at
            if args.get("endAt") == "none":
                ends_at = None
            elif args.get("endAt"):
                ends_at = parse_time(args["endAt"])
            webhook = row.webhook_enabled if webhook is None else webhook
            end_error(timing, ends_at=ends_at, watch=row.kind == "watch", webhook=webhook)
            active = row.active if args.get("active") is None else bool(args["active"])
            if row.missed_at is not None and active and not timed:
                raise ScheduleError(messages.MISSED_NEEDS_TIME)
            prompt = _edit_prompt(row.prompt, args.get("promptEdits") or [])
        except ScheduleError as refused:
            return tool_error(str(refused))
        retimed = timed or timing != base or ends_at != row.ends_at
        wake = row.next_wake_at
        if retimed or (active and not row.active):
            wake = first_wake(timing, now=now, ends_at=ends_at)
        if active and wake is None and not webhook and row.kind == "prompt":
            return tool_error(messages.END_BEFORE_START)
        after = {
            "prompt": prompt,
            "active": active,
            "timing": timing.describe(),
            "endAt": _iso(ends_at),
            "webhook": webhook,
        }
        before = {
            "prompt": row.prompt,
            "active": row.active,
            "timing": base.describe(),
            "endAt": _iso(row.ends_at),
            "webhook": row.webhook_enabled,
        }
        changes: list[dict[str, Any]] = []
        for field, value in after.items():
            if value == before[field]:
                continue
            if field == "prompt":
                changes.append({"field": "prompt", "length": len(prompt)})
            else:
                changes.append({"field": field, "before": before[field], "after": value})
        await session.execute(
            text("""UPDATE ln_routines SET prompt = :prompt, active = :active, cron = :cron,
                    interval_seconds = :interval, run_at = :run_at, timezone = :zone,
                    ends_at = :ends_at, webhook_enabled = :webhook, next_wake_at = :wake,
                    next_run_at = coalesce(:wake, next_run_at),
                    missed_at = CASE WHEN :timed THEN NULL ELSE missed_at END,
                    failure_paused = CASE WHEN :active THEN false ELSE failure_paused END,
                    failure_paused_at = CASE WHEN :active THEN NULL ELSE failure_paused_at END,
                    failure_streak = CASE WHEN :active THEN 0 ELSE failure_streak END
                WHERE id = :id"""),
            {
                "id": row.id,
                "prompt": prompt,
                "active": active,
                "cron": timing.cron,
                "interval": timing.interval_seconds,
                "run_at": timing.run_at,
                "zone": timing.timezone,
                "ends_at": ends_at,
                "webhook": webhook,
                "wake": wake,
                "timed": timed,
            },
        )
        await publish_change(session, await space_member_ids(session, run.agent_id), "routines")
    return tool_result({"routineId": row.id, "changes": changes})


async def schedule_cancel(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    async with run.db.sessions.begin() as session:
        try:
            target = await resolve_target(session, run, args)
        except ScheduleError as refused:
            return tool_error(str(refused))
        row = await _find(session, target.agent_id, args.get("routineId"), args.get("name"))
        if row is None:
            return tool_error(messages.ROUTINE_NOT_FOUND)
        await session.execute(text("DELETE FROM ln_routines WHERE id = :id"), {"id": row.id})
        await publish_change(session, await space_member_ids(session, run.agent_id), "routines")
    return tool_result({"routineId": row.id, "cancelled": True})


async def schedule_list(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    async with run.db.sessions.begin() as session:
        try:
            target = await resolve_target(session, run, args)
        except ScheduleError as refused:
            return tool_error(str(refused))
        rows = (
            await session.execute(
                text(f"""SELECT {ROUTINE_FIELDS} FROM ln_routines WHERE agent_id = :agent
                    ORDER BY active DESC, next_wake_at NULLS LAST, id"""),
                {"agent": target.agent_id},
            )
        ).all()
    return tool_result(
        {
            "routines": [
                {
                    "id": row.id,
                    "name": row.title,
                    "kind": row.kind,
                    "active": row.active,
                    "next_wake_at": _iso(row.next_wake_at),
                    "ends_at": _iso(row.ends_at),
                    "in_chat": row.in_chat,
                    "timing": timing_of(row).describe(),
                    "webhook": row.webhook_enabled,
                    "last_run_at": _iso(row.last_run_at),
                    "failure_paused": row.failure_paused,
                    "missed_at": _iso(row.missed_at),
                }
                for row in rows
            ]
        }
    )
