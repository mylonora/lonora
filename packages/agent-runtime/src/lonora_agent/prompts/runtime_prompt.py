# Derived from Rakazo (Apache-2.0): packages/adapters/src/runtime/runtime.prompt.ts
"""Text used when preparing and restoring a v2 turn."""

AUTOMATED_MESSAGE = "[Automated message from Lonora, not from the user] "
ADDITIONAL_USER_CONTEXT = "Additional user context:"
STOPPED = "stopped"
MODEL_IMAGE_INPUT_ERROR = "The selected model does not accept images."


def uncertain_result(tool: str, *, mutates_money: bool) -> str:
    verify = (
        "Do not place it again. Check the account's positions and orders with account_read, "
        "and wait for Lonora to reconcile it with the broker before proposing another trade."
        if mutates_money
        else "Verify the destination before proposing another action."
    )
    return f'The outcome of tool "{tool}" in the interrupted run is uncertain. {verify}'
