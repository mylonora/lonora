"""The save-time page check: one long-lived Node child running the vendored page kit (09 §9.4.1).

The child is `node page-check.mjs --serve`, built from packages/page-kit/src/check-serve.ts. It
reads one JSON request per line and answers each on one line, so several checks share it.
"""

import asyncio
import itertools
import json
import logging
from dataclasses import dataclass
from typing import Any, Literal, cast

from lonora_contracts.pages import PAGE_SOURCE_MAX_BYTES

log = logging.getLogger(__name__)
PAGE_CHECK_SCRIPT = "/app/page-kit/page-check.mjs"
# A reply carries the compiled page, which can be larger than the source.
_LINE_LIMIT = 16 * 1024 * 1024

PageAbility = Literal["ask", "notify"]


@dataclass(frozen=True)
class PageProblem:
    line: int  # 0 when the check names no line
    column: int  # 0 when the check names no column
    message: str
    severity: Literal["error", "warning"]


@dataclass(frozen=True)
class PageCheck:
    problems: list[PageProblem]
    code: str | None  # the viewer code; None when an error stops the page
    abilities: list[PageAbility]


class PageCheckerUnavailable(RuntimeError):
    """The Node child crashed or timed out twice in a row for one check."""


class _ChildFailed(Exception):
    pass


class _Child:
    def __init__(self, process: asyncio.subprocess.Process) -> None:
        self.process = process
        self.pending: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self.reader = asyncio.create_task(self._read())

    async def _read(self) -> None:
        stdout = self.process.stdout
        assert stdout is not None
        try:
            while line := await stdout.readline():
                reply = cast(dict[str, Any], json.loads(line))
                future = self.pending.pop(reply["id"], None)
                if future is not None and not future.done():
                    future.set_result(reply)
        except (ValueError, KeyError, asyncio.LimitOverrunError):
            log.exception("page check child sent an unreadable reply")
        finally:
            self.kill()
            for future in self.pending.values():
                if not future.done():
                    future.set_exception(_ChildFailed())
            self.pending.clear()

    @property
    def alive(self) -> bool:
        return self.process.returncode is None and not self.reader.done()

    def kill(self) -> None:
        if self.process.returncode is None:
            self.process.kill()


class PageChecker:
    TIMEOUT_S: float = 10
    CONCURRENCY: int = 4  # per process

    def __init__(self, script: str = PAGE_CHECK_SCRIPT, node: str = "node") -> None:
        self._command = (node, script, "--serve")
        self._semaphore = asyncio.Semaphore(self.CONCURRENCY)
        self._start = asyncio.Lock()
        self._child: _Child | None = None
        self._ids = itertools.count()

    async def check(self, source: str) -> PageCheck:
        size = len(source.encode())
        if size > PAGE_SOURCE_MAX_BYTES:
            message = (
                f"The page is {size} bytes; the limit is {PAGE_SOURCE_MAX_BYTES}. "
                "Move data out or split the page."
            )
            return PageCheck([PageProblem(0, 0, message, "error")], None, [])
        async with self._semaphore:
            try:
                return await self._ask(source)
            except (_ChildFailed, OSError):
                log.warning("page check child failed; restarting it once", exc_info=True)
            try:
                return await self._ask(source)
            except (_ChildFailed, OSError) as error:
                raise PageCheckerUnavailable("The page checker is unavailable.") from error

    async def close(self) -> None:
        child, self._child = self._child, None
        if child is not None:
            child.kill()
            await child.process.wait()

    async def _running(self) -> _Child:
        async with self._start:
            if self._child is None or not self._child.alive:
                process = await asyncio.create_subprocess_exec(
                    *self._command,
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    limit=_LINE_LIMIT,
                )
                self._child = _Child(process)
            return self._child

    async def _ask(self, source: str) -> PageCheck:
        child = await self._running()
        stdin = child.process.stdin
        assert stdin is not None
        request_id = next(self._ids)
        future: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        child.pending[request_id] = future
        try:
            stdin.write(json.dumps({"id": request_id, "source": source}).encode() + b"\n")
            await stdin.drain()
            reply = await asyncio.wait_for(future, self.TIMEOUT_S)
        except (TimeoutError, ConnectionError) as error:
            child.pending.pop(request_id, None)
            child.kill()
            raise _ChildFailed from error
        return PageCheck(
            [PageProblem(**problem) for problem in reply["problems"]],
            reply["code"],
            reply["abilities"],
        )
