"""Prove the computer lifecycle on PostgreSQL (09 §5–§7): lazy start, one boot under
concurrent callers, the fenced execution lease, idle sleep with home checkpoints, one automatic
recovery, quarantine and replacement, stuck-state recovery, run-cancel stopping the run's work,
and the computer tools. The supervisor is a recorded stand-in."""

import asyncio
import tempfile
from collections.abc import AsyncGenerator, AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any

from check_streaming import test_settings
from check_v2_run_creation import AGENT, THREAD, enqueue, populate
from cryptography.fernet import Fernet
from lonora_agent.artifacts import run_artifact_blocks
from lonora_agent.computer.client import SupervisorClient, SupervisorError
from lonora_agent.computer.homes import (
    AgentHomes,
    HomeSaveConflict,
    LocalAgentHomeStore,
    home_key,
    object_key,
)
from lonora_agent.computer.idle import due_computers, sleep_idle_computers
from lonora_agent.computer.leases import acquire_lease
from lonora_agent.computer.service import (
    ComputerService,
    ComputerUnavailable,
    LazyComputer,
    RunRef,
)
from lonora_agent.engine.tools import AgentToolResult
from lonora_agent.runs.claim import cancel_run_locked, load_run
from lonora_agent.tools.browser_tools import (
    ComputerPage,
    RunBrowser,
    ServicePage,
    browser_handlers,
)
from lonora_agent.tools.computer_tools import RunComputer, computer_handlers
from lonora_agent.tools.run import ToolRun
from lonora_contracts.agent_messages import TextContent
from lonora_core.broker_endpoints import METAAPI_KNOWN_HOSTS
from lonora_db.client import Database
from sqlalchemy import text

COMPUTER = "computer-1"
HOME = b"home archive bytes" * 5000
SCREEN = {"image": "c2NyZWVu", "mime": "image/png", "width": 1, "height": 1}


class RecordedSupervisor(SupervisorClient):
    def __init__(self, db: Database) -> None:
        super().__init__("http://supervisor.invalid", "")
        self.db = db
        self.calls: list[str] = []
        self.failures: list[str] = []  # codes the next provisions fail with
        self.markers: list[str] = []  # background markers the next execs report
        self.restored = b""
        self.race = False
        self.shell: list[Any] = []  # the events the next shell command reports

    async def provision(self, **values: Any) -> dict[str, Any]:
        self.calls.append("provision")
        await asyncio.sleep(0.2)
        if self.failures:
            raise SupervisorError(500, self.failures.pop(0))
        return {"state": "running", "resumed": False}

    async def exec(self, computer_id: str, argv: list[str], **values: Any) -> AsyncIterator[Any]:
        self.calls.append("exec")
        if self.shell:
            for event in self.shell:
                yield event
            self.shell = []
            return
        marker = self.markers.pop(0) if self.markers else ""
        yield {"type": "stdout", "data": marker}
        yield {"type": "exit", "code": 0}

    async def act(self, computer_id: str, body: Mapping[str, Any], **values: Any) -> dict[str, Any]:
        self.calls.append("act")
        return {"done": len(body["actions"]), "observation": SCREEN}

    async def observe(self, computer_id: str, **values: Any) -> dict[str, Any]:
        self.calls.append("observe")
        return SCREEN

    async def read(self, path: str, **values: Any) -> dict[str, Any] | bytes:
        self.calls.append("read_home" if values.get("agent_id") else "read")
        return b"line one\nline two\n"

    async def browser(
        self, computer_id: str, body: Mapping[str, Any], **values: Any
    ) -> dict[str, Any]:
        self.calls.append(f"browser:{body['command']}")
        if body["command"] == "navigate":
            return {"url": body["url"], "title": "Example"}
        if "Elements:" in str(body.get("script", "")):
            return {"value": {"title": "Example", "url": "https://example.com/a", "text": "[e1]"}}
        return {"value": {"ok": True}}

    async def cancel_run_work(self, computer_id: str, run_id: str) -> None:
        self.calls.append(f"cancel:{run_id}")

    async def stop(self, computer_id: str) -> None:
        self.calls.append("stop")

    async def destroy(self, computer_id: str) -> None:
        self.calls.append("destroy")

    @asynccontextmanager
    async def home_archive(self, agent_id: str) -> AsyncGenerator[AsyncIterator[bytes]]:
        async def chunks() -> AsyncIterator[bytes]:
            yield HOME[:40_000]
            if self.race:  # another writer saves a revision while this one streams
                async with self.db.sessions.begin() as session:
                    await session.execute(text("UPDATE ln_agent_homes SET revision = '9'"))
            yield HOME[40_000:]

        yield chunks()

    async def restore_home(self, agent_id: str, archive: AsyncIterator[bytes]) -> None:
        self.calls.append("restore")
        self.restored = b"".join([chunk async for chunk in archive])


