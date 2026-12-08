# Derived from Rakazo (Apache-2.0): packages/runtime/src/runs/tools/run-tools-computer.ts
"""The computer tools (09 §7.4): shell, the file tools, the desktop and its controls.

Nothing starts the computer until one of these tools needs it; a sleeping computer's files are
read from its home without starting it. Every call carries the run and its lease fence, so a
run that lost its lease is refused by the supervisor. All of them are approval-exempt: the
gates sit at the side effects (05)."""

import hashlib
import json
import mimetypes
import os
import re
import uuid
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urlsplit

from lonora_contracts.agent_messages import ImageContent, TextContent
from lonora_contracts.agent_runtime import ConnectorTool
from lonora_core.user_error import LonoraError
from lonora_security.egress import broker_host_denied

from ..artifacts import RUN_ARTIFACT_MAX_BYTES, store_run_artifact
from ..computer.client import SupervisorError
from ..computer.service import ComputerRef, ComputerService, ComputerUnavailable, LazyComputer
from ..engine.tools import AgentToolResult, ToolArgs
from ..prompts import computer_prompt as text
from .run import ToolRun, tool_error, tool_result

HOME = "/home/lonora"
LAUNCH = "/opt/lonora/bin/lonora-background-launch"
CONTROL = "/opt/lonora/bin/lonora-control"
STILL_RUNNING_MARK = "[lonora: still running in the background; output continues in "
SHELL_TIMEOUT_MS = 300_000
SHELL_TIMEOUT_MAX_MS = 3_600_000
SHELL_OUTPUT_LIMIT = 30_000
READ_LIMIT = 12_000
WRITE_LIMIT = 2 * 2**20
ACTION_LIMIT = 24
APPS = ("browser", "terminal")
_ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_ERRORS = {
    "computer_busy": text.COMPUTER_BUSY,
    "computer_recovery_required": text.COMPUTER_RECOVERY,
    "path_outside_home": text.PATH_OUTSIDE_HOME,
    "file_not_found": text.FILE_NOT_FOUND,
    "file_too_large": text.FILE_TOO_LARGE,
    "control_failed": text.CONTROL_FAILED,
}
Handler = Callable[[ToolRun, ToolArgs], Awaitable[AgentToolResult]]


def shell_timeout_ms(environ: Mapping[str, str] = os.environ) -> int:
    """LONORA_SHELL_TIMEOUT_MS: 5 minutes by default, at most 60."""
    value = int(environ.get("LONORA_SHELL_TIMEOUT_MS", SHELL_TIMEOUT_MS))
    return max(1_000, min(value, SHELL_TIMEOUT_MAX_MS))


def _object(properties: dict[str, Any], *required: str) -> dict[str, Any]:
    schema: dict[str, Any] = {
        "type": "object",
        "properties": properties,
        "additionalProperties": False,
    }
    if required:
        schema["required"] = list(required)
    return schema


def _string(description: str, **extra: Any) -> dict[str, Any]:
    return {"type": "string", "description": description, **extra}


def _tool(name: str, description: str, parameters: dict[str, Any], *, sequential: bool):
    return ConnectorTool(
        name=name,
        label=name.replace("_", " ").capitalize(),
        description=description,
        parameters=parameters,
        execution_mode="sequential" if sequential else "parallel",
        connector="builtin",
        category="computer",
        consequential=False,
        mutates_money=False,
    )


