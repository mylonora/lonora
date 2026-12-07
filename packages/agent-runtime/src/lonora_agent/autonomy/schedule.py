# Derived from Rakazo (Apache-2.0): packages/core/src/routines/schedule.ts
"""Routine timing and its schedule math: missed ticks are never replayed (08 §3.5)."""

from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from croniter import croniter

from ..engine.tools import ToolArgs
from ..prompts import autonomy_prompt as text

UNITS = {"minutes": 60, "hours": 3600, "days": 86400}
TIMING_KEYS = ("cron", "every", "runAt", "delayMinutes", "delaySeconds")


class ScheduleError(ValueError):
    """A schedule the tool refuses, with the message the model reads."""


@dataclass(frozen=True)
class Timing:
    cron: str | None = None
    interval_seconds: int | None = None
    run_at: datetime | None = None
    start_at: datetime | None = None
    timezone: str = "UTC"

    @property
    def repeating(self) -> bool:
        return self.cron is not None or self.interval_seconds is not None

    def describe(self) -> dict[str, Any]:
        if self.cron:
            return {"cron": self.cron, "timezone": self.timezone}
        if self.interval_seconds:
            start = self.start_at.isoformat() if self.start_at else None
            return {"everySeconds": self.interval_seconds, "startAt": start}
        return {"runAt": self.run_at.isoformat() if self.run_at else None}


def parse_time(value: Any) -> datetime:
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        raise ScheduleError(f"Not an ISO time: {value}") from None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def check_zone(zone: str) -> str:
    try:
        ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError):
        raise ScheduleError(text.INVALID_TIMEZONE) from None
    return zone


def parse_timing(args: ToolArgs, *, zone: str, now: datetime, base: Timing | None) -> Timing:
    """The timing the arguments give, or `base` when they give none."""
    given = [key for key in TIMING_KEYS if args.get(key) is not None]
    if len(given) > 1:
        raise ScheduleError(text.ONE_TIMING)
    zone = check_zone(str(args.get("timezone") or (base.timezone if base else zone)))
    start = parse_time(args["startAt"]) if args.get("startAt") else None
    if not given:
        if base is None:
            return Timing(timezone=zone)
        return replace(base, timezone=zone, start_at=start or base.start_at)
    key = given[0]
    if key == "cron":
        cron = str(args["cron"])
        if not croniter.is_valid(cron) or len(cron.split()) != 5:
            raise ScheduleError(text.INVALID_CRON)
        return Timing(cron=cron, start_at=start, timezone=zone)
    if key == "every":
        seconds = int(args["every"]) * UNITS[str(args.get("unit") or "minutes")]
        if seconds < 60:
            raise ScheduleError("A repeating schedule runs at most once a minute.")
        return Timing(interval_seconds=seconds, start_at=start, timezone=zone)
    if key == "runAt":
        run_at = parse_time(args["runAt"])
    else:
        unit = 60 if key == "delayMinutes" else 1
        run_at = now + timedelta(seconds=float(args[key]) * unit)
    if run_at < now - timedelta(minutes=1):
        raise ScheduleError(text.PAST_RUN_AT)
    return Timing(run_at=max(run_at, now), timezone=zone)


def _step(start: datetime, interval: int, after: datetime) -> datetime:
    if start > after:
        return start
    steps = int((after - start).total_seconds() // interval) + 1
    return start + timedelta(seconds=steps * interval)


def next_wake(
    timing: Timing, *, after: datetime, anchor: datetime, ends_at: datetime | None
) -> datetime | None:
    """The first occurrence after `after`, or None once the routine is spent or ended."""
    if timing.cron:
        frm = max(after, timing.start_at) if timing.start_at else after
        zone = ZoneInfo(timing.timezone)
        nxt: datetime | None = croniter(timing.cron, frm.astimezone(zone)).get_next(datetime)
    elif timing.interval_seconds:
        nxt = _step(timing.start_at or anchor, timing.interval_seconds, after)
    else:
        nxt = timing.run_at if timing.run_at and timing.run_at > after else None
    if nxt is None or (ends_at is not None and nxt > ends_at):
        return None
    return nxt.astimezone(UTC)


def first_wake(timing: Timing, *, now: datetime, ends_at: datetime | None) -> datetime | None:
    if timing.run_at is not None:
        return timing.run_at
    return next_wake(timing, after=now, anchor=now, ends_at=ends_at)


def end_error(timing: Timing, *, ends_at: datetime | None, watch: bool, webhook: bool) -> None:
    """Ported from `routineEndError`."""
    if ends_at is None:
        return
    if webhook:
        raise ScheduleError(text.END_WITH_EVENTS)
    if timing.run_at is not None:
        raise ScheduleError(text.ONE_TIME_END)
    if not timing.repeating and not watch:
        raise ScheduleError(text.END_NEEDS_REPEAT)
