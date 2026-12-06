"""Prove an agent's computer on a real Docker host (P-7, 09 §6): it runs as the unprivileged
user with every capability dropped, shares only its guard's network, cannot reach private
addresses, the metadata service or a broker, shows a desktop it can observe and act on, and
hands a long command to the background, where run-cancel stops it.

Needs Docker and the images in LONORA_COMPUTER_IMAGE and LONORA_NETGUARD_IMAGE."""

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

from lonora_computer.docker_api import Docker
from lonora_computer.spec import computer_name
from lonora_computer.supervisor import ExecBody, ProvisionBody, Settings, Supervisor
from lonora_core.broker_endpoints import METAAPI_KNOWN_HOSTS

COMPUTER = "docker-check"
LAUNCH = "/opt/lonora/bin/lonora-background-launch"
REFUSED = ("169.254.169.254", "10.0.0.1", "172.17.0.1", "192.168.0.1")


async def run(sup: Supervisor, name: str, argv: list[str], timeout_ms: int = 30_000) -> str:
    out = ""
    async for line in sup.exec(name, ExecBody(argv=argv, timeout_ms=timeout_ms)):
        event = json.loads(line)
        if event["type"] in ("stdout", "stderr"):
            out += event["data"]
        elif event["type"] == "exit":
            out += f"\nexit={event['code']}"
    return out


async def connects(sup: Supervisor, name: str, host: str) -> bool:
    probe = f"import socket; socket.create_connection(('{host}', 443), timeout=3)"
    return (await run(sup, name, ["python3", "-c", probe])).endswith("exit=0")


async def check(sup: Supervisor, docker: Docker) -> None:
    holder = ("run-1", 1)
    body = ProvisionBody(
        computer_id=COMPUTER, agent_id="agent-1", space_id="space-1", tz="UTC", lang="C.UTF-8"
    )
    await sup.provision(body, holder)
    name = await sup.require_running(COMPUTER)
    inspected = await docker.inspect(name)
    assert inspected is not None
    host = inspected["HostConfig"]
    assert host["CapDrop"] == ["ALL"] and "no-new-privileges" in host["SecurityOpt"], host
    assert host["NetworkMode"].startswith("container:"), host["NetworkMode"]
    assert "uid=1000" in await run(sup, name, ["id"])
    for address in REFUSED:
        assert not await connects(sup, name, address), f"{address} was reachable"
    lookup = f"import socket; socket.getaddrinfo('{sorted(METAAPI_KNOWN_HOSTS)[0]}', 443)"
    assert not (await run(sup, name, ["python3", "-c", lookup])).endswith("exit=0"), "broker"

    seen = await sup.control(name, ["observe"])
    assert seen.get("image") and seen.get("width") == 1280, {k: seen.get(k) for k in seen}
    acted = await sup.control(
        name, ["act", json.dumps({"actions": [{"kind": "move", "x": 10, "y": 10}]})]
    )
    assert acted.get("done") == 1, acted

    long = [LAUNCH, "run-1", "call-1", "2", "echo started; sleep 300"]
    handed = await run(sup, name, long)
    assert handed.endswith("exit=125") and "still running" in handed, handed
    assert "sleep 300" in await run(sup, name, ["ps", "-eo", "args"])
    await sup.cancel_run_work(name, "run-1")
    await asyncio.sleep(1)
    assert "sleep 300" not in await run(sup, name, ["ps", "-eo", "args"]), "cancel left it"


async def main() -> None:
    computer = os.environ.get("LONORA_COMPUTER_IMAGE", "")
    guard = os.environ.get("LONORA_NETGUARD_IMAGE", "")
    if not (computer and guard):
        sys.exit("Set LONORA_COMPUTER_IMAGE and LONORA_NETGUARD_IMAGE")
    docker = Docker()
    with tempfile.TemporaryDirectory() as homes:
        settings = Settings(
            token="check", homes=Path(homes), computer_image=computer, guard_image=guard
        )
        sup = Supervisor(docker, settings, environ={})
        try:
            await check(sup, docker)
        finally:
            await sup.destroy(COMPUTER)
            assert await docker.inspect(computer_name(COMPUTER)) is None
    print("PASS computer on real Docker: locked down, guarded egress, desktop, background work")


if __name__ == "__main__":
    asyncio.run(main())
