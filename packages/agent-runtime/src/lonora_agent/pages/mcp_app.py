"""The `app` block's documents (09 §9.4.9): an MCP app runs one frame down inside a shell, in
a srcdoc frame with `sandbox="allow-scripts allow-forms"`. The Android host builds the same
documents from the same template. The shell only relays messages; the host answers them."""

import html
import ipaddress
import re
from collections.abc import Iterable, Mapping
from typing import Any, cast
from urllib.parse import urlsplit

from lonora_security.egress import broker_host_denied

MCP_APP_DOMAINS_MAX = 32
_INTERNAL_SUFFIXES = (".local", ".localhost", ".internal", ".lan", ".home", ".corp", ".intranet")
_HOST = re.compile(r"^(\*\.)?[a-z0-9-]+(\.[a-z0-9-]+)+$")
_SHELL_SCRIPT = """(function(){var f=document.getElementById("app");
window.addEventListener("message",function(e){if(e.source!==f.contentWindow)return;
if(window.LonoraHost)window.LonoraHost.postMessage(JSON.stringify(e.data));});
window.lonoraToApp=function(m){f.contentWindow.postMessage(JSON.parse(m),"*");};})();"""


def _origin(value: object, exclude: frozenset[str]) -> str | None:
    """`https://host[:port]` for a public, allowed host; `*.` stays as a leading wildcard."""
    if not isinstance(value, str) or len(value) > 255:
        return None
    parts = urlsplit(value if "://" in value else "https://" + value)
    host = (parts.hostname or "").rstrip(".")
    if parts.scheme != "https" or not _HOST.match(host):
        return None
    if parts.username or parts.password or parts.path not in ("", "/") or parts.query:
        return None
    bare = host.removeprefix("*.")
    try:
        ipaddress.ip_address(bare)
        return None
    except ValueError:
        pass
    if bare == "localhost" or bare.endswith(_INTERNAL_SUFFIXES) or broker_host_denied(bare):
        return None
    if any(bare == name or bare.endswith("." + name) for name in exclude):
        return None
    port = f":{parts.port}" if parts.port else ""
    return f"https://{host}{port}"


def mcp_app_domains(
    csp: Mapping[str, Any] | None, exclude_hosts: Iterable[str] = ()
) -> dict[str, list[str]]:
    """The app's declared `connectDomains` and `resourceDomains`, cleaned: at most 32 in all;
    IP literals, internal hosts, broker and venue hosts and `exclude_hosts` removed."""
    exclude = frozenset(name.lower().rstrip(".") for name in exclude_hosts)
    out: dict[str, list[str]] = {"connectDomains": [], "resourceDomains": []}
    total = 0
    for key in out:
        values = (csp or {}).get(key)
        for value in cast(list[object], values) if isinstance(values, list) else []:
            origin = _origin(value, exclude)
            if origin and origin not in out[key] and total < MCP_APP_DOMAINS_MAX:
                out[key].append(origin)
                total += 1
    return out


def mcp_app_csp(domains: Mapping[str, list[str]]) -> str:
    """The app's policy. The shell carries the same one, since its frame inherits it."""
    resources = " ".join(domains.get("resourceDomains", []))
    connect = " ".join(domains.get("connectDomains", [])) or "'none'"
    extra = f" {resources}" if resources else ""
    return (
        f"default-src 'none'; script-src 'unsafe-inline'{extra}; style-src 'unsafe-inline'{extra}; "
        f"img-src data: blob:{extra}; font-src data:{extra}; media-src data: blob:{extra}; "
        f"connect-src {connect}; form-action 'none'; base-uri 'none'"
    )


def mcp_app_document(app_html: str, domains: Mapping[str, list[str]]) -> str:
    """The app's own HTML with its CSP placed first, before anything the app wrote."""
    meta = f'<meta http-equiv="Content-Security-Policy" content="{mcp_app_csp(domains)}">'
    return meta + app_html


def mcp_app_shell_document(app_html: str, domains: Mapping[str, list[str]]) -> str:
    """The shell around the app's frame. The frame has no same-origin access."""
    srcdoc = html.escape(mcp_app_document(app_html, domains), quote=True)
    return (
        f'<!doctype html><html><head><meta charset="utf-8">'
        f'<meta http-equiv="Content-Security-Policy" content="{mcp_app_csp(domains)}">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        "<style>html,body{margin:0;padding:0;background:transparent}"
        "iframe{display:block;width:100%;border:0}</style></head><body>"
        f'<iframe id="app" sandbox="allow-scripts allow-forms" srcdoc="{srcdoc}"></iframe>'
        f"<script>{_SHELL_SCRIPT}</script></body></html>"
    )
