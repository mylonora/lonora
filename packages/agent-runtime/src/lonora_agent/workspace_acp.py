"""The Agent Client Protocol exchange for a workspace provider."""

import json
from collections.abc import Callable
from pathlib import Path
from subprocess import Popen
from typing import Any, cast

from lonora_adapter_kit.model_errors import FailureReason, ModelProviderError, classify_failure

from .workspace_mcp_stdio import SOCKET_ENV, TOKEN_ENV
from .workspace_package import MCP_COMMAND


def record(value: Any) -> dict[str, Any]:
    return cast(dict[str, Any], value) if isinstance(value, dict) else {}


class WorkspaceAcp:
    def __init__(self, process: Popen[bytes], on_text: Callable[[str], None] | None = None):
        assert process.stdin is not None and process.stdout is not None
        self.writer, self.reader, self.on_text = process.stdin, process.stdout, on_text
        self.identity = 0

    def send(self, message: dict[str, Any]) -> None:
        self.writer.write((json.dumps({"jsonrpc": "2.0", **message}) + "\n").encode())
        self.writer.flush()

    def request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        self.identity += 1
        self.send({"id": self.identity, "method": method, "params": params})
        for line in self.reader:
            message = record(json.loads(line))
            if "method" not in message and message.get("id") == self.identity:
                if message.get("error"):
                    error = record(message["error"])
                    data = record(error.get("data"))
                    status = data.get("status")
                    raise classify_failure(
                        status if type(status) is int else None, {**error, **data}
                    )
                return record(message.get("result"))
            if message.get("method") == "session/update" and self.on_text is not None:
                update = record(record(message.get("params")).get("update"))
                if update.get("sessionUpdate") == "agent_message_chunk":
                    content = record(update.get("content"))
                    if content.get("type") == "text" and isinstance(content.get("text"), str):
                        self.on_text(content["text"])
            elif "method" in message and "id" in message:
                # The only pre-authorized tools are on the run-scoped Lonora server.
                if message["method"] == "session/request_permission":
                    self.send(
                        {"id": message["id"], "result": {"outcome": {"outcome": "cancelled"}}}
                    )
                else:
                    self.send(
                        {"id": message["id"], "error": {"code": -32601, "message": "Unsupported"}}
                    )
        raise ValueError("provider_program_disconnected")

    def initialize(self) -> dict[str, Any]:
        return self.request("initialize", {"protocolVersion": 1, "clientCapabilities": {}})


def drive_acp(
    process: Popen[bytes], directory: Path, prompt: list[dict[str, str]], env: dict[str, str]
) -> None:
    def send_text(text: str) -> None:
        print(json.dumps({"text": text}, ensure_ascii=False), flush=True)

    acp = WorkspaceAcp(process, send_text)
    capabilities = record(acp.initialize().get("agentCapabilities"))
    if any(item["type"] == "image" for item in prompt) and not record(
        capabilities.get("promptCapabilities")
    ).get("image"):
        raise ModelProviderError(FailureReason.FORMAT_ERROR, inferred=True)
    session = acp.request(
        "session/new",
        {
            "cwd": str(directory),
            "mcpServers": [
                {
                    "name": "lonora",
                    "command": MCP_COMMAND[0],
                    "args": list(MCP_COMMAND[1:]),
                    "env": [{"name": name, "value": env[name]} for name in (SOCKET_ENV, TOKEN_ENV)],
                }
            ],
        },
    ).get("sessionId")
    if not isinstance(session, str) or not session:
        raise ValueError("provider_session_missing")
    acp.request("session/prompt", {"sessionId": session, "prompt": prompt})
    print(json.dumps({"session_id": session}), flush=True)
