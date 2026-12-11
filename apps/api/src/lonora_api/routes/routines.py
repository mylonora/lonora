import json
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from lonora_agent.autonomy.market_watch import describe_market_watch, parse_market
from lonora_agent.autonomy.routines import active_routine_conflict
from lonora_agent.autonomy.schedule import ScheduleError
from lonora_auth.identity import OwnerIdentity
from lonora_automation.delivery import routine_history
from lonora_automation.service import RoutineService
from lonora_bus.v2_events import publish_change
from lonora_contracts.domain import Contract, new_id
from lonora_contracts.routines import RoutineCreate, RoutineUpdate
from lonora_core.user_error import LonoraError
from lonora_db.agent_binding import assert_payload_binding
from lonora_db.broker_sessions import BrokerSessionRepository
from lonora_db.routines import owned_routine, routine_data
from lonora_db.schema import RoutineRow
from lonora_db.threads import conversation_thread
from lonora_db.transactions import owned_agent
from pydantic import AwareDatetime, Field, ValidationError
from sqlalchemy import select, text
from sqlalchemy.engine import RowMapping
from sqlalchemy.ext.asyncio import AsyncSession

from ..middleware.auth import require_owner, runtime

router = APIRouter(prefix="/routines")


class MarketWatchCreate(Contract):
    prompt: str = Field(min_length=1, max_length=8000)
    market: dict[str, Any]
    ends_at: AwareDatetime | None = None


class MarketWatchChanges(Contract):
    enabled: bool | None = None
    ends_at: AwareDatetime | None = None


class MarketWatchUpdate(Contract):
    market_watch: MarketWatchChanges


_WATCH_FIELDS = "id, agent_id, thread_id, title, prompt, active, ends_at, watch, watch_state"
_MARKET_WATCH = "kind = 'watch' AND watch ->> 'kind' = 'market'"


async def _create_market_watch(
    session: AsyncSession, owner_id: str, agent_id: str, body: MarketWatchCreate
) -> dict[str, Any]:
    if body.ends_at is not None and body.ends_at <= datetime.now(UTC):
        raise LonoraError("watch_expired", 409)
    agent = await owned_agent(session, owner_id, agent_id)
    try:
        market = parse_market(body.market, body.prompt)
    except ScheduleError as error:
        raise LonoraError(str(error), 422) from None
    assert_payload_binding(agent, market)
    if account := market.get("account_id"):
        await BrokerSessionRepository().get(session, owner_id, account)
    thread = await conversation_thread(session, owner_id, agent_id)
    space = await session.scalar(
        text("""SELECT coalesce(a.space_id, s.id) FROM ln_agents a
            LEFT JOIN ln_spaces s ON s.owner_user_id = a.owner_id AND s.kind = 'personal'
            WHERE a.id = :id AND a.archived_at IS NULL ORDER BY s.created_at LIMIT 1"""),
        {"id": agent_id},
    )
    if space is None:
        raise LonoraError("space_not_found", 404)
    # A direct chat created through the compatibility API may still need its v2 scope.
    await session.execute(
        text("UPDATE ln_agents SET space_id = :space WHERE id = :id AND space_id IS NULL"),
        {"space": space, "id": agent_id},
    )
    await session.execute(
        text("""UPDATE ln_threads SET space_id = :space, kind = 'chat'
            WHERE id = :id AND (space_id IS NULL OR kind IS NULL)"""),
        {"space": space, "id": thread.id},
    )
    title = describe_market_watch(market)[:160]
    if await active_routine_conflict(session, agent_id, None, title):
        raise LonoraError("watch_already_scheduled", 409)
    row = (
        (
            await session.execute(
                text(f"""INSERT INTO ln_routines (id, owner_id, space_id, agent_id, prompt,
                    title, timezone, enabled, next_run_at, kind, watch, watch_state, active,
                    created_by, created_by_user_id, ends_at)
                VALUES (:id, :owner, :space, :agent, :prompt, :title, 'UTC', false, now(),
                    'watch', CAST(:watch AS jsonb), jsonb_build_object('next_check', now()),
                    true, 'user', :owner, :ends_at)
                RETURNING {_WATCH_FIELDS}"""),
                {
                    "id": new_id(),
                    "owner": owner_id,
                    "space": space,
                    "agent": agent_id,
                    "prompt": body.prompt,
                    "title": title,
                    "ends_at": body.ends_at,
                    "watch": json.dumps({"kind": "market", "market": market}),
                },
            )
        )
        .mappings()
        .one()
    )
    await publish_change(session, [owner_id], "routines")
    return dict(row)


