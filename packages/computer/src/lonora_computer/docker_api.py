"""The few Docker Engine API calls the supervisor makes, over the local Docker socket."""

import json
import struct
from collections.abc import AsyncIterator, Mapping, Sequence
from typing import Any

import httpx

API = "http://docker/v1.43"
STREAMS = {1: "stdout", 2: "stderr"}


class DockerError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(f"docker {status}: {message}")
        self.status = status


def frames(buffer: bytearray) -> list[tuple[str, bytes]]:
    """Take every complete frame of a multiplexed exec stream off the front of `buffer`."""
    found: list[tuple[str, bytes]] = []
    while len(buffer) >= 8:
        kind, size = buffer[0], struct.unpack("!I", buffer[4:8])[0]
        if len(buffer) < 8 + size:
            break
        found.append((STREAMS.get(kind, "stdout"), bytes(buffer[8 : 8 + size])))
        del buffer[: 8 + size]
    return found


class Docker:
    def __init__(
        self,
        socket: str = "/var/run/docker.sock",
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.http = httpx.AsyncClient(
            base_url=API,
            transport=transport or httpx.AsyncHTTPTransport(uds=socket),
            timeout=httpx.Timeout(60.0, read=None),
        )

    async def close(self) -> None:
        await self.http.aclose()

    async def call(
        self,
        method: str,
        path: str,
        *,
        body: object = None,
        params: Mapping[str, str] | None = None,
        content: bytes | None = None,
        missing_ok: bool = False,
    ) -> Any:
        response = await self.http.request(
            method,
            path,
            json=body if content is None else None,
            content=content,
            params=params,
            headers={"Content-Type": "application/x-tar"} if content is not None else None,
        )
        if response.status_code == 404 and missing_ok:
            return None
        if response.status_code == 304:  # already started or stopped
            return None
        if response.status_code >= 400:
            raise DockerError(response.status_code, response.text[:300])
        return response.json() if response.content else None

    async def inspect(self, name: str) -> dict[str, Any] | None:
        return await self.call("GET", f"/containers/{name}/json", missing_ok=True)

    async def image_id(self, image: str) -> str:
        return (await self.call("GET", f"/images/{image}/json"))["Id"]

    async def create(self, name: str, options: Mapping[str, object]) -> None:
        await self.call("POST", "/containers/create", body=options, params={"name": name})

    async def start(self, name: str) -> None:
        await self.call("POST", f"/containers/{name}/start")

    async def stop(self, name: str) -> None:
        await self.call("POST", f"/containers/{name}/stop", params={"t": "10"}, missing_ok=True)

    async def remove(self, name: str) -> None:
        await self.call(
            "DELETE", f"/containers/{name}", params={"force": "true", "v": "true"}, missing_ok=True
        )

    async def running(self, labels: Mapping[str, str]) -> list[dict[str, Any]]:
        wanted = [f"{key}={value}" for key, value in labels.items()]
        return await self.call(
            "GET", "/containers/json", params={"filters": json.dumps({"label": wanted})}
        )

    async def ensure_network(self, name: str) -> None:
        if await self.call("GET", f"/networks/{name}", missing_ok=True) is None:
            await self.call(
                "POST",
                "/networks/create",
                body={
                    "Name": name,
                    "Driver": "bridge",
                    "Options": {"com.docker.network.bridge.enable_icc": "false"},
                    "Labels": {"lonora.managed": "1"},
                },
            )

    async def put_archive(self, name: str, path: str, tar: bytes) -> None:
        await self.call("PUT", f"/containers/{name}/archive", params={"path": path}, content=tar)

    async def exec(
        self,
        name: str,
        argv: Sequence[str],
        *,
        user: str,
        workdir: str | None = None,
        env: Sequence[str] = (),
    ) -> AsyncIterator[tuple[str, bytes]]:
        """Run `argv` in a running container: yields (stream, bytes) and finally
        ("exit", <code as decimal bytes>)."""
        created = await self.call(
            "POST",
            f"/containers/{name}/exec",
            body={
                "Cmd": list(argv),
                "User": user,
                "WorkingDir": workdir or "",
                "Env": list(env),
                "AttachStdout": True,
                "AttachStderr": True,
            },
        )
        buffer = bytearray()
        async with self.http.stream(
            "POST", f"/exec/{created['Id']}/start", json={"Detach": False, "Tty": False}
        ) as response:
            if response.status_code >= 400:
                raise DockerError(response.status_code, (await response.aread())[:300].decode())
            async for chunk in response.aiter_bytes():
                buffer.extend(chunk)
                for frame in frames(buffer):
                    yield frame
        code = (await self.call("GET", f"/exec/{created['Id']}/json"))["ExitCode"]
        yield "exit", str(code).encode()

    async def run(self, name: str, argv: Sequence[str], *, user: str) -> tuple[int, bytes]:
        """Run `argv` to completion: its exit code and its standard output."""
        out = bytearray()
        code = -1
        async for kind, data in self.exec(name, argv, user=user):
            if kind == "stdout":
                out.extend(data)
            elif kind == "exit":
                code = int(data)
        return code, bytes(out)
