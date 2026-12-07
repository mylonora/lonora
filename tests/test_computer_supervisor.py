"""The computer supervisor's rules (09 §6) against a recorded Docker, and the home seal.
The containers themselves are proved against a real Docker host in the deployment checks."""

import asyncio
import io
import json
import struct
import tarfile
import tempfile
from collections.abc import AsyncIterator, Mapping, Sequence
from pathlib import Path
from typing import Any

import httpx
import pytest
from cryptography.fernet import Fernet
from lonora_agent.computer.homes import HomeSealBroken, Sealer, home_key, unseal
from lonora_computer.docker_api import Docker, frames
from lonora_computer.spec import Limits, computer_name, guard_name
from lonora_computer.supervisor import (
    Refusal,
    Settings,
    Supervisor,
    archive_home,
    create_app,
    home_path,
    restore_home,
)

TOKEN = "test-token"
BODY = {"computer_id": "c1", "agent_id": "a1", "space_id": "s1"}


class RecordedDocker(Docker):
    """Containers as dicts; `probe` and `ready` are the exit codes of the guard's checks."""

    def __init__(self) -> None:
        self.containers: dict[str, dict[str, Any]] = {}
        self.created: list[str] = []
        self.probe, self.ready = 0, 0
        self.controls: list[list[str]] = []

    async def inspect(self, name: str) -> dict[str, Any] | None:
        return self.containers.get(name)

    async def image_id(self, image: str) -> str:
        return f"sha256:{image}"

    async def create(self, name: str, options: Mapping[str, object]) -> None:
        self.created.append(name)
        self.containers[name] = {
            "options": options,
            "Config": {"Labels": dict(options["Labels"])},  # type: ignore[arg-type]
            "State": {"Running": False},
        }

    async def start(self, name: str) -> None:
        self.containers[name]["State"]["Running"] = True

    async def stop(self, name: str) -> None:
        if name in self.containers:
            self.containers[name]["State"]["Running"] = False

    async def remove(self, name: str) -> None:
        self.containers.pop(name, None)

    async def running(self, labels: Mapping[str, str]) -> list[dict[str, Any]]:
        return [
            {"Labels": c["Config"]["Labels"]}
            for c in self.containers.values()
            if c["State"]["Running"]
            and all(c["Config"]["Labels"].get(k) == v for k, v in labels.items())
        ]

    async def ensure_network(self, name: str) -> None:
        return None

    async def exec(
        self,
        name: str,
        argv: Sequence[str],
        *,
        user: str,
        workdir: str | None = None,
        env: Sequence[str] = (),
    ) -> AsyncIterator[tuple[str, bytes]]:
        if argv[0].endswith("lonora-control"):
            self.controls.append(list(argv))
            yield "stdout", b'{"ok": true}'
            code = 0
        elif "--check" in argv:
            code = self.ready
        elif "lonora_computer.probe" in argv:
            code = self.probe
        else:
            yield "stdout", "é".encode()[:1]
            yield "stdout", "é".encode()[1:] + b" " + user.encode()
            code = 0
        yield "exit", str(code).encode()


async def no_sleep(_: float) -> None:
    return None


def supervisor(docker: RecordedDocker, homes: Path, **settings: Any) -> Supervisor:
    values: dict[str, Any] = dict(
        token=TOKEN, homes=homes, computer_image="computer", guard_image="guard"
    )
    return Supervisor(docker, Settings(**(values | settings)), environ={}, sleep=no_sleep)


async def call(
    sup: Supervisor,
    method: str,
    path: str,
    *,
    token: str = TOKEN,
    headers: Mapping[str, str] | None = None,
    **kwargs: Any,
) -> httpx.Response:
    transport = httpx.ASGITransport(app=create_app(sup))
    async with httpx.AsyncClient(transport=transport, base_url="http://supervisor") as client:
        return await client.request(
            method,
            path,
            headers={"Authorization": f"Bearer {token}", **(headers or {})},
            **kwargs,
        )


def test_supervisor_requires_its_token() -> None:
    with pytest.raises(SystemExit):
        Settings.from_env({})
    assert Settings.from_env({"LONORA_ENV": "dev"}).token == ""

    async def go() -> tuple[int, int]:
        with tempfile.TemporaryDirectory() as homes:
            sup = supervisor(RecordedDocker(), Path(homes))
            refused = await call(sup, "POST", "/computers", token="wrong", json=BODY)
            health = await call(sup, "GET", "/health", token="")
            return refused.status_code, health.status_code

    assert asyncio.run(go()) == (401, 200)


