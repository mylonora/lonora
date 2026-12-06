"""Persist meaningful watch health changes in the existing transactional event stream."""

from datetime import datetime
from typing import Any

from lonora_contracts.market_health import HealthSnapshot
from lonora_db.events import emit
from lonora_db.schema import MarketWatchRow
from sqlalchemy.ext.asyncio import AsyncSession


def watch_health_state(
    state: dict[str, Any], health: HealthSnapshot, *, next_check: datetime
) -> tuple[dict[str, Any], str | None]:
    """The watch state with this health measurement, and the event a meaningful change
    calls for (``watch.resumed_health`` or ``watch.suspended_health``), if any."""
    previous = state.get("health", {})
    updated = {
        **state,
        "health": health.model_dump(mode="json"),
        "evaluation_status": "active" if health.healthy else "suspended_health",
        "next_check": next_check.isoformat(),
    }
    if health.healthy:
        updated.pop("code", None)
    else:
        updated["code"] = health.reason_code
    # Refresh measurements but emit only a meaningful health-state/reason change.
    # Initial healthy observations are routine telemetry, not user notifications.
    changed = (previous.get("state"), previous.get("reason_code")) != (
        health.state,
        health.reason_code,
    )
    if changed and (previous or not health.healthy):
        return updated, "watch.resumed_health" if health.healthy else "watch.suspended_health"
    return updated, None


def record_watch_health(
    session: AsyncSession,
    row: MarketWatchRow,
    health: HealthSnapshot,
    *,
    next_check: datetime,
) -> dict[str, Any]:
    state, event = watch_health_state(row.state, health, next_check=next_check)
    if event is not None:
        emit(
            session,
            row.owner_id,
            event,
            agent_id=row.agent_id,
            thread_id=row.thread_id,
            payload={"watch_id": row.id, "health": health.model_dump(mode="json")},
        )
    return state
