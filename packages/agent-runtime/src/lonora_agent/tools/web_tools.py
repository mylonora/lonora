"""web_search and web_fetch (09 §8.4): SearXNG results, and public https pages read as text
through the pinned public-address client. Every address passes the SSRF and broker checks
again on each redirect; what was read joins the run's trusted sites (05)."""

import json
from collections.abc import Awaitable, Callable
from html.parser import HTMLParser
from ipaddress import ip_address
from typing import Any, cast
from urllib.parse import urljoin, urlsplit

import httpx
from lonora_contracts.agent_runtime import ConnectorTool
from lonora_core.user_error import LonoraError
from lonora_security.egress import broker_host_denied
from lonora_security.public_http import PublicResponse, public_get

from ..approvals.sites import site_host, trust
from ..engine.tools import AgentToolResult, ToolArgs
from ..prompts import web_prompt as text
from .run import ToolRun, tool_error, tool_result

FETCH_CHARS = 8_000
FETCH_CHARS_MAX = 50_000
FETCH_BYTES = 5 * 2**20
REDIRECTS = 5
SEARCH_COUNT = 5
SEARCH_COUNT_MAX = 10
SEARCH_BYTES = 2 * 2**20
Handler = Callable[[ToolRun, ToolArgs], Awaitable[AgentToolResult]]
_ERRORS = {
    "unsafe_remote_url": text.URL_REFUSED,
    "egress_broker_denied": text.URL_REFUSED,
    "private_remote_address_forbidden": text.URL_REFUSED,
    "research_source_too_large": text.PAGE_TOO_LARGE,
}


def _tool(name: str, description: str, properties: dict[str, Any], *required: str):
    return ConnectorTool(
        name=name,
        label=name.replace("_", " ").capitalize(),
        description=description,
        parameters={
            "type": "object",
            "properties": properties,
            "required": list(required),
            "additionalProperties": False,
        },
        execution_mode="parallel",
        connector="builtin",
        category="web",
        consequential=False,
        mutates_money=False,
    )


WEB_SEARCH = _tool(
    "web_search",
    text.WEB_SEARCH,
    {
        "query": {
            "type": "string",
            "description": text.WEB_SEARCH_QUERY,
            "minLength": 1,
            "maxLength": 200,
        },
        "count": {
            "type": "integer",
            "description": text.WEB_SEARCH_COUNT,
            "minimum": 1,
            "maximum": SEARCH_COUNT_MAX,
        },
    },
    "query",
)
WEB_FETCH = _tool(
    "web_fetch",
    text.WEB_FETCH,
    {
        "url": {"type": "string", "description": text.WEB_FETCH_URL, "maxLength": 2048},
        "max_chars": {
            "type": "integer",
            "description": text.WEB_FETCH_MAX_CHARS,
            "minimum": 1,
            "maximum": FETCH_CHARS_MAX,
        },
        "offset": {
            "type": "integer",
            "description": text.WEB_FETCH_OFFSET,
            "minimum": 0,
            "maximum": FETCH_BYTES,
        },
    },
    "url",
)


