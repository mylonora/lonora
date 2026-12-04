from typing import Annotated, Any, Literal

from lonora_adapter_kit.types import ModelMessage
from lonora_contracts.domain import Board, Contract, Ticket
from lonora_contracts.input_request import InputChoice
from lonora_core.public_reply import public_reply_violation
from lonora_core.run_state import is_background, may_end_silent, private_helper_result
from lonora_db.boards import BoardRepository
from lonora_db.generated_artifacts import resolve_reply_artifacts
from lonora_db.messages import post_agent_message
from lonora_db.runs import locked_run_thread, require_lease, reserve_financial_notice
from lonora_db.schema import EffectReceiptRow, ThreadRow, TradeApprovalRow
from lonora_db.steering import user_interrupt_pending
from lonora_db.threads import conversation_thread, report_thread
from lonora_db.tickets import TicketRepository
from lonora_db.transactions import owned_thread, resource_data
from lonora_session.idempotency import stable_id
from pydantic import Field, StringConstraints, model_validator
from sqlalchemy import select

from .base import Tool, eager_for
from .context import ToolContext
from .memory import Empty
from .terminal import run_scan

REPLY_TOOL = "reply_to_owner"


class OwnerReply(Contract):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30000)]
    dedupe_key: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180)]
        | None
    ) = Field(default=None, description="Stable identity for the same development.")


