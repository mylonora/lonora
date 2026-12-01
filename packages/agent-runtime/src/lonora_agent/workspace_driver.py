"""Workspace-side launch commands for the provider programs.

The prompt arrives by file, so neither the context nor the run token is in the command line.
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from time import time
from typing import Any

from lonora_adapter_kit.model_errors import FailureReason, ModelProviderError, classify_failure
from lonora_workspace.provider_programs import PROGRAMS

from .workspace_acp import drive_acp
from .workspace_acp import record as fields
from .workspace_mcp_stdio import SOCKET_ENV, TOKEN_ENV
from .workspace_package import MCP_COMMAND, mcp_config, workspace_package
from .workspace_usage import claude_window, reported_windows

PROGRAM_ENV = frozenset(
    {"HOME", "USER", "LOGNAME", "SHELL", "PATH", "LANG", "TMPDIR", SOCKET_ENV, TOKEN_ENV}
)
EFFORT_ENV = "LONORA_PROVIDER_REASONING"
FAST_ENV = "LONORA_PROVIDER_FAST"
RESUME_ENV = "LONORA_PROVIDER_RESUME"


def command(
    provider: str, model: str, directory: Path, prompt: str, environment: dict[str, str]
) -> tuple[list[str], dict[str, str], bytes | None]:
    # These are the only values a provider program needs from the supervisor.
    env = {name: value for name, value in environment.items() if name in PROGRAM_ENV}
    effort = environment.get(EFFORT_ENV)
    resume = environment.get(RESUME_ENV)
    if provider == "claude_subscription":
        message = {"type": "user", "message": {"role": "user", "content": prompt}}
        current = directory / ".claude" / "skills"
        current.parent.mkdir()
        (directory / "skills").rename(current)
        env["DISABLE_AUTOUPDATER"] = "1"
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
                *(["--resume", resume] if resume else []),
                *(["--effort", effort] if effort else []),
                *(["--settings", '{"fastMode":true}'] if environment.get(FAST_ENV) == "on" else []),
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
                *(["--session", resume] if resume else []),
                *(["--variant", effort] if effort else []),
                "--file",
                str(directory / "context.txt"),
                "--",
                "Use the supplied conversation and observations for this Lonora run.",
            ],
            env,
            None,
        )
    if provider == "gemini_subscription":
        agent = directory / ".agents" / "agents" / "lonora" / "agent.md"
        agent.parent.mkdir(parents=True)
        policy = (directory / "lonora.md").read_text()
        agent.write_text(
            "---\nname: lonora\ndescription: The owner's Lonora agent.\n---\n\n" + policy
        )
        (directory / "skills").rename(directory / ".agents" / "skills")
        (directory / ".agents" / "mcp_config.json").write_text(json.dumps(mcp_config()))
        settings = Path(env["HOME"]) / ".gemini" / "antigravity-cli" / "settings.json"
        settings.parent.mkdir(parents=True, exist_ok=True)
        saved = fields(json.loads(settings.read_text())) if settings.is_file() else {}
        saved["permissions"] = {
            "allow": ["mcp(lonora)"],
            "deny": [
                f"{name}(*)"
                for name in ("command", "read_file", "write_file", "read_url", "execute_url")
            ],
        }
        with tempfile.NamedTemporaryFile(mode="w", dir=settings.parent, delete=False) as target:
            json.dump(saved, target)
        Path(target.name).replace(settings)
        event = {"event": "user", "message": {"content": prompt}}
        return (
            [
                "agy",
                "--model",
                model,
                "--agent",
                "lonora",
                *(["--conversation", resume] if resume else []),
                *(["--effort", effort] if effort else []),
                "--input-format",
                "stream-json",
                "--output-format",
                "stream-json",
            ],
            env,
            (json.dumps(event, ensure_ascii=False) + "\n").encode(),
        )
    if provider == "grok_subscription":
        skills = directory / ".agents" / "skills"
        skills.parent.mkdir()
        (directory / "skills").rename(skills)
        return (
            [
                "grok",
                "--no-auto-update",
                "--model",
                model,
                "--tools",
                "",
                "--allow",
                "MCPTool(lonora__*)",
                "--system-prompt-file",
                str(directory / "lonora.md"),
                "--no-subagents",
                "--no-memory",
                *(["--effort", effort] if effort else []),
                "agent",
                "stdio",
            ],
            env,
            None,
        )
    raise ValueError("provider_program_unknown")


def tokens(value: Any) -> int:
    return value if type(value) is int and value >= 0 else 0


def failure_frame(error: ModelProviderError) -> dict[str, Any]:
    return {
        "error": error.reason.value,
        "retry_after": error.retry_after,
        "inferred": error.inferred,
    }


def inspect_event(provider: str, event: dict[str, Any]) -> dict[str, Any] | None:
    """Only these public protocol fields leave the provider's raw output."""
    kind = event.get("type")
    if provider == "claude_subscription":
        if kind == "rate_limit_event":
            limit = fields(event.get("rate_limit_info"))
            window = claude_window(limit)
            facts = {"usage_windows": [window.model_dump(mode="json")]} if window else {}
            if limit.get("status") == "rejected":
                reset = limit.get("resetsAt")
                return facts | failure_frame(
                    ModelProviderError(
                        FailureReason.RATE_LIMIT,
                        retry_after=max(0.0, reset - time())
                        if isinstance(reset, int | float) and not isinstance(reset, bool)
                        else None,
                    )
                )
            return facts or None
        if kind == "stream_event":
            raw = fields(event.get("event"))
            delta = fields(raw.get("delta"))
            if raw.get("type") == "content_block_delta" and delta.get("type") == "text_delta":
                return {"text": delta.get("text")}
        if kind == "result":
            if event.get("is_error"):
                return failure_frame(classify_failure(None, {"message": event.get("result")}))
            usage = fields(event.get("usage"))
            return {
                "done": True,
                "fallback_text": event.get("result"),
                "input_tokens": tokens(usage.get("input_tokens"))
                + tokens(usage.get("cache_read_input_tokens"))
                + tokens(usage.get("cache_creation_input_tokens")),
                "output_tokens": usage.get("output_tokens"),
                "cached_tokens": usage.get("cache_read_input_tokens"),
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
                "usage_windows": [
                    window.model_dump(mode="json") for window in reported_windows(part)
                ],
            }
        if kind == "error":
            failure = fields(event.get("error"))
            data = fields(failure.get("data"))
            status = data.get("statusCode")
            headers = {
                str(name): str(value) for name, value in fields(data.get("responseHeaders")).items()
            }
            return failure_frame(
                classify_failure(status if type(status) is int else None, data, headers)
            )
    elif provider == "gemini_subscription":
        if event.get("event") == "step_update":
            update = fields(event.get("step_update"))
            if update.get("step_type") == "agent_response":
                return {"text": update.get("text_delta")}
        if event.get("event") == "result":
            result = fields(event.get("result"))
            if result.get("status") != "SUCCESS":
                error = result.get("error") or result.get("response")
                return failure_frame(
                    classify_failure(None, error if isinstance(error, dict) else {"message": error})
                )
            usage = fields(result.get("usage"))
            return {
                "fallback_text": result.get("response"),
                "input_tokens": tokens(usage.get("input_tokens"))
                + tokens(usage.get("cache_read_tokens")),
                "output_tokens": usage.get("output_tokens"),
                "cached_tokens": usage.get("cache_read_tokens"),
                "session_id": result.get("conversation_id"),
                "usage_windows": [
                    window.model_dump(mode="json") for window in reported_windows(result)
                ],
            }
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
        args, env, stdin = command(provider, model, directory, prompt, dict(os.environ))
        args[0] = str(PROGRAMS[provider].path())
        with subprocess.Popen(
            args,
            cwd=directory,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        ) as process:
            assert process.stdin is not None and process.stdout is not None
            if provider == "grok_subscription":
                try:
                    drive_acp(process, directory, prompt, env)
                except ModelProviderError as error:
                    print(json.dumps(failure_frame(error)), flush=True)
                finally:
                    process.stdin.close()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                if process.returncode not in (0, None):
                    raise SystemExit(1)
                return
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
