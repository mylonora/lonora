# Derived from Rakazo (Apache-2.0): packages/adapters/src/tools/builtin-work.tool-definition.ts
"""`call_user` rings the person; `end_call` closes the call this run speaks on (11 §12.4)."""

import os
from datetime import UTC, datetime, timedelta
from uuid import NAMESPACE_URL, uuid5

from lonora_bus.event_store import append_event
from sqlalchemy import text

from ..engine.tools import AgentToolResult, ToolArgs
from ..notifications.push import notify_call
from ..runs.jobs import enqueue_job
from ..runs.messages import create_message
from ..tools.run import ToolRun, tool_error, tool_result
from .calls import (
    CALL_COOLDOWN_SECONDS,
    CALL_MISSED_JOB,
    CALL_RING_SECONDS,
    call_id_of,
    request_nonce,
)
from .tool_definitions import (
    CALL_COOLDOWN,
    CALL_OPENING_MAX,
    CALL_REASON_MAX,
    CALLS_DISABLED,
    END_CALL_FAREWELL_MAX,
    END_CALL_TITLE_MAX,
    NO_CALL_CHAT,
    NOT_ON_A_CALL,
)


def phone_calls_enabled() -> bool:
    return os.environ.get("LONORA_PHONE_CALLS_ENABLED", "").lower() in ("1", "true", "yes")


async def call_user(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    if not phone_calls_enabled():
        return tool_error(CALLS_DISABLED)
    if run.thread_id is None or run.user_id is None:
        return tool_error(NO_CALL_CHAT)
    # The engine's call id survives a resumed attempt, so the phone rings once.
    call_id = str(uuid5(NAMESPACE_URL, f"lonora:call:{run.run_id}:{run.call_id}"))
    now = datetime.now(UTC)
    async with run.db.sessions.begin() as session:
        last = await session.scalar(
            text("""SELECT max(created_at) FROM ln_messages
                WHERE thread_id = :thread AND author_agent_id = :agent
                  AND client_nonce LIKE :requests AND client_nonce <> :mine"""),
            {
                "thread": run.thread_id,
                "agent": run.agent_id,
                "requests": request_nonce("%"),
                "mine": request_nonce(call_id),
            },
        )
        if last is not None and now - last < timedelta(seconds=CALL_COOLDOWN_SECONDS):
            return tool_error(CALL_COOLDOWN)
        expires_at = now + timedelta(seconds=CALL_RING_SECONDS)
        reason = str(args["reason"])[:CALL_REASON_MAX]
        await create_message(
            session,
            thread_id=run.thread_id,
            agent_id=run.agent_id,
            role="agent",
            blocks=[
                {
                    "kind": "call_request",
                    "call_id": call_id,
                    "reason": reason,
                    "opening": str(args["opening"])[:CALL_OPENING_MAX],
                    "status": "ringing",
                    "expires_at": expires_at.isoformat(),
                }
            ],
            client_nonce=request_nonce(call_id),
            run_id=run.run_id,
        )
        await notify_call(
            session,
            run.user_id,
            space_id=run.space_id,
            agent_id=run.agent_id,
            thread_id=run.thread_id,
            call_id=call_id,
            reason=reason,
        )
        await enqueue_job(
            session,
            f"{CALL_MISSED_JOB}:{call_id}",
            CALL_MISSED_JOB,
            {"call_id": call_id},
            run_at=expires_at,
        )
    return tool_result({"ok": True, "status": "ringing"})


async def end_call(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    async with run.db.sessions.begin() as session:
        nonce = await session.scalar(
            text("SELECT client_nonce FROM ln_runs WHERE id = :id"), {"id": run.run_id}
        )
        call_id = call_id_of(nonce)
        if call_id is None or run.thread_id is None:
            return tool_error(NOT_ON_A_CALL)
        title = str(args["title"])[:END_CALL_TITLE_MAX]
        farewell = str(args["farewell"])[:END_CALL_FAREWELL_MAX]
        duration = await session.scalar(
            text("""SELECT (b->>'duration_seconds')::int FROM ln_messages m,
                    jsonb_array_elements(m.blocks) b
                WHERE m.client_nonce = :nonce AND b->>'kind' = 'call_request'"""),
            {"nonce": request_nonce(call_id)},
        )
        await create_message(
            session,
            thread_id=run.thread_id,
            agent_id=run.agent_id,
            role="agent",
            blocks=[
                {
                    "kind": "voice_call",
                    "call_id": call_id,
                    "title": title,
                    "farewell": farewell,
                    **({"duration_seconds": duration} if duration is not None else {}),
                }
            ],
            client_nonce=f"call:{call_id}:ended",
            run_id=run.run_id,
        )
        await append_event(
            session,
            thread_id=run.thread_id,
            agent_id=run.agent_id,
            run_id=run.run_id,
            kind="thread.call.ended",
            payload={"call_id": call_id, "title": title, "farewell": farewell},
        )
    return tool_result({"ok": True})
