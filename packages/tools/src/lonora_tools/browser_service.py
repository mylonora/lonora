"""Isolated research Chromium service; no database, owner secrets or saved profile.

Chromium has a deliberately unreachable proxy. Every allowed request is fetched
by the public-address-pinned reader and fulfilled locally, including redirects
and JavaScript subresources. Unhandled/background requests cannot use the network.
"""

import asyncio
import json
import os
import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Annotated, Any, cast
from urllib.parse import urljoin

import httpx
import uvicorn
from fastapi import FastAPI, HTTPException, Path
from lonora_core.user_error import LonoraError
from lonora_security.public_http import PublicResponse, public_address, public_get
from playwright.async_api import (
    Browser,
    BrowserContext,
    Page,
    Request,
    Route,
    WebSocketRoute,
    async_playwright,
)
from playwright.async_api import (
    Error as PlaywrightError,
)
from playwright.async_api import (
    TimeoutError as PlaywrightTimeout,
)
from pydantic import BaseModel, Field

from .browser import BrowseInput

MAX_REQUESTS = 80
MAX_TOTAL_BYTES = 16 * 1024 * 1024
MAX_REDIRECTS = 6
ALLOWED_RESOURCES = frozenset({"document", "script", "stylesheet", "xhr", "fetch"})


def bounded_snapshot(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Reserve output space by UTF-8 bytes, including non-Latin page content."""
    text = str(snapshot.get("untrusted_content", ""))
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if len(json.dumps(text[:middle], ensure_ascii=False).encode()) <= 48000:
            low = middle
        else:
            high = middle - 1
    snapshot["untrusted_content"] = text[:low]
    truncated = snapshot["untrusted_content"] != text
    for name, budget in (("links", 24000), ("controls", 12000)):
        items: list[Any] = snapshot.get(name, [])
        selected: list[Any] = []
        used = 0
        for item in items:
            size = len(json.dumps(item, ensure_ascii=False).encode()) + 1
            if used + size > budget:
                truncated = True
                break
            selected.append(item)
            used += size
        snapshot[name] = selected
    snapshot["truncated"] = truncated
    return snapshot


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(
            executable_path=os.getenv("BROWSER_EXECUTABLE", "/usr/bin/chromium"),
            chromium_sandbox=os.getenv("BROWSER_SANDBOX", "true").lower() == "true",
            headless=True,
            args=[
                "--proxy-server=http://127.0.0.1:9",
                "--proxy-bypass-list=<-loopback>",
                "--disable-background-networking",
                "--disable-component-update",
                "--disable-sync",
                "--disable-quic",
                "--no-first-run",
                "--disable-extensions",
                "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
            ],
        )
        app.state.browser = browser
        app.state.capacity = asyncio.Semaphore(2)
        app.state.sessions = {}
        try:
            yield
        finally:
            for session in sessions().values():
                with suppress(PlaywrightError):
                    await session.guarded.close()
            await browser.close()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/health")
async def health() -> dict[str, str]:
    browser = cast(Browser, app.state.browser)
    if not browser.is_connected():
        raise HTTPException(503, "browser_unavailable")
    return {"status": "ok"}


async def close_websocket(route: WebSocketRoute) -> None:
    await route.close()


class GuardedPage:
    """One page whose every request is fetched by the public-address-pinned reader, with
    the request, byte and redirect budgets of one navigation."""

    def __init__(self, context: BrowserContext) -> None:
        self.context = context
        self.page: Page | None = None
        self.blocked = 0
        self.requests = 0
        self.transferred = 0
        self.request_slots = asyncio.Semaphore(6)
        self.route_tasks: set[asyncio.Task[Any]] = set()
        self.document_failure: str | None = None
        self.next_navigation: str | None = None
        self.navigation_redirects = 0

    @classmethod
    async def open(cls, browser: Browser) -> "GuardedPage":
        context: BrowserContext = await browser.new_context(
            accept_downloads=False,
            java_script_enabled=True,
            service_workers="block",
            permissions=[],
            viewport={"width": 1280, "height": 900},
        )
        guarded = cls(context)
        try:
            await context.route("**/*", guarded.route_request)
            await context.route_web_socket("**/*", close_websocket)
            guarded.page = await context.new_page()
            guarded.page.set_default_timeout(4000)
            guarded.page.set_default_navigation_timeout(15000)

            async def close_popup(popup: Any) -> None:
                if popup != guarded.page:
                    await popup.close()

            context.on("page", close_popup)
        except BaseException:
            await guarded.close()
            raise
        return guarded

    async def route_one(self, route: Route, request: Request) -> None:
        page = self.page
        main_navigation = bool(
            request.is_navigation_request() and page and request.frame == page.main_frame
        )
        self.requests += 1
        if (
            self.requests > MAX_REQUESTS
            or self.transferred >= MAX_TOTAL_BYTES
            or request.method not in {"GET", "HEAD"}
            or request.resource_type not in ALLOWED_RESOURCES
        ):
            self.blocked += 1
            await route.abort("blockedbyclient")
            return
        try:
            async with self.request_slots:
                target = request.url
                result: PublicResponse | None = None
                for hop in range(MAX_REDIRECTS + 1):
                    if hop:
                        self.requests += 1
                    if self.requests > MAX_REQUESTS or self.transferred >= MAX_TOTAL_BYTES:
                        raise LonoraError("research_source_too_large", 413)
                    result = await public_get(target, request.method)
                    self.transferred += len(result.body)
                    if self.transferred > MAX_TOTAL_BYTES:
                        raise LonoraError("research_source_too_large", 413)
                    if result.status not in range(300, 400):
                        break
                    location = result.headers.get("location")
                    if not location or hop == MAX_REDIRECTS:
                        raise LonoraError("browser_source_unavailable", 502)
                    target = urljoin(target, location)
                    await public_address(target)
                    if main_navigation:
                        # Chromium's routing callback is skipped after HTTP redirects.
                        # Abort and navigate explicitly so final URL/origin stay real.
                        self.next_navigation = target
                        await route.abort("blockedbyclient")
                        return
            assert result is not None
            content_type = result.headers.get("content-type", "").lower()
            if "attachment" in result.headers.get("content-disposition", "").lower() or (
                request.resource_type == "document"
                and result.status not in range(300, 400)
                and not any(value in content_type for value in ["text/", "xhtml", "xml", "json"])
            ):
                raise LonoraError("browser_source_unavailable", 502)
            if main_navigation and result.status >= 400:
                raise LonoraError("browser_source_unavailable", 502)
            await route.fulfill(status=result.status, headers=result.headers, body=result.body)
        except (LonoraError, httpx.HTTPError) as error:
            self.blocked += 1
            if main_navigation:
                if isinstance(error, LonoraError):
                    self.document_failure = error.code
                else:
                    self.document_failure = (
                        "browser_timeout"
                        if isinstance(error, httpx.TimeoutException)
                        else "tool_connection_failure"
                    )
            with suppress(PlaywrightError):
                await route.abort("blockedbyclient")

    async def route_request(self, route: Route, request: Request) -> None:
        task = asyncio.current_task()
        if task:
            self.route_tasks.add(task)
        try:
            await self.route_one(route, request)
        except PlaywrightError:
            # Closing a context cancels pending page requests during cleanup.
            pass
        finally:
            if task:
                self.route_tasks.discard(task)

    async def navigate(self, target: str) -> None:
        assert self.page is not None
        while True:
            self.next_navigation = None
            self.document_failure = None
            try:
                await self.page.goto(target, wait_until="domcontentloaded")
            except PlaywrightError:
                if self.next_navigation:
                    self.navigation_redirects += 1
                    if self.navigation_redirects > MAX_REDIRECTS:
                        raise LonoraError("browser_source_unavailable", 502) from None
                    target = self.next_navigation
                    continue
                if self.document_failure:
                    raise LonoraError(self.document_failure, 502) from None
                raise
            return

    async def follow(self) -> None:
        """A navigation a page action started, through the same checks."""
        if self.next_navigation:
            await self.navigate(self.next_navigation)

    async def close(self) -> None:
        pending = list(self.route_tasks)
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        await self.context.close()


async def render(browser: Browser, body: BrowseInput) -> dict[str, Any]:
    await public_address(body.url)
    guarded = await GuardedPage.open(browser)
    page = guarded.page
    assert page is not None
    try:
        await guarded.navigate(body.url)
        await page.wait_for_timeout(400)
        await guarded.follow()
        for action in body.actions:
            await page.evaluate(
                """() => [...document.querySelectorAll('a[href],button,input,textarea,select,[role="button"]')]
                .filter(el => !!el.getClientRects().length && getComputedStyle(el).visibility !== 'hidden')
                .forEach((el,index) => el.setAttribute('data-lonora-control', String(index)))"""
            )
            if action.action == "click":
                try:
                    await page.locator("css=" + (action.selector or "")).first.click()
                except PlaywrightError:
                    if not guarded.next_navigation:
                        raise
            elif action.action == "fill":
                target = page.locator("css=" + (action.selector or "")).first
                kind = await target.get_attribute("type")
                if kind and kind.lower() in {"password", "file", "hidden"}:
                    raise LonoraError("browser_action_failed", 403)
                await target.fill(action.text or "")
            elif action.action == "scroll":
                await page.mouse.wheel(0, action.pixels)
            else:
                await page.wait_for_timeout(action.milliseconds)
            await page.wait_for_timeout(150)
            await guarded.follow()
        if guarded.document_failure:
            raise LonoraError(guarded.document_failure, 502)
        # A navigation to a non-HTTP scheme is never an acceptable final source.
        await public_address(page.url)
        snapshot: dict[str, Any] = await page.evaluate(
            """() => {
              const visible = el => !!(el.getClientRects().length) && getComputedStyle(el).visibility !== 'hidden';
              const elements = [...document.querySelectorAll('a[href],button,input,textarea,select,[role="button"]')].filter(visible);
              elements.forEach((el,index) => el.setAttribute('data-lonora-control', String(index)));
              const label = el => (el.getAttribute('aria-label') || el.labels?.[0]?.innerText || el.innerText || el.getAttribute('placeholder') || el.getAttribute('name') || '').trim().slice(0,240);
              const selector = el => '[data-lonora-control="' + el.getAttribute('data-lonora-control') + '"]';
              return {
                title: document.title.slice(0,300),
                untrusted_content: (document.body?.innerText || '').slice(0,24000),
                links: elements.filter(el => el.tagName === 'A' && el.href.startsWith('https://')).slice(0,60).map(el => ({title: label(el), url: el.href.slice(0,2048), selector: selector(el)})),
                controls: elements.filter(el => el.tagName !== 'A' && el.getAttribute('type') !== 'password' && el.getAttribute('type') !== 'file').slice(0,40).map(el => ({label: label(el), role: el.getAttribute('role') || el.tagName.toLowerCase(), selector: selector(el)}))
              };
            }"""
        )
        return {
            "source": page.url,
            "observed_at": datetime.now(UTC).isoformat(),
            **bounded_snapshot(snapshot),
            "blocked_requests": guarded.blocked,
        }
    finally:
        await guarded.close()


@app.post("/browse")
async def browse(body: BrowseInput) -> dict[str, Any]:
    capacity = cast(asyncio.Semaphore, app.state.capacity)
    try:
        await asyncio.wait_for(capacity.acquire(), timeout=2)
    except TimeoutError:
        raise HTTPException(503, "browser_busy") from None
    try:
        async with asyncio.timeout(40):
            return await render(cast(Browser, app.state.browser), body)
    except (TimeoutError, PlaywrightTimeout):
        raise HTTPException(504, "browser_timeout") from None
    except LonoraError as error:
        raise HTTPException(error.status, error.code) from None
    except PlaywrightError:
        raise HTTPException(502, "browser_action_failed") from None
    finally:
        capacity.release()


# Page sessions (09 §8.4): one page per run that the agent drives with browser_navigate,
# browser_snapshot and browser_act. The run's tools evaluate the snapshot and action scripts;
# every request still goes through the pinned public reader, and nothing persists.
SESSION_LIMIT = 4
SESSION_IDLE_SECONDS = 600
NAVIGATION_SECONDS = 8
SESSION_ID = r"^[A-Za-z0-9_-]{1,80}$"


class NavigateBody(BaseModel):
    url: str = Field(min_length=1, max_length=2048)


class EvaluateBody(BaseModel):
    script: str = Field(min_length=1, max_length=20_000)
    arg: Any = None


@dataclass
class Session:
    guarded: GuardedPage
    used: float = field(default_factory=time.monotonic)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


def sessions() -> dict[str, Session]:
    return cast(dict[str, Session], app.state.sessions)


async def expire_sessions() -> None:
    now = time.monotonic()
    for key, session in list(sessions().items()):
        if now - session.used > SESSION_IDLE_SECONDS and not session.lock.locked():
            del sessions()[key]
            await session.guarded.close()


async def session_for(session_id: str, *, create: bool) -> Session:
    await expire_sessions()
    current = sessions().get(session_id)
    if current is None:
        if not create:
            raise HTTPException(404, "browser_session_missing")
        if len(sessions()) >= SESSION_LIMIT:
            raise HTTPException(503, "browser_busy")
        current = Session(await GuardedPage.open(cast(Browser, app.state.browser)))
        assert current.guarded.page is not None
        current.guarded.page.set_default_navigation_timeout(NAVIGATION_SECONDS * 1000)
        sessions()[session_id] = current
    current.used = time.monotonic()
    return current


def page_failure(error: Exception) -> HTTPException:
    if isinstance(error, LonoraError):
        return HTTPException(error.status, error.code)
    if isinstance(error, (TimeoutError, PlaywrightTimeout)):
        return HTTPException(504, "browser_timeout")
    return HTTPException(502, "browser_action_failed")


@app.post("/sessions/{session_id}/navigate")
async def session_navigate(
    session_id: Annotated[str, Path(pattern=SESSION_ID)], body: NavigateBody
) -> dict[str, Any]:
    await public_address(body.url)
    session = await session_for(session_id, create=True)
    async with session.lock:
        guarded = session.guarded
        page = guarded.page
        assert page is not None
        guarded.requests = guarded.transferred = guarded.navigation_redirects = 0
        try:
            async with asyncio.timeout(NAVIGATION_SECONDS + 4):
                await guarded.navigate(body.url)
                await page.wait_for_timeout(300)
                await guarded.follow()
            await public_address(page.url)
            return {"url": page.url, "title": (await page.title())[:300]}
        except (LonoraError, PlaywrightError, TimeoutError) as error:
            raise page_failure(error) from None


@app.post("/sessions/{session_id}/evaluate")
async def session_evaluate(
    session_id: Annotated[str, Path(pattern=SESSION_ID)], body: EvaluateBody
) -> dict[str, Any]:
    session = await session_for(session_id, create=False)
    async with session.lock:
        guarded = session.guarded
        page = guarded.page
        assert page is not None
        try:
            async with asyncio.timeout(NAVIGATION_SECONDS + 4):
                value = await page.evaluate(body.script, body.arg)
                await page.wait_for_timeout(150)
                await guarded.follow()
            if guarded.document_failure:
                raise LonoraError(guarded.document_failure, 502)
            return {"value": value, "url": page.url}
        except (LonoraError, PlaywrightError, TimeoutError) as error:
            raise page_failure(error) from None


@app.delete("/sessions/{session_id}")
async def session_close(session_id: Annotated[str, Path(pattern=SESSION_ID)]) -> dict[str, str]:
    session = sessions().pop(session_id, None)
    if session is not None:
        await session.guarded.close()
    return {"state": "closed"}


def main() -> None:
    uvicorn.run(app, host="0.0.0.0", port=8090, access_log=False)


if __name__ == "__main__":
    main()
