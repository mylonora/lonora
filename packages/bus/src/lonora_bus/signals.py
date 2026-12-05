"""Share a PostgreSQL LISTEN connection across in-process subscribers."""

import asyncio
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Protocol, cast

import asyncpg  # pyright: ignore[reportMissingTypeStubs]
from sqlalchemy.engine import URL

SIGNAL_ERRORS = (asyncpg.PostgresError, asyncpg.InterfaceError, OSError, TimeoutError)


class _Connection(Protocol):
    def is_closed(self) -> bool: ...
    def add_termination_listener(self, callback: Callable[["_Connection"], None]) -> None: ...
    def close(self, *, timeout: float) -> Awaitable[None]: ...
    async def add_listener(self, channel: str, callback: "_Listener") -> None: ...
    async def remove_listener(self, channel: str, callback: "_Listener") -> None: ...


_Listener = Callable[[_Connection, int, str, str], None]


class _Connect(Protocol):
    def __call__(self, dsn: str, *, timeout: int) -> Awaitable[_Connection]: ...


_connect = cast(_Connect, asyncpg.connect)  # pyright: ignore[reportUnknownMemberType]


class PostgresSignals:
    def __init__(self, url: URL) -> None:
        self._url = url.set(drivername="postgresql")
        self._connection: _Connection | None = None
        self._channels: dict[str, set[asyncio.Queue[str | None]]] = {}
        self._lock = asyncio.Lock()

    @staticmethod
    def _offer(queue: asyncio.Queue[str | None], payload: str | None) -> None:
        if queue.full():
            queue.get_nowait()
        queue.put_nowait(payload)

    def _received(self, _conn: _Connection, _pid: int, channel: str, payload: str) -> None:
        for queue in self._channels.get(channel, ()):
            self._offer(queue, payload)

    def _disconnected(self, conn: _Connection) -> None:
        if self._connection is conn:
            self._connection = None
            for queues in self._channels.values():
                for queue in queues:
                    self._offer(queue, None)

    async def _open(self, channel: str) -> _Connection:
        current = self._connection
        if current is not None and not current.is_closed():
            if channel not in self._channels:
                await current.add_listener(channel, self._received)
            return current
        conn = await _connect(self._url.render_as_string(hide_password=False), timeout=3)
        try:
            for name in {*self._channels, channel}:
                await conn.add_listener(name, self._received)
        except BaseException:
            await conn.close(timeout=3)
            raise
        self._connection = conn
        conn.add_termination_listener(self._disconnected)
        return conn

    @asynccontextmanager
    async def subscribe(self, channel: str) -> AsyncGenerator[asyncio.Queue[str | None]]:
        queue: asyncio.Queue[str | None] = asyncio.Queue(256)
        async with self._lock:
            await self._open(channel)
            self._channels.setdefault(channel, set()).add(queue)
        try:
            yield queue
        finally:
            async with self._lock:
                active = self._channels[channel]
                active.discard(queue)
                if not active:
                    self._channels.pop(channel)
                    conn = self._connection
                    if conn is not None and not conn.is_closed():
                        await conn.remove_listener(channel, self._received)

    async def close(self) -> None:
        async with self._lock:
            conn = self._connection
            if conn is not None and not conn.is_closed():
                await conn.close(timeout=3)
