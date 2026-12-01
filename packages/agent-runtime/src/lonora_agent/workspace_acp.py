"""The Agent Client Protocol exchange for a workspace provider."""

import json
from pathlib import Path
from subprocess import Popen
from typing import Any, cast

from .workspace_mcp_stdio import SOCKET_ENV, TOKEN_ENV
from .workspace_package import MCP_COMMAND


def record(value: Any) -> dict[str, Any]:
    return cast(dict[str, Any], value) if isinstance(value, dict) else {}


def drive_acp(process: Popen[bytes], directory: Path, prompt: str, env: dict[str, str]) -> None:
    assert process.stdin is not None and process.stdout is not None
    writer, reader = process.stdin, process.stdout

    def send(message: dict[str, Any]) -> None:
        writer.write((json.dumps({"jsonrpc": "2.0", **message}) + "\n").encode())
        writer.flush()

    def request(identity: int, method: str, params: dict[str, Any]) -> dict[str, Any]:
        send({"id": identity, "method": method, "params": params})
        for line in reader:
            message = record(json.loads(line))
            if "method" not in message and message.get("id") == identity:
                if message.get("error"):
                    raise ValueError("provider_request_failed")
                return record(message.get("result"))
            if message.get("method") == "session/update":
                params = record(message.get("params"))
                update = record(params.get("update"))
                if update.get("sessionUpdate") == "agent_message_chunk":
                    content = record(update.get("content"))
                    if content.get("type") == "text" and isinstance(content.get("text"), str):
                        print(json.dumps({"text": content["text"]}, ensure_ascii=False), flush=True)
            elif "method" in message and "id" in message:
                # The only pre-authorized tools are on the run-scoped Lonora server.
                if message["method"] == "session/request_permission":
                    send({"id": message["id"], "result": {"outcome": {"outcome": "cancelled"}}})
                else:
                    send({"id": message["id"], "error": {"code": -32601, "message": "Unsupported"}})
        raise ValueError("provider_program_disconnected")

    request(1, "initialize", {"protocolVersion": 1, "clientCapabilities": {}})
    session = request(
        2,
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
    request(
        3, "session/prompt", {"sessionId": session, "prompt": [{"type": "text", "text": prompt}]}
    )
    print(json.dumps({"session_id": session}), flush=True)
