"""Where a broker event wakes an agent under the v2 engine (10 §10.4).

The producers (closed-trade wakes, external account activity) keep running in the trading
package, which cannot reach the agent runtime. Under the v2 engine the Worker installs a
sink that turns each event into a ``broker_event`` run in the agent's chat; without one
the producers keep their v1 wakes.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True)
class BrokerEvent:
    kind: Literal["position_closed", "external_activity"]
    agent_id: str
    account_id: str
    # One run per key: the producer's own idempotency key for the event.
    key: str
    facts: dict[str, Any]


BrokerEventSink = Callable[[AsyncSession, BrokerEvent], Awaitable[None]]
_sinks: list[BrokerEventSink | None] = [None]


def install_broker_event_sink(sink: BrokerEventSink | None) -> None:
    _sinks[0] = sink


def broker_event_sink() -> BrokerEventSink | None:
    return _sinks[0]
