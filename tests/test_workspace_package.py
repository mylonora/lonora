"""The program package reflects the runtime sources and ships no credentials."""

import gzip
import hashlib
import json
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from lonora_adapter_kit.types import ModelMessage
from lonora_agent.skills.document import skill_document
from lonora_agent.skills.loader import resources_root
from lonora_agent.workspace_catalog import claude_catalog, opencode_catalog
from lonora_agent.workspace_driver import EFFORT_ENV, command, prompt_parts
from lonora_agent.workspace_login import challenge
from lonora_agent.workspace_mcp_stdio import SOCKET_ENV, TOKEN_ENV
from lonora_agent.workspace_package import MCP_COMMAND, workspace_package
from lonora_agent.workspace_program import context_text
from lonora_agent.workspace_usage import opencode_go_key, opencode_go_windows
from lonora_workspace.provider_programs import Archive, Program, install_program


def test_the_workspace_package_has_the_current_prompt_and_every_builtin_skill() -> None:
    source = resources_root()
    files = workspace_package()
    assert files["lonora.md"] == (source / "system/lonora.md").read_text()
    skills = sorted(  # v2-only built-ins carry no skill.json and stay out of the v1 package
        path
        for path in (source / "skills").glob("*/SKILL.md")
        if path.with_name("skill.json").exists()
    )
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
        {
            "HOME": str(tmp_path / "program-user"),
            SOCKET_ENV: "/run/program.sock",
            TOKEN_ENV: token,
            EFFORT_ENV: "high",
            "OWNER_PROVIDER_KEY": "an injected secret",
        },
    )
    assert args[0] == binary
    assert "fixture-model" in args
    assert ("--variant" if provider == "opencode" else "--effort") in args
    assert "OWNER_PROVIDER_KEY" not in environment
    assert EFFORT_ENV not in environment
    assert all(token not in arg and context not in arg for arg in args)
    assert environment[TOKEN_ENV] == token
    assert all(token not in file.read_text() for file in tmp_path.rglob("*") if file.is_file())
    if provider == "grok_subscription":
        settings = tmp_path / "program-user/.claude/settings.json"
        permissions = json.loads(settings.read_text())["permissions"]
        assert permissions == {
            "defaultMode": "dontAsk",
            "allow": ["MCPTool(lonora__*)"],
            "deny": ["Bash", "Read", "Edit", "Grep", "WebFetch", "WebSearch"],
        }


def test_program_pin_checks_content_before_atomic_install(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = b"the provider's binary"
    compressed = gzip.compress(payload)
    monkeypatch.setattr("lonora_workspace.provider_programs.platform.machine", lambda: "x86_64")

    def download(*_args: object, **_kwargs: object) -> BytesIO:
        return BytesIO(compressed)

    monkeypatch.setattr("lonora_workspace.provider_programs.urlopen", download)
    from lonora_workspace.provider_programs import PROGRAMS

    provider = "fixture-provider"
    bad = Program("example", "1.0", {"x86_64": Archive("https://example.test/", "bad", None)})
    monkeypatch.setitem(PROGRAMS, provider, bad)
    with pytest.raises(ValueError, match="provider_program_checksum_invalid"):
        install_program(provider, tmp_path)
    assert not bad.path(tmp_path).exists()
    pinned = Program(
        "example",
        "1.0",
        {"x86_64": Archive("https://example.test/", hashlib.sha512(compressed).hexdigest(), None)},
    )
    monkeypatch.setitem(PROGRAMS, provider, pinned)
    assert install_program(provider, tmp_path) == "1.0"
    assert pinned.path(tmp_path).read_bytes() == payload
    assert pinned.path(tmp_path).stat().st_mode & 0o777 == 0o555


@pytest.mark.parametrize(
    "provider", ["claude_subscription", "gemini_subscription", "opencode", "grok_subscription"]
)
def test_program_receives_real_attachments_with_their_untrusted_labels(
    tmp_path: Path, provider: str
) -> None:
    for name, value in workspace_package().items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value)
    messages = [
        ModelMessage(
            role="user",
            context_origin="tool_observation",
            content="الشارت\u2028بيانات خارجية",
            images=["data:image/png;base64,cGl4ZWxz"],
        ),
    ]
    text, images = prompt_parts(context_text(messages).decode())
    assert '"attachment_numbers": [1]' in text
    assert '"context_origin": "tool_observation"' in text
    assert "cGl4ZWxz" not in text
    assert images == [{"type": "image", "mimeType": "image/png", "data": "cGl4ZWxz"}]
    argv, _, stdin = command(
        provider, "fixture-model", tmp_path, text, {"HOME": str(tmp_path)}, images
    )
    if provider == "claude_subscription":
        assert stdin is not None
        assert json.loads(stdin)["message"]["content"][1] == {
            "type": "image",
            "source": {"type": "base64", "media_type": "image/png", "data": "cGl4ZWxz"},
        }
    elif provider == "opencode":
        assert str(tmp_path / "attachment-1.png") in argv
        assert (tmp_path / "attachment-1.png").read_bytes() == b"pixels"
    else:
        assert argv[-1] in {"stdio", "acp"} and stdin is None


