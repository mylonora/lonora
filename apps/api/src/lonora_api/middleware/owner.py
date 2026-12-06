"""The signed-in owner, for routes that must not reach the trading services the full
runtime holds (pages, 10 T-E6)."""

from time import perf_counter
from typing import Protocol, cast

from fastapi import Request
from lonora_auth.identity import OwnerIdentity
from lonora_auth.sessions import check_csrf, read_session
from lonora_bus.signals import PostgresSignals
from lonora_db.client import Database
from lonora_db.personal_agent import ensure_personal_agent

from ..env import Settings


class BaseRuntime(Protocol):
    settings: Settings
    db: Database

    @property
    def signals(self) -> PostgresSignals: ...


def base_runtime(request: Request) -> BaseRuntime:
    return cast(BaseRuntime, request.app.state.runtime)


async def require_owner(request: Request) -> OwnerIdentity:
    started = perf_counter()
    authorization = request.headers.get("authorization", "")
    bearer = authorization[7:] if authorization.lower().startswith("bearer ") else None
    token = bearer or request.cookies.get("lonora_session")
    async with base_runtime(request).db.sessions() as session, session.begin():
        identity = await read_session(session, token)
        if not bearer and request.method not in {"GET", "HEAD", "OPTIONS"}:
            await check_csrf(session, identity, request.headers.get("x-csrf-token"))
        await ensure_personal_agent(session, identity.id)
        request.state.auth_ms = round((perf_counter() - started) * 1000, 2)
        return identity
