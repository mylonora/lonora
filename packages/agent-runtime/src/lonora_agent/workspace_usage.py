"""Normalize the allowance a provider reports through its own program."""

import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from typing import Any, Literal, cast

from lonora_contracts.model_catalog import PlanUsageWindow
from lonora_workspace.provider_programs import PROGRAMS
from pydantic import ValidationError

from .workspace_acp import record


def reset_time(value: object) -> datetime | None:
    try:
        if isinstance(value, int | float) and not isinstance(value, bool):
            return datetime.fromtimestamp(value, UTC)
        if isinstance(value, str):
            parsed = datetime.fromisoformat(value)
            return parsed.astimezone(UTC) if parsed.tzinfo else None
    except (ValueError, OverflowError, OSError):
        return None
    return None


def window_kind(minutes: int) -> Literal["short", "weekly", "monthly", "included"]:
    if minutes < 24 * 60:
        return "short"
    return "monthly" if minutes >= 28 * 24 * 60 else "weekly"


def reported_windows(payload: dict[str, Any]) -> list[PlanUsageWindow]:
    """Use explicit reset times and reported fractions. Unknown reports remain unknown."""
    result = record(payload.get("result")) or payload
    windows = result.get("windows", result.get("rateLimits", []))
    if isinstance(windows, dict):
        windows = [
            window
            for key, window in record(windows).items()
            if key in ("primary", "secondary", "included")
        ]
    if not isinstance(windows, list):
        return []
    reported: list[PlanUsageWindow] = []
    for data in cast(list[Any], windows):
        value = record(data)
        reset = reset_time(value.get("resetsAt") or value.get("resetTime"))
        remaining = value.get("remainingFraction")
        used = value.get("usedPercent")
        if remaining is None and isinstance(used, int | float) and not isinstance(used, bool):
            remaining = 1.0 - used / 100.0
        minutes = value.get("windowDurationMins")
        duration = (
            minutes
            if isinstance(minutes, int) and not isinstance(minutes, bool) and minutes > 0
            else None
        )
        kind = value.get("kind") or (window_kind(duration) if duration else "included")
        if reset is not None and remaining is not None:
            try:
                reported.append(
                    PlanUsageWindow.model_validate(
                        {
                            "kind": kind,
                            "remaining": remaining,
                            "resets_at": reset,
                            "duration_minutes": duration,
                            "model": value.get("model"),
                        }
                    )
                )
            except ValidationError:
                continue
    return reported


def claude_window(data: dict[str, Any]) -> PlanUsageWindow | None:
    limit_type = data.get("rateLimitType")
    reset = reset_time(data.get("resetsAt"))
    if reset is None or not isinstance(limit_type, str):
        return None
    if limit_type.startswith("seven_day"):
        kind, duration = "weekly", 7 * 24 * 60
    elif limit_type == "five_hour":
        kind, duration = "short", 5 * 60
    elif limit_type == "overage":
        kind, duration = "included", None
    else:
        return None
    used = data.get("utilization")
    if data.get("status") == "rejected":
        used = 1.0
    if not isinstance(used, int | float) or isinstance(used, bool) or not 0 <= used <= 1:
        return None
    return PlanUsageWindow.model_validate(
        {"kind": kind, "duration_minutes": duration, "remaining": 1 - used, "resets_at": reset}
    )


def main() -> None:
    provider = sys.argv[1]
    if provider != "gemini_subscription":
        print('{"windows":[]}')
        return
    environment = {
        key: value
        for key, value in os.environ.items()
        if key in {"HOME", "PATH", "LANG", "TMPDIR", "USER"}
    }
    try:
        result = subprocess.run(
            [
                str(PROGRAMS[provider].path()),
                "--print",
                "/usage",
                "--output-format",
                "json",
                "--print-timeout",
                "15",
            ],
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=30,
            check=True,
        )
        windows = reported_windows(record(json.loads(result.stdout)))
    except (OSError, ValueError, subprocess.SubprocessError):
        print('{"usage_error":true}')
        return
    print(json.dumps({"windows": [window.model_dump(mode="json") for window in windows]}))


if __name__ == "__main__":
    main()
