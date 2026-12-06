"""The page browser tools (09 §8.4): one page per run, on the agent's computer when it is
already running, otherwise in the protected browser service. A run keeps the backend it
started on. Both backends run the same snapshot and action scripts."""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol, cast
from urllib.parse import urlsplit

import httpx
from lonora_contracts.agent_runtime import ConnectorTool
from lonora_security.egress import broker_host_denied

from ..approvals.sites import site_host, trust
from ..computer.client import SupervisorError
from ..computer.service import ComputerService, ComputerUnavailable, LazyComputer
from ..engine.tools import AgentToolResult, ToolArgs
from ..prompts import web_prompt as text
from .run import ToolRun, tool_error, tool_result

SNAPSHOT_LIMIT = 12_000
NAVIGATE_SNAPSHOT_HEAD = 2_000
ACTION_LIMIT = 10
Handler = Callable[[ToolRun, ToolArgs], Awaitable[AgentToolResult]]

# Refs stay on their elements across snapshots, so a ref from an earlier snapshot still
# names the same element while the page has not changed.
SNAPSHOT_SCRIPT = r"""(query) => {
  const visible = el => !!el.getClientRects().length && getComputedStyle(el).visibility !== 'hidden';
  const selector = 'a[href],button,input,textarea,select,[role=button],[role=link],[role=checkbox],[role=tab],[role=menuitem],[contenteditable=""],[contenteditable=true]';
  window.__lonoraNext = window.__lonoraNext || 1;
  const role = el => el.getAttribute('role') || ({A: 'link', BUTTON: 'button', SELECT: 'combobox', TEXTAREA: 'textbox'})[el.tagName]
    || (el.tagName === 'INPUT' ? ({checkbox: 'checkbox', radio: 'radio', submit: 'button', button: 'button', file: 'file'})[(el.type || '').toLowerCase()] || 'textbox' : 'textbox');
  const label = el => (el.getAttribute('aria-label') || el.labels?.[0]?.innerText || el.innerText || el.getAttribute('placeholder')
    || el.getAttribute('title') || el.getAttribute('alt') || el.getAttribute('name') || '').trim().replace(/\s+/g, ' ').slice(0, 120);
  const want = (query || '').toLowerCase();
  const lines = [];
  for (const el of document.querySelectorAll(selector)) {
    if (!visible(el) || (el.type || '').toLowerCase() === 'hidden') continue;
    if (!el.dataset.lonoraRef) el.dataset.lonoraRef = 'e' + (window.__lonoraNext++);
    let line = '[' + el.dataset.lonoraRef + '] ' + role(el) + ' "' + label(el) + '"';
    if (el.tagName === 'A' && el.href) line += ' -> ' + el.href.slice(0, 300);
    if ('value' in el && el.type !== 'password' && el.value) line += ' value="' + String(el.value).slice(0, 80) + '"';
    if (el.checked) line += ' checked';
    if (!want || line.toLowerCase().includes(want)) lines.push(line);
  }
  let body = (document.body?.innerText || '').split('\n').map(l => l.trim()).filter(Boolean);
  if (want) body = body.filter(l => l.toLowerCase().includes(want));
  return {title: document.title.slice(0, 300), url: location.href,
          text: 'Elements:\n' + lines.join('\n') + '\n\nText:\n' + body.join('\n')};
}"""

ACT_SCRIPT = r"""(action) => {
  const el = document.querySelector('[data-lonora-ref="' + String(action.ref).replace(/"/g, '') + '"]');
  if (!el) return {error: 'ref_not_found'};
  el.scrollIntoView({block: 'center'});
  if (action.kind === 'click') { el.click(); return {ok: true}; }
  const type = (el.getAttribute('type') || '').toLowerCase();
  if (['password', 'file', 'hidden'].includes(type)) return {error: 'field_refused'};
  el.focus();
  const setValue = value => {
    if (el.isContentEditable) { el.textContent = value; }
    else {
      const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype
        : el instanceof HTMLSelectElement ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
      Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, value);
    }
    el.dispatchEvent(new Event('input', {bubbles: true}));
    el.dispatchEvent(new Event('change', {bubbles: true}));
  };
  const words = String(action.text ?? '');
  if (action.kind === 'fill') { setValue(words); return {ok: true}; }
  if (action.kind === 'type') {
    if (!document.execCommand('insertText', false, words)) setValue((el.value ?? el.textContent ?? '') + words);
    return {ok: true};
  }
  return {error: 'action_unknown'};
}"""

