"""The program package reflects the runtime sources and ships no credentials."""

import json
from pathlib import Path

import pytest
from lonora_agent.skills.document import skill_document
from lonora_agent.skills.loader import resources_root
from lonora_agent.workspace_driver import command
from lonora_agent.workspace_mcp_stdio import SOCKET_ENV, TOKEN_ENV
from lonora_agent.workspace_package import MCP_COMMAND, workspace_package


def test_the_workspace_package_has_the_current_prompt_and_every_builtin_skill() -> None:
    source = resources_root()
    files = workspace_package()
    assert files["lonora.md"] == (source / "system/lonora.md").read_text()
    skills = sorted((source / "skills").glob("*/SKILL.md"))
    assert set(files) == {"lonora.md", "mcp.json"} | {
        str(path.relative_to(source)) for path in skills
    }
    for path in skills:
        exported = files[str(path.relative_to(source))]
        assert exported == path.read_text()
        description, body = skill_document(exported, path.parent.name, required=True)
        assert description and body
    transport = json.loads(files["mcp.json"])["mcpServers"]["lonora"]
    assert transport == {"command": MCP_COMMAND[0], "args": list(MCP_COMMAND[1:])}


@pytest.mark.parametrize(
    ("provider", "binary"),
    [
        ("claude_subscription", "claude"),
        ("gemini_subscription", "agy"),
        ("grok_subscription", "grok"),
        ("opencode", "opencode"),
    ],
)
def test_program_launch_uses_a_private_context_and_keeps_run_credentials_out_of_files(
    tmp_path: Path, provider: str, binary: str
) -> None:
    directory = tmp_path / "run"
    for name, value in workspace_package().items():
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value)
    context = "The context of this run belongs to the owner."
    token = "fixture-program-token"
    args, environment, _ = command(
        provider,
        "fixture-model",
        directory,
        context,
        {"HOME": str(tmp_path / "program-user"), SOCKET_ENV: "/run/program.sock", TOKEN_ENV: token},
    )
    assert args[0] == binary
    assert "fixture-model" in args
    assert all(token not in arg and context not in arg for arg in args)
    assert environment[TOKEN_ENV] == token
    assert all(token not in file.read_text() for file in tmp_path.rglob("*") if file.is_file())
