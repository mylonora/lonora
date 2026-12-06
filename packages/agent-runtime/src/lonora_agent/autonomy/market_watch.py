"""Market watches as routines (08 §4.3, 10 §10.3): stored on `ln_routines`, evaluated by the
market worker without the model, and fired as a routine run with untrusted framing."""

import asyncio
import json
import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, cast

from lonora_adapters.brokers.base import BrokerManager
from lonora_bus.event_store import append_event
from lonora_contracts.market import Candle, Quote
from lonora_contracts.market_health import HealthSnapshot
from lonora_contracts.market_watch import Watch
from lonora_core.user_error import LonoraError
from lonora_db.client import Database
from lonora_market.watch_health import watch_health_state
from lonora_market.watchers import (
    WATCH_OBSERVATION_TIMEOUT_SECONDS,
    RoutineWatch,
    SecretReader,
    WatchSkipped,
    evaluate_observation,
    fired_state,
    observe_watch,
)
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.engine import Row
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.billing.hold import current_billing_hold
from ..prompts.market_prompt import market_watch_note
from ..runs.service import create_run, start_after_commit
from .schedule import ScheduleError

log = logging.getLogger(__name__)
MARKET_WATCH_BATCH = 200
# Fields the routine carries instead of the watch (08 §4.3).
CARRIED_BY_ROUTINE = frozenset({"prompt", "enabled", "expires_at", "dedupe_key"})
UNSUPPORTED_KINDS = frozenset({"telegram_channel"})
# A check that raised unexpectedly waits this long before the next attempt.
FAILED_CHECK_BACKOFF = timedelta(seconds=60)
_FIELDS = """id, owner_id, agent_id, thread_id, title, prompt, watch, watch_state, ends_at,
    created_by_user_id, active"""


def market_watch_nonce(receipt_id: str) -> str:
    return f"market-watch:{receipt_id}"


def parse_market(market: Any, prompt: str) -> dict[str, Any]:
    """The market object as stored, validated by the kept contract; its error codes pass
    through unchanged (`watch_symbol_required`, ...)."""
    if not isinstance(market, dict):
        raise ScheduleError("watch_market_required")
    fields = {
        key: value
        for key, value in cast(dict[str, Any], market).items()
        if key not in CARRIED_BY_ROUTINE
    }
    if "interval_seconds" in fields and "everyMinutes" in fields:
        raise ScheduleError("market_watch_interval_in_spec")
    if fields.get("kind") in UNSUPPORTED_KINDS:
        raise ScheduleError("market_watch_kind_unsupported")
    try:
        watch = Watch.model_validate({**fields, "prompt": prompt})
    except ValidationError as error:
        message = str(error.errors()[0]["msg"])
        raise ScheduleError(message.removeprefix("Value error, ")) from None
    return watch.model_dump(mode="json", exclude=set(CARRIED_BY_ROUTINE), exclude_none=True)


def describe_market_watch(market: dict[str, Any]) -> str:
    kind = market.get("kind", "price")
    subject = market.get("symbol") or market.get("metric") or kind
    if kind == "dynamic":
        return f"{subject} dynamic"
    return f"{subject} {market.get('condition', 'changed')} {market.get('level', 0)}"


def _config(routine: Row[Any]) -> Watch:
    return Watch.model_validate(
        {**routine.watch["market"], "prompt": routine.prompt, "expires_at": routine.ends_at}
    )


def _public(
    routine: Row[Any],
    config: Watch,
    state: dict[str, Any],
    observation: str,
    previous: Decimal | None,
    current: Decimal,
    metadata: dict[str, Any],
    now: datetime,
) -> dict[str, Any]:
    public = {
        "watch_id": routine.id,
        "symbol": config.symbol,
        "observation": observation,
        "previous_value": str(previous) if previous is not None else None,
        "current_value": str(current),
        "condition": config.condition,
        "level": str(config.level),
        "lifecycle": state.get("lifecycle"),
        "observed_at": now.isoformat(),
    }
    if metadata.get("events"):
        public["events"] = metadata["events"]
    return public


async def fire_market_watch(
    session: AsyncSession, routine: Row[Any], receipt_id: str, observation: dict[str, Any]
) -> str | None:
    """Start the watch's routine run once per receipt; the run id, or None when this
    receipt already fired or a pristine tick of the routine is still waiting."""
    # Imported here: wake imports the routine tools, which import this module.
    from .wake import coalesced, routine_thread_id

    nonce = market_watch_nonce(receipt_id)
    thread_id = await routine_thread_id(session, routine)
    if thread_id is None or await coalesced(session, routine.id, nonce):
        return None
    run = await create_run(
        session,
        thread_id=thread_id,
        agent_id=routine.agent_id,
        user_id=routine.created_by_user_id,
        trigger="routine",
        prompt=routine.prompt
        + market_watch_note(
            describe_market_watch(routine.watch["market"]),
            json.dumps(observation, default=str, ensure_ascii=False),
        ),
        source_message_id=None,
        client_nonce=nonce,
        routine_id=routine.id,
        wake_at=None,
    )
    await append_event(
        session,
        thread_id=thread_id,
        agent_id=routine.agent_id,
        run_id=run.id,
        kind="routine.fired",
        payload={"routine_id": routine.id},
    )
    return run.id


