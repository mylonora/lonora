"""`message_agent`: deliver a message to a teammate's chat and wake it (08 §12.4)."""

from sqlalchemy import text

from ..engine.tools import AgentToolResult, ToolArgs
from ..prompts import agents_prompt as prompt_text
from ..runs.messages import create_message
from ..tools.run import ToolRun, tool_error, tool_result
from .lookup import active_agent, agent_chat_thread
from .returns import (
    AGENT_MESSAGE_MAX_LENGTH,
    ASKS,
    deliver,
    hop_exhausted,
    next_hop,
    received_block,
)


async def message_agent(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    body = str(args["message"])
    intent = str(args.get("intent") or "request")
    if len(body) > AGENT_MESSAGE_MAX_LENGTH:
        return tool_error(
            prompt_text.AGENT_MESSAGE_TOO_LONG.format(
                length=len(body), limit=AGENT_MESSAGE_MAX_LENGTH
            )
        )
    if args["agent_id"] == run.agent_id:
        return tool_error(prompt_text.AGENT_MESSAGE_TO_SELF)
    if run.thread_id is None or run.user_id is None:
        return tool_error(prompt_text.AGENT_MESSAGE_SENDER_ENDED)
    delivery_key = f"{run.run_id}:{run.call_id}"
    async with run.db.sessions.begin() as session:
        target = await active_agent(session, run.space_id, str(args["agent_id"]))
        if target is None:
            return tool_error(prompt_text.AGENT_NOT_FOUND)
        if args["confirm_name"] != target.name:
            return tool_error(prompt_text.AGENT_NAME_MISMATCH)
        thread = await agent_chat_thread(session, target.id)
        if thread is None:
            return tool_error(prompt_text.AGENT_NOT_FOUND)
        running = await session.scalar(
            text("""SELECT 1 FROM ln_runs WHERE id = :id AND status IN ('leased','running')"""),
            {"id": run.run_id},
        )
        if not running:
            return tool_error(prompt_text.AGENT_MESSAGE_SENDER_ENDED)
        source = await received_block(session, run.run_id)
        hop = next_hop(int(source["hop"]) if source else 0)
        answers = (
            intent == "result"
            and source is not None
            and source.get("from_agent_id") == target.id
            and source.get("intent") in ASKS
        )
        if not answers and hop_exhausted(hop):
            return tool_error(prompt_text.AGENT_MESSAGE_HOPS_EXHAUSTED)
        sender = await session.scalar(
            text("SELECT name FROM ln_agents WHERE id = :id"), {"id": run.agent_id}
        )
        await create_message(
            session,
            thread_id=run.thread_id,
            agent_id=run.agent_id,
            role="agent",
            blocks=[
                {
                    "kind": "agent_message_sent",
                    "to_agent_id": target.id,
                    "to_name": target.name,
                    "intent": intent,
                    "text": body,
                }
            ],
            client_nonce=f"agent-message-sent:{delivery_key}",
            run_id=run.run_id,
            automated=True,
        )
        await deliver(
            session,
            sender_id=run.agent_id,
            sender_name=str(sender),
            sender_thread=run.thread_id,
            target_id=target.id,
            target_thread=thread,
            user_id=run.user_id,
            text_body=body,
            intent=intent,
            hop=hop,
            answers_own_request=answers,
            nonce=f"agent-message:{delivery_key}",
        )
    return tool_result({"delivered": True, "agent_id": target.id, "intent": intent})
