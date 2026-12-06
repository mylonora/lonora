"""One broker-host policy for every server-side outbound path (09 §10.4, P-7).

Only the trading door reaches a broker; web reads, the browser service, MCP servers and
secret cards never do. Matching is by domain suffix, as in the computers' network guard.
"""

from lonora_core.broker_endpoints import BROKER_DOMAINS, OTHER_VENUE_DOMAINS, under
from lonora_core.user_error import LonoraError

DENIED_DOMAINS = (*BROKER_DOMAINS, *OTHER_VENUE_DOMAINS)


def broker_host_denied(host: str) -> bool:
    """True for a broker or trading-venue host, in any letter case, with or without a
    trailing dot, written in Unicode or in its IDNA form."""
    name = host.strip().lower().rstrip(".")
    try:
        name = name.encode("idna").decode("ascii")
    except UnicodeError:
        pass
    return any(under(name, domain) for domain in DENIED_DOMAINS)


def refuse_broker_host(host: str) -> None:
    if broker_host_denied(host):
        raise LonoraError("egress_broker_denied", 403)