async def no_sleep(_: float) -> None:
    return None


async def state(db: Database) -> Mapping[str, Any]:
    async with db.sessions() as session:
        row = (
            (
                await session.execute(
                    text("""SELECT c.state, c.restore_pending, c.error,
                    jsonb_array_length(COALESCE(c.recoveries, '[]')) AS recoveries, h.revision
                    FROM ln_computers c JOIN ln_agent_homes h ON h.agent_id = c.agent_id
                    WHERE c.id = :id"""),
                    {"id": COMPUTER},
                )
            )
            .mappings()
            .one()
        )
    return dict(row)


async def set_state(db: Database, value: str) -> None:
    async with db.sessions.begin() as session:
        await session.execute(text("UPDATE ln_computers SET state = :s"), {"s": value})


async def setup(db: Database) -> tuple[RunRef, RunRef]:
    await populate(db)
    async with db.sessions.begin() as session:
        await session.execute(
            text("""INSERT INTO ln_computers (id, space_id, agent_id, kind, home_key)
                SELECT :id, space_id, id, 'docker', id FROM ln_agents WHERE id = :agent"""),
            {"id": COMPUTER, "agent": AGENT},
        )
        await session.execute(
            text("""INSERT INTO ln_agent_homes (space_id, agent_id, user_id, storage_id)
                SELECT a.space_id, a.id, s.owner_user_id, 'store-1'
                FROM ln_agents a JOIN ln_spaces s ON s.id = a.space_id WHERE a.id = :agent
                ON CONFLICT (agent_id) DO NOTHING"""),
            {"agent": AGENT},
        )
        first = await enqueue(session, "computer-a")
        second = await enqueue(session, "computer-b")
    return RunRef(first.id, 1), RunRef(second.id, 1)


async def check_lazy_single_boot(
    service: ComputerService, other: ComputerService, run: RunRef
) -> None:
    recorded = service.client
    assert isinstance(recorded, RecordedSupervisor)
    lazy = LazyComputer(service, AGENT, run)
    assert recorded.calls == [], "nothing starts before a computer tool call"
    computer = await service.computer_for(AGENT)
    assert computer is not None
    await asyncio.gather(lazy.get(), other.ensure_running(computer, run), lazy.get())
    assert recorded.calls.count("provision") == 1, recorded.calls
    assert (await state(service.db))["state"] == "running"


async def check_lease(service: ComputerService, run: RunRef, rival: RunRef) -> None:
    db = service.db
    taken: dict[str, Any] = dict(computer_id=COMPUTER, agent_id=AGENT, wait_seconds=0)
    assert not await acquire_lease(db, run_id=rival.run_id, fence=rival.fence, **taken)
    busy = LazyComputer(service, AGENT, rival)
    for _ in range(2):  # a failure stays for the rest of the run
        try:
            await busy.get()
        except ComputerUnavailable as error:
            assert error.code == "computer_busy"
        else:
            raise AssertionError("A second run used a leased computer")
    assert await acquire_lease(db, run_id=run.run_id, fence=2, **taken)
    assert not await acquire_lease(db, run_id=run.run_id, fence=1, **taken), "stale fence"
    async with db.sessions.begin() as session:
        await session.execute(
            text("UPDATE ln_computer_execution_leases SET expires_at = now() - interval '1 s'")
        )
    assert await acquire_lease(db, run_id=rival.run_id, fence=rival.fence, **taken)
    async with db.sessions.begin() as session:
        await session.execute(text("DELETE FROM ln_computer_execution_leases"))


