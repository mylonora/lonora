# Derived from Rakazo (Apache-2.0): packages/adapters/src/runs/assembly/current-time.prompt.ts
"""State the present moment, since a model has no clock."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

NEVER_INFER = (
    "Never infer today's date from your training data or from timestamps quoted in the "
    "conversation."
)
UNKNOWN_TIME_ZONE_INSTRUCTION = (
    "If the user asks for something at a clock time and neither they nor your memory give their "
    "time zone, use UTC and say so instead of asking first."
)


def _zone(tz: str | None) -> ZoneInfo | None:
    if not tz:
        return None
    try:
        return ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError):
        return None


def utc_instant(now: datetime) -> str:
    return now.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _offset(local: datetime) -> str:
    delta = local.utcoffset() or timedelta()
    minutes = int(delta.total_seconds() // 60)
    sign = "-" if minutes < 0 else "+"
    hours, rest = divmod(abs(minutes), 60)
    return f"UTC{sign}{hours:02d}:{rest:02d}"


def local_date_time(now: datetime, tz: str | None) -> str | None:
    """`{Weekday}, {YYYY-MM-DD HH:MM} (UTC±HH:MM)` in a usable zone, else None."""
    zone = _zone(tz)
    if zone is None:
        return None
    local = now.astimezone(zone)
    return f"{local:%A}, {local:%Y-%m-%d %H:%M} ({_offset(local)})"


def _previous_message_note(now: datetime, previous: datetime | None, tz: str | None) -> str:
    if previous is None:
        return ""
    gap = now - previous
    if gap < timedelta(hours=1):
        return ""
    hours = int(gap.total_seconds() // 3600)
    span = f"{hours // 24} days" if hours >= 48 else f"{hours} hour{'' if hours == 1 else 's'}"
    when = local_date_time(previous, tz)
    when = f"{when} ({tz})" if when else f"{utc_instant(previous)} (UTC)"
    return (
        f" The previous message in this chat was sent {when}, {span} earlier. Time passing is not "
        "an error in what you said earlier."
    )


def format_current_time_instruction(
    now: datetime, tz: str | None = None, previous_message_at: datetime | None = None
) -> str:
    local = local_date_time(now, tz)
    if local:
        anchor = (
            f"Current date and time for the user: {local} ({tz}). That is {utc_instant(now)} (UTC)."
        )
        rule = (
            "Use the user's time zone for times you mention unless they ask otherwise, judge what "
            "is past, upcoming, or overdue from it, and write absolute dates rather than relative "
            "ones."
        )
    else:
        anchor = f"Current date and time: {now.astimezone(UTC):%A}, {utc_instant(now)} (UTC)."
        rule = (
            "Use it to judge what is past, upcoming, or overdue, convert it to the user's time zone "
            "when one is known, and write absolute dates rather than relative ones."
        )
    return f"{anchor}{_previous_message_note(now, previous_message_at, tz)} {rule} {NEVER_INFER}"


def unknown_time_zone_instruction(tz: str | None) -> str | None:
    return None if _zone(tz) else UNKNOWN_TIME_ZONE_INSTRUCTION


def current_time_block(
    now: datetime,
    tz: str | None,
    previous_message_at: datetime | None,
    *,
    unknown_zone_rule: bool,
) -> str:
    text = format_current_time_instruction(now, tz, previous_message_at)
    unknown = unknown_time_zone_instruction(tz) if unknown_zone_rule else None
    if unknown:
        text = f"{text} {unknown}"
    return f"<current_time>\n{text}\n</current_time>"
