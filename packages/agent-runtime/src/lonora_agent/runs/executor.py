"""Translate the v2 runtime stream into fenced run state and public events."""

import asyncio
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from lonora_bus.event_store import append_event
from lonora_bus.signals import PostgresSignals
from lonora_contracts.agent_errors import (
    AccountModelError,
    ContextBudgetError,
    ModelError,
    ModelOutputError,
    RunHistoryWriteError,
    TransientModelError,
)
from lonora_contracts.agent_messages import TextContent
from lonora_contracts.agent_runtime import (
    AskEvent,
    DoneEvent,
    ProgressEvent,
    SteeredEvent,
    TakeoverEvent,
    TextEvent,
    ThinkingEvent,
    ToolEvent,
    TurnCheckpoint,
    TurnEvent,
    UsageEvent,
    YieldedEvent,
)
from lonora_core.run_state import assert_transition
from lonora_db.client import Database
from lonora_security.envelope import RecordCipher
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..agents.outcomes import return_run_outcome
from ..approvals.effects import deny_intended
from ..artifacts import run_artifact_blocks
from ..autonomy.completion import on_routine_run_complete
from ..engine.tools import AgentToolResult
from ..models.billing.hold import current_billing_hold
from ..models.errors import BillingHold, ModelNotConfigured, ModelUnpriced
from ..notifications import push
from ..notifications.billing_notice import PERSON_TRIGGERS, post_billing_notice
from ..pages.store import run_page_blocks
from ..prompts.run_status_prompt import TAKEOVER_EXPIRED_RESULT
from ..runtime.history import TurnTranscript
from ..runtime.port import (
    AgentRunRequest,
    AgentRuntime,
    SteeringItem,
    ToolAudit,
    with_runtime_cleanup,
)
from ..runtime.tool_results import ToolResultRecovery
from ..tools.registry import META_TOOLS
from .checkpoints import SavedTurn, load_checkpoint, save_checkpoint
from .claim import (
    DB_ERRORS,
    Claim,
    claim_run,
    hold_run,
    lock_run_thread,
    mark_executing_effects_uncertain,
    renew_run_lease,
    require_active_lease,
)
from .messages import create_message
from .pause import pause_run
from .service import RETURNING_TRIGGERS, LocalRunStart, RunRecord, start_after_commit
from .steering import (
    claim_steering,
    consume_steering,
    create_pending_steering_run,
    release_steering,
)
from .tool_execution import Authorize, EffectLedger, bind_tool_execution

PROGRESS_INTERVAL_S = 0.25
MAX_REPLY_CHARS = 100_000
PrepareRun = Callable[[Claim], Awaitable[AgentRunRequest]]
AdmitRun = Callable[[Claim], Awaitable[bool]]
RecordUsage = Callable[[Claim, UsageEvent], Awaitable[None]]
AuthorizeRun = Callable[[Claim, Sequence[ToolAudit]], Authorize]


@dataclass
class _Turn:
    redact: ToolResultRecovery
    text: str = ""
    tools: list[ToolEvent] = field(default_factory=list[ToolEvent])
    audit: list[ToolAudit] = field(default_factory=list[ToolAudit])
    transcript: TurnTranscript | None = None
    checkpoint: SavedTurn | None = None
    progress_at: float = float("-inf")

    async def record_transcript(self, transcript: TurnTranscript) -> None:
        self.transcript = transcript

    async def record_completed_tool(self, audit: ToolAudit) -> None:
        self.audit.append(audit)

    def steps(self) -> list[dict[str, str]]:
        """The reply's folded steps: each tool the run called, in order, and whether it
        failed. Only names: arguments and results stay in the sealed tool history."""
        failed = {audit.execution_id for audit in self.audit if audit.outcome == "failed"}
        return [
            {"name": tool.name, "status": "failed" if tool.execution_id in failed else "ok"}
            for tool in self.tools
            if tool.name not in META_TOOLS
        ]

    def private_history(self) -> dict[str, Any]:
        history: dict[str, Any] = {}
        if self.tools:
            history["tools"] = [tool.model_dump(mode="json") for tool in self.tools]
        if self.transcript is not None:
            history["transcript"] = self.transcript.model_dump(mode="json")
        return history