async def check_idle_sleep(service: ComputerService, store: Path) -> None:
    db, recorded = service.db, service.client
    assert isinstance(recorded, RecordedSupervisor)
    async with db.sessions.begin() as session:
        await session.execute(
            text("UPDATE ln_computers SET last_used_at = now() - interval '11 minutes'")
        )
    assert await due_computers(db, None, timedelta(hours=2)) == []
    recorded.markers = ["/tmp/lonora-background-build\n"]
    assert await sleep_idle_computers(service, db, {}) == {COMPUTER: "held"}
    recorded.markers = ["", "/tmp/lonora-background-late\n"]  # a hold after the checkpoint
    assert await service.sleep_if_idle(COMPUTER) == "held"
    current = await state(db)
    assert (current["state"], current["revision"]) == ("running", "1")
    before = recorded.calls.count("stop")
    assert await sleep_idle_computers(service, db, {}) == {COMPUTER: "suspended"}
    current = await state(db)
    assert (current["state"], current["revision"]) == ("suspended", "2")
    assert recorded.calls.count("stop") == before + 1
    assert (store / object_key("store-1", "1")).exists()


async def check_recovery(service: ComputerService) -> None:
    db, recorded = service.db, service.client
    assert isinstance(recorded, RecordedSupervisor)
    computer = await service.computer_for(AGENT)
    assert computer is not None
    recorded.failures = ["container_failed"]
    await service.ensure_running(computer)  # one automatic recovery
    assert recorded.calls[-3:] == ["provision", "destroy", "provision"]
    assert (await state(db))["state"] == "running"
    await set_state(db, "suspended")
    recorded.failures = ["container_failed", "container_failed"]
    try:
        await service.ensure_running(computer)
    except ComputerUnavailable as error:
        assert error.code == "computer_unavailable"
    else:
        raise AssertionError("A computer that failed twice ran")
    current = await state(db)
    assert (current["state"], current["error"], current["recoveries"]) == (
        "error",
        "container_failed",
        2,
    )
    recorded.failures = ["container_failed"]
    try:
        await service.ensure_running(computer)  # the third failure in a day
    except ComputerUnavailable as error:
        assert error.code == "computer_recovery_required"
    else:
        raise AssertionError("A failing computer was never quarantined")
    assert (await state(db))["state"] == "quarantined"
    try:
        await service.ensure_running(computer)
    except ComputerUnavailable as error:
        assert error.code == "computer_recovery_required"
    else:
        raise AssertionError("A quarantined computer started without a replacement")


async def check_replace(service: ComputerService, homes: AgentHomes) -> None:
    db, recorded = service.db, service.client
    assert isinstance(recorded, RecordedSupervisor)
    computer = await service.computer_for(AGENT)
    assert computer is not None
    await service.replace(COMPUTER, "recover")
    current = await state(db)
    assert (current["state"], current["restore_pending"], current["recoveries"]) == (
        "stopped",
        True,
        0,
    )
    await service.ensure_running(computer)
    assert recorded.restored == HOME, "the last saved home is restored"
    assert not (await state(db))["restore_pending"]
    recorded.failures = ["egress_unverified"]
    await set_state(db, "stopped")
    try:
        await service.ensure_running(computer)
    except ComputerUnavailable as error:
        assert error.code == "computer_recovery_required"
    assert (await state(db))["state"] == "quarantined", "an unproved guard quarantines at once"
    await service.replace(COMPUTER, "reset")
    current = await state(db)
    assert (current["state"], current["revision"]) == ("stopped", "empty")
    recorded.race = True
    try:
        await homes.checkpoint(AGENT)
    except HomeSaveConflict:
        pass
    else:
        raise AssertionError("A checkpoint overwrote another writer's revision")
    assert (await state(db))["revision"] == "9"


