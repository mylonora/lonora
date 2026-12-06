"""The HTTP client of the computer supervisor (09 §6.4): loopback, bearer token, NDJSON."""

import json
import os
from collections.abc import AsyncGenerator, AsyncIterator, Mapping
from contextlib import asynccontextmanager
from typing import Any

import httpx

EXEC_MARGIN_SECONDS = 30


class SupervisorError(Exception):
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status, self.code = status, code


class SupervisorClient:
    def __init__(
        self,
        base_url: str,
        token: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.http = httpx.AsyncClient(
            base_url=base_url,
            headers={"Authorization": f"Bearer {token}"} if token else {},
            transport=transport,
            timeout=httpx.Timeout(120.0),
        )

    @classmethod
    def from_env(cls, environ: Mapping[str, str] = os.environ) -> "SupervisorClient":
        host = environ.get("LONORA_COMPUTER_SUPERVISOR_HOST", "127.0.0.1")
        port = environ.get("LONORA_COMPUTER_SUPERVISOR_PORT", "7091")
        return cls(f"http://{host}:{port}", environ.get("LONORA_COMPUTER_SUPERVISOR_TOKEN", ""))

    async def close(self) -> None:
        await self.http.aclose()

    @staticmethod
    def run_headers(run_id: str | None, fence: int | None) -> dict[str, str]:
        if run_id is None or fence is None:
            return {}
        return {"x-lonora-run-id": run_id, "x-lonora-fence": str(fence)}

    @staticmethod
    async def checked(response: httpx.Response) -> None:
        if response.status_code >= 400:
            await response.aread()
            try:
                code = str(response.json()["error"])
            except (ValueError, KeyError, TypeError):
                code = f"supervisor_{response.status_code}"
            raise SupervisorError(response.status_code, code)

    async def call(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            response = await self.http.request(method, path, **kwargs)
        except httpx.TransportError:
            raise SupervisorError(503, "supervisor_unreachable") from None
        await self.checked(response)
        return response.json()

    async def provision(
        self,
        *,
        computer_id: str,
        agent_id: str,
        space_id: str,
        run_id: str | None = None,
        fence: int | None = None,
    ) -> dict[str, Any]:
        body = {"computer_id": computer_id, "agent_id": agent_id, "space_id": space_id}
        return await self.call(
            "POST", "/computers", json=body, headers=self.run_headers(run_id, fence)
        )

    async def exec(
        self,
        computer_id: str,
        argv: list[str],
        *,
        timeout_ms: int,
        cwd: str = "/home/lonora",
        env: Mapping[str, str] | None = None,
        run_id: str | None = None,
        fence: int | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """The command's events: `stdout`/`stderr` text, then `exit` with its code."""
        body = {"argv": argv, "cwd": cwd, "env": dict(env or {}), "timeout_ms": timeout_ms}
        try:
            async with self.http.stream(
                "POST",
                f"/computers/{computer_id}/exec",
                json=body,
                headers=self.run_headers(run_id, fence),
                timeout=timeout_ms / 1000 + EXEC_MARGIN_SECONDS,
            ) as response:
                await self.checked(response)
                async for line in response.aiter_lines():
                    if line:
                        yield json.loads(line)
        except httpx.TransportError:
            raise SupervisorError(503, "supervisor_unreachable") from None

    async def observe(
        self, computer_id: str, *, run_id: str | None = None, fence: int | None = None
    ) -> dict[str, Any]:
        return await self.call(
            "POST", f"/computers/{computer_id}/observe", headers=self.run_headers(run_id, fence)
        )

    async def act(
        self,
        computer_id: str,
        body: Mapping[str, Any],
        *,
        run_id: str | None = None,
        fence: int | None = None,
    ) -> dict[str, Any]:
        return await self.call(
            "POST",
            f"/computers/{computer_id}/actions",
            json=dict(body),
            headers=self.run_headers(run_id, fence),
        )

    async def browser(
        self,
        computer_id: str,
        body: Mapping[str, Any],
        *,
        run_id: str | None = None,
        fence: int | None = None,
    ) -> dict[str, Any]:
        return await self.call(
            "POST",
            f"/computers/{computer_id}/browser",
            json=dict(body),
            headers=self.run_headers(run_id, fence),
        )

    async def cancel_run_work(self, computer_id: str, run_id: str) -> None:
        await self.call(
            "POST", f"/computers/{computer_id}/cancel-run-work", json={"run_id": run_id}
        )

    async def read(
        self,
        path: str,
        *,
        computer_id: str | None = None,
        agent_id: str | None = None,
        run_id: str | None = None,
        fence: int | None = None,
    ) -> dict[str, Any] | bytes:
        """A directory's entries or a file's bytes, from a running computer or, given only
        the agent, from a sleeping computer's home."""
        url = f"/computers/{computer_id}/files" if computer_id else f"/homes/{agent_id}/files"
        try:
            response = await self.http.get(
                url, params={"path": path}, headers=self.run_headers(run_id, fence)
            )
        except httpx.TransportError:
            raise SupervisorError(503, "supervisor_unreachable") from None
        await self.checked(response)
        if response.headers.get("content-type", "").startswith("application/json"):
            return response.json()
        return response.content

    async def write(
        self,
        computer_id: str,
        path: str,
        data: bytes,
        *,
        run_id: str | None = None,
        fence: int | None = None,
    ) -> dict[str, Any]:
        return await self.call(
            "POST",
            f"/computers/{computer_id}/files",
            params={"path": path},
            content=data,
            headers=self.run_headers(run_id, fence),
        )

    async def stop(self, computer_id: str) -> None:
        await self.call("POST", f"/computers/{computer_id}/stop")

    async def destroy(self, computer_id: str) -> None:
        await self.call("DELETE", f"/computers/{computer_id}")

    @asynccontextmanager
    async def home_archive(self, agent_id: str) -> AsyncGenerator[AsyncIterator[bytes]]:
        """The agent's home as a gzip tar, streamed."""
        async with self.http.stream(
            "GET", f"/homes/{agent_id}/archive", timeout=httpx.Timeout(120.0, read=None)
        ) as response:
            await self.checked(response)
            yield response.aiter_bytes()

    async def restore_home(self, agent_id: str, archive: AsyncIterator[bytes]) -> None:
        await self.call(
            "PUT",
            f"/homes/{agent_id}/archive",
            content=archive,
            timeout=httpx.Timeout(120.0, write=None),
        )
