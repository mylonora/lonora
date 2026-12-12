"""Assemble a claimed run's request: model, system prompt, history, memory, tools and the
credit meter (03 §2.4, 04 §5). Every model call it allows is charged through the meter."""

import json
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from lonora_contracts.agent_runtime import ConnectorTool
from lonora_db.broker_sessions import BrokerSessionRepository
from lonora_db.client import Database
from lonora_security.envelope import RecordCipher
from lonora_security.secrets import SecretBox
from sqlalchemy import text
from sqlalchemy.engine import Row
from sqlalchemy.ext.asyncio import AsyncSession

from ..agents import groups as agent_groups
from ..agents import messages as agent_messages
from ..agents import service as agent_service
from ..agents import subagents
from ..agents import tools as agent_tools
from ..agents.settings_tool import update_agent
from ..agents.tool_definitions import UPDATE_AGENT
from ..artifacts import store_run_artifact
from ..autonomy import routines, scratchpad, tickets
from ..autonomy import tools as routine_tools
from ..autonomy.check_in import CHECK_IN_SAFE_TOOLS, check_in_tool_allowed, is_check_in
from ..autonomy.routines import fleet_management
from ..autonomy.run_context import routine_turn
from ..computer.homes import AgentHomeStore
from ..computer.service import ComputerService, LazyComputer, RunRef
from ..engine.tools import AgentToolResult, ToolArgs, ToolUpdate
from ..memory import tool_definitions as memory_tools
from ..memory.context import load_agent_memory_context
from ..memory.history import history_my_chats_allowed, read_history, search_history
from ..memory.tools import STORE, delete_shared_memory, remember
from ..models.billing.hold import dev_unmetered
from ..models.config import load_current_config
from ..models.credits.meter import CreditMeter
from ..models.resolution import resolve_run_model
from ..pages.tools import SAVE_PAGE, Checker, PageTools, page_handlers, shared_page_card
from ..prompts import computer_prompt, tools_prompt
from ..prompts.agents_prompt import (
    render_agent_directory,
    render_agent_group_directory,
    render_group_members_context,
)
from ..prompts.reply_prompt import (
    reply_guidance_for_offered_tools,
    run_allows_silent_empty,
    run_reply_guidance,
    run_reply_mode,
)
from ..prompts.run_instructions_prompt import FLEET_WRITE_TOOLS, TurnInstructionContext
from ..prompts.skills_prompt import format_skills_catalog_instruction
from ..prompts.system_prompt import build
from ..prompts.turn_prompt import TurnPromptContext, build_turn_prompt
from ..prompts.work_prompt import CHECK_IN_TOOL_NOT_ALLOWED
from ..runtime.history import HistoryItem, TurnTranscript
from ..runtime.port import AgentRunRequest, CardSummary, ToolRoute
from ..skills.builtin import builtin_skills
from ..skills.library import catalog_entries
from ..skills.tool_definitions import SKILL_READ
from ..skills.tools import skill_read
from ..tools import secrets as secret_tools
from ..tools.browser_tools import BROWSER_TOOLS, RunBrowser, browser_handlers
from ..tools.builtin.trading import CONNECTOR as TRADING
from ..tools.builtin.trading import HandlerContext, TradingDispatch, trading_tools
from ..tools.builtin.trading.turn_data import unresolved_operations_note
from ..tools.computer_tools import (
    ATTACH_FILE,
    FILE_TOOLS,
    SCREEN_TOOLS,
    RunComputer,
    computer_handlers,
    shell_timeout_ms,
)
from ..tools.connections import CONNECT_APP, connect_app
from ..tools.conversation import (
    ASK_USER,
    MESSAGE_REACT,
    message_user,
    message_user_tool,
    reaction_handler,
)
from ..tools.mcp.connector import CONNECTOR as MCP
from ..tools.mcp.connector import McpConnector, McpRunTools
from ..tools.mcp.tools import ADD_MCP_SERVER, REMOVE_MCP_SERVER, mcp_server_handlers
from ..tools.registry import assemble_toolset
from ..tools.run import ToolRun, tool_error
from ..tools.web_tools import WEB_FETCH, WEB_SEARCH, web_handlers
from ..voice.calls import call_id_of
from ..voice.tool_definitions import CALL_USER, END_CALL
from ..voice.tools import call_user, end_call, phone_calls_enabled
from .claim import Claim