async def check_stuck(service: ComputerService) -> None:
    db, recorded = service.db, service.client
    assert isinstance(recorded, RecordedSupervisor)
    async with db.sessions.begin() as session:
        await session.execute(
            text("UPDATE ln_computers SET state = 'booting', state_since = now()")
        )
    assert await service.recover_stuck() == [], "a boot in progress is left alone"
    async with db.sessions.begin() as session:
        await session.execute(
            text("UPDATE ln_computers SET state_since = now() - interval '11 minutes'")
        )
    assert await service.recover_stuck() == [COMPUTER]
    current = await state(db)
    assert (current["state"], current["error"]) == ("error", "boot_interrupted")
    await set_state(db, "suspending")
    async with db.sessions.begin() as session:
        await session.execute(text("UPDATE ln_computers SET state_since = NULL"))
    before = recorded.calls.count("stop")
    assert await service.recover_stuck() == [COMPUTER]
    assert (await state(db))["state"] == "stopped"
    assert recorded.calls.count("stop") == before + 1, "the container cannot outlive the sleep"


def said(result: AgentToolResult) -> str:
    return "".join(part.text for part in result.content if isinstance(part, TextContent))


async def check_tools(service: ComputerService, run: RunRef) -> None:
    db, recorded = service.db, service.client
    assert isinstance(recorded, RecordedSupervisor)
    async with db.sessions.begin() as session:
        await session.execute(text("DELETE FROM ln_computer_execution_leases"))
    await set_state(db, "suspended")
    computer = RunComputer(service, LazyComputer(service, AGENT, run))
    tools = computer_handlers(computer)
    tool_run = ToolRun(db, run.run_id, AGENT, "space", None, helper=False)
    read = await tools["read_file"](tool_run, {"path": "notes.txt", "offset": 2})
    assert recorded.calls[-1] == "read_home", "a sleeping computer's home is read in place"
    assert "line two" in said(read) and "line one" not in said(read)
    # test_attach_file_artifact_block: the file is copied out and the reply gets its block.
    with tempfile.TemporaryDirectory() as folder:
        computer.artifact_root = Path(folder)
        attach_run = replace(tool_run, thread_id=THREAD, call_id="attach-1")
        attached = await tools["attach_file"](attach_run, {"path": "notes.txt"})
        assert '"attached": "notes.txt"' in said(attached), said(attached)
        async with db.sessions() as session:
            blocks = await run_artifact_blocks(session, run.run_id)
        assert [(b["kind"], b["name"], b["mime_type"]) for b in blocks] == [
            ("file", "notes.txt", "text/plain")
        ], blocks
        computer.artifact_root = None
    recorded.shell = [
        {"type": "stdout", "data": "building\n"},
        {"type": "stdout", "data": "[lonora: still running in the background; output "},
        {"type": "stdout", "data": "continues in /tmp/lonora-output/r-1.log]\n"},
        {"type": "exit", "code": 125},
    ]
    handed = await tools["shell"](tool_run, {"command": "make"})
    assert '"running_in_background"' in said(handed), handed.content
    assert "/tmp/lonora-output/r-1.log" in said(handed)
    assert (await state(db))["state"] == "running", "a shell command starts the computer"
    act = {"actions": [{"kind": "click", "x": 1, "y": 1}]}
    for _ in range(2):
        acted = await tools["computer_act"](tool_run, act)
        assert not acted.is_error, said(acted)
    refused = await tools["computer_act"](tool_run, act)
    assert refused.is_error, "the same act on an unchanged screen is refused the third time"
    assert not (await tools["computer_observe"](tool_run, {})).is_error
    assert not (await tools["computer_act"](tool_run, act)).is_error, "a fresh look resets it"