SHELL = _tool(
    "shell",
    text.SHELL,
    _object(
        {
            "command": _string(text.SHELL_COMMAND, minLength=1, maxLength=100_000),
            "cwd": _string(text.SHELL_CWD),
        },
        "command",
    ),
    sequential=True,
)
READ_FILE = _tool(
    "read_file",
    text.READ_FILE,
    _object(
        {
            "path": _string(text.READ_FILE_PATH, minLength=1),
            "offset": {"type": "integer", "minimum": 1, "description": text.READ_FILE_OFFSET},
            "limit": {"type": "integer", "minimum": 1, "description": text.READ_FILE_LIMIT},
        },
        "path",
    ),
    sequential=False,
)
WRITE_FILE = _tool(
    "write_file",
    text.WRITE_FILE,
    _object(
        {
            "path": _string(text.WRITE_FILE_PATH, minLength=1),
            "content": _string(text.WRITE_FILE_CONTENT),
        },
        "path",
        "content",
    ),
    sequential=True,
)
LIST_FILES = _tool(
    "list_files",
    text.LIST_FILES,
    _object({"path": _string(text.LIST_FILES_PATH)}),
    sequential=False,
)
OPEN_PATH = _tool(
    "open_path",
    text.OPEN_PATH,
    _object({"path": _string(text.OPEN_PATH_PATH), "url": _string(text.OPEN_PATH_URL)}),
    sequential=True,
)
LAUNCH_APP = _tool(
    "launch_app",
    text.LAUNCH_APP,
    _object(
        {
            "application": _string(text.LAUNCH_APP_APPLICATION, enum=list(APPS)),
            "uri": _string(text.LAUNCH_APP_URI),
        },
        "application",
    ),
    sequential=True,
)
ATTACH_FILE = _tool(
    "attach_file",
    text.ATTACH_FILE,
    _object({"path": _string(text.ATTACH_FILE_PATH, minLength=1)}, "path"),
    sequential=False,
)
COMPUTER_OBSERVE = _tool("computer_observe", text.COMPUTER_OBSERVE, _object({}), sequential=False)
_ACTION = {
    "type": "object",
    "properties": {
        "kind": {
            "type": "string",
            "enum": ["click", "move", "down", "up", "type", "key", "scroll", "wait", "focus"],
        },
        "x": {"type": "integer"},
        "y": {"type": "integer"},
        "button": {"type": "string", "enum": ["left", "middle", "right"]},
        "count": {"type": "integer", "minimum": 1, "maximum": 3},
        "text": {"type": "string"},
        "keys": {"type": "string"},
        "dx": {"type": "integer"},
        "dy": {"type": "integer"},
        "ms": {"type": "integer", "minimum": 0, "maximum": 10_000},
        "window": {"type": "string"},
    },
    "required": ["kind"],
    "additionalProperties": False,
}
COMPUTER_ACT = _tool(
    "computer_act",
    text.COMPUTER_ACT,
    _object(
        {
            "actions": {
                "type": "array",
                "items": _ACTION,
                "minItems": 1,
                "maxItems": ACTION_LIMIT,
                "description": text.COMPUTER_ACT_ACTIONS,
            },
            "observe": {"type": "boolean", "description": text.COMPUTER_ACT_OBSERVE},
            "settle_ms": {
                "type": "integer",
                "minimum": 0,
                "maximum": 5_000,
                "description": text.COMPUTER_ACT_SETTLE,
            },
        },
        "actions",
    ),
    sequential=True,
)
FILE_TOOLS = (SHELL, READ_FILE, WRITE_FILE, LIST_FILES, OPEN_PATH, LAUNCH_APP)
SCREEN_TOOLS = (COMPUTER_OBSERVE, COMPUTER_ACT)


def home_path(value: str | None) -> str:
    """The absolute form of a path given relative to the home; the supervisor refuses one that
    leaves the home."""
    value = (value or "").strip() or HOME
    return value if value.startswith("/") else f"{HOME}/{value}"


def shortened(output: str) -> tuple[str, bool]:
    if len(output) <= SHELL_OUTPUT_LIMIT:
        return output, False
    half = SHELL_OUTPUT_LIMIT // 2
    return output[:half] + "\n…\n" + output[-half:], True


def text_page(data: bytes, offset: int, limit: int | None) -> dict[str, Any] | None:
    """The lines of a text file from `offset` (1-based), at most READ_LIMIT characters; None
    for a binary file."""
    if b"\x00" in data[:8192]:
        return None
    try:
        content = data.decode()
    except UnicodeDecodeError:
        return None
    lines = content.splitlines(keepends=True)
    chosen = lines[offset - 1 : None if limit is None else offset - 1 + limit]
    page = "".join(chosen)
    truncated = len(page) > READ_LIMIT
    if truncated:
        page = page[:READ_LIMIT]
    shown = page.count("\n") + (0 if page.endswith("\n") or not page else 1)
    return {
        "content": page,
        "start_line": offset,
        "end_line": offset + max(shown - 1, 0),
        "total_lines": len(lines),
        "truncated": truncated or offset - 1 + len(chosen) < len(lines),
    }


def _observation(body: Mapping[str, Any]) -> list[TextContent | ImageContent]:
    if body.get("error"):
        return [TextContent(text=json.dumps({"error": body["error"]}))]
    facts = {key: body.get(key) for key in ("window", "width", "height")}
    return [
        TextContent(text=json.dumps(facts, ensure_ascii=False)),
        ImageContent(data=str(body.get("image", "")), mime_type=str(body.get("mime", "image/png"))),
    ]


def _shot_hash(body: Mapping[str, Any] | None) -> str | None:
    if not body or not body.get("image"):
        return None
    return hashlib.sha256(str(body["image"]).encode()).hexdigest()