def test_computer_starts_locked_down_inside_a_probed_guard() -> None:
    async def go() -> RecordedDocker:
        docker = RecordedDocker()
        with tempfile.TemporaryDirectory() as homes:
            response = await call(supervisor(docker, Path(homes)), "POST", "/computers", json=BODY)
        assert response.status_code == 200, response.text
        return docker

    docker = asyncio.run(go())
    assert docker.created == [guard_name("c1"), computer_name("c1")]
    options = docker.containers[computer_name("c1")]["options"]
    host = options["HostConfig"]
    assert options["User"] == "1000:1000"
    assert host["CapDrop"] == ["ALL"] and "CapAdd" not in host
    assert host["SecurityOpt"] == ["no-new-privileges"]
    assert host["Memory"] == host["MemorySwap"] == Limits().memory
    assert host["NetworkMode"] == f"container:{guard_name('c1')}"
    assert docker.containers[guard_name("c1")]["options"]["HostConfig"]["CapAdd"] == [
        "NET_ADMIN",
        "NET_BIND_SERVICE",
    ]


@pytest.mark.parametrize("failing", ["probe", "ready"])
def test_computer_never_starts_when_the_guard_is_unproved(failing: str) -> None:
    async def go() -> tuple[httpx.Response, RecordedDocker]:
        docker = RecordedDocker()
        setattr(docker, failing, 1)
        with tempfile.TemporaryDirectory() as homes:
            response = await call(supervisor(docker, Path(homes)), "POST", "/computers", json=BODY)
        return response, docker

    response, docker = asyncio.run(go())
    assert (response.status_code, response.json()) == (503, {"error": "egress_unverified"})
    assert computer_name("c1") not in docker.containers
    assert not docker.containers[guard_name("c1")]["State"]["Running"]


def test_stopped_computer_resumes_only_while_its_spec_matches() -> None:
    async def go() -> tuple[list[str], list[str]]:
        docker = RecordedDocker()
        with tempfile.TemporaryDirectory() as homes:
            first = supervisor(docker, Path(homes))
            await call(first, "POST", "/computers", json=BODY)
            await docker.stop(computer_name("c1"))
            resumed = await call(first, "POST", "/computers", json=BODY)
            assert resumed.json() == {"state": "running", "resumed": True}
            kept = list(docker.created)
            smaller = supervisor(docker, Path(homes), limits=Limits(memory=2**30))
            await call(smaller, "POST", "/computers", json=BODY)
        return kept, docker.created

    kept, after = asyncio.run(go())
    assert kept == [guard_name("c1"), computer_name("c1")]
    assert after == [*kept, computer_name("c1")]


def test_space_limit_refuses_another_agents_computer() -> None:
    async def go() -> int:
        docker = RecordedDocker()
        with tempfile.TemporaryDirectory() as homes:
            sup = supervisor(docker, Path(homes), space_limit=1)
            await call(sup, "POST", "/computers", json=BODY)
            again = await call(sup, "POST", "/computers", json=BODY)
            assert again.status_code == 200
            other = {"computer_id": "c2", "agent_id": "a2", "space_id": "s1"}
            return (await call(sup, "POST", "/computers", json=other)).status_code

    assert asyncio.run(go()) == 429


def test_exec_streams_events_for_the_holder_only() -> None:
    async def go() -> tuple[int, list[dict[str, Any]], int]:
        docker = RecordedDocker()
        with tempfile.TemporaryDirectory() as homes:
            sup = supervisor(docker, Path(homes))
            command = {"argv": ["true"]}
            not_running = await call(sup, "POST", "/computers/c1/exec", json=command)
            holder = {"x-lonora-run-id": "r1", "x-lonora-fence": "2"}
            await call(sup, "POST", "/computers", json=BODY, headers=holder)
            ran = await call(sup, "POST", "/computers/c1/exec", json=command, headers=holder)
            stale = {"x-lonora-run-id": "r1", "x-lonora-fence": "1"}
            fenced = await call(sup, "POST", "/computers/c1/exec", json=command, headers=stale)
        events = [json.loads(line) for line in ran.text.splitlines()]
        return not_running.status_code, events, fenced.status_code

    not_running, events, fenced = asyncio.run(go())
    assert not_running == 409
    assert events == [{"type": "stdout", "data": "é 1000:1000"}, {"type": "exit", "code": 0}]
    assert fenced == 409


def test_paths_stay_inside_the_home() -> None:
    assert home_path("notes/a.txt") == "/home/lonora/notes/a.txt"
    assert home_path("/home/lonora") == "/home/lonora"
    for escape in ("../etc/passwd", "/etc/passwd", "/home/lonora/../root", "/home/lonoraX"):
        with pytest.raises(Refusal):
            home_path(escape)


