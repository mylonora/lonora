# Derived from Rakazo (Apache-2.0): infra/sandboxes/supervisor/src/routes.ts
"""The computer supervisor (09 §6): the one Lonora process with the Docker socket.

`python -m lonora_computer.supervisor` serves 127.0.0.1:7091. Every route but /health needs
the bearer token. Provisioning first starts the computer's network guard, waits until it is
ready and runs the egress probe from inside its namespace; only when nothing got through is
the computer started in that namespace. Run-scoped calls carry the run and its lease fence;
the supervisor accepts them only from the run and fence that last provisioned the computer.
"""

import asyncio
import codecs
import hmac
import io
import json
import logging
import os
import re
import secrets
import shutil
import tarfile
import tempfile
from collections import defaultdict
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import IO, Literal, cast

import uvicorn
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from .docker_api import Docker
from .spec import (
    AGENT_ID,
    FINGERPRINT,
    HOME,
    MANAGED,
    NETWORK,
    ROLE,
    SPACE_ID,
    USER,
    Computer,
    Limits,
    computer_name,
    computer_options,
    fingerprint,
    guard_name,
    guard_options,
)

FILE_LIMIT = 50 * 2**20
LIST_LIMIT = 500
READY_SECONDS = 30
CHUNK = 64 * 2**10
CACHE_TAG = "CACHEDIR.TAG"
ACTION_LIMIT = 24
CONTROL = "/opt/lonora/bin/lonora-control"
CANCEL_RUN_WORK = "/opt/lonora/bin/lonora-background-cancel"
# Inside the computer: refuse a path whose links lead out of the home (exit 3).
INSIDE_HOME = (
    'p=$(realpath -m -- "$1") || exit 3; '
    'case "$p" in /home/lonora|/home/lonora/*) ;; *) exit 3;; esac; '
)
OUTSIDE_HOME = 3
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
log = logging.getLogger("lonora.computer.supervisor")
Holder = tuple[str, int]


class Refusal(Exception):
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status, self.code = status, code


def checked_id(value: str) -> str:
    if not _ID.match(value):
        raise Refusal(400, "id_invalid")
    return value


def home_path(value: str) -> str:
    """An absolute path inside the computer's home; `..` and other roots are refused."""
    path = PurePosixPath(os.path.normpath(value if value.startswith("/") else f"{HOME}/{value}"))
    if path != PurePosixPath(HOME) and PurePosixPath(HOME) not in path.parents:
        raise Refusal(400, "path_outside_home")
    return str(path)


@dataclass(frozen=True)
class Settings:
    token: str
    homes: Path
    computer_image: str
    guard_image: str
    space_limit: int = 10
    limits: Limits = field(default_factory=Limits)

    @classmethod
    def from_env(cls, environ: Mapping[str, str] = os.environ) -> "Settings":
        token = environ.get("LONORA_COMPUTER_SUPERVISOR_TOKEN", "")
        if not token and environ.get("LONORA_ENV") != "dev":
            raise SystemExit("computer_supervisor_token_required")
        image = environ.get("LONORA_IMAGE", "ghcr.io/mylonora/lonora:main")
        return cls(
            token=token,
            homes=Path(environ.get("LONORA_COMPUTER_HOMES", "/data/homes")),
            computer_image=environ.get(
                "LONORA_COMPUTER_IMAGE", "ghcr.io/mylonora/lonora-computer:main"
            ),
            guard_image=environ.get("LONORA_NETGUARD_IMAGE", image),
            space_limit=int(environ.get("LONORA_COMPUTER_SPACE_LIMIT", "10")),
            limits=Limits.from_env(environ),
        )


class ProvisionBody(BaseModel):
    computer_id: str
    agent_id: str
    space_id: str
    tz: str = Field("UTC", pattern=r"^[A-Za-z0-9_+/-]{1,64}$")
    lang: str = Field("en_US.UTF-8", pattern=r"^[A-Za-z0-9_.@-]{1,32}$")


class ActionsBody(BaseModel):
    actions: list[dict[str, object]] = Field(
        default_factory=list[dict[str, object]], max_length=ACTION_LIMIT
    )
    observe: bool = True
    settle_ms: int = Field(300, ge=0, le=5000)


class BrowserBody(BaseModel):
    command: Literal["navigate", "evaluate", "upload"]
    url: str | None = Field(None, max_length=2048)
    ref: str | None = Field(None, max_length=20)
    path: str | None = Field(None, max_length=4096)
    script: str | None = Field(None, max_length=20_000)
    arg: object = None