Handler = Callable[[ToolRun, ToolArgs], Awaitable[AgentToolResult]]
# The Worker's trading handler context for one run: (owner id, claim) -> call id -> context.
TradingContexts = Callable[[str, Claim], HandlerContext]
ROLES = {"user": "user", "agent": "assistant", "system": "system"}
ROUTINE_RECENT_MESSAGES = 10
ROUTINE_EARLIER_RESULTS = 2
ROUTINE_RECENT_HISTORY_CHARS = 16_000
FOLLOW_UP_TOOLS = ("scratchpad_add", "scratchpad_complete", "schedule_create", "schedule_cancel")
WORK_HANDLERS: dict[str, Handler] = {
    "scratchpad_list": scratchpad.scratchpad_list,
    "scratchpad_add": scratchpad.scratchpad_add,
    "scratchpad_update": scratchpad.scratchpad_update,
    "scratchpad_complete": scratchpad.scratchpad_complete,
    "scratchpad_remove": scratchpad.scratchpad_remove,
    "board_tickets": tickets.board_tickets,
    "ticket_get": tickets.ticket_get,
    "ticket_create": tickets.ticket_create,
    "ticket_update": tickets.ticket_update,
    "ticket_comment": tickets.ticket_comment,
}


@dataclass(frozen=True)
class AgentReach:
    """What decides which agent, subagent and group tools a run is offered (08 §§2, 11-13)."""

    trigger: str
    fleet: bool
    teammates: bool
    group_thread: bool
    in_groups: bool
    check_in: bool


def _agent_tools(reach: AgentReach) -> list[tuple[ConnectorTool, Handler]]:
    person = reach.trigger in ("user", "follow_up")
    offered: list[tuple[ConnectorTool, Handler]] = [
        (agent_tools.LIST_AGENTS, agent_service.list_agents)
    ]
    if person:
        offered.append((agent_tools.CREATE_AGENT, agent_service.create_agent))
    if person and reach.fleet:
        offered += [
            (agent_tools.ARCHIVE_AGENT, agent_service.archive_agent),
            (agent_tools.CREATE_GROUP, agent_groups.create_group),
            (agent_tools.UPDATE_GROUP, agent_groups.update_group),
        ]
    if subagents.helpers_allowed(reach.trigger) and not reach.check_in:
        offered.append((agent_tools.RUN_SUBAGENT, subagents.run_subagent))
    if (
        reach.teammates
        and not reach.group_thread
        and not reach.check_in
        and reach.trigger not in ("tickets", "helper")
    ):
        offered.append((agent_tools.MESSAGE_AGENT, agent_messages.message_agent))
    if reach.group_thread or reach.in_groups:
        offered.append((agent_tools.HANDOFF_TO_AGENT, agent_groups.handoff_to_agent))
    if reach.in_groups:
        offered.append((agent_tools.POST_TO_GROUP, agent_groups.post_to_group))
    return offered