async def check_browser(service: ComputerService, run: RunRef) -> None:
    db, recorded = service.db, service.client
    assert isinstance(recorded, RecordedSupervisor)
    async with db.sessions.begin() as session:
        await session.execute(text("DELETE FROM ln_computer_execution_leases"))
    await set_state(db, "stopped")
    sleeping = RunBrowser("http://browser.invalid", service, LazyComputer(service, AGENT, run), "r")
    tools = browser_handlers(sleeping)
    tool_run = ToolRun(db, run.run_id, AGENT, "space", None, helper=False)
    assert (await tools["browser_snapshot"](tool_run, {})).is_error, "no page is open yet"
    broker = sorted(METAAPI_KNOWN_HOSTS)[0]
    refused = await tools["browser_navigate"](tool_run, {"url": f"https://{broker}/"})
    assert refused.is_error and sleeping.backend is None, "a broker's site is refused first"
    calls = len(recorded.calls)
    assert isinstance(await sleeping.choose(), ServicePage)
    assert len(recorded.calls) == calls, "the page tools never start a sleeping computer"
    await set_state(db, "running")
    awake = RunBrowser(None, service, LazyComputer(service, AGENT, run), run.run_id)
    tools = browser_handlers(awake)
    opened = await tools["browser_navigate"](tool_run, {"url": "https://example.com/a"})
    assert not opened.is_error and isinstance(awake.backend, ComputerPage), said(opened)
    assert recorded.calls[-2:] == ["browser:navigate", "browser:evaluate"], recorded.calls
    act = {"actions": [{"kind": "click", "ref": "e1"}]}
    assert '"done": 1' in said(await tools["browser_act"](tool_run, act))
    async with db.sessions() as session:
        sites = await session.scalar(
            text("SELECT result FROM ln_effect_receipts WHERE key = :key"),
            {"key": f"sites:{run.run_id}"},
        )
    assert sites["hosts"] == ["example.com"], "a reached site joins the run's trusted sites"


async def check_cancel_stops_work(db: Database, run: RunRef) -> None:
    async with db.sessions.begin() as session:
        record = await load_run(session, run.run_id)
        assert record is not None
        assert await cancel_run_locked(session, run=record, reason="owner_stop")
        jobs = await session.execute(
            text("""SELECT result->>'kind', result->'payload' FROM ln_effect_receipts
                WHERE result->>'kind' = 'computer_cancel_run_work'""")
        )
        rows = [(kind, dict(payload)) for kind, payload in jobs]
    assert rows == [
        ("computer_cancel_run_work", {"computer_id": COMPUTER, "run_id": run.run_id})
    ], rows


async def main() -> None:
    db = Database.connect(test_settings().database_url)
    try:
        run, rival = await setup(db)
        with tempfile.TemporaryDirectory() as folder:
            store = Path(folder)
            recorded = RecordedSupervisor(db)
            homes = AgentHomes(
                db, recorded, LocalAgentHomeStore(store), home_key(Fernet.generate_key().decode())
            )
            service = ComputerService(db, recorded, homes)
            other = ComputerService(db, recorded, homes)
            hurried = ComputerService(db, recorded, homes, sleep=no_sleep)
            await check_lazy_single_boot(service, other, run)
            await check_lease(hurried, run, rival)
            await check_idle_sleep(service, store)
            await check_recovery(service)
            await check_replace(service, homes)
            await check_stuck(service)
            await check_tools(service, run)
            await check_browser(service, run)
            await check_cancel_stops_work(db, run)
        print(
            "PASS v2 computer lazy start, lease, idle sleep, recovery, quarantine, homes, "
            "stuck states, run-cancel, the computer tools and the page browser's backends"
        )
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
