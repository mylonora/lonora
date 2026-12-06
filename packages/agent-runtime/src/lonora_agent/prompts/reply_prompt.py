# Derived from Rakazo (Apache-2.0): packages/adapters/src/runs/assembly/run-replies.prompt.ts
"""How and when the agent replies (04 §3.5, system block 27)."""

from typing import Literal

from ..runtime.replies import NO_RESPONSE

ReplyMode = Literal["chat", "messages"]
MESSAGE_USER_MAX = 500
SILENT_TRIGGERS = frozenset({"reaction", "routine", "webhook", "tickets"})
CONVERSATIONAL_TRIGGERS = frozenset({"user", "follow_up", "created", "agent_message", "helper"})


def long_work_progress_guidance(max_len: int = MESSAGE_USER_MAX) -> str:
    return (
        "Send progress updates only when the work will take minutes — long computer tasks or "
        "multi-step jobs — never for quick replies and never to announce that you are starting. "
        "The one exception: once you are working in a browser or on a desktop on a task that will "
        "take a few minutes, tell the person right away with message_user that it will take a "
        "while. Even then send at most a few brief updates (a sentence or two each), not one per "
        "tool call, and do not narrate routine steps. Thinking stays private. message_user is "
        f"capped at {max_len} characters and will be silently cut off if you exceed it — never put "
        "your final answer, a report, or any long-form deliverable in it. Always put the complete "
        "final answer in your normal reply, never split across message_user calls, and never "
        "assume a message_user update already delivered your content."
    )


def messages_mode_reply_guidance(max_len: int = MESSAGE_USER_MAX) -> str:
    return (
        "Text you write while working is private and never shown to the person. To tell them "
        "anything before your final answer, such as what you are starting on, something important "
        "you found, or a question, call message_user with one or two short sentences (at most "
        f"{max_len} characters). Your final answer, the text you write after your last tool call, "
        "is shown. Put the complete answer there, never in message_user."
    )


_ROUTINE_NO_MESSAGE_USER = " Do not call message_user unless you have something to report."
ROUTINE_SILENT_REPLY_GUIDANCE = (
    "If this routine's prompt, or the instructions it points to, says to stay silent when there is "
    "nothing to report, or makes reporting depend on a condition that does not hold, the entire "
    f"final assistant reply must be exactly {NO_RESPONSE} — no surrounding prose, no variants, no "
    "progress updates, no all-clear, and no meta note that you are staying silent. An instruction "
    f"to leave the reply empty or write nothing means the same: reply {NO_RESPONSE}."
    + _ROUTINE_NO_MESSAGE_USER
    + " Carry the owner’s latest answers into the requested work, including partial answers to "
    "earlier questions. Ask only for input or action still needed. If ask_user pauses a requested "
    "deliverable, include the completed portion in its detail. If that work exceeds the "
    "4,000-character detail limit, do not call ask_user: send the full deliverable and the "
    "outstanding question together in your final reply."
)
_REACTION_NO_MESSAGE_USER = ", with no message_user call"
REACTION_SILENT_REPLY_GUIDANCE = (
    "The user reacted with an emoji to your message. Reply only if the reaction calls for it, such "
    "as a correction after 👎, a go-ahead on something you proposed, or a question. Otherwise the "
    f"entire final assistant reply must be exactly {NO_RESPONSE}{_REACTION_NO_MESSAGE_USER}."
)
TICKET_SILENT_REPLY_GUIDANCE = (
    "Ticket work is reported on the board, not in chat. Put updates and results in ticket_comment "
    "and keep the ticket status current with ticket_update. Use the existing ask or approval "
    "mechanism when user input is needed. Leave the final reply empty."
)
GROUP_UNADDRESSED_REPLY_GUIDANCE = (
    "This message went to every member of the group and names nobody. Members decide at about the "
    "same time, so do not count on seeing the others' replies. Before using any tools, decide "
    "whether it is for you. Answer when it falls within your own description, or when it asks "
    "each member to reply. Stay silent when it fits another member's description better, or when "
    "no member's description fits it and you are not the first member listed. To stay silent, the "
    f"entire final assistant reply must be exactly {NO_RESPONSE}, with no tool calls, never a dot, "
    "a placeholder or an empty message."
)
FINAL_ANSWER_IN_REPLY = "Always put the complete final answer in your normal reply."


def run_allows_silent_empty(trigger: str) -> bool:
    return trigger in SILENT_TRIGGERS


def run_reply_mode(trigger: str, reply_mode: ReplyMode, disabled: frozenset[str]) -> ReplyMode:
    """Messages mode only for a conversational run of a messages-mode agent that can message."""
    if (
        reply_mode == "messages"
        and trigger in CONVERSATIONAL_TRIGGERS
        and trigger not in {"agent_message", "helper"}
        and not run_allows_silent_empty(trigger)
        and "message_user" not in disabled
    ):
        return "messages"
    return "chat"


def run_reply_guidance(trigger: str, mode: ReplyMode) -> str:
    if mode == "messages":
        return messages_mode_reply_guidance()
    if trigger in {"routine", "webhook"}:
        return ROUTINE_SILENT_REPLY_GUIDANCE
    if trigger == "reaction":
        return REACTION_SILENT_REPLY_GUIDANCE
    if trigger == "tickets":
        return TICKET_SILENT_REPLY_GUIDANCE
    return long_work_progress_guidance()


def reply_guidance_for_offered_tools(guidance: str, disabled: frozenset[str]) -> str | None:
    """Never mention message_user to a run that cannot call it."""
    if "message_user" not in disabled:
        return guidance
    if guidance == long_work_progress_guidance():
        return FINAL_ANSWER_IN_REPLY
    if guidance == REACTION_SILENT_REPLY_GUIDANCE:
        return guidance.replace(_REACTION_NO_MESSAGE_USER, "")
    if guidance == ROUTINE_SILENT_REPLY_GUIDANCE:
        return guidance.replace(_ROUTINE_NO_MESSAGE_USER, "")
    return None if "message_user" in guidance else guidance