def test_program_catalogs_report_plan_models_and_supported_options() -> None:
    claude = {
        "type": "control_response",
        "response": {
            "subtype": "success",
            "request_id": "catalog",
            "response": {
                "account": {"tokenSource": "oauth"},
                "models": [
                    {
                        "resolvedModel": "sonnet-test",
                        "displayName": "Sonnet Test",
                        "supportedEffortLevels": ["low", "high"],
                    },
                    {
                        "resolvedModel": "opus-test",
                        "displayName": "Opus Test",
                        "supportsFastMode": True,
                    },
                ],
            },
        },
    }
    sonnet, opus = list(claude_catalog(json.dumps(claude)))
    assert sonnet.reasoning_levels == ["low", "high"] and not sonnet.options
    assert opus.options == {"fast": [False, True]}
    opencode: dict[str, Any] = {
        "id": "fixture",
        "providerID": "opencode",
        "capabilities": {"toolcall": True, "input": {"text": True, "image": True}},
        "cost": {"input": 0, "output": 0},
        "variants": {"max": {}},
    }
    paid = {**opencode, "id": "paid", "cost": {"input": 0, "output": 1}}
    output = "opencode/fixture\n" + json.dumps(opencode) + "\nopencode/paid\n" + json.dumps(paid)
    free = list(opencode_catalog(output, free=True))
    assert [row.id for row in free] == ["opencode/fixture"]
    assert free[0].reasoning_levels == ["max"] and "vision" in free[0].capabilities
    assert [row.id for row in opencode_catalog(output, free=False)] == [
        "opencode/fixture",
        "opencode/paid",
    ]


def test_program_sign_in_projects_only_the_provider_challenge() -> None:
    printed = "Visit https://invalid.example/first\nOpen https://claude.ai/authorize?nonce=fixture\nPaste the authorization code here:\nSecret provider diagnostics"
    assert challenge("claude_subscription", printed) == {
        "authorization_url": "https://claude.ai/authorize?nonce=fixture",
        "needs_input": True,
    }
    assert challenge(
        "grok_subscription", "Open https://grok.com/example\nYour code: AAAA-5555\nRaw diagnostics"
    ) == {
        "authorization_url": "https://grok.com/example",
        "user_code": "AAAA-5555",
    }


def test_opencode_go_reports_all_its_windows_from_the_account_private_home(tmp_path: Path) -> None:
    assert not opencode_go_key(tmp_path)
    credential = tmp_path / ".local" / "share" / "opencode" / "auth.json"
    credential.parent.mkdir(parents=True)
    credential.write_text(json.dumps({"opencode-go": {"type": "api", "key": "fixture-go-key"}}))
    assert opencode_go_key(tmp_path) == "fixture-go-key"
    reset = "2027-01-03T18:00:00Z"
    windows = opencode_go_windows(
        {
            "usage": {
                "rolling": {"percent": 25, "resetsAt": reset},
                "weekly": {"percent": 100, "resetsAt": reset},
                "monthly": {"percent": 50, "resetsAt": reset},
            }
        }
    )
    assert [(window.kind, window.remaining) for window in windows] == [
        ("short", 0.75),
        ("weekly", 0),
        ("monthly", 0.5),
    ]
    assert opencode_go_windows({"usage": {"weekly": {"resetsAt": reset}}}) == []
