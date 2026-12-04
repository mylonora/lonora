import hashlib
import json
from decimal import Decimal
from typing import Any

from lonora_adapters.brokers.base import BrokerManager
from lonora_contracts.domain import Contract, utcnow
from lonora_contracts.market_intelligence import DetectorDefinition
from lonora_contracts.market_watch import Watch
from lonora_core.chart_controller import validate_timeframe
from lonora_core.user_error import ToolRefusal
from lonora_db.agent_binding import agent_binding, assert_payload_binding
from lonora_db.market_watches import (
    MarketWatchRepository,
    WatchAction,
    control_watch,
    stop_watch,
    update_watch,
    watch_active,
)
from lonora_db.runs import require_lease
from lonora_db.schema import EventRow, MarketWatchRow, RunRow
from lonora_db.threads import report_thread
from lonora_db.transactions import resource_data
from pydantic import AwareDatetime, Field, ValidationError
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from .base import Tool, eager_for
from .context import ToolContext
from .memory import Empty
from .profile_taint import mark_from
from .provenance import owner_message_id
from .resolve import Option, resolve, stating
from .symbols import read_symbol


async def resolve_watch_market(
    brokers: BrokerManager, owner_id: str, payload: dict[str, Any]
) -> dict[str, Any]:
    """Verify a watch's broker symbols before committing or replacing its configuration."""
    kind = payload.get("kind", "price")
    if not isinstance(kind, str) or kind not in {"price", "indicator", "dynamic"}:
        return payload
    timeframe = payload.get("timeframe", "1h")
    if isinstance(timeframe, str):
        validate_timeframe(timeframe)
    if (
        kind == "price"
        and payload.get("condition") == "closed"
        and payload.get("evaluation_mode") != "candle_close"
    ):
        raise ToolRefusal(
            "watch_candle_close_required",
            422,
            details={
                "hint": "Use evaluation_mode=candle_close and the timeframe you want to monitor."
            },
        )
    account_id, requested = payload.get("account_id"), payload.get("symbol")
    if not isinstance(account_id, str) or not isinstance(requested, str) or not requested:
        # The repository supplies a bound agent's default or reports missing fields.
        return payload
    watch = Watch.model_validate(payload)
    broker = await brokers.get(owner_id, account_id)

    async def exact(symbol: str) -> str:
        verified, result = await read_symbol(broker, symbol, require_exists=True)
        match = result.get("symbol_resolution", {})
        if match.get("other_matches"):
            raise ToolRefusal(
                "symbol_ambiguous",
                409,
                details={
                    "requested_symbol": symbol,
                    "candidates": [{"symbol": verified}, *match["other_matches"]],
                    "hint": "Choose the exact contract to monitor on this account.",
                },
            )
        return verified

    async def normalize_detector(node: DetectorDefinition) -> DetectorDefinition:
        return node.model_copy(
            update={
                "related_symbol": await exact(node.related_symbol) if node.related_symbol else None,
                "children": [await normalize_detector(child) for child in node.children],
            }
        )

    return watch.model_copy(
        update={
            "symbol": await exact(requested),
            "detector": await normalize_detector(watch.detector) if watch.detector else None,
        }
    ).model_dump(mode="json")


def same_watch(saved: dict[str, Any], requested: dict[str, Any]) -> bool:
    try:
        return Watch.model_validate(saved).model_dump(mode="json") == requested
    except ValidationError:
        return False


async def keyed_watch(
    session: AsyncSession, context: ToolContext, key: str, *, task_thread: str | None = None
) -> MarketWatchRow | None:
    """The live watch for a key within this Task or the Agent's conversations."""
    if session.get_bind().dialect.name == "postgresql":
        scope = context.agent_id + (":" + task_thread if task_thread else "")
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": "watch-dedupe:" + scope + ":" + key},
        )
    same_work = (
        MarketWatchRow.thread_id == task_thread
        if task_thread
        else MarketWatchRow.state["task_run_id"].as_string().is_(None)
        & MarketWatchRow.state["task_id"].as_string().is_(None)
    )
    row = await session.scalar(
        select(MarketWatchRow)
        .where(
            MarketWatchRow.owner_id == context.owner_id,
            MarketWatchRow.agent_id == context.agent_id,
            MarketWatchRow.payload["dedupe_key"].as_string() == key,
            MarketWatchRow.payload["enabled"].as_boolean().is_(True),
            same_work,
        )
        .order_by(MarketWatchRow.created_at.desc())
        .limit(1)
        .with_for_update()
    )
    # An expired watch is enabled and will never fire: the request gets a new one.
    return row if row is not None and watch_active(row) else None


