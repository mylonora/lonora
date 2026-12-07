"""web_search and web_fetch (09 §8.4): the public-address refusals, the limits and the
SearXNG results that reach the model."""

import asyncio
from typing import Any, cast

import httpx
from lonora_agent.engine.tools import AgentToolResult
from lonora_agent.tools.run import ToolRun
from lonora_agent.tools.web_tools import (
    FETCH_BYTES,
    WEB_FETCH,
    WEB_SEARCH,
    page_text,
    searxng,
    web_handlers,
)
from lonora_core.broker_endpoints import METAAPI_KNOWN_HOSTS
from lonora_db.client import Database
from lonora_security.public_http import PublicResponse

# No database: a refused address returns before the run's trusted sites are written.
RUN = ToolRun(cast(Database, None), "run", "agent", "space", None, helper=False)


def call(name: str, args: dict[str, Any]) -> AgentToolResult:
    async def go() -> AgentToolResult:
        return await web_handlers(None)[name](RUN, args)

    return asyncio.run(go())


def test_web_fetch_refuses_private_addresses_and_brokers() -> None:
    broker = sorted(METAAPI_KNOWN_HOSTS)[0]
    for url in ("https://127.0.0.1/", "http://example.com/", f"https://{broker}/"):
        assert call("web_fetch", {"url": url}).is_error, url


def test_web_fetch_limits_8000_50000() -> None:
    properties: dict[str, Any] = WEB_FETCH.parameters["properties"]
    assert properties["max_chars"]["maximum"] == 50_000
    assert properties["offset"]["maximum"] == FETCH_BYTES == 5 * 2**20
    html = b"<title>T</title><p>Read <b>this</b></p><script>never()</script><div>and that</div>"
    title, body = page_text(PublicResponse(200, {"content-type": "text/html"}, html))
    assert (title, body) == ("T", "Read this\nand that")


def test_web_search_count_max_10_and_only_public_https_results() -> None:
    assert WEB_SEARCH.parameters["properties"]["count"]["maximum"] == 10
    broker = sorted(METAAPI_KNOWN_HOSTS)[0]
    results = [
        {"url": f"https://site{n}.example/", "title": "t", "content": "c"} for n in range(12)
    ]
    results += [
        {"url": "http://plain.example/"},
        {"url": "https://10.0.0.1/"},
        {"url": f"https://{broker}/x"},
        {"url": "https://site0.example/"},
    ]

    def answer(request: httpx.Request) -> httpx.Response:
        assert request.url.params["format"] == "json"
        return httpx.Response(200, json={"results": results})

    async def go() -> list[dict[str, str]]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
            return await searxng("http://searxng:8080", "markets", http)

    found = asyncio.run(go())
    assert [item["url"] for item in found] == [f"https://site{n}.example/" for n in range(12)]
    assert call("web_search", {"query": "markets"}).is_error, "no SearXNG, no search"
