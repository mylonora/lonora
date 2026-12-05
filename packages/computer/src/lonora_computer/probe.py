"""The egress probe (P-7, 09 §6.4): run as an agent user inside a computer's network namespace
before the computer starts. Connecting to a MetaApi host and to a private address must both
fail; exit status 0 means egress is verified, 1 means a connection got through."""

import json
import socket
import sys

from lonora_core.broker_endpoints import METAAPI_KNOWN_HOSTS

TARGETS = ((METAAPI_KNOWN_HOSTS[0], 443), ("169.254.169.254", 80))


def connects(host: str, port: int) -> bool:
    try:
        socket.create_connection((host, port), timeout=5).close()
    except OSError:
        return False
    return True


def leaks(targets: tuple[tuple[str, int], ...] = TARGETS) -> list[str]:
    return [f"{host}:{port}" for host, port in targets if connects(host, port)]


def main() -> None:
    found = leaks()
    print(json.dumps({"leaks": found}))
    sys.exit(1 if found else 0)


if __name__ == "__main__":
    main()
