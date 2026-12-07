"""`run_subagent`: one level of private background helpers (08 §11.4)."""

from typing import Any

from lonora_contracts.domain import new_id
from sqlalchemy import text

from ..engine.tools import AgentToolResult, ToolArgs
from ..prompts import agents_prompt as prompt_text
from ..prompts.reply_prompt import CONVERSATIONAL_TRIGGERS
from ..runs.messages import create_message
from ..runs.service import RUN_READY_CHANNEL, create_run
from ..tools.run import ToolRun, tool_error, tool_result

MAX_PARALLEL_SUBAGENTS = 4
ACTIVE = ("queued", "leased", "running", "waiting_input", "waiting_takeover")


def helpers_allowed(trigger: str) -> bool:
    return trigger in CONVERSATIONAL_TRIGGERS and trigger not in {"helper", "helper_result"}


def _card(name: str, helper_run_id: str, status: str, **extra: Any) -> dict[str, Any]:
    return {"kind": "subagent", "name": name, "run_id": helper_run_id, "status": status, **extra}


async def run_subagent(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    if not helpers_allowed(run.trigger) or run.thread_id is None or run.user_id is None:
        return tool_error(prompt_text.SUBAGENT_CANNOT_DELEGATE)
    name = " ".join(str(args["name"]).split())
    nonce = f"background-helper:{run.call_id or new_id()}"
    async with run.db.sessions.begin() as session:
        await session.execute(
            text("SELECT 1 FROM ln_threads WHERE id = :id FOR NO KEY UPDATE"),
            {"id": run.thread_id},
        )
        if await session.scalar(
            text("SELECT 1 FROM ln_runs WHERE parent_run_id = :run AND client_nonce = :nonce"),
            {"run": run.run_id, "nonce": nonce},
        ):
            return tool_result({"started": True, "note": prompt_text.started_note(name)})
        working = await session.scalar(
            text("""SELECT count(*) FROM ln_runs h JOIN ln_runs p ON p.id = h.parent_run_id
                WHERE h.trigger = 'helper' AND p.thread_id = :thread
                  AND h.status = ANY(CAST(:active AS text[]))"""),
            {"thread": run.thread_id, "active": list(ACTIVE)},
        )
        if working >= MAX_PARALLEL_SUBAGENTS:
            return tool_error(prompt_text.subagent_limit_note(working))
        thread_id = new_id()
        await session.execute(
            text("""INSERT INTO ln_threads (id, owner_id, agent_id, title, next_seq, created_at,
                    context_summary, summary_seq, space_id, kind, parent_run_id)
                SELECT :thread, owner_id, id, '', 1, now(), '', 0, space_id, 'helper', :run
                FROM ln_agents WHERE id = :agent"""),
            {"thread": thread_id, "agent": run.agent_id, "run": run.run_id},
        )
        helper = await create_run(
            session,
            thread_id=thread_id,
            agent_id=run.agent_id,
            user_id=run.user_id,
            trigger="helper",
            prompt=prompt_text.helper_prompt(
                name, str(args.get("instructions") or ""), str(args["task"])
            ),
            source_message_id=None,
            client_nonce=nonce,
            parent_run_id=run.run_id,
        )
        await create_message(
            session,
            thread_id=run.thread_id,
            agent_id=run.agent_id,
            role="agent",
            blocks=[_card(name, helper.id, "running")],
            client_nonce=f"subagent:{helper.id}",
            run_id=run.run_id,
            automated=True,
        )
        await session.execute(
            text("SELECT pg_notify(:channel, :id)"), {"channel": RUN_READY_CHANNEL, "id": helper.id}
        )
    return tool_result({"started": True, "note": prompt_text.started_note(name)})
