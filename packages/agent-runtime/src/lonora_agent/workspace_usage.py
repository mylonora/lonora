"""Normalize the allowance a provider reports through its own program."""

import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, cast

import httpx
from lonora_contracts.model_catalog import PlanUsageWindow
from lonora_workspace.provider_programs import PROGRAMS
from pydantic import ValidationError

from .workspace_acp import record

OPENCODE_GO_USAGE = "https://opencode.ai/inference/go/v1/usage"


def opencode_go_key(home: Path) -> str | None:
    """The program's own private credential. Called only in the program's Unix home."""
    file = home / ".local" / "share" / "opencode" / "auth.json"
    if not file.is_file():
        return None
    entry = record(record(json.loads(file.read_text())).get("opencode-go"))
    key = entry.get("key")
    return key if entry.get("type") == "api" and isinstance(key, str) and key else None


def opencode_go_windows(payload: dict[str, Any]) -> list[PlanUsageWindow]:
    meters = record(payload.get("usage"))
    reported: list[PlanUsageWindow] = []
    for label, kind in (("rolling", "short"), ("weekly", "weekly"), ("monthly", "monthly")):
        meter = record(meters.get(label))
        percent, reset = meter.get("percent"), reset_time(meter.get("resetsAt"))
        if isinstance(percent, int | float) and not isinstance(percent, bool) and reset is not None:
            try:
                reported.append(
                    PlanUsageWindow.model_validate(
                        {
                            "kind": kind,
                            "remaining": 1.0 - percent / 100,
                            "resets_at": reset,
                        }
                    )
                )
            except ValidationError:
                continue
    return reported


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


def program_windows(
    provider: Literal["gemini_subscription", "grok_subscription"],
) -> list[PlanUsageWindow]:
    arguments = (
        ("usage", "--json")
        if provider == "grok_subscription"
        else ("--print", "/usage", "--output-format", "json", "--print-timeout", "15s")
    )
    result = subprocess.run(
        [str(PROGRAMS[provider].path()), *arguments],
        env={
            key: value
            for key, value in os.environ.items()
            if key in {"HOME", "PATH", "LANG", "TMPDIR", "USER"}
        },
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=30,
    )
    if provider == "grok_subscription" and b"can't show your plan's usage here" in result.stderr:
        return []
    result.check_returncode()
    return reported_windows(record(json.loads(result.stdout)))


def main() -> None:
    provider = sys.argv[1]
    if provider == "opencode":
        try:
            key = opencode_go_key(Path.home())
            if not key:
                print('{"windows":[]}')
                return
            with httpx.Client(timeout=15, follow_redirects=False) as client:
                response = client.get(OPENCODE_GO_USAGE, headers={"Authorization": "Bearer " + key})
                response.raise_for_status()
                windows = opencode_go_windows(record(response.json()))
        except (OSError, ValueError, httpx.HTTPError):
            print('{"usage_error":true}')
            return
        print(json.dumps({"windows": [window.model_dump(mode="json") for window in windows]}))
        return
    if provider not in ("gemini_subscription", "grok_subscription"):
        print('{"windows":[]}')
        return
    try:
        windows = program_windows(provider)
    except (OSError, ValueError, subprocess.SubprocessError):
        print('{"usage_error":true}')
        return
    print(json.dumps({"windows": [window.model_dump(mode="json") for window in windows]}))


if __name__ == "__main__":
    main()
