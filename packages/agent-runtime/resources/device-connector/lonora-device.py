#!/usr/bin/env python3
"""Portable stdio MCP transport for one Lonora agent, with browser OAuth."""

import base64
import hashlib
import json
import os
import secrets
import sys
import tempfile
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from time import monotonic, time
from typing import Any, cast
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


HTTP = build_opener(NoRedirect())
CLIENT = "lonora-device"


def authorize(origin: str, resource: str) -> dict[str, Any]:
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=")
    code: str | None = None

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            pass

        def do_GET(self) -> None:
            nonlocal code
            url = urlsplit(self.path)
            query = parse_qs(url.query)
            if url.path != "/callback" or query.get("state") != [state] or not query.get("code"):
                self.send_error(400, "Invalid authorization response")
                return
            code = query["code"][0]
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(
                "تم ربط الجهاز. يمكنك إغلاق هذه الصفحة.\nDevice connected. You can close this page.".encode()
            )

    server = origin + "/api/device-connector/oauth"
    with ThreadingHTTPServer(("127.0.0.1", 0), Callback) as callback:
        redirect = f"http://127.0.0.1:{callback.server_port}/callback"
        url = (
            server
            + "/authorize?"
            + urlencode(
                {
                    "client_id": CLIENT,
                    "response_type": "code",
                    "redirect_uri": redirect,
                    "resource": resource,
                    "state": state,
                    "code_challenge": challenge.decode(),
                    "code_challenge_method": "S256",
                }
            )
        )
        print(
            "Open the Lonora sign-in page if your browser does not open:\n" + url,
            file=sys.stderr,
            flush=True,
        )
        webbrowser.open(url)
        callback.timeout = 1
        until = monotonic() + 300
        while code is None and monotonic() < until:
            callback.handle_request()
    if code is None:
        raise ValueError("Lonora sign-in expired")
    data = urlencode(
        {
            "client_id": CLIENT,
            "grant_type": "authorization_code",
            "redirect_uri": redirect,
            "resource": resource,
            "code": code,
            "code_verifier": verifier,
        }
    ).encode()
    with HTTP.open(Request(server + "/token", data=data), timeout=30) as response:
        return cast(dict[str, Any], json.load(response))


def token_file(resource: str) -> Path:
    home = Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state")))
    folder = home / "lonora" / "devices"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    return folder / (hashlib.sha256(resource.encode()).hexdigest() + ".json")


def connect(origin: str, resource: str, path: Path) -> str:
    data = authorize(origin, resource)
    token = cast(str, data["access_token"])
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as target:
        json.dump({"access_token": token, "expires_at": time() + data["expires_in"]}, target)
    Path(target.name).replace(path)
    return token


def main() -> None:
    connect_only = "--connect" in sys.argv[1:]
    origin, agent = (part for part in sys.argv[1:] if part != "--connect")
    origin = origin.rstrip("/")
    url = urlsplit(origin)
    if (
        url.scheme != "https"
        or not url.netloc
        or url.username
        or url.path
        or url.query
        or url.fragment
    ):
        raise ValueError("Lonora requires a trusted HTTPS installation address")
    resource = origin + "/api/device-connector/mcp/" + agent
    path = token_file(resource)
    if connect_only:
        connect(origin, resource, path)
        print("Device connected.", file=sys.stderr)
        return
    saved = cast(dict[str, Any], json.loads(path.read_text())) if path.is_file() else {}
    token = cast(str, saved["access_token"]) if saved.get("expires_at", 0) > time() + 10 else None
    if not token:
        raise SystemExit(
            "Run this command with --connect to sign in before opening Lonora in your program."
        )
    session = None
    for line in sys.stdin.buffer:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if session is not None:
            headers["Mcp-Session-Id"] = session
        for attempt in range(2):
            request = Request(resource, data=line, headers=headers)
            request.add_unredirected_header("Authorization", "Bearer " + token)
            try:
                with HTTP.open(request, timeout=60) as response:
                    session = response.headers.get("Mcp-Session-Id", session)
                    if response.status != 202:
                        sys.stdout.buffer.write(response.read() + b"\n")
                        sys.stdout.buffer.flush()
                break
            except HTTPError as error:
                if error.code == 401:
                    path.unlink(missing_ok=True)
                    raise SystemExit(
                        "The Lonora device sign-in ended. Run this command again with --connect."
                    ) from None
                if attempt or error.code not in {502, 503, 504}:
                    raise


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError):
        raise SystemExit("The Lonora device connection ended") from None
