# Derived from Rakazo (Apache-2.0): packages/adapters/src/runs/assembly/current-time.prompt.ts
"""State the present moment, since a model has no clock."""

from datetime import UTC, datetime


def format_current_time_instruction(now: datetime) -> str:
    utc = now.astimezone(UTC)
    instant = utc.isoformat(timespec="seconds").replace("+00:00", "Z")
    return (
        f"Current date and time: {utc:%A}, {instant} (UTC). Use it to judge what is past, upcoming, "
        "or overdue, convert it to the user's time zone when one is known, and write absolute dates "
        "rather than relative ones. Never infer today's date from your training data or from "
        "timestamps quoted in the conversation."
    )