class CancelBody(BaseModel):
    run_id: str


class ExecBody(BaseModel):
    argv: list[str] = Field(min_length=1)
    cwd: str = HOME
    env: dict[str, str] = Field(default_factory=dict[str, str])
    timeout_ms: int = Field(300_000, ge=1, le=3_600_000)


def ndjson(value: Mapping[str, object]) -> bytes:
    return (json.dumps(value) + "\n").encode()


def archive_home(home: Path, out: IO[bytes]) -> None:
    """Tar the home into `out`, skipping directories tagged with CACHEDIR.TAG. Links are
    stored as links, never followed."""
    with tarfile.open(fileobj=out, mode="w|gz") as tar:
        for root, dirs, files in os.walk(home):
            dirs[:] = [d for d in dirs if not (Path(root, d) / CACHE_TAG).exists()]
            for name in sorted(dirs + files):
                path = Path(root, name)
                tar.add(path, arcname=str(path.relative_to(home)), recursive=False)


def restore_home(archive: Path, home: Path) -> None:
    """Replace the home with the archive's contents, owned by the computer user."""
    fresh = home.with_name(f".restore-{home.name}-{secrets.token_hex(4)}")
    fresh.mkdir(parents=True)
    with tarfile.open(archive, mode="r:*") as tar:
        tar.extractall(fresh, filter="data")
    own(fresh, recursive=True)
    old = home.with_name(f".old-{home.name}-{secrets.token_hex(4)}")
    if home.exists():
        home.rename(old)
    fresh.rename(home)
    shutil.rmtree(old, ignore_errors=True)


def own(path: Path, *, recursive: bool = False) -> None:
    if os.geteuid() != 0:
        return  # a development supervisor runs as its user and owns what it makes
    os.chown(path, 1000, 1000)
    if recursive:
        for root, dirs, files in os.walk(path):
            for name in dirs + files:
                os.lchown(Path(root, name), 1000, 1000)


