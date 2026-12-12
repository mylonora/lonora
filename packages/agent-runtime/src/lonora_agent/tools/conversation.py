# Derived from Rakazo (Apache-2.0): packages/adapters/src/tools/builtin-conversation.tool-definition.ts
"""`ask_user` and `message_user` (11 §§6.1, 7.3).

`ask_user` pauses in the tool host and never reaches a handler here. `message_user` posts a short
interim message in the run's chat; it is not the final reply and sends no push.
"""

import os
from collections.abc import Awaitable, Callable
from typing import Any

from lonora_bus.event_store import append_event
from lonora_contracts.agent_runtime import ConnectorTool
from lonora_contracts.blocks import MAX_APPROVAL_DETAIL
from lonora_contracts.reactions import AGENT_REACTION_EMOJIS
from lonora_db.reactions import first_agent_reaction
from lonora_security.secrets import SecretScan

from ..engine.tools import AgentToolResult, ToolArgs
from ..runs.claim import Claim, lock_run_thread, require_active_lease
from ..runs.messages import create_message
from .run import ToolRun, tool_error, tool_result

USER_PROGRESS_MESSAGE_MAX_LENGTH = 500
ASK_QUESTION_MAX_LENGTH = 240
ASK_OPTION_MAX_LENGTH = 80
NO_CHAT = "This run has no chat to post in."


def message_user_max_length() -> int:
    value = os.environ.get("LONORA_MESSAGE_USER_MAX_CHARS", "")
    return int(value) if value.isdigit() and int(value) > 0 else USER_PROGRESS_MESSAGE_MAX_LENGTH


def _tool(name: str, label: str, description: str, properties: dict[str, Any], required: list[str]):
    return ConnectorTool(
        name=name,
        label=label,
        connector="builtin",
        category="conversation",
        execution_mode="sequential",
        consequential=False,
        mutates_money=False,
        description=description,
        parameters={
            "type": "object",
            "additionalProperties": False,
            "properties": properties,
            "required": required,
        },
    )


ASK_USER = _tool(
    "ask_user",
    "Ask the user",
    "Ask the user one short multiple-choice question with tappable options, then wait for their "
    "selection. Use this instead of listing two to four choices in text; they can still type "
    "their own. Put the content the user is deciding about, such as a draft email, in `detail`.",
    {
        "question": {"type": "string", "minLength": 1, "maxLength": ASK_QUESTION_MAX_LENGTH},
        "detail": {"type": "string", "maxLength": MAX_APPROVAL_DETAIL},
        "options": {
            "type": "array",
            "minItems": 2,
            "maxItems": 4,
            "uniqueItems": True,
            "items": {"type": "string", "minLength": 1, "maxLength": ASK_OPTION_MAX_LENGTH},
        },
    },
    ["question", "options"],
)


MESSAGE_REACT = _tool(
    "message_react",
    "React to the user's message",
    "Set one emoji on the user's current message when a reaction fits the conversation. "
    "You may skip it. The reaction does not replace an answer the user needs.",
    {"emoji": {"type": "string", "enum": list(AGENT_REACTION_EMOJIS)}},
    ["emoji"],
)


def reaction_handler(
    claim: Claim, message_id: str
) -> Callable[[ToolRun, ToolArgs], Awaitable[AgentToolResult]]:
    async def react(run: ToolRun, args: ToolArgs) -> AgentToolResult:
        async with run.db.sessions.begin() as session:
            await lock_run_thread(session, claim.run.id)
            await require_active_lease(session, claim.lease)
            seq = await first_agent_reaction(
                session, claim.run.agent_id, claim.run.thread_id, message_id, str(args["emoji"])
            )
            if seq is not None:
                await append_event(
                    session,
                    thread_id=claim.run.thread_id,
                    agent_id=claim.run.agent_id,
                    run_id=claim.run.id,
                    kind="thread.reactions.changed",
                    payload={"message_seq": seq},
                )
        return tool_result({"ok": True})

    return react


def message_user_tool() -> ConnectorTool:
    limit = message_user_max_length()
    return _tool(
        "message_user",
        "Message the user",
        "Post a short progress update to the user in this chat immediately. Does not end your "
        "turn. Use sparingly during long work for high-signal beats (what you are checking, then "
        "a result). Do not dump tool logs, thinking, or a play-by-play of every call. HARD LIMIT: "
        f"cut off silently at {limit} characters, so never put your final answer, a report, or "
        "any long-form content here — it will arrive mangled and the user will never see the "
        "rest. Always write your complete final answer in your normal reply, not here.",
        {
            "message": {
                "type": "string",
                "minLength": 1,
                "maxLength": limit,
                "description": "Short user-visible update, not the final answer — longer text is "
                "silently truncated.",
            }
        },
        ["message"],
    )


async def message_user(run: ToolRun, args: ToolArgs) -> AgentToolResult:
    if run.thread_id is None:
        return tool_error(NO_CHAT)
    body = SecretScan(run.secrets).text(str(args["message"])[: message_user_max_length()])
    async with run.db.sessions.begin() as session:
        # The call id survives a resumed attempt, so the update is posted once.
        await create_message(
            session,
            thread_id=run.thread_id,
            agent_id=run.agent_id,
            role="agent",
            blocks=[{"kind": "text", "text": body}],
            client_nonce=f"user-progress:{run.run_id}:{run.call_id}",
            run_id=run.run_id,
        )
    return tool_result({"ok": True})