async def _locked(session: AsyncSession, routine_id: str) -> Row[Any] | None:
    return (
        await session.execute(
            text(f"""SELECT {_FIELDS} FROM ln_routines WHERE id = :id AND active
                AND kind = 'watch' AND watch ->> 'kind' = 'market' FOR UPDATE"""),
            {"id": routine_id},
        )
    ).one_or_none()


async def _store(session: AsyncSession, routine_id: str, state: dict[str, Any]) -> None:
    await session.execute(
        text("UPDATE ln_routines SET watch_state = CAST(:state AS jsonb) WHERE id = :id"),
        {"id": routine_id, "state": json.dumps(state, default=str)},
    )


async def check_market_watch(
    db: Database,
    brokers: BrokerManager,
    routine: Row[Any],
    price_update: Quote | None,
    candle_update: Candle | None,
    *,
    read_secret: SecretReader | None = None,
) -> int:
    config = _config(routine)
    now = datetime.now(UTC)
    stored: dict[str, Any] = routine.watch_state or {}
    polled = price_update is None and candle_update is None
    if stored.get("lifecycle") == "expired" or (routine.ends_at and routine.ends_at <= now):
        return 0  # The reconciler ends a routine past its end.
    if polled and stored.get("next_check") and datetime.fromisoformat(stored["next_check"]) > now:
        return 0
    subject = RoutineWatch(routine.id, routine.owner_id, routine.agent_id, stored)
    try:
        async with asyncio.timeout(WATCH_OBSERVATION_TIMEOUT_SECONDS):
            current, observation, metadata = await observe_watch(
                db,
                brokers,
                subject,
                config,
                now,
                price_update,
                candle_update,
                read_secret=read_secret,
                bind=False,
            )
    except WatchSkipped:
        return 0
    except (LonoraError, TimeoutError) as error:
        code = error.code if isinstance(error, LonoraError) else "watch_observation_timeout"
        health = HealthSnapshot(
            state="stale" if "stale" in code else "unavailable",
            reason_code=code,
            observed_at=now,
            account_id=config.account_id,
            symbol=config.symbol or None,
            timeframe=config.timeframe if config.kind == "indicator" else None,
            resource="watch",
            last_good_at=stored.get("health", {}).get("last_good_at"),
        )
        async with db.sessions.begin() as session:
            locked = await _locked(session, routine.id)
            if locked is not None:
                state, _ = watch_health_state(
                    locked.watch_state or {},
                    health,
                    next_check=now + timedelta(seconds=config.interval_seconds),
                )
                await _store(session, routine.id, state)
        return 0
    now = datetime.now(UTC)
    run_id: str | None = None
    async with db.sessions() as session:
        async with session.begin():
            locked = await _locked(session, routine.id)
            if locked is None:
                return 0
            evaluation = evaluate_observation(
                locked.id,
                config,
                locked.watch_state or {},
                current,
                observation,
                metadata,
                now,
                polled=polled,
            )
            if evaluation is None:
                return 0
            state = evaluation.state
            hold = await current_billing_hold(session) if evaluation.fire else None
            if hold is not None:
                # Imported here: hold imports the routine tools, which import this module.
                from .hold import record_hold_skip
                from .wake import routine_thread_id

                # Suppressed, not consumed: no cooldown, seen events or receipt are written.
                if thread_id := await routine_thread_id(session, locked):
                    await record_hold_skip(session, locked, thread_id, now, hold)
            elif evaluation.fire:
                public = _public(
                    locked,
                    config,
                    state,
                    observation,
                    evaluation.previous,
                    current,
                    metadata,
                    now,
                )
                run_id = await fire_market_watch(session, locked, evaluation.receipt_id, public)
                if run_id is not None:
                    state = fired_state(config, state, metadata, now)
                    await session.execute(
                        text("UPDATE ln_routines SET last_run_at = now() WHERE id = :id"),
                        {"id": locked.id},
                    )
            await _store(session, locked.id, state)
        if run_id is not None:
            await start_after_commit(session, run_id)
    return int(run_id is not None)