async def reply_to_owner(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    from lonora_agent.context.financial_result import (
        FINANCIAL_CALLS,
        financial_notice,
        public_broker_ids,
    )

    text = (await run_scan(context)).text(args["text"]).strip()
    async with context.db.sessions() as session, session.begin():
        run, work = await locked_run_thread(session, context.lease)
        if (
            work.owner_id != context.owner_id
            or run.agent_id != context.agent_id
            or private_helper_result(run.trigger, run.model_metadata, run.execution_state)
        ):
            return {"ok": False, "code": "reply_not_allowed"}
        thread_id = await report_thread(session, run)
        if thread_id == work.id and work.purpose == "work":
            thread_id = (await conversation_thread(session, context.owner_id, context.agent_id)).id
        await owned_thread(session, context.owner_id, thread_id, lock=True)
        identity = "notice:" + args["dedupe_key"] if args.get("dedupe_key") else context.effect_key
        key = "owner-reply:" + stable_id(thread_id, context.agent_id + ":" + identity)
        if receipt := await session.get(EffectReceiptRow, key):
            return receipt.result
        if await user_interrupt_pending(session, run.id):
            return {"ok": False, "code": "tool_call_superseded"}
        messages = [
            ModelMessage.model_validate(item) for item in run.execution_state.get("messages", [])
        ]
        if any(
            any(call.id == context.call_id for call in message.tool_calls)
            and any(call.name in FINANCIAL_CALLS for call in message.tool_calls)
            for message in messages
        ):
            return {
                "ok": False,
                "code": "reply_requires_financial_result",
                "guidance": "Send the update after reading the trading tool's result.",
            }
        notice = financial_notice(messages, context.locale)
        text, artifacts = await resolve_reply_artifacts(
            session, context.owner_id, run, notice.text if notice else text, include_pending=False
        )
        if (not text and not artifacts) or public_reply_violation(
            text, public_ids=public_broker_ids(messages)
        ):
            return {
                "ok": False,
                "code": "reply_wording_private",
                "guidance": "Send a natural update in the owner's language without private identifiers, credentials or filesystem paths.",
            }
        if notice and not await reserve_financial_notice(session, run, notice.call_id):
            result = {"ok": True, "posted": False, "duplicate": True}
            session.add(EffectReceiptRow(key=key, result=result))
            return result
        message = await post_agent_message(
            session,
            context.owner_id,
            context.agent_id,
            text,
            thread_id=thread_id,
            run_id=run.id,
            artifacts=artifacts,
        )
        result = {"ok": True, "posted": True, "message_id": message.id}
        session.add(EffectReceiptRow(key=key, result=result))
        return result


class WaitInput(Contract):
    purpose: Literal["clarification", "execution_authorization"] = Field(
        default="clarification",
        description="Missing information only. Financial consent is trade_execute, never a question.",
    )
    question: str = Field(min_length=1, max_length=8000)
    choices: list[InputChoice] = Field(
        default_factory=list[InputChoice],
        max_length=6,
        description="Options for this question, in the conversation language; never a generic Approve/Reject list. Free text is always allowed.",
    )

    @model_validator(mode="after")
    def unique_choices(self) -> "WaitInput":
        if len({choice.id for choice in self.choices}) != len(self.choices):
            raise ValueError("input_choice_ids_must_be_unique")
        return self


async def status(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    from lonora_db.agent_state import agent_live_state

    async with context.db.sessions() as session:
        live = await agent_live_state(session, context.owner_id, context.agent_id)
        run = await require_lease(session, context.lease)
        environment = run.execution_state.get("environment", {})
        operational = {
            "phase": environment.get("phase", "working"),
            "recent_observations": environment.get("recent", [])[-12:],
            "retry": environment.get("retry"),
            "task_id": run.model_metadata.get("task_id"),
            "trigger": run.trigger,
        }
    return {
        "run_id": context.lease.run_id,
        "agent_state": live.model_dump(mode="json"),
        "environment": operational,
    }


async def wait(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    if args.get("purpose") == "execution_authorization":
        return {
            "ok": False,
            "code": "financial_consent_requires_trade_request",
            "next_tool": "trade_execute",
            # A trade is not the answer to an owner-only control (G0 baseline I07).
            "guidance": "An order or close is trade_execute. Authority is an "
            "owner_action_propose card (through tool_call).",
        }
    if any(
        public_reply_violation(text)
        for text in [args["question"], *[choice["label"] for choice in args.get("choices", [])]]
    ):
        return {
            "ok": False,
            "code": "question_wording_private",
            "guidance": "Ask naturally in the owner's language without private identifiers, credentials or filesystem paths. Keep the actual question and relevant choices; do not ask for financial consent here.",
        }
    async with context.db.sessions() as session:
        await require_lease(session, context.lease)
        pending = await session.scalar(
            select(TradeApprovalRow.id)
            .where(
                TradeApprovalRow.owner_id == context.owner_id,
                TradeApprovalRow.run_id == context.lease.run_id,
                TradeApprovalRow.status == "pending",
            )
            .limit(1)
        )
        if pending:
            return {
                "ok": False,
                "code": "trade_confirmation_already_pending",
                "approval_id": pending,
            }
    # A choice that binds nothing is stored as before: its id and label.
    choices = [
        {key: value for key, value in choice.items() if key != "actions" or value}
        for choice in args.get("choices", [])
    ]
    return {"_runtime_wait": True, "question": args["question"], "choices": choices}


async def silence(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    async with context.db.sessions() as session:
        run = await require_lease(session, context.lease)
        # Background work with nothing new may end silent until the owner writes to it.
        quiet = may_end_silent(is_background(run.trigger, run.model_metadata), run.execution_state)
        thread = await session.get(ThreadRow, context.thread_id)
        if thread is None or (not thread.group_id and not quiet):
            return {
                "ok": False,
                "code": "silence_requires_group",
                "guidance": "Respond to the request in this conversation.",
            }
        if not quiet:
            return {
                "ok": False,
                "code": "reply_required",
                "guidance": "You were selected to answer this request. Give the substantive answer, or use wait_for_input for a necessary clarification. Do not stay silent.",
            }
    return {"_runtime_silence": True}


class TicketStart(Contract):
    ticket_id: str


async def boards(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    async with context.db.sessions() as session:
        return {
            "boards": [
                resource_data(row)
                for row in await BoardRepository().list(session, context.owner_id)
            ]
        }


async def board_create(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    async with context.db.sessions() as session, session.begin():
        await require_lease(session, context.lease, lock=True)
        existing = await session.get(BoardRepository.row_type, context.resource_id)
        row = existing or await BoardRepository().create(
            session,
            context.owner_id,
            args,
            agent_id=context.agent_id,
            resource_id=context.resource_id,
        )
        return resource_data(row)


async def ticket_create(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    async with context.db.sessions() as session, session.begin():
        await require_lease(session, context.lease, lock=True)
        existing = await session.get(TicketRepository.row_type, context.resource_id)
        row = existing or await TicketRepository().create(
            session,
            context.owner_id,
            args,
            agent_id=context.agent_id,
            resource_id=context.resource_id,
        )
        return resource_data(row)


async def ticket_start(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    from lonora_agent.automation.background import start_ticket

    return await start_ticket(
        context.db,
        context.owner_id,
        args["ticket_id"],
        lease=context.lease,
        effect_key=context.effect_key,
    )


def tools() -> list[Tool]:
    return [
        Tool("board_list", "List durable task boards.", Empty, boards, True),
        Tool("board_create", "Create a durable board for tasks.", Board, board_create),
        Tool(
            "ticket_create", "Create a task ticket assigned to this agent.", Ticket, ticket_create
        ),
        Tool(
            "ticket_start",
            "Run an owned ticket through the same agent runtime.",
            TicketStart,
            ticket_start,
        ),
        Tool(
            "runtime_status",
            "Read this run's runtime state and your live agent state; this tool cannot enable trading.",
            Empty,
            status,
            True,
            poller=True,
        ),
        Tool(
            "wait_for_input",
            "Ask the owner one question when a decision that is really the owner's blocks progress; never a numbered or lettered menu. First recover earlier answers and finish the work already asked for. A choice that makes you act lists its exact calls in actions (never a trade): the pick is carried out as bound. With a trade's parameters known, call trade_execute instead of asking: an answer never approves a trade or grants authority, and nothing is asked while a trade confirmation is pending. Ask naturally, without naming tools, cards or internal processing.",
            WaitInput,
            wait,
            eager=eager_for("core"),
        ),
        Tool(
            REPLY_TOOL,
            "Send a meaningful update or an answer due before suspending. Use the owner's language, share the outcome, and reuse the dedupe key for the same development.",
            OwnerReply,
            reply_to_owner,
            replay_safe=True,
            eager=eager_for("core"),
        ),
        Tool(
            "group_silence",
            "Skip redundant background group participation only. Owner-selected requests, direct messages, and peer requests require a substantive answer or clarification.",
            Empty,
            silence,
            True,
            parallel_safe=False,
        ),
    ]