async def _market_watch(session: AsyncSession, owner_id: str, routine_id: str) -> RowMapping:
    row = (
        (
            await session.execute(
                text(f"""SELECT {_WATCH_FIELDS} FROM ln_routines
                WHERE owner_id = :owner AND id = :id AND {_MARKET_WATCH} FOR UPDATE"""),
                {"owner": owner_id, "id": routine_id},
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise LonoraError("routine_not_found", 404)
    return row


async def _update_market_watch(
    session: AsyncSession, owner_id: str, routine_id: str, body: MarketWatchChanges
) -> dict[str, Any]:
    row = await _market_watch(session, owner_id, routine_id)
    now = datetime.now(UTC)
    current_end = row["ends_at"]
    if current_end is not None and current_end <= now:
        raise LonoraError("watch_expired", 409)
    ends_at = current_end if body.ends_at is None else body.ends_at
    if ends_at is not None and ends_at <= now:
        raise LonoraError("watch_expired", 409)
    active = row["active"] if body.enabled is None else body.enabled
    resumed = active and not row["active"]
    if resumed:
        agent = await owned_agent(session, owner_id, row["agent_id"], lock=True)
        if await active_routine_conflict(
            session,
            agent.id,
            row["thread_id"],
            row["title"] or describe_market_watch(row["watch"]["market"])[:160],
        ):
            raise LonoraError("watch_already_scheduled", 409)
    updated = (
        (
            await session.execute(
                text(f"""UPDATE ln_routines SET active = :active, ends_at = :ends_at,
                    watch_state = CASE WHEN :resumed THEN jsonb_build_object('next_check', now())
                        ELSE watch_state END
                WHERE id = :id RETURNING {_WATCH_FIELDS}"""),
                {"id": routine_id, "active": active, "ends_at": ends_at, "resumed": resumed},
            )
        )
        .mappings()
        .one()
    )
    await publish_change(session, [owner_id], "routines")
    return dict(updated)


@router.get("")
async def routines(
    request: Request,
    agent_id: str | None = None,
    kind: Literal["market"] | None = None,
    owner: OwnerIdentity = Depends(require_owner),
) -> list[dict[str, Any]]:
    rt = runtime(request)
    async with rt.db.sessions() as session:
        if kind == "market":
            if rt.settings.engine != "v2":
                raise LonoraError("endpoint_retired", 410)
            rows = await session.execute(
                text(f"""SELECT {_WATCH_FIELDS} FROM ln_routines
                    WHERE owner_id = :owner AND {_MARKET_WATCH}
                      AND (CAST(:agent AS varchar) IS NULL OR agent_id = :agent)
                    ORDER BY id"""),
                {"owner": owner.id, "agent": agent_id},
            )
            return [dict(row) for row in rows.mappings()]
        query = select(RoutineRow).where(RoutineRow.owner_id == owner.id)
        if rt.settings.engine == "v2":
            query = query.where(text("kind = 'prompt'"))
        if agent_id:
            query = query.where(RoutineRow.agent_id == agent_id)
        return [
            routine_data(row)
            for row in (await session.scalars(query.order_by(RoutineRow.next_run_at))).all()
        ]


@router.post("/{agent_id}", status_code=201)
async def create(
    request: Request,
    agent_id: str,
    body: RoutineCreate | MarketWatchCreate,
    owner: OwnerIdentity = Depends(require_owner),
) -> dict[str, Any]:
    rt = runtime(request)
    if isinstance(body, MarketWatchCreate):
        if rt.settings.engine != "v2":
            raise LonoraError("endpoint_retired", 410)
        async with rt.db.sessions.begin() as session:
            return await _create_market_watch(session, owner.id, agent_id, body)
    return await RoutineService(rt.db).create(owner.id, agent_id, body)


@router.put("/{routine_id}")
async def update(
    request: Request,
    routine_id: str,
    body: RoutineUpdate | MarketWatchUpdate,
    owner: OwnerIdentity = Depends(require_owner),
) -> dict[str, Any]:
    """A partial edit: what the body leaves out keeps its stored value."""
    rt = runtime(request)
    if isinstance(body, MarketWatchUpdate):
        if rt.settings.engine != "v2":
            raise LonoraError("endpoint_retired", 410)
        async with rt.db.sessions.begin() as session:
            return await _update_market_watch(session, owner.id, routine_id, body.market_watch)
    try:
        return await RoutineService(rt.db).configure(owner.id, routine_id, body)
    except ValidationError as error:
        # The merged routine breaks a schedule rule (run_at_past, one_schedule_required, …).
        message = str(error.errors()[0].get("msg", "invalid_request"))
        raise LonoraError(message.removeprefix("Value error, "), 422) from None


@router.delete("/{routine_id}")
async def delete(
    request: Request, routine_id: str, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, bool]:
    rt = runtime(request)
    async with rt.db.sessions.begin() as session:
        await session.delete(await owned_routine(session, owner.id, routine_id))
        if rt.settings.engine == "v2":
            await publish_change(session, [owner.id], "routines")
    return {"deleted": True}


@router.get("/{routine_id}/history")
async def execution_history(
    request: Request, routine_id: str, owner: OwnerIdentity = Depends(require_owner)
) -> list[dict[str, Any]]:
    return await routine_history(runtime(request).db, routine_id, owner.id)