async def check_market_watches(
    db: Database,
    brokers: BrokerManager,
    *,
    price_update: Quote | None = None,
    candle_update: Candle | None = None,
    connection_id: str | None = None,
    owner_id: str | None = None,
    read_secret: SecretReader | None = None,
) -> int:
    """The market worker's v2 pass (08 §4.3): due market-watch routines, or those a
    streamed quote or candle matches; each is checked on its own."""
    kinds: list[str] = []
    if price_update is not None:
        kinds = ["price", "dynamic"]
    elif candle_update is not None:
        kinds = ["indicator", "dynamic"]
    streamed = price_update or candle_update
    async with db.sessions() as session:
        routines = (
            await session.execute(
                text(f"""SELECT {_FIELDS.replace("id,", "r.id,", 1)} FROM ln_routines r
                    JOIN ln_agents a ON a.id = r.agent_id AND a.archived_at IS NULL
                    WHERE r.active AND r.kind = 'watch' AND r.watch ->> 'kind' = 'market'
                      AND (CAST(:owner AS varchar) IS NULL OR r.owner_id = :owner)
                      AND (CAST(:streamed AS boolean)
                           OR r.watch_state ->> 'next_check' IS NULL
                           OR (r.watch_state ->> 'next_check')::timestamptz <= now())
                      AND (NOT CAST(:streamed AS boolean) OR (
                           r.watch -> 'market' ->> 'kind' = ANY(:kinds)
                           AND r.watch -> 'market' ->> 'account_id' = :connection
                           AND r.watch -> 'market' ->> 'symbol' = :symbol
                           AND (CAST(:timeframe AS varchar) IS NULL
                                OR r.watch -> 'market' ->> 'timeframe' = :timeframe)))
                    ORDER BY r.watch_state ->> 'next_check' NULLS FIRST, r.id
                    LIMIT :limit"""),
                {
                    "owner": owner_id,
                    "streamed": streamed is not None,
                    "kinds": kinds,
                    "connection": connection_id,
                    "symbol": streamed.symbol if streamed else None,
                    "timeframe": candle_update.timeframe if candle_update else None,
                    "limit": MARKET_WATCH_BATCH,
                },
            )
        ).all()
    fired = 0
    for routine in routines:
        try:
            fired += await check_market_watch(
                db, brokers, routine, price_update, candle_update, read_secret=read_secret
            )
        except Exception:  # noqa: BLE001 - one watch's failure never stops the others
            log.exception("market_watch_check_failed routine_id=%s", routine.id)
            async with db.sessions.begin() as session:
                await session.execute(
                    text("""UPDATE ln_routines SET watch_state = jsonb_set(
                            coalesce(watch_state, '{}'::jsonb), '{next_check}', to_jsonb(:at))
                        WHERE id = :id"""),
                    {
                        "id": routine.id,
                        "at": (datetime.now(UTC) + FAILED_CHECK_BACKOFF).isoformat(),
                    },
                )
    return fired


async def merge_market_watches(session: AsyncSession) -> int:
    """Cut-over import (08 §4.4, 9.3): live v1 market watches become watch routines with the
    same id and state, so the cooldown carries over. Idempotent. Cancelled, paused, expired
    and telegram channel watches, and Task-held watches that are no longer live, stay
    behind; past 50 live routines an agent's watches with the latest next check come over
    inactive (08#10)."""
    result = await session.execute(
        text("""INSERT INTO ln_routines (id, owner_id, space_id, agent_id, thread_id, prompt,
                title, timezone, enabled, next_run_at, skipped_occurrences, kind, watch,
                watch_state, in_chat, active, ends_at, next_wake_at, created_by,
                created_by_user_id, notify)
            SELECT w.id, w.owner_id, a.space_id, w.agent_id, NULL, w.payload::jsonb ->> 'prompt',
                left(coalesce(w.payload::jsonb ->> 'dedupe_key',
                    concat_ws(' ', w.payload::jsonb ->> 'symbol',
                        w.payload::jsonb ->> 'condition', w.payload::jsonb ->> 'level')), 160),
                'UTC', false, now(), 0, 'watch',
                jsonb_build_object('kind', 'market', 'market', w.payload::jsonb
                    - 'prompt' - 'enabled' - 'expires_at' - 'dedupe_key'),
                (w.state::jsonb - 'task_run_id'), false,
                coalesce((w.payload::jsonb ->> 'enabled')::boolean, true) AND NOT a.paused
                    AND row_number() OVER (PARTITION BY w.agent_id
                        ORDER BY w.state::jsonb ->> 'next_check' NULLS FIRST, w.id)
                      + (SELECT count(*) FROM ln_routines o
                         WHERE o.agent_id = w.agent_id AND o.active) <= 50,
                (w.payload::jsonb ->> 'expires_at')::timestamptz, NULL, 'agent',
                (SELECT m.user_id FROM ln_space_members m
                 WHERE m.space_id = a.space_id AND m.role = 'owner' LIMIT 1), true
            FROM ln_market_watches w JOIN ln_agents a ON a.id = w.agent_id
            WHERE a.space_id IS NOT NULL
              AND coalesce(w.payload::jsonb ->> 'kind', 'price') <> 'telegram_channel'
              AND coalesce(w.state::jsonb ->> 'lifecycle', '') <> 'expired'
              AND coalesce(w.state::jsonb ->> 'code', '') NOT IN ('watch_cancelled',
                  'watch_paused', 'task_terminal')
              AND (w.state::jsonb ->> 'task_run_id' IS NULL OR (
                  coalesce((w.payload::jsonb ->> 'enabled')::boolean, true)
                  AND coalesce((w.payload::jsonb ->> 'expires_at')::timestamptz > now(), true)))
            ON CONFLICT (id) DO NOTHING""")
    )
    return result.rowcount or 0  # type: ignore[attr-defined]