class _PageText(HTMLParser):
    BLOCKS = frozenset({"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "section"})

    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self.hidden = 0
        self.in_title = False
        self.title = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "noscript", "template"}:
            self.hidden += 1
        elif tag == "title":
            self.in_title = True
        elif tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript", "template"}:
            self.hidden = max(0, self.hidden - 1)
        elif tag == "title":
            self.in_title = False

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title += data.strip()
        elif not self.hidden and data.strip():
            self.parts.append(" ".join(data.split()))


def page_text(response: PublicResponse) -> tuple[str, str]:
    """The (title, text) of a page; HTML is reduced to its visible text."""
    kind = response.headers.get("content-type", response.headers.get("Content-Type", "")).lower()
    body = response.body.decode("utf-8", errors="replace")
    if "html" in kind or (not kind and body.lstrip()[:15].lower().startswith("<!doctype html")):
        parser = _PageText()
        parser.feed(body)
        lines = (" ".join(line.split()) for line in " ".join(parser.parts).split("\n"))
        return parser.title[:300], "\n".join(line for line in lines if line)
    if kind and not (kind.startswith("text/") or "json" in kind or "xml" in kind):
        raise LonoraError("browser_source_unavailable", 415)
    return "", body


async def fetch_page(url: str, maximum_bytes: int = FETCH_BYTES) -> tuple[str, PublicResponse]:
    """Follows up to five redirects, each one checked again as a new address."""
    for _ in range(REDIRECTS + 1):
        response = await public_get(url, maximum_bytes=maximum_bytes)
        location = response.headers.get("location") or response.headers.get("Location")
        if response.status in (301, 302, 303, 307, 308) and location:
            url = urljoin(url, location)
            continue
        if response.status >= 400:
            raise LonoraError("browser_source_unavailable", 502)
        return url, response
    raise LonoraError("browser_source_unavailable", 502)


def result_url(value: object) -> str | None:
    """A search result's address when it is a public https page; never a broker's."""
    if not isinstance(value, str) or len(value) > 2048 or value.strip() != value:
        return None
    try:
        parts = urlsplit(value)
        host = (parts.hostname or "").rstrip(".").lower()
        if (
            parts.scheme != "https"
            or not host
            or parts.username
            or parts.password
            or parts.port not in (None, 443)
            or host == "localhost"
            or host.endswith(".localhost")
            or broker_host_denied(host)
        ):
            return None
    except ValueError:
        return None
    try:
        if not ip_address(host).is_global:
            return None
    except ValueError:
        pass
    return parts._replace(fragment="").geturl()


async def searxng(endpoint: str, query: str, http: httpx.AsyncClient) -> list[dict[str, str]]:
    response = await http.get(
        endpoint.rstrip("/") + "/search",
        params={"q": query, "format": "json", "categories": "general", "safesearch": "1"},
    )
    if response.is_error or response.is_redirect or len(response.content) > SEARCH_BYTES:
        raise LonoraError("research_provider_unavailable", 502)
    payload: Any = json.loads(response.content)
    items: Any = cast(dict[str, Any], payload).get("results") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        raise LonoraError("research_provider_unavailable", 502)
    found: list[dict[str, str]] = []
    seen: set[str] = set()
    for raw in cast(list[Any], items):
        item = cast(dict[str, Any], raw) if isinstance(raw, dict) else {}
        url = result_url(item.get("url"))
        if not url or url in seen:
            continue
        seen.add(url)
        title, excerpt = item.get("title"), item.get("content")
        found.append(
            {
                "title": title[:300] if isinstance(title, str) else "",
                "url": url,
                "excerpt": excerpt[:1600] if isinstance(excerpt, str) else "",
            }
        )
    return found


def _bounded(value: Any, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(int(value), high))
    except (TypeError, ValueError):
        return default


def web_handlers(searxng_url: str | None) -> dict[str, Handler]:
    async def web_search(run: ToolRun, args: ToolArgs) -> AgentToolResult:
        if not searxng_url:
            return tool_error(text.SEARCH_UNAVAILABLE)
        query = str(args.get("query") or "").strip()[:200]
        if not query:
            return tool_error("query_required")
        count = _bounded(args.get("count"), SEARCH_COUNT, 1, SEARCH_COUNT_MAX)
        try:
            async with httpx.AsyncClient(
                timeout=20, follow_redirects=False, trust_env=False
            ) as http:
                results = (await searxng(searxng_url, query, http))[:count]
        except (httpx.HTTPError, ValueError, LonoraError):
            return tool_error(text.PAGE_UNAVAILABLE)
        if results:
            await trust(run.db, run.run_id, urls=[result["url"] for result in results])
        return tool_result({"query": query, "results": results})

    async def web_fetch(run: ToolRun, args: ToolArgs) -> AgentToolResult:
        url = str(args.get("url") or "").strip()
        limit = _bounded(args.get("max_chars"), FETCH_CHARS, 1, FETCH_CHARS_MAX)
        offset = _bounded(args.get("offset"), 0, 0, FETCH_BYTES)
        try:
            final, response = await fetch_page(url)
            title, body = page_text(response)
        except LonoraError as error:
            return tool_error(_ERRORS.get(error.code, text.PAGE_UNAVAILABLE))
        except httpx.HTTPError:
            return tool_error(text.PAGE_UNAVAILABLE)
        hosts = {host for host in (site_host(url), site_host(final)) if host}
        await trust(run.db, run.run_id, hosts=sorted(hosts))
        part = body[offset : offset + limit]
        page: dict[str, Any] = {"url": final, "title": title, "text": part}
        if offset + limit < len(body):
            page["next_offset"] = offset + limit
            page["total_chars"] = len(body)
        return tool_result(page)

    return {"web_search": web_search, "web_fetch": web_fetch}