@dataclass
class RunComputer:
    """One run's computer, as its tools use it."""

    service: ComputerService
    lazy: LazyComputer
    env: Mapping[str, str] = field(default_factory=dict[str, str])
    timeout_ms: int = SHELL_TIMEOUT_MS
    # Where attached files are kept; without it there is no attach_file.
    artifact_root: Path | None = None
    # (actions, screenshot after them) of each computer_act, for the loop guard.
    acts: list[tuple[str, str | None]] = field(default_factory=list[tuple[str, str | None]])

    @property
    def fenced(self) -> dict[str, Any]:
        return {"run_id": self.lazy.run.run_id, "fence": self.lazy.run.fence}

    async def computer(self) -> ComputerRef:
        return await self.lazy.get()

    async def read(self, path: str) -> dict[str, Any] | bytes:
        """From the home of a sleeping computer without starting it, else from the computer."""
        client = self.service.client
        if self.lazy.ready is None:
            state = await self.service.sleeping_state(self.lazy.agent_id)
            if state is not None:
                try:
                    return await client.read(path, agent_id=self.lazy.agent_id)
                except SupervisorError as error:
                    if error.code != "computer_running":
                        raise
        computer = await self.computer()
        return await client.read(path, computer_id=computer.computer_id, **self.fenced)

    async def write(self, path: str, data: bytes) -> dict[str, Any]:
        ref = await self.computer()
        return await self.service.client.write(
            ref.computer_id, home_path(path), data, **self.fenced
        )

    async def shell(self, command: str, cwd: str) -> dict[str, Any]:
        computer = await self.computer()
        env = {name: value for name, value in self.env.items() if _ENV_NAME.match(name)}
        deadline = max(1, self.timeout_ms // 1000)
        argv = [LAUNCH, self.lazy.run.run_id, uuid.uuid4().hex, str(deadline), command]
        output, code = "", None
        async for event in self.service.client.exec(
            computer.computer_id,
            argv,
            timeout_ms=self.timeout_ms + 15_000,
            cwd=cwd,
            env=env,
            **self.fenced,
        ):
            if event.get("type") in ("stdout", "stderr"):
                output += str(event.get("data", ""))
            elif event.get("type") == "exit":
                code = int(event.get("code", -1))
        if code == 125 and STILL_RUNNING_MARK in output:
            head, _, tail = output.rpartition(STILL_RUNNING_MARK)
            shown, cut = shortened(head)
            return {
                "status": "running_in_background",
                "output": shown,
                "output_file": tail.rstrip().removesuffix("]"),
                "note": text.STILL_RUNNING,
                **({"truncated": text.OUTPUT_TRUNCATED} if cut else {}),
            }
        shown, cut = shortened(output)
        return {
            "exit_code": code,
            "output": shown,
            **({"truncated": text.OUTPUT_TRUNCATED} if cut else {}),
        }

    async def act(self, args: Mapping[str, Any]) -> AgentToolResult:
        actions = list(args.get("actions") or [])
        if not actions or len(actions) > ACTION_LIMIT:
            return tool_error("actions_invalid")
        key = json.dumps(actions, sort_keys=True)
        recent = self.acts[-2:]
        if len(recent) == 2 and all(k == key for k, _ in recent) and recent[0][1] == recent[1][1]:
            return tool_error(text.LOOP_REFUSED)
        computer = await self.computer()
        body = {
            "actions": actions,
            "observe": bool(args.get("observe", True)),
            "settle_ms": int(args.get("settle_ms", 300)),
        }
        result = await self.service.client.act(computer.computer_id, body, **self.fenced)
        observation: Mapping[str, Any] | None = result.get("observation")
        self.acts.append((key, _shot_hash(observation)))
        facts = {
            "done": result.get("done", 0),
            **({"error": result["error"]} if result.get("error") else {}),
        }
        content: list[TextContent | ImageContent] = [TextContent(text=json.dumps(facts))]
        if observation:
            content += _observation(observation)
        return AgentToolResult(content, is_error=bool(result.get("error")))


def _failed(error: Exception) -> AgentToolResult:
    code = error.code if isinstance(error, (ComputerUnavailable, SupervisorError)) else ""
    return tool_error(_ERRORS.get(code, text.COMPUTER_UNAVAILABLE))


def computer_handlers(computer: RunComputer) -> dict[str, Handler]:
    async def guarded(work: Callable[[], Awaitable[AgentToolResult]]) -> AgentToolResult:
        try:
            return await work()
        except (ComputerUnavailable, SupervisorError) as error:
            return _failed(error)

    async def shell(_: ToolRun, args: ToolArgs) -> AgentToolResult:
        command = str(args.get("command") or "")
        if not command.strip():
            return tool_error("command_required")

        async def work() -> AgentToolResult:
            return tool_result(await computer.shell(command, home_path(args.get("cwd"))))

        return await guarded(work)

    async def read_file(_: ToolRun, args: ToolArgs) -> AgentToolResult:
        path = home_path(str(args.get("path") or ""))
        offset = max(1, int(args.get("offset") or 1))
        limit = int(args["limit"]) if args.get("limit") else None

        async def work() -> AgentToolResult:
            data = await computer.read(path)
            if isinstance(data, dict):
                return tool_error("is_a_folder", path=path)
            page = text_page(data, offset, limit)
            if page is None:
                return tool_result({"path": path, "size": len(data), "binary": True})
            return tool_result({"path": path, **page})

        return await guarded(work)

    async def write_file(_: ToolRun, args: ToolArgs) -> AgentToolResult:
        path = home_path(str(args.get("path") or ""))
        data = str(args.get("content", "")).encode()
        if len(data) > WRITE_LIMIT:
            return tool_error(text.CONTENT_TOO_LARGE)

        async def work() -> AgentToolResult:
            return tool_result(await computer.write(path, data))

        return await guarded(work)

    async def list_files(_: ToolRun, args: ToolArgs) -> AgentToolResult:
        path = home_path(args.get("path"))

        async def work() -> AgentToolResult:
            listing = await computer.read(path)
            if not isinstance(listing, dict):
                return tool_error("not_a_folder", path=path)
            return tool_result({"path": path, **listing})

        return await guarded(work)

    async def attach_file(run: ToolRun, args: ToolArgs) -> AgentToolResult:
        path = home_path(str(args.get("path") or ""))
        root = computer.artifact_root
        if root is None or run.thread_id is None:
            return tool_error(text.COMPUTER_UNAVAILABLE)

        async def work() -> AgentToolResult:
            data = await computer.read(path)
            if isinstance(data, dict):
                return tool_error("is_a_folder", path=path)
            if len(data) > RUN_ARTIFACT_MAX_BYTES:
                return tool_error(text.FILE_TOO_LARGE)
            name = PurePosixPath(path).name
            media_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
            kind = "image" if media_type.startswith("image/") else "file"
            try:
                artifact_id = await store_run_artifact(
                    run.db, root, run_id=run.run_id, call_id=run.call_id,
                    agent_id=run.agent_id, thread_id=str(run.thread_id), name=name,
                    content=data, media_type=media_type,
                    block={"kind": kind, "name": name, "mime_type": media_type},
                )  # fmt: skip
            except LonoraError as error:
                return tool_error(error.code)
            return tool_result({"attached": name, "artifact_id": artifact_id, "size": len(data)})

        return await guarded(work)

    async def run_control(argv: list[str]) -> AgentToolResult:
        ref = await computer.computer()
        out = ""
        async for event in computer.service.client.exec(
            ref.computer_id, [CONTROL, *argv], timeout_ms=30_000, **computer.fenced
        ):
            if event.get("type") == "stdout":
                out += str(event.get("data", ""))
        try:
            body = json.loads(out)
        except ValueError:
            return tool_error(text.CONTROL_FAILED)
        return tool_result(body, is_error=bool(body.get("error")))

    async def open_path(_: ToolRun, args: ToolArgs) -> AgentToolResult:
        url, path = args.get("url"), args.get("path")
        if url:
            parts = urlsplit(str(url))
            if parts.scheme not in ("http", "https") or not parts.hostname:
                return tool_error(text.URL_REFUSED)
            if broker_host_denied(parts.hostname):
                return tool_error(text.URL_REFUSED)
            target = str(url)
        elif path:
            target = home_path(str(path))
        else:
            return tool_error(text.NEEDS_PATH_OR_URL)
        return await guarded(lambda: run_control(["open", target]))

    async def launch_app(_: ToolRun, args: ToolArgs) -> AgentToolResult:
        application = str(args.get("application") or "")
        if application not in APPS:
            return tool_error("app_unknown", apps=list(APPS))
        uri = [str(args["uri"])] if args.get("uri") else []
        return await guarded(lambda: run_control(["launch", application, *uri]))

    async def computer_observe(_: ToolRun, __: ToolArgs) -> AgentToolResult:
        async def work() -> AgentToolResult:
            ref = await computer.computer()
            body = await computer.service.client.observe(ref.computer_id, **computer.fenced)
            computer.acts.clear()  # a fresh look ends the loop guard's run of repeats
            return AgentToolResult(list(_observation(body)), is_error=bool(body.get("error")))

        return await guarded(work)

    async def computer_act(_: ToolRun, args: ToolArgs) -> AgentToolResult:
        return await guarded(lambda: computer.act(args))

    return {
        "shell": shell,
        "read_file": read_file,
        "write_file": write_file,
        "list_files": list_files,
        "attach_file": attach_file,
        "open_path": open_path,
        "launch_app": launch_app,
        "computer_observe": computer_observe,
        "computer_act": computer_act,
    }
