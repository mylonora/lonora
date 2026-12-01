"""Workspace-side launch commands for the provider programs.

The prompt arrives by file, so neither the context nor the run token is in the command line.
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, cast

from .workspace_package import MCP_COMMAND, workspace_package


def command(
    provider: str, model: str, directory: Path, prompt: str
) -> tuple[list[str], dict[str, str], bytes | None]:
    env = dict(os.environ)
    if provider == "claude_subscription":
        for key in ("ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN"):
            env.pop(key, None)
        message = {"type": "user", "message": {"role": "user", "content": prompt}}
        current = directory / ".claude" / "skills"
        current.parent.mkdir()
        (directory / "skills").rename(current)
        return (
            [
                "claude",
                "-p",
                "--model",
                model,
                "--input-format",
                "stream-json",
                "--output-format",
                "stream-json",
                "--include-partial-messages",
                "--verbose",
                "--system-prompt-file",
                str(directory / "lonora.md"),
                "--mcp-config",
                str(directory / "mcp.json"),
                "--strict-mcp-config",
                "--tools",
                "",
                "--allowedTools",
                "mcp__lonora__*",
                "--setting-sources",
                "project",
            ],
            env,
            (json.dumps(message, ensure_ascii=False) + "\n").encode(),
        )
    if provider == "opencode":
        config = {
            "autoupdate": False,
            "mcp": {"lonora": {"type": "local", "command": list(MCP_COMMAND), "enabled": True}},
            "permission": {"*": "deny", "lonora_*": "allow", "skill": "allow"},
            "agent": {
                "lonora": {
                    "description": "The owner's Lonora agent.",
                    "mode": "primary",
                    "prompt": "{file:./lonora.md}",
                }
            },
            "skills": {"paths": [str(directory / "skills")]},
        }
        path = directory / "opencode.json"
        path.write_text(json.dumps(config))
        (directory / "context.txt").write_text(prompt)
        env.update(
            {
                "OPENCODE_CONFIG": str(path),
                "OPENCODE_DISABLE_AUTOUPDATE": "1",
                "OPENCODE_DISABLE_CLAUDE_CODE": "1",
            }
        )
        return (
            [
                "opencode",
                "run",
                "--model",
                model,
                "--agent",
                "lonora",
                "--format",
                "json",
                "--file",
                str(directory / "context.txt"),
                "--",
                "Use the supplied conversation and observations for this Lonora run.",
            ],
            env,
            None,
        )
    raise ValueError("provider_program_unknown")


def fields(value: Any) -> dict[str, Any]:
    return cast(dict[str, Any], value) if isinstance(value, dict) else {}


def tokens(value: Any) -> int:
    return value if type(value) is int and value >= 0 else 0


def inspect_event(provider: str, event: dict[str, Any]) -> dict[str, Any] | None:
    """Only these public protocol fields leave the provider's raw output."""
    kind = event.get("type")
    if provider == "claude_subscription":
        if kind == "stream_event":
            raw = fields(event.get("event"))
            delta = fields(raw.get("delta"))
            if raw.get("type") == "content_block_delta" and delta.get("type") == "text_delta":
                return {"text": delta.get("text")}
        if kind == "result":
            usage = fields(event.get("usage"))
            return {
                "done": True,
                "fallback_text": event.get("result"),
                "input_tokens": tokens(usage.get("input_tokens"))
                + tokens(usage.get("cache_read_input_tokens"))
                + tokens(usage.get("cache_creation_input_tokens")),
                "output_tokens": usage.get("output_tokens"),
                "cached_tokens": usage.get("cache_read_input_tokens"),
                "error": event.get("subtype") if event.get("is_error") else None,
                "session_id": event.get("session_id"),
            }
    elif provider == "opencode":
        part = fields(event.get("part"))
        if kind == "text":
            return {"text": part.get("text")}
        if kind == "step_finish":
            usage = fields(part.get("tokens"))
            cache = fields(usage.get("cache"))
            return {
                "input_tokens": tokens(usage.get("input")) + tokens(cache.get("read")),
                "output_tokens": usage.get("output"),
                "cached_tokens": cache.get("read"),
                "session_id": event.get("sessionID"),
            }
        if kind == "error":
            failure = fields(event.get("error"))
            return {"error": failure.get("name") or "program_failed"}
    return None


def main() -> None:
    provider, model, input_path = sys.argv[1:]
    context = Path(input_path)
    try:
        prompt = context.read_text()
    finally:
        context.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(prefix="lonora-provider-") as work:
        directory = Path(work)
        for name, value in workspace_package().items():
            file = directory / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(value)
        args, env, stdin = command(provider, model, directory, prompt)
        with subprocess.Popen(
            args,
            cwd=directory,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        ) as process:
            assert process.stdin is not None and process.stdout is not None
            if stdin is not None:
                process.stdin.write(stdin)
            process.stdin.close()
            for line in process.stdout:
                try:
                    event = json.loads(line)
                    frame = inspect_event(provider, fields(event))
                except (ValueError, TypeError, AttributeError):
                    continue
                if frame is not None:
                    print(json.dumps(frame, ensure_ascii=False), flush=True)
            if process.wait():
                raise SystemExit(1)


if __name__ == "__main__":
    main()