def test_exec_stream_frames() -> None:
    buffer = bytearray(struct.pack("!BxxxI", 1, 2) + b"hi" + struct.pack("!BxxxI", 2, 3) + b"er")
    assert frames(buffer) == [("stdout", b"hi")]
    buffer.extend(b"r")
    assert frames(buffer) == [("stderr", b"err")] and not buffer


def test_home_archive_skips_caches_and_restores() -> None:
    with tempfile.TemporaryDirectory() as folder:
        home = Path(folder, "a1")
        (home / "work").mkdir(parents=True)
        (home / "work" / "notes.txt").write_text("keep")
        (home / ".cache").mkdir()
        (home / ".cache" / "CACHEDIR.TAG").write_text("Signature: 8a477f597d28d172789f06886806bc55")
        (home / ".cache" / "big").write_text("drop")
        archive = Path(folder, "home.tgz")
        with archive.open("wb") as out:
            archive_home(home, out)
        with tarfile.open(archive) as tar:
            assert sorted(tar.getnames()) == ["work", "work/notes.txt"]
        (home / "work" / "notes.txt").write_text("changed")
        restore_home(archive, home)
        assert (home / "work" / "notes.txt").read_text() == "keep"
        assert not (home / ".cache").exists()


def sealed(key: bytes, data: bytes) -> bytes:
    out = io.BytesIO()
    sealer = Sealer(key, "store", "1", out)
    sealer.feed(data)
    sealer.close()
    return out.getvalue()


def test_home_seal_round_trips_and_refuses_tampering() -> None:
    key = home_key(Fernet.generate_key().decode())
    data = bytes(range(256)) * 600  # three segments
    box = sealed(key, data)
    assert b"".join(unseal(key, "store", "1", io.BytesIO(box))) == data
    tampered = bytearray(box)
    tampered[-1] ^= 1
    broken = [
        bytes(tampered),
        box[:-20],  # truncated last segment
        box[: len(box) // 2],  # missing the last segment
        box + b"x",  # trailing bytes
    ]
    for each in broken:
        with pytest.raises(HomeSealBroken):
            b"".join(unseal(key, "store", "1", io.BytesIO(each)))
    with pytest.raises(HomeSealBroken):  # a revision's seal never opens another revision
        b"".join(unseal(key, "store", "2", io.BytesIO(box)))


def test_sleeping_home_is_read_on_the_host_inside_the_home_only() -> None:
    async def go() -> list[tuple[int, Any]]:
        docker = RecordedDocker()
        with tempfile.TemporaryDirectory() as homes:
            sup = supervisor(docker, Path(homes))
            home = sup.home_dir("a1")
            (home / "notes").mkdir(parents=True)
            (home / "notes" / "a.txt").write_text("saved")
            (home / "out").symlink_to("/etc")
            results: list[tuple[int, Any]] = []
            for path in ("/home/lonora/notes", "notes/a.txt", "out/passwd"):
                answer = await call(sup, "GET", "/homes/a1/files", params={"path": path})
                json_body = answer.headers["content-type"] == "application/json"
                results.append((answer.status_code, answer.json() if json_body else answer.text))
            await call(sup, "POST", "/computers", json=BODY)
            running = await call(sup, "GET", "/homes/a1/files", params={"path": "notes"})
            results.append((running.status_code, running.json()))
        return results

    listing, file, escape, running = asyncio.run(go())
    assert listing == (
        200,
        {"entries": [{"name": "a.txt", "type": "file", "size": 5}], "truncated": False},
    )
    assert file == (200, "saved")
    assert escape[0] == 400 and "path_outside_home" in json.dumps(escape[1])
    assert running[0] == 409, "a running computer's home is read through the computer"


def test_browser_uploads_only_from_inside_the_home() -> None:
    async def go() -> tuple[int, int, list[list[str]]]:
        docker = RecordedDocker()
        with tempfile.TemporaryDirectory() as homes:
            sup = supervisor(docker, Path(homes))
            await call(sup, "POST", "/computers", json=BODY)
            upload = {"command": "upload", "ref": "e3"}
            escape = await call(
                sup, "POST", "/computers/c1/browser", json=upload | {"path": "../etc/passwd"}
            )
            sent = await call(
                sup, "POST", "/computers/c1/browser", json=upload | {"path": "files/a.pdf"}
            )
        return escape.status_code, sent.status_code, docker.controls

    escape, sent, controls = asyncio.run(go())
    assert escape == 400 and sent == 200
    assert len(controls) == 1 and controls[0][1] == "browser"
    assert json.loads(controls[0][2])["path"] == "/home/lonora/files/a.pdf"