class Supervisor:
    def __init__(
        self,
        docker: Docker,
        settings: Settings,
        environ: Mapping[str, str] = os.environ,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ):
        self.docker, self.settings, self.environ, self.sleep = docker, settings, environ, sleep
        self.locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self.holders: dict[str, Holder] = {}

    def home_dir(self, agent_id: str) -> Path:
        home = self.settings.homes / checked_id(agent_id)
        if not home.exists():
            home.mkdir(parents=True)
            own(home)
        return home

    def fenced(self, computer_id: str, holder: Holder | None) -> None:
        """A run-scoped call from anyone but the run and fence that last provisioned is
        stale. After a supervisor restart the first caller is adopted."""
        if holder is not None and self.holders.setdefault(computer_id, holder) != holder:
            raise Refusal(409, "lease_fenced")

    async def require_running(self, computer_id: str) -> str:
        name = computer_name(checked_id(computer_id))
        current = await self.docker.inspect(name)
        if current is None or not current["State"]["Running"]:
            raise Refusal(409, "not_running")
        return name

    async def provision(self, body: ProvisionBody, holder: Holder | None) -> dict[str, object]:
        computer = Computer(
            checked_id(body.computer_id),
            checked_id(body.agent_id),
            checked_id(body.space_id),
            body.tz,
            body.lang,
        )
        async with self.locks[computer.computer_id]:
            result = await self._provision(computer)
            if holder is not None:
                self.holders[computer.computer_id] = holder
            return result

    async def _provision(self, computer: Computer) -> dict[str, object]:
        name = computer_name(computer.computer_id)
        options = computer_options(
            computer,
            image=self.settings.computer_image,
            home_dir=str(self.home_dir(computer.agent_id)),
            limits=self.settings.limits,
        )
        wanted = fingerprint(options, await self.docker.image_id(self.settings.computer_image))
        current = await self.docker.inspect(name)
        matches = current is not None and current["Config"]["Labels"].get(FINGERPRINT) == wanted
        if matches and current is not None and current["State"]["Running"]:
            return {"state": "running", "resumed": True}
        await self.check_space(computer)
        if await self.start_guard(computer):
            matches = False  # the guard is new, so the computer must join its namespace again
        if not matches:
            await self.docker.remove(name)
            labels = options["Labels"]
            assert isinstance(labels, dict)
            labels[FINGERPRINT] = wanted
            await self.docker.create(name, options)
        await self.docker.start(name)
        return {"state": "running", "resumed": matches}

    async def check_space(self, computer: Computer) -> None:
        running = await self.docker.running(
            {MANAGED: "1", ROLE: "computer", SPACE_ID: computer.space_id}
        )
        others = [c for c in running if c["Labels"].get(AGENT_ID) != computer.agent_id]
        if len(others) >= self.settings.space_limit:
            raise Refusal(429, "space_limit")

    async def start_guard(self, computer: Computer) -> bool:
        """Start the guard, wait until its rules are in, then probe. True when the guard was
        created anew."""
        name = guard_name(computer.computer_id)
        options = guard_options(computer, image=self.settings.guard_image, environ=self.environ)
        wanted = fingerprint(options, await self.docker.image_id(self.settings.guard_image))
        current = await self.docker.inspect(name)
        created = current is None or current["Config"]["Labels"].get(FINGERPRINT) != wanted
        if created:
            await self.docker.remove(computer_name(computer.computer_id))
            await self.docker.remove(name)
            await self.docker.ensure_network(NETWORK)
            labels = options["Labels"]
            assert isinstance(labels, dict)
            labels[FINGERPRINT] = wanted
            await self.docker.create(name, options)
        await self.docker.start(name)
        if not await self.guard_ready(name) or not await self.egress_verified(name):
            await self.docker.stop(computer_name(computer.computer_id))
            await self.docker.stop(name)
            raise Refusal(503, "egress_unverified")
        return created

    async def guard_ready(self, name: str) -> bool:
        check = ["python", "-m", "lonora_computer.netguard", "--check"]
        for _ in range(int(READY_SECONDS / 0.5)):
            code, _ = await self.docker.run(name, check, user="0:0")
            if code == 0:
                return True
            await self.sleep(0.5)
        return False

    async def egress_verified(self, name: str) -> bool:
        code, out = await self.docker.run(
            name, ["python", "-m", "lonora_computer.probe"], user=USER
        )
        if code != 0:
            # An operator alert: the guard let a connection through (P-7).
            log.error("computer_egress_probe_failed guard=%s result=%s", name, out[:200])
        return code == 0

    async def exec(self, name: str, body: ExecBody) -> AsyncIterator[bytes]:
        seconds = f"{body.timeout_ms / 1000:.3f}"
        argv = ["timeout", "-k", "5", seconds, *body.argv]
        env = [f"{key}={value}" for key, value in body.env.items()]
        decoders = {
            s: codecs.getincrementaldecoder("utf-8")("replace") for s in ("stdout", "stderr")
        }
        async for kind, data in self.docker.exec(
            name, argv, user=USER, workdir=home_path(body.cwd), env=env
        ):
            if kind == "exit":
                yield ndjson({"type": "exit", "code": int(data)})
            elif text := decoders[kind].decode(data):
                yield ndjson({"type": kind, "data": text})

    async def read(self, name: str, path: str) -> Response:
        script = INSIDE_HOME + (
            'if [ -d "$1" ]; then printf D; find "$1" -mindepth 1 -maxdepth 1 '
            "-printf '%y\\t%s\\t%f\\n' | head -n $2; "
            'else printf F; head -c $3 -- "$1"; fi'
        )
        code, out = await self.docker.run(
            name,
            ["sh", "-c", script, "sh", path, str(LIST_LIMIT + 1), str(FILE_LIMIT + 1)],
            user=USER,
        )
        if code == OUTSIDE_HOME:
            raise Refusal(400, "path_outside_home")
        if code != 0 or not out:
            raise Refusal(404, "file_not_found")
        return listing_or_file(out[:1] == b"D", out[1:])

    async def write(self, name: str, path: str, data: bytes) -> dict[str, object]:
        if len(data) > FILE_LIMIT:
            raise Refusal(413, "file_too_large")
        staged = f"/tmp/lonora-upload-{secrets.token_hex(16)}"
        await self.docker.put_archive(name, "/tmp", tar_with(staged[5:], data))
        # Moved by the computer user, so the home's own links and permissions apply.
        move = INSIDE_HOME.replace("$1", "$2") + (
            'mkdir -p -- "$(dirname -- "$2")" && mv -fT -- "$1" "$2" || { rm -f -- "$1"; exit 1; }'
        )
        code, _ = await self.docker.run(name, ["sh", "-c", move, "sh", staged, path], user=USER)
        if code == OUTSIDE_HOME:
            await self.docker.run(name, ["rm", "-f", "--", staged], user=USER)
            raise Refusal(400, "path_outside_home")
        if code != 0:
            raise Refusal(400, "file_write_failed")
        return {"path": path, "size": len(data)}

    async def control(self, name: str, argv: list[str]) -> dict[str, object]:
        """Run the desktop controls in the computer (infra/computer/bin/lonora-control)."""
        code, out = await self.docker.run(name, [CONTROL, *argv], user=USER)
        try:
            result: object = json.loads(out)
        except ValueError:
            result = None
        if code != 0 or not isinstance(result, dict):
            raise Refusal(502, "control_failed")
        return cast(dict[str, object], result)

    async def cancel_run_work(self, name: str, run_id: str) -> None:
        await self.docker.run(name, [CANCEL_RUN_WORK, checked_id(run_id)], user=USER)

    async def home_file(self, agent_id: str, path: str) -> Response:
        """Read a sleeping computer's home from the host, without starting it."""
        running = await self.docker.running(
            {MANAGED: "1", ROLE: "computer", AGENT_ID: checked_id(agent_id)}
        )
        if running:
            raise Refusal(409, "computer_running")
        home = self.home_dir(agent_id)
        return listing_or_file(*await asyncio.to_thread(read_home, home, path))

    async def stop(self, computer_id: str) -> None:
        async with self.locks[checked_id(computer_id)]:
            await self.docker.stop(computer_name(computer_id))
            await self.docker.stop(guard_name(computer_id))

    async def destroy(self, computer_id: str) -> None:
        async with self.locks[checked_id(computer_id)]:
            await self.docker.remove(computer_name(computer_id))
            await self.docker.remove(guard_name(computer_id))
            self.holders.pop(computer_id, None)

    async def home_archive(self, agent_id: str) -> Iterator[bytes]:
        home = self.home_dir(agent_id)
        spool = tempfile.TemporaryFile()
        await asyncio.to_thread(archive_home, home, spool)
        spool.seek(0)

        def chunks() -> Iterator[bytes]:
            with spool:
                while chunk := spool.read(CHUNK):
                    yield chunk

        return chunks()

    async def restore(self, agent_id: str, request: Request) -> None:
        running = await self.docker.running(
            {MANAGED: "1", ROLE: "computer", AGENT_ID: checked_id(agent_id)}
        )
        if running:
            raise Refusal(409, "computer_running")
        with tempfile.NamedTemporaryFile() as spool:
            async for chunk in request.stream():
                spool.write(chunk)
            spool.flush()
            await asyncio.to_thread(restore_home, Path(spool.name), self.home_dir(agent_id))