def _error_code(error: Exception) -> str:
    if isinstance(error, ContextBudgetError):
        return "context_budget"
    if isinstance(error, TransientModelError):
        return "model_transient"
    if isinstance(error, ModelOutputError):
        return "model_output"
    if isinstance(error, (BillingHold, ModelUnpriced, ModelNotConfigured)):
        return str(error)
    if isinstance(error, AccountModelError):
        return "model_unavailable"
    if isinstance(error, ModelError):
        return "model"
    return "internal"


async def _steps_block(
    session: AsyncSession, run_id: str, steps: Sequence[dict[str, str]]
) -> dict[str, Any]:
    """The `steps` block: the calls and the time the run spent working, waits excluded."""
    seconds = await session.scalar(
        text("""SELECT COALESCE(sum(extract(epoch FROM coalesce(ended_at, now()) - started_at)), 0)
                FROM ln_attempts WHERE run_id = :id"""),
        {"id": run_id},
    )
    return {"kind": "steps", "steps": list(steps), "duration_ms": round(float(seconds) * 1000)}


async def finalize_run(
    session: AsyncSession,
    *,
    claim: Claim,
    cipher: RecordCipher,
    reply: str | None,
    tool_history: dict[str, Any] | None = None,
    steps: Sequence[dict[str, str]] = (),
    error_code: str | None = None,
    retryable: bool = False,
) -> RunRecord | None:
    run, lease = claim.run, claim.lease
    await lock_run_thread(session, run.id)
    target: Literal["completed", "failed"] = "failed" if error_code else "completed"
    assert_transition("running", target)
    changed = await session.scalar(
        text("""UPDATE ln_runs SET status = :status, error_code = :error, retryable = :retryable,
                    result = :reply, finished_at = now(), updated_at = now(), lease_owner = NULL,
                    lease_expires_at = NULL, runtime_checkpoint = NULL, pending_tool_call_id = NULL
                WHERE id = :id AND status = 'running' AND lease_owner = :owner AND lease_fence = :fence
                  AND lease_expires_at > now() RETURNING id"""),
        dict(
            id=run.id,
            owner=lease.owner,
            fence=lease.fence,
            status=target,
            error=error_code,
            reply=reply,
            retryable=retryable,
        ),
    )
    if changed is None:
        return None
    await session.execute(
        text("""UPDATE ln_attempts SET ended_at = now(), outcome = :status, error = :error
                WHERE id = :attempt AND outcome IS NULL"""),
        dict(attempt=claim.attempt_id, status=target, error=error_code),
    )
    await mark_executing_effects_uncertain(session, run_id=run.id, before_fence=lease.fence + 1)
    await deny_intended(session, run.id)
    await release_steering(session, run.id)
    if run.trigger == "routine":
        did_work = bool(reply) or bool(tool_history and tool_history.get("tools"))
        await on_routine_run_complete(session, run, error_code=error_code, did_work=did_work)
    pages = await run_page_blocks(session, run.id, routine=run.trigger == "routine")
    pages += await run_artifact_blocks(session, run.id)
    if reply or pages:
        folded = [await _steps_block(session, run.id, steps)] if steps else []
        await create_message(
            session,
            thread_id=run.thread_id,
            agent_id=run.agent_id,
            role="agent",
            run_id=run.id,
            blocks=folded + ([{"kind": "text", "text": reply}] if reply else []) + pages,
            client_nonce=f"reply:{run.id}",
            automated=run.trigger not in {"user", "follow_up", "resume"},
            cipher=cipher,
            tool_history=tool_history,
        )
    if run.trigger in RETURNING_TRIGGERS:
        await return_run_outcome(session, run.id)
    if error_code == "billing_hold" and run.trigger in PERSON_TRIGGERS:
        hold = await current_billing_hold(session)
        if hold is not None:
            await post_billing_notice(
                session,
                thread_id=run.thread_id,
                agent_id=run.agent_id,
                reason=hold.reason,
                stopped="run",
                run_id=run.id,
                hold_since=hold.since,
            )
    await append_event(
        session,
        thread_id=run.thread_id,
        kind=f"run.{target}",
        agent_id=run.agent_id,
        run_id=run.id,
        payload={"error_code": error_code, "retryable": retryable} if error_code else {},
    )
    await session.execute(
        text("DELETE FROM ln_events WHERE run_id = :id AND transient"), {"id": run.id}
    )
    await session.execute(
        text("DELETE FROM ln_computer_execution_leases WHERE run_id = :id AND fence = :fence"),
        dict(id=run.id, fence=lease.fence),
    )
    follow_up = await create_pending_steering_run(session, run)
    if error_code:
        await push.notify_run(
            session,
            run.model_copy(update={"error_code": error_code}),
            "failure",
            body=push.FAILURE_BODY,
            delivery_id=f"failure:{run.id}",
        )
    elif reply and follow_up is None:
        # A run continued by the person's next words announces nothing: that run answers.
        await push.notify_run(
            session, run, "completion", body=reply, delivery_id=f"completion:{run.id}"
        )
    return follow_up


