"""Assemble a claimed run's request: model, system prompt, history, memory, tools and the
credit meter (03 §2.4, 04 §5). Every model call it allows is charged through the meter."""

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, cast

from lonora_contracts.agent_runtime import ConnectorTool
from lonora_db.client import Database
from lonora_security.envelope import RecordCipher
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..agents.settings_tool import update_agent
from ..agents.tool_definitions import UPDATE_AGENT
from ..engine.tools import AgentToolResult, ToolArgs, ToolUpdate
from ..memory import tool_definitions as memory_tools
from ..memory.context import load_agent_memory_context
from ..memory.history import history_my_chats_allowed, read_history, search_history
from ..memory.tools import STORE, delete_shared_memory, remember
from ..models.billing.hold import dev_unmetered
from ..models.config import load_current_config
from ..models.credits.meter import CreditMeter
from ..models.resolution import resolve_run_model
from ..prompts.reply_prompt import run_reply_guidance
from ..prompts.run_instructions_prompt import TurnInstructionContext
from ..prompts.skills_prompt import format_skills_catalog_instruction
from ..prompts.system_prompt import build
from ..prompts.turn_prompt import TurnPromptContext, build_turn_prompt
from ..runtime.history import HistoryItem, TurnTranscript
from ..runtime.port import AgentRunRequest, ToolRoute
from ..skills.builtin import builtin_skills
from ..skills.library import catalog_entries
from ..skills.tool_definitions import SKILL_READ
from ..skills.tools import skill_read
from ..tools.run import ToolRun
from .claim import Claim

Handler = Callable[[ToolRun, ToolArgs], Awaitable[AgentToolResult]]
ROLES = {"user": "user", "agent": "assistant", "system": "system"}


def _tools(my_chats: bool) -> dict[str, tuple[ConnectorTool, Handler]]:
    return {
        tool.name: (tool, handler)
        for tool, handler in (
            (memory_tools.remember_tool(), remember),
            (memory_tools.DELETE_SHARED_MEMORY, delete_shared_memory),
            (memory_tools.search_history_tool(my_chats), search_history),
            (memory_tools.READ_HISTORY, read_history),
            (UPDATE_AGENT, update_agent),
            (SKILL_READ, skill_read),
        )
    }


async def load_history(
    session: AsyncSession, thread_id: str, before_seq: int | None, cipher: RecordCipher
) -> list[HistoryItem]:
    """The thread's messages before the run's input, with each stored turn's transcript."""
    rows = (
        await session.execute(
            text("""SELECT id, created_at, role, content, blocks, tool_history FROM ln_messages
                WHERE thread_id = :thread
                  AND (CAST(:before AS integer) IS NULL OR seq <= :before)
                  AND id NOT IN (SELECT edited_from FROM ln_messages
                                 WHERE thread_id = :thread AND edited_from IS NOT NULL)
                ORDER BY seq"""),
            dict(thread=thread_id, before=before_seq),
        )
    ).all()
    items: list[HistoryItem] = []
    for row in rows:
        transcript = None
        if row.tool_history:
            sealed = json.loads(bytes(row.tool_history))
            private = json.loads(cipher.open(sealed, row.id))
            if private.get("transcript"):
                transcript = TurnTranscript.model_validate(private["transcript"])
        items.append(
            HistoryItem(
                id=row.id,
                created_at=row.created_at,
                role=cast(Any, ROLES.get(row.role, "system")),
                content=row.content,
                blocks=list(row.blocks or []),
                transcript=transcript,
            )
        )
    return items


@dataclass(frozen=True)
class RunAssembly:
    db: Database
    cipher: RecordCipher

    async def prepare(self, claim: Claim) -> AgentRunRequest:
        run = claim.run
        now = datetime.now(UTC)
        async with self.db.sessions.begin() as session:
            model = await resolve_run_model(session, run.id)
            agent = (
                await session.execute(
                    text("SELECT name, description, instructions FROM ln_agents WHERE id = :id"),
                    {"id": run.agent_id},
                )
            ).one()
            source = (
                await session.execute(
                    text("""SELECT r.input_seq, m.role FROM ln_runs r
                        LEFT JOIN ln_messages m ON m.id = r.source_message_id
                        WHERE r.id = :id"""),
                    {"id": run.id},
                )
            ).one()
            history = await load_history(session, run.thread_id, source.input_seq, self.cipher)
            config = await load_current_config(session)
            offering = None if config is None else config.offering(model.offering_id)
        memory, _plan = await load_agent_memory_context(
            self.db, STORE, space_id=run.space_id, agent_id=run.agent_id, now=now, run_id=run.id
        )
        my_chats = history_my_chats_allowed(
            trigger=run.trigger,
            external=False,
            source_role=source.role,
            source_in_thread=source.role is not None,
        )
        tools = _tools(my_chats)
        person = run.trigger in ("user", "follow_up")
        instructions = build(
            TurnInstructionContext(
                trigger=cast(Any, run.trigger),
                agent_name=agent.name,
                agent_description=agent.description or "",
                agent_instructions=agent.instructions or "",
                offered_builtins=frozenset(tools),
                history_retrieval_enabled=True,
                history_my_chats=my_chats,
                skills_line=format_skills_catalog_instruction(
                    catalog_entries(list(builtin_skills().values()))
                ),
                reply_guidance=run_reply_guidance(run.trigger, "chat"),
                current_turn_data_in_prompt=person,
                memory_context=memory,
                has_historical_context=bool(history),
            )
        )
        prompt = build_turn_prompt(
            TurnPromptContext(
                trigger=cast(Any, run.trigger),
                base_prompt=run.prompt,
                now=now,
                durable_memory=memory,
                current_turn_data_in_prompt=person,
            )
        )
        tool_run = ToolRun(
            db=self.db,
            run_id=run.id,
            agent_id=run.agent_id,
            space_id=run.space_id,
            user_id=run.user_id,
            helper=False,
            model_name=None if offering is None else offering.display_name,
            thread_id=run.thread_id,
            my_chats_allowed=my_chats,
        )

        async def dispatch(
            name: str, args: ToolArgs, _execution_id: str, _route: ToolRoute, _up: ToolUpdate
        ) -> AgentToolResult:
            return await tools[name][1](tool_run, args)

        return AgentRunRequest(
            space_id=run.space_id,
            thread_id=run.thread_id,
            agent_id=run.agent_id,
            run_id=run.id,
            source_message_id=run.source_message_id,
            prompt=prompt,
            instructions=instructions,
            history=history,
            tools=[tool for tool, _ in tools.values()],
            execute_tool=dispatch,
            model=model,
            call_observer=CreditMeter(
                self.db,
                run.space_id,
                run.user_id,
                run.agent_id,
                thread_id=run.thread_id,
                metered=not dev_unmetered(),
            ),
        )
