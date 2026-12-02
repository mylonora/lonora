"""Run native provider sign-in in the account's workspace home."""

import json
import os
import re
import selectors
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

from lonora_workspace.provider_programs import PROGRAMS

from .workspace_driver import PROGRAM_ENV

LOGIN = {
    "claude_subscription": ("auth", "login", "--claudeai"),
    "gemini_subscription": ("acp", "--login", "--cli-log-file", "/dev/null", "--disable-telemetry"),
    "grok_subscription": ("--no-auto-update", "login", "--device-auth"),
    "opencode": ("auth", "login", "--provider", "opencode-go", "--method", "API key"),
}
LOGOUT = {
    "claude_subscription": ("auth", "logout"),
    "gemini_subscription": ("--prompt-interactive", "/logout"),
    "grok_subscription": ("--no-auto-update", "logout"),
    "opencode": ("auth", "logout"),
}
LOGIN_DOMAINS = {
    "claude_subscription": ("claude.ai", "claude.com"),
    "gemini_subscription": ("accounts.google.com",),
    "grok_subscription": ("x.ai", "grok.com"),
    "opencode": ("opencode.ai",),
}
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
LINK = re.compile(r'https://[^\s<>"\x1b]+')
DEVICE_CODE = re.compile(r"\b([A-Z0-9]{4,8}-[A-Z0-9]{4,8})\b")
PASTE = re.compile(r"(?:paste|enter)\b[^\r\n]{0,80}\b(?:code|api key)\b", re.I)


def challenge(provider: str, output: str) -> dict[str, str | bool]:
    """Only the consent link, short device code and prompt type may leave the workspace."""
    text = ANSI.sub("", output)
    result: dict[str, str | bool] = {}
    for candidate in LINK.finditer(text):
        value = candidate.group().rstrip(".,);]")
        try:
            address = urlsplit(value)
        except ValueError:
            continue
        host = address.hostname or ""
        if (
            (address.username is None and address.password is None)
            and len(value) <= 8192
            and any(
                host == domain or host.endswith("." + domain) for domain in LOGIN_DOMAINS[provider]
            )
        ):
            result["authorization_url"] = value
            break
    if provider == "grok_subscription" and (device := DEVICE_CODE.search(text)):
        result["user_code"] = device.group(1)
    if provider != "grok_subscription" and PASTE.search(text):
        result["needs_input"] = True
        if provider == "opencode":
            result.setdefault("authorization_url", "https://opencode.ai/go")
    return result


def clean_home(home: Path) -> None:
    # This is the private home of this program account's Unix identity.
    for path in home.iterdir():
        if not path.is_symlink() and path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()


def sign_in(provider: str, binary: str, home: Path, environment: dict[str, str]) -> bool:
    with (
        subprocess.Popen(
            [binary, *LOGIN[provider]],
            cwd=home,
            env=environment,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        ) as program,
        selectors.DefaultSelector() as selector,
    ):
        assert program.stdin is not None and program.stdout is not None
        selector.register(program.stdout, selectors.EVENT_READ, "provider")
        selector.register(sys.stdin.buffer, selectors.EVENT_READ, "owner")
        output = ""
        sent: dict[str, str | bool] = {}
        while program.poll() is None:
            for key, _ in selector.select(0.25):
                if key.data == "owner":
                    code = sys.stdin.buffer.readline(16386)
                    if not code:
                        program.terminate()
                        return False
                    program.stdin.write(code)
                    program.stdin.flush()
                    continue
                block = os.read(program.stdout.fileno(), 4096)
                if not block:
                    break
                output = (output + block.decode(errors="replace"))[-16384:]
                data = challenge(provider, output)
                if data and data != sent:
                    sent = data
                    print(json.dumps(data), flush=True)
        return program.wait() == 0


def main() -> None:
    provider, action = sys.argv[1:]
    home = Path.home()
    binary = str(PROGRAMS[provider].path())
    environment = {
        key: value
        for key, value in os.environ.items()
        if key in PROGRAM_ENV and not key.startswith("LONORA_")
    }
    environment.update(
        {
            "BROWSER": "/bin/false",
            "NO_COLOR": "1",
            "DISABLE_AUTOUPDATER": "1",
            "DISABLE_ERROR_REPORTING": "1",
            "DISABLE_TELEMETRY": "1",
            "OPENCODE_DISABLE_AUTOUPDATE": "1",
        }
    )
    if action == "sign-out":
        if provider in LOGOUT:
            try:
                subprocess.run(
                    [binary, *LOGOUT[provider]],
                    cwd=home,
                    env=environment,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=15,
                    check=False,
                )
            except (OSError, subprocess.SubprocessError):
                pass  # The local credential must be removed even when revocation fails.
        clean_home(home)
        return
    if action == "sign-in":
        try:
            success = sign_in(provider, binary, home, environment)
        except (OSError, ValueError):
            success = False
        raise SystemExit(0 if success else 1)
    raise SystemExit(2)


if __name__ == "__main__":
    main()