async def _answered_by_person(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    raise AssertionError("ask_user and request_secret pause in the tool host")


def _secret_tools(
    handlers: dict[str, Handler], trigger: str | None
) -> list[tuple[ConnectorTool, Handler]]:
    offered = [
        (tool, handlers[tool.name])
        for tool in (
            secret_tools.LIST_SECRETS,
            secret_tools.GENERATE_SECRET,
            secret_tools.SECRET_REQUEST,
            secret_tools.FORGET_SECRET,
            ADD_MCP_SERVER,
            REMOVE_MCP_SERVER,
        )
    ]
    # Only a person can type the value (09 §4.4).
    if trigger in ("user", "follow_up"):
        offered.append((secret_tools.REQUEST_SECRET, _answered_by_person))
    return offered


def _tools(
    my_chats: bool,
    *,
    routine: bool,
    fleet: bool,
    check_in: bool = False,
    reach: AgentReach | None = None,
    secrets: dict[str, Handler] | None = None,
) -> dict[str, tuple[ConnectorTool, Handler]]:
    offered: list[tuple[ConnectorTool, Handler]] = [
        (memory_tools.remember_tool(), remember),
        (memory_tools.DELETE_SHARED_MEMORY, delete_shared_memory),
        (memory_tools.search_history_tool(my_chats), search_history),
        (memory_tools.READ_HISTORY, read_history),
        (UPDATE_AGENT, update_agent),
        (SKILL_READ, skill_read),
        (CONNECT_APP, connect_app),
        (routine_tools.schedule_create(fleet), routines.schedule_create),
        (routine_tools.SCHEDULE_UPDATE, routines.schedule_update),
        (routine_tools.SCHEDULE_CANCEL, routines.schedule_cancel),
        (routine_tools.SCHEDULE_LIST, routines.schedule_list),
        (ASK_USER, _answered_by_person),
    ]
    # Background ticket work reports on the board, never in chat (09 §1.4).
    if reach is None or reach.trigger != "tickets":
        offered.append((message_user_tool(), message_user))
    offered += [
        (tool, WORK_HANDLERS[tool.name])
        for tool in (*routine_tools.SCRATCHPAD_TOOLS, *routine_tools.TICKET_TOOLS)
    ]
    if fleet:
        offered.append((routine_tools.CREATE_CHILD_ROUTINE, routines.create_child_routine))
    if reach is not None:
        offered += _agent_tools(reach)
    if secrets is not None:
        offered += _secret_tools(secrets, None if reach is None else reach.trigger)
    hidden = routine_tools.ROUTINE_RUN_HIDDEN_TOOLS if routine else frozenset[str]()
    if reach is not None and reach.trigger == "helper":
        hidden |= agent_tools.SUBAGENT_HIDDEN_TOOLS
    return {
        tool.name: (tool, handler)
        for tool, handler in offered
        if tool.name not in hidden and (not check_in or tool.name in CHECK_IN_SAFE_TOOLS)
    }


_UNUSED_SECRET_HANDLERS: dict[str, Handler] = {
    name: _answered_by_person
    for name in (
        "list_secrets",
        "generate_secret",
        "secret_request",
        "forget_secret",
        "add_mcp_server",
        "remove_mcp_server",
    )
}


def unavailable_reasons(
    offered: frozenset[str], *, routine: bool, helper: bool, check_in: bool
) -> dict[str, str]:
    """Why each built-in a direct person run could have is off in this run (09 §1.4)."""
    every = _tools(
        True,
        routine=False,
        fleet=True,
        reach=AgentReach("user", True, True, False, True, False),
        secrets=_UNUSED_SECRET_HANDLERS,
    )
    reasons: dict[str, str] = {}
    for name in sorted(frozenset(every) | agent_tools.SUBAGENT_HIDDEN_TOOLS):
        if name in offered:
            continue
        if check_in:
            reasons[name] = tools_prompt.OFF_IN_CHECK_INS
        elif routine and name in routine_tools.ROUTINE_RUN_HIDDEN_TOOLS:
            reasons[name] = tools_prompt.OFF_IN_ROUTINE_RUNS
        elif helper and name in agent_tools.SUBAGENT_HIDDEN_TOOLS:
            reasons[name] = tools_prompt.OFF_FOR_HELPERS
        else:
            reasons[name] = tools_prompt.OFF_IN_THIS_RUN
    return reasons


def routine_reach[R: Row[Any] | Any](rows: Sequence[R], routine_id: str) -> list[R]:
    """An alongside routine sees the chat's latest messages and its own earlier results,
    within a character budget (08 §3.7)."""
    recent = {row.id for row in rows[-ROUTINE_RECENT_MESSAGES:]}
    own = [row for row in rows if row.routine_id == routine_id and row.role == "agent"]
    recent |= {row.id for row in own[-ROUTINE_EARLIER_RESULTS:]}
    kept = [row for row in rows if row.id in recent]
    while kept and sum(len(row.content) for row in kept) > ROUTINE_RECENT_HISTORY_CHARS:
        kept.pop(0)
    return kept


async def load_history(
    session: AsyncSession,
    thread_id: str,
    before_seq: int | None,
    cipher: RecordCipher,
    *,
    alongside_routine: str | None = None,
    group_self: str | None = None,
) -> list[HistoryItem]:
    """The thread's messages before the run's input, with each stored turn's transcript.

    In a group thread (`group_self` is the reading agent) other members' messages read as
    labelled user turns and the person's as "[User]" (08 §13.4)."""
    rows = (
        await session.execute(
            text("""SELECT m.id, m.created_at, m.role, m.content, m.blocks, m.tool_history,
                    r.routine_id, m.author_agent_id, a.name AS author_name
                FROM ln_messages m LEFT JOIN ln_runs r ON r.id = m.run_id
                LEFT JOIN ln_agents a ON a.id = m.author_agent_id
                WHERE m.thread_id = :thread
                  AND (CAST(:before AS integer) IS NULL OR m.seq <= :before)
                  AND m.id NOT IN (SELECT edited_from FROM ln_messages
                                 WHERE thread_id = :thread AND edited_from IS NOT NULL)
                ORDER BY m.seq"""),
            dict(thread=thread_id, before=before_seq),
        )
    ).all()
    if alongside_routine is not None:
        rows = routine_reach(rows, alongside_routine)
    items: list[HistoryItem] = []
    for row in rows:
        transcript = None
        if row.tool_history:
            sealed = json.loads(bytes(row.tool_history))
            private = json.loads(cipher.open(sealed, row.id))
            if private.get("transcript"):
                transcript = TurnTranscript.model_validate(private["transcript"])
        role, speaker = ROLES.get(row.role, "system"), None
        if group_self is not None and row.role == "user":
            speaker = "User"
        elif group_self is not None and row.role == "agent" and row.author_agent_id != group_self:
            role, speaker, transcript = "user", row.author_name, None
        items.append(
            HistoryItem(
                id=row.id,
                created_at=row.created_at,
                role=cast(Any, role),
                speaker=speaker,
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
    # Set in the Worker, which holds the brokers; without it no `trading` tool is offered.
    trading: TradingContexts | None = None
    # Seals the agent's secrets; without it no secret tool is offered (09 §4).
    secrets: SecretBox | None = None
    # The agent's MCP servers, discovered once per run (09 §2).
    mcp: McpConnector | None = None
    # The agents' computers; without it no computer tool is offered (09 §§5–7).
    computers: ComputerService | None = None
    # SearXNG for web_search and the protected browser service for the page tools (09 §8).
    searxng_url: str | None = None
    browser_url: str | None = None
    # The page kit's check and the picture store; without them no save_page (09 §9.4).
    page_checker: Checker | None = None
    page_objects: AgentHomeStore | None = None
    # Where files a run posts with its reply are kept; without it MCP app views are not shown.
    artifact_root: Path | None = None

    async def prepare(self, claim: Claim) -> AgentRunRequest:
        run = claim.run
        now = datetime.now(UTC)
        async with self.db.sessions.begin() as session:
            model = await resolve_run_model(session, run.id)
            agent = (
                await session.execute(
                    text("""SELECT name, description, instructions, owner_id, settings
                        FROM ln_agents WHERE id = :id"""),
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
            routine = await routine_turn(session, run, now)
            thread = (
                await session.execute(
                    text("""SELECT t.kind, t.group_id, g.name AS group_name FROM ln_threads t
                        LEFT JOIN ln_chat_groups g ON g.id = t.group_id WHERE t.id = :id"""),
                    {"id": run.thread_id},
                )
            ).one()
            in_group = thread.kind == "group" and thread.group_id is not None
            history = await load_history(
                session,
                run.thread_id,
                source.input_seq,
                self.cipher,
                alongside_routine=routine.routine_id if routine and not routine.in_chat else None,
                group_self=run.agent_id if in_group else None,
            )
            fleet = await fleet_management(session, run.agent_id)
            teammates = [
                (row.name, row.id, row.description or "")
                for row in (
                    await session.execute(
                        text("""SELECT id, name, description FROM ln_agents
                            WHERE space_id = :space AND id <> :me AND archived_at IS NULL
                            ORDER BY created_at"""),
                        {"space": run.space_id, "me": run.agent_id},
                    )
                ).all()
            ]
            my_groups = await agent_groups.member_groups(session, run.agent_id)
            group_context = None
            if in_group:
                members = await agent_groups.group_members(session, str(thread.group_id))
                group_context = render_group_members_context(
                    thread.group_name or "",
                    [(row.name, row.id, row.description or "") for row in members],
                    agent.name,
                    run.agent_id,
                    unaddressed=await agent_groups.unaddressed(
                        session, run.thread_id, run.source_message_id
                    ),
                )
            time_zone = await session.scalar(
                text("SELECT timezone FROM ln_users WHERE id = :id"), {"id": run.user_id}
            )
            config = await load_current_config(session)
            offering = None if config is None else config.offering(model.offering_id)
            open_work = await scratchpad.open_scratchpad(
                session, space_id=run.space_id, agent_id=run.agent_id, user_id=run.user_id
            )
            check_in = is_check_in(run.client_nonce)
            trading = (
                None
                if self.trading is None or check_in or run.trigger == "created"
                else TradingDispatch(self.trading(agent.owner_id, claim))
            )
            accounts = trading is not None and bool(
                await BrokerSessionRepository().list(session, agent.owner_id)
            )
            unresolved = (
                await unresolved_operations_note(session, agent.owner_id) if accounts else None
            )
        secret_values = (
            {}
            if self.secrets is None
            else await secret_tools.secret_values(self.db, self.secrets, run.space_id, run.agent_id)
        )
        memory, _plan = await load_agent_memory_context(
            self.db, STORE, space_id=run.space_id, agent_id=run.agent_id, now=now, run_id=run.id
        )
        my_chats = history_my_chats_allowed(
            trigger=run.trigger,
            external=False,
            source_role=source.role,
            source_in_thread=source.role is not None,
        )
        tools = _tools(
            my_chats,
            routine=routine is not None,
            fleet=fleet,
            check_in=check_in,
            reach=AgentReach(
                trigger=run.trigger,
                fleet=fleet,
                teammates=bool(teammates),
                group_thread=in_group,
                in_groups=bool(my_groups),
                check_in=check_in,
            ),
            secrets=None
            if self.secrets is None
            else {
                **secret_tools.secret_handlers(self.secrets),
                **mcp_server_handlers(self.secrets),
            },
        )
        on_call = call_id_of(run.client_nonce) is not None
        if on_call:
            tools[END_CALL.name] = (END_CALL, end_call)
        elif (
            run.trigger in ("user", "follow_up")
            and source.role == "user"
            and run.source_message_id is not None
        ):
            tools[MESSAGE_REACT.name] = (
                MESSAGE_REACT,
                reaction_handler(claim, run.source_message_id),
            )
        if phone_calls_enabled() and not check_in and run.trigger != "helper":
            tools[CALL_USER.name] = (CALL_USER, call_user)
        computer = (
            None
            if self.computers is None or check_in
            else await self.computers.computer_for(run.agent_id)
        )
        sees_images = "image" in model.input
        computer_unavailable: dict[str, str] = {}
        lazy = (
            None
            if computer is None or self.computers is None
            else LazyComputer(self.computers, run.agent_id, RunRef(run.id, claim.lease.fence))
        )
        if not check_in:
            web = web_handlers(self.searxng_url)
            for tool in (WEB_SEARCH, WEB_FETCH) if self.searxng_url else (WEB_FETCH,):
                tools[tool.name] = (tool, web[tool.name])
            if lazy is not None or self.browser_url:
                pages = browser_handlers(RunBrowser(self.browser_url, self.computers, lazy, run.id))
                for tool in BROWSER_TOOLS:
                    tools[tool.name] = (tool, pages[tool.name])
        run_computer = (
            None
            if lazy is None or self.computers is None
            else RunComputer(
                self.computers,
                lazy,
                env=secret_values,
                timeout_ms=shell_timeout_ms(),
                artifact_root=self.artifact_root,
            )
        )
        if run_computer is not None:
            handlers = computer_handlers(run_computer)
            if trading is not None:
                trading.save = run_computer.write
            attach = (ATTACH_FILE,) if self.artifact_root is not None else ()
            for tool in FILE_TOOLS + attach + (SCREEN_TOOLS if sees_images else ()):
                tools[tool.name] = (tool, handlers[tool.name])
            if not sees_images:
                computer_unavailable = {
                    tool.name: computer_prompt.MODEL_CANNOT_SEE for tool in SCREEN_TOOLS
                }
        if self.page_checker is not None and self.page_objects is not None and not check_in:
            page_tools = PageTools(
                self.page_checker,
                self.page_objects,
                web_fetch="web_fetch" in tools,
                read_path=None
                if run_computer is None or "read_file" not in tools
                else run_computer.read,
            )
            tools[SAVE_PAGE.name] = (SAVE_PAGE, page_handlers(page_tools)[SAVE_PAGE.name])
        directory = "\n\n".join(
            part
            for part in (
                render_agent_directory(teammates, message_agent="message_agent" in tools),
                None
                if in_group
                else render_agent_group_directory([(row.name, row.id) for row in my_groups]),
            )
            if part
        )
        person = run.trigger in ("user", "follow_up")
        no_messages = frozenset[str]() if "message_user" in tools else frozenset({"message_user"})
        settings = cast(dict[str, Any], agent.settings or {})
        reply_mode = run_reply_mode(run.trigger, settings.get("reply_mode", "chat"), no_messages)
        instructions = build(
            TurnInstructionContext(
                trigger=cast(Any, run.trigger),
                agent_name=agent.name,
                agent_description=agent.description or "",
                agent_instructions=agent.instructions or "",
                offered_builtins=frozenset(tools),
                computer_instruction=""
                if computer is None
                else " ".join(
                    (
                        computer_prompt.COMPUTER_USE_INSTRUCTION,
                        computer_prompt.GRAPHICAL_COMPUTER_INSTRUCTION
                        if sees_images
                        else computer_prompt.SANDBOX_COMPUTER_INSTRUCTION,
                    )
                ),
                workspace_instruction=""
                if computer is None
                else computer_prompt.PRIVATE_WORKSPACE_INSTRUCTION,
                agent_environment_instruction=None
                if computer is None
                else computer_prompt.agent_environment_instruction(list(secret_values)),
                history_retrieval_enabled=True,
                history_my_chats=my_chats,
                skills_line=format_skills_catalog_instruction(
                    catalog_entries(list(builtin_skills().values()))
                ),
                reply_guidance=reply_guidance_for_offered_tools(
                    run_reply_guidance(run.trigger, reply_mode), no_messages
                ),
                current_turn_data_in_prompt=person,
                memory_context=memory,
                scratchpad_context=open_work,
                follow_ups_offered=person and all(name in tools for name in FOLLOW_UP_TOOLS),
                has_historical_context=bool(history),
                offered_fleet_tools=frozenset(tools) & frozenset(FLEET_WRITE_TOOLS),
                agent_directory=directory or None,
                group_context=group_context,
                background_helpers_allowed="run_subagent" in tools,
            )
        )
        prompt = build_turn_prompt(
            TurnPromptContext(
                trigger=cast(Any, run.trigger),
                base_prompt=run.prompt,
                now=now,
                durable_memory=memory,
                open_scratchpad=open_work,
                current_turn_data_in_prompt=person,
                user_time_zone=time_zone,
                routine_note=routine.note if routine else None,
                late_routine_note=routine.late_note if routine else None,
                unresolved_operations_note=unresolved,
                voice_call=on_call,
                end_call_offered=on_call,
            )
        )
        tool_run = ToolRun(
            db=self.db,
            run_id=run.id,
            agent_id=run.agent_id,
            space_id=run.space_id,
            user_id=run.user_id,
            helper=run.trigger == "helper",
            model_name=None if offering is None else offering.display_name,
            thread_id=run.thread_id,
            time_zone=time_zone or "UTC",
            my_chats_allowed=my_chats,
            trigger=run.trigger,
            secrets=secret_values,
            prompt=run.prompt,
        )

        mcp: McpRunTools | None = (
            None
            if self.mcp is None or check_in
            else await self.mcp.discover(run.space_id, run.agent_id)
        )
        if mcp is not None and self.artifact_root is not None:
            root = self.artifact_root

            async def post_app(call_id: str, html: str, block: dict[str, Any]) -> None:
                await store_run_artifact(
                    self.db,
                    root,
                    run_id=run.id,
                    call_id=call_id,
                    agent_id=run.agent_id,
                    thread_id=run.thread_id,
                    name="app.html",
                    content=html.encode(),
                    media_type="text/html",
                    block=block,
                    hidden=True,
                )

            mcp.post_app = post_app
        toolset = assemble_toolset(
            [tool for tool, _ in tools.values()]
            + (trading_tools() if trading else [])
            + (mcp.tools if mcp else []),
            trading_accounts=accounts,
            unavailable={
                **unavailable_reasons(
                    frozenset(tools),
                    routine=routine is not None,
                    helper=run.trigger == "helper",
                    check_in=check_in,
                ),
                **(mcp.unavailable if mcp else {}),
                **computer_unavailable,
            },
            catalog_labels={MCP: "Connectors"},
        )

        async def summarize(
            definition: ConnectorTool, args: ToolArgs, effect_key: str
        ) -> CardSummary | None:
            if trading is not None and definition.connector == TRADING:
                return await trading.summarize(definition, args, effect_key)
            if mcp is not None and definition.connector == MCP:
                return await mcp.summarize(definition, args, effect_key)
            if definition.connector == "builtin" and definition.name == SAVE_PAGE.name:
                async with self.db.sessions() as session:
                    return await shared_page_card(session, tool_run, args)
            return None

        async def dispatch(
            name: str, args: ToolArgs, execution_id: str, route: ToolRoute, update: ToolUpdate
        ) -> AgentToolResult:
            if route.connector == TRADING and trading is not None:
                return await trading(name, args, execution_id, route, update)
            if route.connector == MCP and mcp is not None:
                return await mcp.execute(name, args, route.effect, call_id=execution_id)
            if not check_in_tool_allowed(run.client_nonce, name):
                return tool_error(CHECK_IN_TOOL_NOT_ALLOWED)
            return await tools[name][1](
                replace(tool_run, call_id=execution_id, effect=route.effect), args
            )

        return AgentRunRequest(
            space_id=run.space_id,
            thread_id=run.thread_id,
            agent_id=run.agent_id,
            run_id=run.id,
            source_message_id=run.source_message_id,
            prompt=prompt,
            instructions=instructions,
            history=history,
            tools=list(toolset.listed),
            execute_tool=dispatch,
            search_tools=toolset.search,
            deferred_tools=tuple(tool.name for tool in toolset.deferred),
            unavailable_tools=dict(toolset.unavailable),
            tool_catalogs=dict(toolset.catalogs),
            result_secrets=secret_values,
            summarize_call=summarize,
            reconcile_call=trading.reconcile if trading else None,
            model=model,
            # Private returns and group members may stay silent with NO_RESPONSE (03 §5.4).
            allow_silent_empty=run_allows_silent_empty(run.trigger)
            or run.trigger in ("helper", "agent_message")
            or in_group,
            call_observer=CreditMeter(
                self.db,
                run.space_id,
                run.user_id,
                run.agent_id,
                thread_id=run.thread_id,
                metered=not dev_unmetered(),
            ),
        )