async def identical_watch(
    session: AsyncSession, context: ToolContext, run: RunRow, thread_id: str, args: dict[str, Any]
) -> MarketWatchRow | None:
    """This Agent's live watch with exactly this condition, in the same conversation or
    Task: a repeated identical request (a model that asks again after a worker restart or
    a later wake re-arming what is already armed) keeps the one watch, never adds one."""
    stored = await MarketWatchRepository().stored_payload(
        session, context.owner_id, context.agent_id, args
    )
    if session.get_bind().dialect.name == "postgresql":
        digest = hashlib.sha256(
            json.dumps(stored, sort_keys=True, default=str).encode()
        ).hexdigest()
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": "watch-identical:" + context.agent_id + ":" + digest},
        )
    task_id = run.model_metadata.get("task_id")
    for row in await session.scalars(
        select(MarketWatchRow)
        .where(
            MarketWatchRow.owner_id == context.owner_id,
            MarketWatchRow.agent_id == context.agent_id,
            MarketWatchRow.thread_id == thread_id,
            MarketWatchRow.payload["enabled"].as_boolean().is_(True),
        )
        .order_by(MarketWatchRow.created_at.desc())
        .limit(50)
        .with_for_update()
    ):
        if (
            same_watch(row.payload, stored)
            and (
                row.state.get("task_id") == task_id
                or bool(task_id and row.state.get("task_run_id"))
            )
            and watch_active(row)
        ):
            return row
    return None


def created_to_run(kind: str, stop: str) -> ToolRefusal:
    """The refusal for creating a watch or a routine switched off: nothing is made to try."""
    return ToolRefusal(
        "create_disabled_refused",
        400,
        details={
            "class": "input",
            "retryable": False,
            "hint": f"A {kind} is created to run: create it enabled, and only when the owner "
            f"asked for it. To stop one that exists, use {stop}.",
        },
    )