_ERRORS = {
    "ref_not_found": text.REF_NOT_FOUND,
    "field_refused": text.FIELD_REFUSED,
    "unsafe_remote_url": text.URL_REFUSED,
    "egress_broker_denied": text.URL_REFUSED,
    "private_remote_address_forbidden": text.URL_REFUSED,
    "browser_session_missing": text.NO_PAGE_OPEN,
    "research_source_too_large": text.PAGE_TOO_LARGE,
    "browser_source_unavailable": text.PAGE_UNAVAILABLE,
    "remote_host_unavailable": text.PAGE_UNAVAILABLE,
}


def _mapping(value: Any) -> dict[str, Any] | None:
    return cast(dict[str, Any], value) if isinstance(value, dict) else None


class BrowserFailed(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _object(properties: dict[str, Any], *required: str) -> dict[str, Any]:
    schema: dict[str, Any] = {
        "type": "object",
        "properties": properties,
        "additionalProperties": False,
    }
    if required:
        schema["required"] = list(required)
    return schema


def _tool(name: str, description: str, parameters: dict[str, Any], *, sequential: bool):
    return ConnectorTool(
        name=name,
        label=name.replace("_", " ").capitalize(),
        description=description,
        parameters=parameters,
        execution_mode="sequential" if sequential else "parallel",
        connector="builtin",
        category="computer",
        consequential=False,
        mutates_money=False,
    )


BROWSER_NAVIGATE = _tool(
    "browser_navigate",
    text.BROWSER_NAVIGATE,
    _object(
        {"url": {"type": "string", "description": text.BROWSER_NAVIGATE_URL, "maxLength": 2048}},
        "url",
    ),
    sequential=True,
)
BROWSER_SNAPSHOT = _tool(
    "browser_snapshot",
    text.BROWSER_SNAPSHOT,
    _object(
        {"query": {"type": "string", "description": text.BROWSER_SNAPSHOT_QUERY, "maxLength": 200}}
    ),
    sequential=True,
)
BROWSER_ACT = _tool(
    "browser_act",
    text.BROWSER_ACT,
    _object(
        {
            "actions": {
                "type": "array",
                "description": text.BROWSER_ACT_ACTIONS,
                "minItems": 1,
                "maxItems": ACTION_LIMIT,
                "items": _object(
                    {
                        "kind": {"type": "string", "enum": ["click", "fill", "type", "upload"]},
                        "ref": {"type": "string", "maxLength": 20},
                        "text": {"type": "string", "maxLength": 10_000},
                        "path": {"type": "string", "maxLength": 4096},
                    },
                    "kind",
                    "ref",
                ),
            }
        },
        "actions",
    ),
    sequential=True,
)
BROWSER_TOOLS = (BROWSER_NAVIGATE, BROWSER_SNAPSHOT, BROWSER_ACT)


class PageBackend(Protocol):
    async def navigate(self, url: str) -> dict[str, Any]: ...
    async def evaluate(self, script: str, arg: Any) -> Any: ...
    async def upload(self, ref: str, path: str) -> None: ...


@dataclass
class ServicePage:
    """The protected browser service (lonora_tools.browser_service), one session per run."""

    base_url: str
    session_id: str
    http: httpx.AsyncClient = field(
        default_factory=lambda: httpx.AsyncClient(timeout=20, trust_env=False)
    )

    async def _post(self, path: str, body: Mapping[str, Any]) -> dict[str, Any]:
        url = f"{self.base_url.rstrip('/')}/sessions/{self.session_id}/{path}"
        try:
            answer = await self.http.post(url, json=dict(body))
        except httpx.HTTPError:
            raise BrowserFailed("browser_unavailable") from None
        try:
            payload: Any = answer.json()
        except ValueError:
            payload = {}
        body = _mapping(payload) or {}
        if answer.is_error:
            detail = body.get("detail")
            raise BrowserFailed(detail if isinstance(detail, str) else "browser_unavailable")
        return body

    async def navigate(self, url: str) -> dict[str, Any]:
        return await self._post("navigate", {"url": url})

    async def evaluate(self, script: str, arg: Any) -> Any:
        return (await self._post("evaluate", {"script": script, "arg": arg})).get("value")

    async def upload(self, ref: str, path: str) -> None:
        raise BrowserFailed("upload_unavailable")


@dataclass
class ComputerPage:
    """The Chromium on the agent's running computer, behind its network guard."""

    lazy: LazyComputer

    async def _call(self, body: Mapping[str, Any]) -> dict[str, Any]:
        computer = await self.lazy.get()
        run = self.lazy.run
        result = await self.lazy.service.client.browser(
            computer.computer_id, body, run_id=run.run_id, fence=run.fence
        )
        if result.get("error"):
            raise BrowserFailed(str(result["error"]))
        return result

    async def navigate(self, url: str) -> dict[str, Any]:
        return await self._call({"command": "navigate", "url": url})

    async def evaluate(self, script: str, arg: Any) -> Any:
        return (await self._call({"command": "evaluate", "script": script, "arg": arg})).get(
            "value"
        )

    async def upload(self, ref: str, path: str) -> None:
        await self._call({"command": "upload", "ref": ref, "path": path})


@dataclass
class RunBrowser:
    """One run's page; the backend is chosen at the first navigation and kept."""

    service_url: str | None
    computers: ComputerService | None
    lazy: LazyComputer | None
    run_id: str
    backend: PageBackend | None = None

    async def choose(self) -> PageBackend:
        if self.backend is None:
            running = (
                self.lazy is not None
                and self.computers is not None
                and await self.computers.running(self.lazy.agent_id)
            )
            if running and self.lazy is not None:
                self.backend = ComputerPage(self.lazy)
            elif self.service_url:
                self.backend = ServicePage(self.service_url, self.run_id)
            else:
                raise BrowserFailed("browser_unavailable")
        return self.backend

    def opened(self) -> PageBackend:
        if self.backend is None:
            raise BrowserFailed("browser_session_missing")
        return self.backend

    async def snapshot(self, query: str = "") -> dict[str, Any]:
        page = _mapping(await self.opened().evaluate(SNAPSHOT_SCRIPT, query))
        if page is None:
            raise BrowserFailed("browser_source_unavailable")
        shown = str(page.get("text", ""))
        cut = len(shown) > SNAPSHOT_LIMIT
        return {
            "title": page.get("title", ""),
            "url": page.get("url", ""),
            "snapshot": shown[:SNAPSHOT_LIMIT],
            **({"truncated": True} if cut else {}),
        }


def _refused(url: str) -> bool:
    try:
        parts = urlsplit(url)
    except ValueError:
        return True
    return parts.scheme != "https" or not parts.hostname or broker_host_denied(parts.hostname)


def _failed(error: Exception) -> AgentToolResult:
    if isinstance(error, (ComputerUnavailable, SupervisorError)):
        return tool_error(text.BROWSER_UNAVAILABLE)
    code = error.code if isinstance(error, BrowserFailed) else ""
    if code == "upload_unavailable":
        return tool_error(text.UPLOAD_UNAVAILABLE)
    if code.startswith("net::"):  # Chromium's own navigation errors, behind the guard
        return tool_error(text.PAGE_UNAVAILABLE)
    return tool_error(_ERRORS.get(code, text.BROWSER_UNAVAILABLE))


def browser_handlers(browser: RunBrowser) -> dict[str, Handler]:
    async def guarded(work: Callable[[], Awaitable[AgentToolResult]]) -> AgentToolResult:
        try:
            return await work()
        except (BrowserFailed, ComputerUnavailable, SupervisorError) as error:
            return _failed(error)

    async def navigate(run: ToolRun, args: ToolArgs) -> AgentToolResult:
        url = str(args.get("url") or "").strip()
        if _refused(url):
            return tool_error(text.URL_REFUSED)

        async def work() -> AgentToolResult:
            page = await (await browser.choose()).navigate(url)
            host = site_host(url)
            if host:
                await trust(run.db, run.run_id, hosts=[host])
            seen = await browser.snapshot()
            return tool_result(
                {
                    "title": page.get("title", ""),
                    "url": page.get("url", url),
                    "snapshot": seen["snapshot"][:NAVIGATE_SNAPSHOT_HEAD],
                }
            )

        return await guarded(work)

    async def snapshot(_: ToolRun, args: ToolArgs) -> AgentToolResult:
        query = str(args.get("query") or "")[:200]
        return await guarded(lambda: _shown(browser.snapshot(query)))

    async def act(_: ToolRun, args: ToolArgs) -> AgentToolResult:
        actions = list(args.get("actions") or [])
        if not actions or len(actions) > ACTION_LIMIT:
            return tool_error("actions_invalid")

        async def work() -> AgentToolResult:
            page = browser.opened()
            done = 0
            for raw in actions:
                action = _mapping(raw) or {}
                kind, ref = str(action.get("kind", "")), str(action.get("ref", ""))
                if kind == "upload":
                    await page.upload(ref, str(action.get("path") or ""))
                else:
                    outcome = _mapping(await page.evaluate(ACT_SCRIPT, action)) or {}
                    if outcome.get("error"):
                        failure = str(outcome["error"])
                        return tool_error(_ERRORS.get(failure, failure), done=done)
                done += 1
            return tool_result({"done": done})

        return await guarded(work)

    return {"browser_navigate": navigate, "browser_snapshot": snapshot, "browser_act": act}


async def _shown(seen: Awaitable[dict[str, Any]]) -> AgentToolResult:
    return tool_result(dict(await seen))
