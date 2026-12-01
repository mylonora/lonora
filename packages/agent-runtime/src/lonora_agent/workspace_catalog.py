"""Read models and options from each provider's program inside the owner's workspace."""

import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

from lonora_contracts.model_catalog import ModelDescriptor
from lonora_contracts.model_routing import ProviderId
from lonora_workspace.provider_programs import PROGRAMS
from pydantic import ValidationError

from .workspace_acp import WorkspaceAcp, record
from .workspace_driver import PROGRAM_ENV

MODEL_ID = re.compile(r"[A-Za-z0-9._:/-]{1,200}")
INITIALIZE = {
    "type": "control_request",
    "request_id": "catalog",
    "request": {"subtype": "initialize"},
}


def as_list(value: Any) -> list[Any]:
    return cast(list[Any], value) if isinstance(value, list) else []


def model_row(
    provider: str,
    model: Any,
    name: Any,
    *,
    vision: bool = False,
    levels: Any = None,
    options: dict[str, list[bool | str | int]] | None = None,
    context: Any = None,
    output: Any = None,
) -> ModelDescriptor | None:
    if not isinstance(model, str) or not MODEL_ID.fullmatch(model):
        return None
    efforts = [
        level for level in as_list(levels) if isinstance(level, str) and 0 < len(level) <= 40
    ]
    try:
        return ModelDescriptor(
            id=model,
            provider=cast(ProviderId, provider),
            name=name[:200] if isinstance(name, str) else model,
            capabilities=[
                "text",
                "tools",
                *(["vision"] if vision else []),
                *(["reasoning"] if efforts else []),
            ],
            context_window=context if type(context) is int and context > 0 else None,
            maximum_output_tokens=output if type(output) is int and output > 0 else None,
            reasoning_levels=list(dict.fromkeys(efforts)),
            options=options or {},
            source="provider_program:" + PROGRAMS[provider].version,
        )
    except ValidationError:
        return None


def claude_catalog(output: str) -> Iterator[ModelDescriptor]:
    for line in output.splitlines():
        try:
            response = record(record(json.loads(line)).get("response"))
        except ValueError:
            continue
        if response.get("request_id") != "catalog" or response.get("subtype") != "success":
            continue
        result = record(response.get("response"))
        if record(result.get("account")).get("tokenSource") in (None, "none"):
            return
        for value in as_list(result.get("models")):
            model = record(value)
            fast = model.get("supportsFastMode") is True and not result.get(
                "fast_mode_disabled_reason"
            )
            row = model_row(
                "claude_subscription",
                model.get("resolvedModel") or model.get("value"),
                model.get("displayName"),
                vision=True,
                levels=model.get("supportedEffortLevels"),
                options={"fast": [False, True]} if fast else None,
            )
            if row:
                yield row
        return


def opencode_catalog(
    output: str, free: bool, model_provider: str = "opencode"
) -> Iterator[ModelDescriptor]:
    # The program prints a model ID followed by its JSON report with --verbose.
    start = re.compile(r"^\{", re.MULTILINE)
    decoder = json.JSONDecoder()
    for match in start.finditer(output):
        try:
            value, _ = decoder.raw_decode(output, match.start())
        except ValueError:
            continue
        model = record(value)
        capabilities, price = record(model.get("capabilities")), record(model.get("cost"))
        inputs = record(capabilities.get("input"))
        if (
            model.get("providerID") != model_provider
            or model.get("status") == "deprecated"
            or capabilities.get("toolcall") is not True
            or inputs.get("text") is not True
            or (free and not (price.get("input") == price.get("output") == 0))
        ):
            continue
        model_id, limit = model.get("id"), record(model.get("limit"))
        if not isinstance(model_id, str):
            continue
        row = model_row(
            "opencode",
            model_provider + "/" + model_id,
            model.get("name"),
            vision=inputs.get("image") is True,
            levels=list(record(model.get("variants"))),
            context=limit.get("context"),
            output=limit.get("output"),
        )
        if row:
            yield row


def selects(options: Any, category: str) -> dict[str, Any]:
    for value in as_list(options):
        entry = record(value)
        if entry.get("category") == category:
            return entry
    return {}