async def create(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    async with context.db.sessions() as session:
        await require_lease(session, context.lease)
        row = await session.get(MarketWatchRepository.row_type, context.resource_id)
        if row is not None:
            return resource_data(row)
    if args.get("enabled") is False:
        raise created_to_run("watch", "watch_pause")
    args = await resolve_watch_market(context.brokers, context.owner_id, args)
    async with context.db.sessions() as session, session.begin():
        run = await require_lease(session, context.lease, lock=True)
        row = await session.get(MarketWatchRepository.row_type, context.resource_id)
        if row is not None:
            return resource_data(row)
        assert_payload_binding(
            await agent_binding(session, context.owner_id, context.agent_id), args
        )
        # A wake's watch belongs to the Agent's conversation, like one set up in chat;
        # a Task's watch stays with the Task's own work.
        thread_id = (
            context.thread_id
            if run.model_metadata.get("task_id")
            else await report_thread(session, run)
        )
        key = args.get("dedupe_key")
        if not isinstance(key, str):
            same = await identical_watch(session, context, run, thread_id, args)
            if same is not None:
                return {**resource_data(same), "deduplicated": True}
        task_thread = thread_id if run.model_metadata.get("task_id") else None
        existing = (
            await keyed_watch(session, context, key, task_thread=task_thread)
            if isinstance(key, str)
            else None
        )
        if existing is not None:
            # Compare what would be stored, server-filled fields included.
            stored = await MarketWatchRepository().stored_payload(
                session, context.owner_id, context.agent_id, args
            )
            if same_watch(existing.payload, stored):
                return {**resource_data(existing), "deduplicated": True}
            # A changed condition replaces the live watch for this key, never adds one.
            stop_watch(existing, "watch_replaced")
            existing.version += 1
            existing.updated_at = utcnow()
            session.add(
                EventRow(
                    owner_id=context.owner_id,
                    agent_id=existing.agent_id,
                    thread_id=existing.thread_id,
                    kind="market_watches.updated",
                    payload={"id": existing.id, "version": existing.version},
                )
            )
        row = await MarketWatchRepository().create(
            session,
            context.owner_id,
            args,
            agent_id=context.agent_id,
            thread_id=thread_id,
            resource_id=context.resource_id,
        )
        if run.model_metadata.get("task_id"):
            row.state = {
                **row.state,
                "task_id": run.model_metadata["task_id"],
                "task_run_id": run.id,
            }
        await mark_from(session, run, "watch", row.id)
        return resource_data(row)


async def read(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    async with context.db.sessions() as session:
        return {
            "watches": [
                resource_data(row)
                for row in await MarketWatchRepository().list(
                    session, context.owner_id, context.agent_id
                )
            ]
        }


class WatchReference(Contract):
    # An id, or the name the owner gives the watch (its symbol, condition or prompt).
    watch_id: str = Field(min_length=1, max_length=120)


class WatchUpdate(WatchReference):
    expires_at: AwareDatetime | None = Field(
        default=None, description="New expiry with a timezone offset, e.g. the session close."
    )
    clear_expiry: bool = Field(default=False, description="Watch until cancelled.")
    level: Decimal | None = Field(default=None, description="New price or indicator level.")


def _applies(row: MarketWatchRow, action: str) -> bool:
    """Whether a watch is one the action can still do something to."""
    paused = not row.payload.get("enabled", True) and row.state.get("code") == "watch_paused"
    if action == "resume":
        return not row.payload.get("enabled", True)
    return watch_active(row) or (paused and action != "pause")


async def named_watch(
    session: AsyncSession, context: ToolContext, requested: str, action: str
) -> tuple[str, dict[str, Any] | None]:
    """The agent's own watch a call named by its id, or by its symbol or condition.

    Only a cancel or a pause takes the one watch whose name is exactly that: it stops a
    wake and is undone by a resume. A resume or a change is refused with the watch, so
    nothing is switched back on or rewritten by a guess.
    """
    row = await session.get(MarketWatchRow, requested)
    if row is not None and row.owner_id == context.owner_id and row.agent_id == context.agent_id:
        return requested, None
    options = [
        Option(
            item.id,
            (
                str(item.payload.get("symbol") or ""),
                " ".join(
                    str(item.payload.get(key) or "") for key in ("symbol", "condition", "level")
                ),
                str(item.payload.get("prompt") or "")[:80],
            ),
            {
                key: item.payload[key]
                for key in ("symbol", "kind", "condition", "level", "enabled", "expires_at")
                if item.payload.get(key) not in (None, "")
            },
        )
        for item in await MarketWatchRepository().list(session, context.owner_id, context.agent_id)
        if isinstance(item, MarketWatchRow) and _applies(item, action)
    ]
    return resolve(
        requested,
        options,
        missing="market_watches_not_found",
        argument="watch_id",
        use="exact" if action in {"cancel", "pause"} else "refuse",
        listing="watch_list",
    )


async def steer(context: ToolContext, watch_id: str, action: WatchAction) -> dict[str, Any]:
    async with context.db.sessions() as session, session.begin():
        run = await require_lease(session, context.lease, lock=True)
        watch_id, named = await named_watch(session, context, watch_id, action)
        row = await control_watch(
            session,
            context.owner_id,
            watch_id,
            action,
            agent_id=context.agent_id,
            owner_message=await owner_message_id(session, run) is not None,
        )
        await mark_from(session, run, "watch", row.id)
        return stating(
            {
                **resource_data(row),
                "undo": "watch_resume" if action != "resume" else "watch_pause",
            },
            named,
        )


async def cancel(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    return await steer(context, WatchReference.model_validate(args).watch_id, "cancel")


async def pause(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    return await steer(context, WatchReference.model_validate(args).watch_id, "pause")


async def resume(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    return await steer(context, WatchReference.model_validate(args).watch_id, "resume")


async def update(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    params = WatchUpdate.model_validate(args)
    async with context.db.sessions() as session, session.begin():
        run = await require_lease(session, context.lease, lock=True)
        watch_id, _ = await named_watch(session, context, params.watch_id, "update")
        row = await update_watch(
            session,
            context.owner_id,
            watch_id,
            agent_id=context.agent_id,
            expires_at=params.expires_at,
            clear_expiry=params.clear_expiry,
            level=params.level,
        )
        await mark_from(session, run, "watch", row.id)
        return resource_data(row)


def tools() -> list[Tool]:
    return [
        Tool(
            "watch_create",
            "Persist a watch for your next review. In candle_close mode, closed follows each bar "
            "close and price levels use its close price. Tick mode uses live bid. Reuse dedupe_key "
            "within the Task to update a watch.",
            Watch,
            create,
            replay_safe=True,
            eager=eager_for("market"),
        ),
        Tool(
            "watch_list",
            "Read this agent's durable market watches.",
            Empty,
            read,
            True,
            poller=True,
            eager=eager_for("market"),
            search_terms="list show alerts متابعة المتابعة متابعات المتابعات مراقبة المراقبة تنبيه التنبيه تنبيهات التنبيهات اعرض قائمة",
        ),
        Tool(
            "watch_cancel",
            "Stop one of your own watches; its record stays, and watch_resume undoes it.",
            WatchReference,
            cancel,
            replay_safe=True,
            eager=eager_for("market"),
            search_terms="delete remove cancel stop clear erase حذف احذف امسح مسح ألغ ألغِ الغ إلغاء الغاء أوقف وقف ايقاف إيقاف شيل ازل أزل إزالة watch watches alert alerts متابعة المتابعة متابعات المتابعات مراقبة المراقبة تنبيه التنبيه تنبيهات التنبيهات",
        ),
        Tool(
            "watch_pause",
            "Pause one of your own watches until watch_resume.",
            WatchReference,
            pause,
            replay_safe=True,
            search_terms="suspend hold علق علّق تعليق أوقف مؤقتا مؤقتًا متابعة المتابعة المتابعات",
        ),
        Tool(
            "watch_resume",
            "Resume one of your own paused or cancelled watches (an expired one needs a later "
            "expiry first, through watch_update).",
            WatchReference,
            resume,
            replay_safe=True,
        ),
        Tool(
            "watch_update",
            "Move the expiry or level of one of your own watches; its condition and market "
            "stay. A later expiry revives an expired watch.",
            WatchUpdate,
            update,
            replay_safe=True,
        ),
    ]