def read_home(home: Path, path: str) -> tuple[bool, bytes]:
    """A directory listing (True) or a file's bytes from a home on the host. Links that lead
    out of the home are refused."""
    home = home.resolve()
    target = Path(os.path.realpath(home / PurePosixPath(path).relative_to(HOME)))
    if target != home and home not in target.parents:
        raise Refusal(400, "path_outside_home")
    if target.is_dir():
        rows: list[str] = []
        with os.scandir(target) as entries:
            for entry in sorted(entries, key=lambda e: e.name)[: LIST_LIMIT + 1]:
                kind = "d" if entry.is_dir(follow_symlinks=False) else "f"
                rows.append(f"{kind}\t{entry.stat(follow_symlinks=False).st_size}\t{entry.name}")
        return True, "\n".join(rows).encode()
    if not target.is_file():
        raise Refusal(404, "file_not_found")
    if target.stat().st_size > FILE_LIMIT:
        raise Refusal(413, "file_too_large")
    return False, target.read_bytes()


def listing_or_file(directory: bool, out: bytes) -> Response:
    if directory:
        rows = [line.split("\t", 2) for line in out.decode(errors="replace").splitlines()]
        entries = [
            {"name": n, "type": "directory" if k == "d" else "file", "size": int(s)}
            for k, s, n in rows[:LIST_LIMIT]
        ]
        return JSONResponse({"entries": entries, "truncated": len(rows) > LIST_LIMIT})
    if len(out) > FILE_LIMIT:
        raise Refusal(413, "file_too_large")
    return Response(out, media_type="application/octet-stream")


def tar_with(name: str, data: bytes) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as tar:
        info = tarfile.TarInfo(name)
        info.size, info.uid, info.gid, info.mode = len(data), 1000, 1000, 0o644
        tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def holder_of(request: Request) -> Holder | None:
    run, fence = request.headers.get("x-lonora-run-id"), request.headers.get("x-lonora-fence")
    if not run or not fence:
        return None
    try:
        return run, int(fence)
    except ValueError:
        raise Refusal(400, "fence_invalid") from None


