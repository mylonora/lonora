# Derived from Rakazo (Apache-2.0): packages/adapters/src/routines/routine-watch.ts
"""Model-free watches: a check that starts a routine run only when something changed
(08 §4.2). The http kind is checked here; files, command and tool watches need the agent's
computer and tool registry (09) and are refused until those exist."""

import asyncio
import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal, cast

from lonora_core.user_error import LonoraError
from lonora_security.public_http import public_get
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..prompts import autonomy_prompt as messages
from ..prompts.prompt_data import escape_prompt_data
from ..prompts.routine_prompt import routine_watch_note
from .schedule import ScheduleError

WATCH_EVERY_MINUTES = (5, 1440)
WATCH_DEFAULT_MINUTES = 15
CHECK_TIMEOUT = 60.0
MAX_DETAIL = 1500
AVAILABLE_KINDS = frozenset({"http"})
# A url the egress policy refuses is the watch's own mistake: it pauses, never retries.
REFUSED_URL_CODES = frozenset(
    {"unsafe_remote_url", "egress_broker_denied", "private_remote_address_forbidden"}
)


class WatchSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["files", "command", "tool", "http"]
    paths: list[str] | None = None
    command: str | None = None
    tool: str | None = None
    args: dict[str, Any] | None = None
    url: str | None = Field(default=None, max_length=2048)
    track: list[str] | None = Field(default=None, max_length=20)
    everyMinutes: int = Field(
        default=WATCH_DEFAULT_MINUTES, ge=WATCH_EVERY_MINUTES[0], le=WATCH_EVERY_MINUTES[1]
    )
    loud: bool = False


def parse_watch(raw: dict[str, Any]) -> WatchSpec:
    try:
        spec = WatchSpec.model_validate(raw)
    except ValidationError as error:
        first = error.errors()[0]
        raise ScheduleError(
            f"watch.{'.'.join(str(part) for part in first['loc'])}: {first['msg']}"
        ) from None
    if spec.kind not in AVAILABLE_KINDS:
        raise ScheduleError(messages.WATCH_KIND_UNAVAILABLE.format(kind=spec.kind))
    if not spec.url or not spec.url.startswith("https://"):
        raise ScheduleError(messages.WATCH_URL_REQUIRED)
    return spec


def describe_watch(spec: WatchSpec) -> str:
    return f"http: {spec.url}"


class CheckFailed(Exception):
    """The source could not be read this time; the watch keeps checking."""


@dataclass(frozen=True)
class WatchTick:
    run: bool
    state: dict[str, Any]
    note: str = ""
    # (role, text) of a line posted in the routine's chat without a run.
    message: tuple[Literal["agent", "system"], str] | None = None
    paused: bool = False


def _pluck(data: Any, path: str) -> Any:
    for part in path.split("."):
        if isinstance(data, dict):
            data = cast(dict[str, Any], data).get(part)
        elif isinstance(data, list) and part.isdigit() and int(part) < len(cast(list[Any], data)):
            data = cast(list[Any], data)[int(part)]
        else:
            return None
    return data


async def observe_http(spec: WatchSpec) -> tuple[Any, str]:
    """What the url shows now: the tracked JSON fields, or the body's text."""
    assert spec.url is not None
    try:
        response = await asyncio.wait_for(public_get(spec.url), CHECK_TIMEOUT)
    except TimeoutError:
        raise CheckFailed("the request timed out") from None
    except LonoraError as error:
        if error.code in REFUSED_URL_CODES:
            raise
        raise CheckFailed(error.code) from None
    if not 200 <= response.status < 300:
        raise CheckFailed(f"HTTP {response.status}")
    body = response.body.decode("utf-8", "replace")
    if not spec.track:
        return None, body
    try:
        data = json.loads(body)
    except ValueError:
        raise CheckFailed("the response is not JSON") from None
    values = {path: _pluck(data, path) for path in spec.track}
    return values, json.dumps(values, ensure_ascii=False, sort_keys=True, default=str)


def _detail(spec: WatchSpec, before: Any, after: Any, text: str) -> str:
    if spec.track and isinstance(before, dict) and isinstance(after, dict):
        old, new = cast(dict[str, Any], before), cast(dict[str, Any], after)
        text = "\n".join(
            f"{path}: {json.dumps(old.get(path), default=str)} -> "
            f"{json.dumps(new.get(path), default=str)}"
            for path in spec.track
            if old.get(path) != new.get(path)
        )
    return escape_prompt_data(text[:MAX_DETAIL])


async def tick_watch(name: str, raw: dict[str, Any], state: dict[str, Any] | None) -> WatchTick:
    """One model-free check (`tickRoutineWatch`): a change starts a run with the watch note;
    the first check records the baseline."""
    spec = WatchSpec.model_validate(raw)
    state = dict(state or {})
    now = datetime.now(UTC).isoformat()
    try:
        values, text = await observe_http(spec)
    except CheckFailed as failed:
        detail = str(failed)
        # Said once when a run of good checks turns into failures, not at every retry.
        message = (
            None
            if state.get("outcome") == "failed"
            else ("system", messages.WATCH_HTTP_FAILED.format(name=name, detail=detail))
        )
        return WatchTick(
            run=False,
            state={
                **state,
                "checked_at": now,
                "outcome": "failed",
                "retrying": True,
                "detail": detail,
            },
            message=message,
        )
    except LonoraError as refused:
        return WatchTick(
            run=False,
            state={**state, "checked_at": now, "outcome": "paused", "detail": refused.code},
            message=("agent", messages.WATCH_PAUSED.format(name=name, reason=refused.code)),
            paused=True,
        )
    fingerprint = hashlib.sha256(text.encode()).hexdigest()
    previous = state.get("fingerprint")
    updated = {
        "checked_at": now,
        "outcome": "ok",
        "fingerprint": fingerprint,
        **({"values": values} if values is not None else {}),
    }
    if previous is None or previous == fingerprint:
        line = messages.WATCH_BASELINE if previous is None else messages.WATCH_NO_CHANGE
        return WatchTick(
            run=False,
            state=updated,
            message=("system", line.format(name=name)) if spec.loud else None,
        )
    detail = _detail(spec, state.get("values"), values, text)
    return WatchTick(
        run=True,
        state=updated,
        note=routine_watch_note(describe_watch(spec), detail),
    )
