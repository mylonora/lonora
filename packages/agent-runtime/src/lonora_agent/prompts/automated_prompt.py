# Derived from Rakazo (Apache-2.0): packages/adapters/src/runs/assembly/continuation.prompt.ts
"""Continuation prompts for automated turns."""

import re

SILENT_TOOL_CONTINUATION_PROMPT = (
    "Your last turn ended right after a tool result, without a reply. Continue the original task "
    "from the latest tool result. If you need information or a decision from the user, ask them "
    "instead of guessing; otherwise use any remaining tools needed, then give the user the final answer."
)
SILENT_ALLOWED_TOOL_CONTINUATION_PROMPT = (
    "Your last turn ended right after a tool result, without a reply. Continue the original task "
    "from the latest tool result. If you need information or a decision from the user, ask them "
    "instead of guessing, even if you were told to stay silent. Otherwise, if you were instructed "
    "to stay silent when there is nothing to report, follow that instruction for the entire final "
    "assistant reply; if not, use any remaining tools needed, then give the user the final answer."
)
CUT_REPLY_CONTINUATION_PROMPT = (
    "Your previous reply was cut off by a connection error. Continue exactly where it stopped, "
    "mid-word if needed, without repeating anything."
)


def cut_reply_at_limit_prompt(text: str) -> str:
    end = text.rstrip()[-200:]
    words = re.search(r"(?:\S+\s+){0,5}\S+$", end)
    quoted = (words.group() if words else end)[-80:].replace("\\", "\\\\").replace('"', '\\"')
    return (
        f'Your previous reply hit the output limit. It ended with: "{quoted}" Continue it: '
        "start by repeating those last words exactly, then carry on without repeating anything else."
    )


def mid_task_message_prompt(text: str, can_message_user: bool) -> str:
    guidance = (
        "If it asks something or changes the plan, answer briefly with message_user, then continue the task."
        if can_message_user
        else "Take it into account and continue the task."
    )
    return f"The person sent this while you were working:\n\n{text}\n\n{guidance}"


def mid_task_message_from_prompt(text: str, source: str) -> str:
    return f"A message arrived from {source} while you were working:\n\n{text}"
