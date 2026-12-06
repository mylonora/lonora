# Derived from Rakazo (Apache-2.0): packages/adapters/src/runtime/runtime.prompt.ts
"""Text used when preparing and restoring a v2 turn."""

AUTOMATED_MESSAGE = "[Automated message from Lonora, not from the user] "
TOOL_IMAGES_LABEL = (
    AUTOMATED_MESSAGE + "Screenshot(s) returned by your last tool call. The user has not replied."
)
ADDITIONAL_USER_CONTEXT = "Additional user context:"
STOPPED = "stopped"
MODEL_IMAGE_INPUT_ERROR = "The selected model does not accept images."
EMPTY_RESPONSE = "No response. Try again."
MISSING_TOOL_FINAL_RESPONSE_ERROR = "The tools finished, but the model did not write a final answer. Rephrase the request and try again."
SKIPPED_TOOL_BUDGET = "Skipped: tool-call limit reached."
TAKEOVER_REQUESTED = "Takeover requested."
WAITING_FOR_CHOICE = "Waiting for the user's choice."
BAD_CHOICES = "ask_user requires two to four unique, non-empty options"
TOOL_RESULT_UNAVAILABLE = "[Lonora shortened this result. The omitted text was kept for the earlier attempt and is now unavailable.]"
TOOL_RESULT_BAD_OFFSET = "Continue at the result's nextOffset."


def tool_result_notice(identifier: str) -> str:
    return f'[Lonora shortened this result. Read it with read_tool_result, id "{identifier}".]'


def tool_budget_progress(limit: int) -> str:
    return f"Stopped: more than {limit} tool calls in one turn."


def tool_budget_reply(limit: int) -> str:
    return f"I stopped after reaching the limit of {limit} tool calls in this turn. Send another message to continue."


def uncertain_result(tool: str, *, mutates_money: bool) -> str:
    verify = (
        "Do not place it again. Check the account's positions and orders with account_read, "
        "and wait for Lonora to reconcile it with the broker before proposing another trade."
        if mutates_money
        else "Verify the destination before proposing another action."
    )
    return f'The outcome of tool "{tool}" in the interrupted run is uncertain. {verify}'


UNKNOWN_RUN_TOOL = "This tool is unavailable in this run."
READ_ONLY_RUN_TOOL = "This run can only use read-only tools."
INVALID_RUN_TOOL_ARGUMENTS = "The tool arguments do not match its schema."
DENIED_ACTION_ERROR = (
    "The user denied this action. Do not retry or rephrase it; tell the user and ask what they "
    "want instead."
)
DENIED_BY_RULE = "An approval rule blocks this action."
DENIED_IN_NEVER_MODE = (
    "Never ask mode refused this call because outside content could have requested it."
)
WAITING_FOR_APPROVAL = "Waiting for approval."
APPROVAL_EXPIRED_RESULT = (
    '{"error": "Nobody answered the approval request in time, so this was not done. '
    'Don\'t retry in this run; mention it in your reply.", "expired": true}'
)