def choices(option: dict[str, Any]) -> Iterator[dict[str, Any]]:
    for value in as_list(option.get("options")):
        item = record(value)
        if "options" in item:
            yield from (record(nested) for nested in as_list(item["options"]))
        elif "value" in item:
            yield item


def acp_catalog(program: WorkspaceAcp, provider: str, directory: Path) -> Iterator[ModelDescriptor]:
    info = program.initialize()
    session = program.request("session/new", {"cwd": str(directory), "mcpServers": []})
    options = session.get("configOptions")
    model_config = selects(options, "model")
    legacy = record(session.get("models"))
    models = list(choices(model_config)) or [
        record(row) for row in as_list(legacy.get("availableModels"))
    ]
    session_id, config_id = session.get("sessionId"), model_config.get("id")
    supports_images = (
        record(record(info.get("agentCapabilities")).get("promptCapabilities")).get("image") is True
    )
    for candidate in models[:100]:
        model_id = candidate.get("value") or candidate.get("modelId")
        if not isinstance(model_id, str) or not MODEL_ID.fullmatch(model_id):
            continue
        current = session
        if config_id and session_id and model_id != model_config.get("currentValue"):
            current = program.request(
                "session/set_config_option",
                {"sessionId": session_id, "configId": config_id, "value": model_id},
            )
        effort = selects(current.get("configOptions"), "thought_level")
        if not config_id and model_id != legacy.get("currentModelId"):
            effort = {}  # Legacy responses describe only the current model's options.
        row = model_row(
            provider,
            model_id,
            candidate.get("name"),
            vision=supports_images,
            levels=[level["value"] for level in choices(effort)],
        )
        if row:
            yield row


def read_program_catalog(provider: str, access: str) -> list[ModelDescriptor]:
    program = PROGRAMS[provider]
    binary = str(program.path())
    environment = {
        name: value
        for name, value in os.environ.items()
        if name in PROGRAM_ENV and name.startswith("LONORA_") is False
    }
    environment.update(
        {"DISABLE_AUTOUPDATER": "1", "OPENCODE_DISABLE_AUTOUPDATE": "1", "NO_COLOR": "1"}
    )
    with tempfile.TemporaryDirectory(prefix="lonora-catalog-") as empty:
        if provider in {"gemini_subscription", "grok_subscription"}:
            args = (
                [binary, "acp"]
                if provider == "gemini_subscription"
                else [binary, "--no-auto-update", "agent", "stdio"]
            )
            with subprocess.Popen(
                args,
                cwd=empty,
                env=environment,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            ) as process:
                try:
                    models = list(acp_catalog(WorkspaceAcp(process), provider, Path(empty)))
                finally:
                    process.terminate()
        elif provider == "opencode":
            from .workspace_usage import opencode_go_key

            model_provider = "opencode"
            if access != "free" and opencode_go_key(Path.home()):
                model_provider = "opencode-go"
            result = subprocess.run(
                [binary, "models", model_provider, "--verbose", "--refresh"],
                cwd=empty,
                env=environment,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                check=True,
                timeout=60,
            )
            models = list(
                opencode_catalog(result.stdout.decode(), access == "free", model_provider)
            )
        else:
            result = subprocess.run(
                [
                    binary,
                    "-p",
                    "--verbose",
                    "--input-format",
                    "stream-json",
                    "--output-format",
                    "stream-json",
                    "--tools",
                    "",
                    "--strict-mcp-config",
                ],
                cwd=empty,
                env=environment,
                input=(json.dumps(INITIALIZE) + "\n").encode(),
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                check=False,
                timeout=45,
            )
            models = list(claude_catalog(result.stdout.decode()))
    return list({model.id: model for model in reversed(models)}.values())[::-1]


def main() -> None:
    provider, access = sys.argv[1:]
    try:
        models = read_program_catalog(provider, access)
    except (ValueError, KeyError, OSError, subprocess.SubprocessError):
        print('{"catalog_error":true}')
    else:
        print(json.dumps({"models": [model.model_dump(mode="json") for model in models]}))


if __name__ == "__main__":
    main()
