"""Wait/wake for existing Task/Run identities; driven by the resident scheduler."""

from datetime import timedelta
from typing import Any, cast

from lonora_contracts.domain import utcnow
from lonora_contracts.runs import Lease
from lonora_contracts.tasks import TaskWait
from lonora_core.user_error import LonoraError
from lonora_session.idempotency import request_hash, stable_id
from sqlalchemy import Select, and_, exists, func, literal, or_, select
from sqlalchemy import cast as sql_cast
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from .client import Database
from .events import emit
from .item_failures import ItemGuard, blocked
from .market_watches import watch_active
from .runs import locked_run_thread
from .schema import BrokerSessionRow, EffectReceiptRow, MarketWatchRow, RunRow, ThreadRow, TicketRow
from .tasks import cancel_scope_run, has_ended_scope, save_task, task_state


def watch_sources(wait: dict[str, Any]) -> set[str]:
    extra: list[Any] = wait.get("source_ids") or []
    return {
        identifier
        for identifier in [wait.get("source_id"), *extra]
        if isinstance(identifier, str) and identifier
    }


def task_watch_query(run: RunRow, owner_id: str, watch_ids: set[str]) -> Select[MarketWatchRow]:
    return (
        select(MarketWatchRow)
        .where(
            MarketWatchRow.id.in_(watch_ids),
            MarketWatchRow.owner_id == owner_id,
            MarketWatchRow.agent_id == run.agent_id,
            MarketWatchRow.thread_id == run.thread_id,
        )
        .order_by(MarketWatchRow.id)
    )


async def prepare_wait(
    session: AsyncSession, lease: Lease, request: TaskWait, call_id: str
) -> dict[str, Any]:
    run, thread = await locked_run_thread(session, lease)
    task = await session.get(TicketRow, run.model_metadata.get("task_id", ""), with_for_update=True)
    if task is None or task.agent_id != run.agent_id or task.thread_id != run.thread_id:
        raise LonoraError("task_run_mismatch", 409)
    state = task_state(task)
    if state.control_requested or state.status in {"cancelled", "paused", "failed", "completed"}:
        raise LonoraError("task_not_running", 409)
    intent = request.model_dump(mode="json")
    if request.kind == "watch":
        sources = watch_sources(intent)
        watches = await session.scalars(task_watch_query(run, thread.owner_id, sources))
        if {watch.id for watch in watches if watch_active(watch)} != sources:
            raise LonoraError("task_wait_source_invalid", 409)
    elif request.kind == "broker_recovery":
        # Any owned account: an agent's financial work is not bound to its pair (6.9).
        source = await session.get(BrokerSessionRow, request.source_id)
        if source is None or source.owner_id != thread.owner_id:
            raise LonoraError("task_wait_source_invalid", 409)
    # Older saved waits hash the original fields. Empty additions change no intent.
    if not request.source_ids:
        intent.pop("source_ids")
    if request.reassess_after_seconds is None:
        intent.pop("reassess_after_seconds")
    fingerprint = request_hash(intent)
    key = "task-wait:" + stable_id(run.id, call_id)
    receipt = await session.get(EffectReceiptRow, key)
    if receipt:
        wait = dict(receipt.result)
        if wait.get("intent") != fingerprint:
            raise LonoraError("operation_id_conflict", 409)
        if wait.get("resumed"):
            raise LonoraError("task_wait_already_resumed", 409)
    else:
        now = utcnow()
        seconds = request.seconds if request.kind == "timer" else request.reassess_after_seconds
        wait = {
            "kind": request.kind,
            "source_id": request.source_id,
            **({"source_ids": request.source_ids} if request.source_ids else {}),
            "task_id": task.id,
            "run_id": run.id,
            "call_id": call_id,
            "created_at": now.isoformat(),
            "intent": fingerprint,
            "due_at": (now + timedelta(seconds=seconds)).isoformat()
            if seconds is not None
            else None,
        }
        session.add(EffectReceiptRow(key=key, result=wait))
    state.status, state.phase, state.waiting_reason = (
        "waiting",
        "waiting",
        "external_" + request.kind,
    )
    save_task(session, task, state)
    return wait


