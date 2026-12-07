# Derived from Rakazo (Apache-2.0): packages/adapters/src/memory/memory-expiry.ts
"""Saved dates and end dates on memory entries, and moving ended entries out (06 §6.3)."""

import re
from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

STAMP = re.compile(r"\s*\(saved (\d{4}-\d{2}-\d{2})(?:, ends (.+))?\)$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ENDED_ZONE = ZoneInfo("Etc/GMT+12")


def without_stamp(content: str) -> str:
    return STAMP.sub("", content)


def without_saved_date(line: str) -> str:
    """The entry as written, keeping only its end: two saves of one fact compare equal."""
    match = STAMP.search(line)
    if match is None:
        return line
    end = f" (ends {match.group(2)})" if match.group(2) else ""
    return line[: match.start()] + end


def stamp_entry(content: str, today: str, until: str = "") -> str:
    until = until.strip()
    if until.lower().startswith("until "):
        until = until[6:]
    until = until.replace("(", "").replace(")", "").strip()
    entry = without_stamp(content.strip())
    if not until:
        return f"{entry} (saved {today})"
    entry = " ".join(entry.split())
    if _DATE.fullmatch(until):
        return f"{entry} (saved {today}, ends {until})"
    event = until[5:] if until.lower().startswith("when ") else until
    return f"{entry} (saved {today}, ends when {event})"


def latest_ended_date(now: datetime) -> str:
    """The earliest date anywhere: an end date before it has passed in every time zone."""
    return now.astimezone(_ENDED_ZONE).date().isoformat()


def user_memory_date(user_tz: str | None, now: datetime) -> str:
    try:
        zone = ZoneInfo(user_tz or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        zone = ZoneInfo("UTC")
    return now.astimezone(zone).date().isoformat()


def _ended(line: str, today: str) -> bool:
    match = STAMP.search(line)
    if match is None or not match.group(2) or not _DATE.fullmatch(match.group(2)):
        return False
    try:
        return date.fromisoformat(match.group(2)) < date.fromisoformat(today)
    except ValueError:
        return False


def split_ended_entries(content: str, today: str) -> tuple[str, list[str]]:
    """Entries whose dated end is before `today`; event ends never expire by themselves."""
    kept: list[str] = []
    ended: list[str] = []
    for line in content.split("\n"):
        (ended if _ended(line, today) else kept).append(line)
    return ("\n".join(kept), [line.strip() for line in ended]) if ended else (content, [])
