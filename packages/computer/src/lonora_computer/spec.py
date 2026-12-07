# Derived from Rakazo (Apache-2.0): infra/sandboxes/supervisor/src/computer-spec.ts
"""The Docker create options of a computer and of its network guard sidecar (09 §6.4).

The computer runs as uid 1000 with every capability dropped, no new privileges, swap off and
fixed resource limits, and has no network of its own: it joins the namespace of its guard,
which installs the egress rules (egress.py) before the computer exists.
"""

import hashlib
import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass

HOME = "/home/lonora"
USER = "1000:1000"
# The computer image's entrypoint: a virtual display and window manager (infra/computer).
DESKTOP = "/opt/lonora/bin/lonora-desktop"
NETWORK = "lonora-computers"
MANAGED = "lonora.managed"
ROLE = "lonora.role"
COMPUTER_ID = "lonora.computerId"
AGENT_ID = "lonora.agentId"
SPACE_ID = "lonora.spaceId"
FINGERPRINT = "lonora.spec"
_SIZE = re.compile(r"^(\d+)([kmg]?)$")
_UNITS = {"": 1, "k": 2**10, "m": 2**20, "g": 2**30}
# The guard settings a sidecar inherits from the supervisor's own environment.
GUARD_ENV = (
    "LONORA_DOMAIN",
    "LONORA_WORKSPACE_BLOCKED_DOMAINS",
    "LONORA_WORKSPACE_BLOCKED_ADDRESSES",
    "LONORA_WORKSPACE_HOST_ADDRESSES",
)


def size_bytes(value: str) -> int:
    match = _SIZE.match(value.strip().lower())
    if match is None:
        raise ValueError("computer_size_invalid")
    return int(match[1]) * _UNITS[match[2]]


@dataclass(frozen=True)
class Limits:
    memory: int = 2 * 2**30
    cpus: float = 2.0
    pids: int = 2048

    @classmethod
    def from_env(cls, environ: Mapping[str, str] = os.environ) -> "Limits":
        return cls(
            memory=size_bytes(environ.get("LONORA_COMPUTER_MEMORY", "2g")),
            cpus=float(environ.get("LONORA_COMPUTER_CPUS", "2")),
            pids=int(environ.get("LONORA_COMPUTER_PIDS", "2048")),
        )


@dataclass(frozen=True)
class Computer:
    computer_id: str
    agent_id: str
    space_id: str
    tz: str = "UTC"
    lang: str = "en_US.UTF-8"


def computer_name(computer_id: str) -> str:
    return f"lonora-computer-{computer_id}"


def guard_name(computer_id: str) -> str:
    return f"lonora-netguard-{computer_id}"


def labels(computer: Computer, role: str) -> dict[str, str]:
    return {
        MANAGED: "1",
        ROLE: role,
        COMPUTER_ID: computer.computer_id,
        AGENT_ID: computer.agent_id,
        SPACE_ID: computer.space_id,
    }


def computer_options(
    computer: Computer, *, image: str, home_dir: str, limits: Limits
) -> dict[str, object]:
    return {
        "Image": image,
        "User": USER,
        "WorkingDir": HOME,
        "Entrypoint": [DESKTOP],
        "Env": [
            "DISPLAY=:1",
            f"HOME={HOME}",
            "PIP_USER=1",
            f"TZ={computer.tz}",
            f"LANG={computer.lang}",
        ],
        "Labels": labels(computer, "computer"),
        "HostConfig": {
            "Init": True,
            "CapDrop": ["ALL"],
            "SecurityOpt": ["no-new-privileges"],
            "ShmSize": 256 * 2**20,
            "Memory": limits.memory,
            "MemorySwap": limits.memory,
            "NanoCpus": int(limits.cpus * 10**9),
            "PidsLimit": limits.pids,
            "Binds": [f"{home_dir}:{HOME}"],
            "NetworkMode": f"container:{guard_name(computer.computer_id)}",
        },
    }


def guard_options(
    computer: Computer, *, image: str, environ: Mapping[str, str] = os.environ
) -> dict[str, object]:
    return {
        "Image": image,
        "User": "0:0",
        "Entrypoint": ["python", "-m", "lonora_computer.netguard"],
        "Env": [f"{name}={environ[name]}" for name in GUARD_ENV if environ.get(name)],
        "Labels": labels(computer, "netguard"),
        "HostConfig": {
            "Init": True,
            "CapDrop": ["ALL"],
            "CapAdd": ["NET_ADMIN", "NET_BIND_SERVICE"],
            "SecurityOpt": ["no-new-privileges"],
            "Memory": 192 * 2**20,
            "NanoCpus": 5 * 10**8,
            "NetworkMode": NETWORK,
        },
    }


def fingerprint(options: Mapping[str, object], image_id: str) -> str:
    """What must match for a stopped computer to be resumed rather than replaced: the image
    digest, the mounts, the network mode, the limits and the locale."""
    kept: dict[str, object] = {
        "image": image_id,
        "env": options["Env"],
        "host": options["HostConfig"],
    }
    return hashlib.sha256(json.dumps(kept, sort_keys=True).encode()).hexdigest()