async def wake_waiting_run(
    session: AsyncSession,
    run_id: str,
    *,
    expected_call_id: str,
) -> bool:
    initial = await session.get(RunRow, run_id)
    if initial is None:
        return False
    thread = await session.get(
        ThreadRow, initial.thread_id, with_for_update=True, populate_existing=True
    )
    run = await session.get(RunRow, run_id, with_for_update=True, populate_existing=True)
    if run is None or thread is None or run.status != "waiting_takeover":
        return False
    environment = dict(run.execution_state.get("environment", {}))
    wait = environment.get("wait", {})
    if wait.get("call_id") != expected_call_id:
        return False
    if await has_ended_scope(session, run):
        await cancel_scope_run(session, run)
        return False
    task = await session.get(TicketRow, run.model_metadata.get("task_id", ""), with_for_update=True)
    if (
        task is None
        or task.agent_id != run.agent_id
        or task.thread_id != run.thread_id
        or task.payload.get("run_id") != run.id
    ):
        return False
    state = task_state(task)
    if state.status != "waiting" or state.control_requested:
        return False
    kind, source_id = wait["kind"], wait.get("source_id")
    now = utcnow()
    due = wait.get("due_at")
    due = due if isinstance(due, str) and due <= now.isoformat() else None
    observation = ""
    observations: list[dict[str, Any]] = []
    consumed: list[str] = []
    if kind == "watch":
        watches = await session.scalars(
            task_watch_query(run, thread.owner_id, watch_sources(wait))
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        for watch in watches:
            stamp = watch.state.get("last_triggered")
            if (
                not watch_active(watch, now)
                or not isinstance(stamp, str)
                or stamp < watch.created_at.isoformat()
            ):
                continue
            key = "task-watch-observation:" + watch.id + ":" + stamp
            if await session.get(EffectReceiptRow, key):
                continue
            admitted = watch.state.get("trigger_observation")
            facts = cast(dict[str, Any], admitted) if isinstance(admitted, dict) else {}
            observations.append(
                {
                    **facts,
                    "watch_id": watch.id,
                    "symbol": watch.payload.get("symbol"),
                    "triggered_at": stamp,
                }
            )
            consumed.append(key)
        if observations:
            source_id, observation = observations[0]["watch_id"], observations[0]["triggered_at"]
    elif kind == "broker_recovery":
        source = await session.get(BrokerSessionRow, source_id)
        recovery: dict[str, Any] = (
            source.state.get("broker_recovery", {})
            if source and source.owner_id == thread.owner_id
            else {}
        )
        if (
            recovery.get("status") == "connected"
            and recovery.get("observed_at", "") >= wait["created_at"]
        ):
            observation = recovery["observed_at"]
    if not observation:
        if due is None:
            return False
        kind, source_id, observation = "timer", None, due
    receipt_key = "task-wake:" + stable_id(run.id, expected_call_id + ":" + observation)
    if await session.get(EffectReceiptRow, receipt_key):
        return False
    for key in consumed:
        session.add(EffectReceiptRow(key=key, result={"run_id": run.id, "task_id": task.id}))
    session.add(EffectReceiptRow(key=receipt_key, result={"run_id": run.id, "task_id": task.id}))
    admission = await session.get(
        EffectReceiptRow, "task-wait:" + stable_id(run.id, str(wait["call_id"]))
    )
    if admission:
        admission.result = {**admission.result, "resumed": True}
    environment.pop("wait", None)
    environment.pop("wait_update", None)
    environment["last_wake"] = {
        "kind": kind,
        "source_id": source_id,
        "observation": observation,
        "at": now.isoformat(),
        **({"observations": observations} if observations else {}),
        **({"reassessment_due_at": due} if due else {}),
    }
    environment["phase"] = "revalidating"
    run.execution_state = {
        # A real external wake starts a fresh bounded review. Worker retries
        # and restarts alone must not replenish this compute budget.
        **{
            key: value
            for key, value in run.execution_state.items()
            if key not in {"task_continuation", "continuous_stop_gate"}
        },
        "environment": environment,
        "prior_attempt_rounds": int(run.execution_state.get("prior_attempt_rounds", 0))
        + int(run.execution_state.get("rounds", 0)),
        "rounds": 0,
    }
    run.status, run.lease_expires_at = "queued", None
    run.updated_at = utcnow()
    state.status, state.phase, state.waiting_reason = "queued", "revalidating", None
    save_task(session, task, state)
    emit(
        session,
        thread.owner_id,
        "task.woken",
        thread_id=state.origin_thread_id,
        agent_id=run.agent_id,
        run_id=run.id,
        payload={"id": task.id, "source_kind": kind, "source_id": source_id},
    )
    return True


async def resume_ready_waits(db: Database) -> int:
    wait = RunRow.execution_state["environment"]["wait"]
    source_id = wait["source_id"].as_string()
    observed = MarketWatchRow.state["last_triggered"].as_string()
    if db.engine.dialect.name == "postgresql":
        extra_watch = sql_cast(wait["source_ids"], JSONB).contains(
            func.jsonb_build_array(MarketWatchRow.id)
        )
    else:
        entries = func.json_each(wait["source_ids"]).table_valued("value")
        extra_watch = exists(
            select(1).where(entries.c.value == MarketWatchRow.id).correlate(RunRow, MarketWatchRow)
        )
    consumed = exists(
        select(EffectReceiptRow.key)
        .where(
            EffectReceiptRow.key
            == literal("task-watch-observation:") + MarketWatchRow.id + literal(":") + observed
        )
        .correlate(MarketWatchRow)
    )
    watch_ready = exists(
        select(MarketWatchRow.id)
        .where(
            or_(MarketWatchRow.id == source_id, extra_watch),
            MarketWatchRow.agent_id == RunRow.agent_id,
            MarketWatchRow.thread_id == RunRow.thread_id,
            # A watch stopped after it fired wakes nobody: the owner believes it is gone.
            MarketWatchRow.payload["enabled"].as_boolean().is_not(False),
            observed.is_not(None),
            ~consumed,
        )
        .correlate(RunRow)
    )
    broker_ready = exists(
        select(BrokerSessionRow.id)
        .where(
            BrokerSessionRow.id == source_id,
            BrokerSessionRow.state["broker_recovery"]["status"].as_string() == "connected",
            BrokerSessionRow.state["broker_recovery"]["observed_at"].as_string()
            >= wait["created_at"].as_string(),
        )
        .correlate(RunRow)
    )
    ready_source = or_(
        wait["due_at"].as_string() <= utcnow().isoformat(),
        and_(wait["kind"].as_string() == "watch", watch_ready),
        and_(wait["kind"].as_string() == "broker_recovery", broker_ready),
    )
    async with db.sessions() as session:
        rows = list(
            await session.execute(
                select(RunRow, ThreadRow.owner_id)
                .join(ThreadRow, ThreadRow.id == RunRow.thread_id)
                .join(TicketRow, TicketRow.id == RunRow.model_metadata["task_id"].as_string())
                .where(
                    RunRow.status == "waiting_takeover",
                    TicketRow.state["task"]["status"].as_string() == "waiting",
                    ready_source,
                    ~blocked("task_wait", RunRow.id),
                )
                .order_by(RunRow.updated_at)
                .limit(50)
            )
        )
    guard = ItemGuard(db, "task_wait")
    await guard.prepare(candidate.id for candidate, _ in rows)
    changed = 0
    for candidate, owner_id in rows:

        async def resume(candidate: RunRow = candidate) -> bool:
            return await resume_one(db, candidate)

        changed += int(bool(await guard.run(candidate.id, owner_id, resume)))
    return changed


async def resume_one(db: Database, candidate: RunRow) -> bool:
    wait = candidate.execution_state["environment"]["wait"]
    async with db.sessions() as session, session.begin():
        return await wake_waiting_run(
            session,
            candidate.id,
            expected_call_id=wait["call_id"],
        )