def create_app(supervisor: Supervisor) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    token = supervisor.settings.token

    @app.middleware("http")
    async def authorize(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if request.url.path != "/health" and token:
            given = request.headers.get("authorization", "")
            if not hmac.compare_digest(given.encode(), f"Bearer {token}".encode()):
                return JSONResponse({"error": "unauthorized"}, status_code=401)
        return await call_next(request)

    @app.exception_handler(Refusal)
    async def refused(_: Request, refusal: Refusal) -> JSONResponse:
        return JSONResponse({"error": refusal.code}, status_code=refusal.status)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/computers")
    async def provision(body: ProvisionBody, request: Request) -> dict[str, object]:
        return await supervisor.provision(body, holder_of(request))

    @app.post("/computers/{computer_id}/exec")
    async def run(computer_id: str, body: ExecBody, request: Request) -> StreamingResponse:
        supervisor.fenced(computer_id, holder_of(request))
        name = await supervisor.require_running(computer_id)
        home_path(body.cwd)
        return StreamingResponse(supervisor.exec(name, body), media_type="application/x-ndjson")

    @app.get("/computers/{computer_id}/files")
    async def read(computer_id: str, path: str, request: Request) -> Response:
        supervisor.fenced(computer_id, holder_of(request))
        name = await supervisor.require_running(computer_id)
        return await supervisor.read(name, home_path(path))

    @app.post("/computers/{computer_id}/files")
    async def write(computer_id: str, path: str, request: Request) -> dict[str, object]:
        supervisor.fenced(computer_id, holder_of(request))
        name = await supervisor.require_running(computer_id)
        data = bytearray()
        async for chunk in request.stream():
            data.extend(chunk)
            if len(data) > FILE_LIMIT:
                raise Refusal(413, "file_too_large")
        return await supervisor.write(name, home_path(path), bytes(data))

    @app.post("/computers/{computer_id}/observe")
    async def observe(computer_id: str, request: Request) -> dict[str, object]:
        supervisor.fenced(computer_id, holder_of(request))
        name = await supervisor.require_running(computer_id)
        return await supervisor.control(name, ["observe"])

    @app.post("/computers/{computer_id}/actions")
    async def actions(computer_id: str, body: ActionsBody, request: Request) -> dict[str, object]:
        supervisor.fenced(computer_id, holder_of(request))
        name = await supervisor.require_running(computer_id)
        return await supervisor.control(name, ["act", body.model_dump_json()])

    @app.post("/computers/{computer_id}/browser")
    async def browser(computer_id: str, body: BrowserBody, request: Request) -> dict[str, object]:
        supervisor.fenced(computer_id, holder_of(request))
        name = await supervisor.require_running(computer_id)
        if body.path is not None:
            body.path = home_path(body.path)
        return await supervisor.control(name, ["browser", body.model_dump_json()])

    @app.post("/computers/{computer_id}/cancel-run-work")
    async def cancel_run_work(computer_id: str, body: CancelBody) -> dict[str, str]:
        name = await supervisor.require_running(computer_id)
        await supervisor.cancel_run_work(name, body.run_id)
        return {"state": "cancelled"}

    @app.get("/homes/{agent_id}/files")
    async def home_file(agent_id: str, path: str) -> Response:
        return await supervisor.home_file(agent_id, home_path(path))

    @app.post("/computers/{computer_id}/stop")
    async def stop(computer_id: str) -> dict[str, str]:
        await supervisor.stop(computer_id)
        return {"state": "stopped"}

    @app.delete("/computers/{computer_id}")
    async def destroy(computer_id: str) -> dict[str, str]:
        await supervisor.destroy(computer_id)
        return {"state": "destroyed"}

    @app.get("/homes/{agent_id}/archive")
    async def home(agent_id: str) -> StreamingResponse:
        chunks = await supervisor.home_archive(agent_id)
        return StreamingResponse(chunks, media_type="application/gzip")

    @app.put("/homes/{agent_id}/archive")
    async def restore(agent_id: str, request: Request) -> dict[str, str]:
        await supervisor.restore(agent_id, request)
        return {"state": "restored"}

    return app


def main() -> None:
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    settings = Settings.from_env()
    supervisor = Supervisor(Docker(), settings)
    uvicorn.run(
        create_app(supervisor),
        host=os.environ.get("LONORA_COMPUTER_SUPERVISOR_HOST", "127.0.0.1"),
        port=int(os.environ.get("LONORA_COMPUTER_SUPERVISOR_PORT", "7091")),
    )


if __name__ == "__main__":
    main()