class RunExecutor:
    def __init__(
        self,
        db: Database,
        signals: PostgresSignals,
        runtime: AgentRuntime,
        cipher: RecordCipher,
        *,
        worker_id: str,
        prepare: PrepareRun,
        start_local: LocalRunStart | None = None,
        admit: AdmitRun | None = None,
        record_usage: RecordUsage | None = None,
        authorize: AuthorizeRun | None = None,
        yield_signal: asyncio.Event | None = None,
    ) -> None:
        self._db = db
        self._signals = signals
        self._runtime = runtime
        self._cipher = cipher
        self._worker_id = worker_id
        self._prepare = prepare
        self._start_local = start_local
        self._admit = admit
        self._record_usage = record_usage
        self._authorize = authorize
        self._yield_signal = yield_signal or asyncio.Event()

    async def execute(self, run_id: str) -> None:
        claim = await claim_run(self._db, run_id, self._worker_id)
        if claim is None:
            return
        turn = _Turn(ToolResultRecovery())
        try:
            if self._admit is not None and not await self._admit(claim):
                return
            async with hold_run(self._db, self._signals, claim) as stop:
                request = await self._build_request(claim, turn)
                await self._emit(claim, "run.started", {})
                async for event in with_runtime_cleanup(
                    self._runtime.run(request, signal=stop), stop
                ):
                    if stop.is_set():
                        return
                    if isinstance(event, (AskEvent, TakeoverEvent)):
                        if await renew_run_lease(self._db, claim.lease) is None:
                            return
                        async with self._db.sessions.begin() as session:
                            next_run = await pause_run(
                                session,
                                claim=claim,
                                cipher=self._cipher,
                                event=event,
                                tool_history=turn.tools,
                            )
                        await self._wake(next_run)
                        return
                    if isinstance(event, DoneEvent):
                        await self._finish(claim, turn, event.text)
                        return
                    if isinstance(event, YieldedEvent):
                        handed_back = False
                        try:
                            await self._requeue(
                                claim,
                                "yielded",
                                checkpoint=SavedTurn(checkpoint=event.checkpoint, tools=turn.tools),
                            )
                            handed_back = True
                        finally:
                            event.answer(handed_back)
                        return
                    if isinstance(event, TextEvent):
                        turn.text = (turn.text + event.text)[:MAX_REPLY_CHARS]
                        await self._progress(claim, turn, turn.text)
                    elif isinstance(event, TurnEvent) and turn.text:
                        turn.text += "\n\n"
                    elif isinstance(event, ProgressEvent):
                        await self._progress(claim, turn, event.text)
                    elif isinstance(event, ThinkingEvent):
                        await self._emit(
                            claim,
                            "thread.meta",
                            {"activity": {"thinking": event.active}},
                            transient=True,
                        )
                    elif isinstance(event, SteeredEvent):
                        await self._record_steering(claim)
                    elif isinstance(event, ToolEvent):
                        turn.tools.append(event)
                        await self._emit(
                            claim,
                            "agent.tool.called",
                            {"name": event.name, "execution_id": event.execution_id},
                        )
                    elif (
                        isinstance(event, UsageEvent) and not event.accounted and self._record_usage
                    ):
                        await self._record_usage(claim, event)
                await self._requeue(claim, "stream_closed", checkpoint=turn.checkpoint)
        except RunHistoryWriteError:
            return
        except DB_ERRORS:
            try:
                await self._requeue(claim, "db_outage", delay=2, checkpoint=turn.checkpoint)
            except (RunHistoryWriteError, *DB_ERRORS):
                # The durable lease is the safety net if the database is still unreachable.
                return
        except asyncio.CancelledError:
            try:
                await asyncio.shield(self._requeue(claim, "yielded", checkpoint=turn.checkpoint))
            except (RunHistoryWriteError, *DB_ERRORS):
                pass
            raise
        except Exception as error:  # noqa: BLE001 - resolve the current run's terminal state
            await self._finish(claim, turn, turn.text, error_code=_error_code(error))

    async def _build_request(self, claim: Claim, turn: _Turn) -> AgentRunRequest:
        run = claim.run
        request = await self._prepare(claim)
        if (request.run_id, request.space_id, request.thread_id, request.agent_id) != (
            run.id,
            run.space_id,
            run.thread_id,
            run.agent_id,
        ):
            raise RunHistoryWriteError("Run preparation changed the claimed scope")
        async with self._db.sessions.begin() as session:
            await require_active_lease(session, claim.lease)
            saved = await load_checkpoint(session, run.id, self._cipher)
        if saved is not None:
            turn.tools.extend(saved.tools)
        answer = saved.answer if saved is not None else None
        if answer is None and claim.previous_status == "waiting_takeover" and saved is not None:
            answer = TAKEOVER_EXPIRED_RESULT
        turn.redact = ToolResultRecovery(request.result_secrets)

        async def checkpoint(
            build: Callable[[], TurnCheckpoint], execution_id: str, durable: bool
        ) -> None:
            captured = SavedTurn(
                checkpoint=build(), execution_id=execution_id, tools=list(turn.tools)
            )
            turn.checkpoint = captured
            if durable:
                async with self._db.sessions.begin() as session:
                    await save_checkpoint(session, claim=claim, cipher=self._cipher, saved=captured)

        async def steering(seen: frozenset[str]) -> tuple[SteeringItem, ...]:
            async with self._db.sessions.begin() as session:
                return await claim_steering(session, claim, seen)

        async def before_dispatch() -> None:
            async with self._db.sessions.begin() as session:
                await require_active_lease(session, claim.lease)

        request = bind_tool_execution(
            request,
            before_dispatch=before_dispatch,
            authorize=self._authorize(claim, turn.audit) if self._authorize else None,
            ledger=EffectLedger(
                self._db,
                claim.lease,
                run.space_id,
                summarize=request.summarize_call,
                reconcile=request.reconcile_call,
            ),
        )
        return request.model_copy(
            update=dict(
                turn_checkpoint=saved.checkpoint if saved is not None else None,
                resume_tool_result=AgentToolResult([TextContent(text=answer)])
                if answer is not None
                else None,
                on_checkpoint=checkpoint,
                on_transcript=turn.record_transcript,
                on_tool_completed=turn.record_completed_tool,
                claim_steering=steering,
                yield_signal=self._yield_signal,
            )
        )

    async def _emit(
        self, claim: Claim, kind: str, payload: dict[str, Any], *, transient: bool = False
    ) -> None:
        async with self._db.sessions.begin() as session:
            await lock_run_thread(session, claim.run.id)
            await require_active_lease(session, claim.lease)
            await append_event(
                session,
                thread_id=claim.run.thread_id,
                kind=kind,
                payload=payload,
                agent_id=claim.run.agent_id,
                run_id=claim.run.id,
                transient=transient,
            )
            if kind in ("thread.progress", "agent.tool.called"):
                await session.execute(
                    text("""UPDATE ln_runs SET first_response_at = now() WHERE id = :id
                              AND lease_owner = :owner AND lease_fence = :fence AND first_response_at IS NULL"""),
                    dict(id=claim.run.id, owner=claim.lease.owner, fence=claim.lease.fence),
                )

    async def _record_steering(self, claim: Claim) -> None:
        async with self._db.sessions.begin() as session:
            await lock_run_thread(session, claim.run.id)
            await require_active_lease(session, claim.lease)
            await consume_steering(session, claim)
            await append_event(
                session,
                thread_id=claim.run.thread_id,
                kind="run.steered",
                payload={},
                agent_id=claim.run.agent_id,
                run_id=claim.run.id,
            )

    async def _progress(self, claim: Claim, turn: _Turn, progress: str) -> None:
        now = time.monotonic()
        if now - turn.progress_at >= PROGRESS_INTERVAL_S:
            await self._emit(
                claim,
                "thread.progress",
                {"text": turn.redact.redact(progress[:MAX_REPLY_CHARS])},
                transient=True,
            )
            turn.progress_at = now

    async def _wake(self, run: RunRecord | None) -> None:
        if run is not None:
            async with self._db.sessions() as session:
                await start_after_commit(session, run.id, start_local=self._start_local)

    async def _finish(
        self, claim: Claim, turn: _Turn, reply: str | None, *, error_code: str | None = None
    ) -> None:
        visible = turn.redact.redact(reply[:MAX_REPLY_CHARS]) if reply else None
        async with self._db.sessions.begin() as session:
            if turn.audit:
                await lock_run_thread(session, claim.run.id)
                await require_active_lease(session, claim.lease)
                for audit in turn.audit:
                    await append_event(
                        session,
                        thread_id=claim.run.thread_id,
                        kind="agent.tool.completed",
                        agent_id=claim.run.agent_id,
                        run_id=claim.run.id,
                        payload={
                            "execution_id": audit.execution_id,
                            "name": audit.name,
                            "duration_ms": audit.duration_ms,
                            "outcome": audit.outcome,
                        },
                    )
            follow_up = await finalize_run(
                session,
                claim=claim,
                cipher=self._cipher,
                reply=visible,
                tool_history=turn.private_history(),
                steps=turn.steps(),
                error_code=error_code,
                retryable=(
                    claim.run.trigger == "user"
                    and claim.lease.fence == 1
                    and not turn.tools
                    and not visible
                    and error_code in {"model_transient", "model_output"}
                ),
            )
        await self._wake(follow_up)

    async def _requeue(
        self, claim: Claim, reason: str, *, delay: int = 0, checkpoint: SavedTurn | None = None
    ) -> None:
        run, lease = claim.run, claim.lease
        assert_transition("running", "queued")
        async with self._db.sessions.begin() as session:
            await lock_run_thread(session, run.id)
            await require_active_lease(session, lease)
            if checkpoint is not None:
                await save_checkpoint(
                    session,
                    claim=claim,
                    cipher=self._cipher,
                    saved=checkpoint,
                )
            changed = await session.scalar(
                text("""UPDATE ln_runs SET status = 'queued', wake_at = now() + make_interval(secs => :delay),
                    updated_at = now(), lease_owner = NULL, lease_expires_at = NULL
                    WHERE id = :id AND status = 'running' AND lease_owner = :owner AND lease_fence = :fence
                    RETURNING id"""),
                dict(id=run.id, owner=lease.owner, fence=lease.fence, delay=delay),
            )
            if changed is None:
                return
            await session.execute(
                text(
                    "UPDATE ln_attempts SET ended_at = now(), outcome = 'lost', error = :reason WHERE id = :attempt"
                ),
                dict(attempt=claim.attempt_id, reason=reason),
            )
            await mark_executing_effects_uncertain(
                session, run_id=run.id, before_fence=lease.fence + 1
            )
            await session.execute(
                text("DELETE FROM ln_events WHERE run_id = :id AND transient"), {"id": run.id}
            )
        async with self._db.sessions() as session:
            await start_after_commit(session, run.id, start_local=self._start_local)
