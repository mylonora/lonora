"""Assemble the v2 run executor one process serves: the API starts its own committed runs,
the Worker also scans the lanes and recovers what any process left behind (02 §2.1)."""

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from lonora_bus.signals import PostgresSignals
from lonora_contracts.agent_runtime import ConnectorTool
from lonora_db.client import Database
from lonora_security.envelope import RecordCipher
from sqlalchemy import text

from ..approvals.checker import ApprovalChecker
from ..approvals.gate import AskApproval, GateDecision, RunApproval, gate_tool_call
from ..approvals.rules import (
    PAGE_ASK_NONCE_PREFIX,
    RunTaint,
    effective_rules,
    effective_target,
    load_preference,
    mode_from_preference,
    run_starts_tainted,
    tool_result_taints_run,
)
from ..approvals.sites import load_trust
from ..engine.tools import ToolArgs
from ..models.credits.admission import admit_run
from ..models.providers.registry import ProviderRegistry
from ..notifications.billing_notice import PERSON_TRIGGERS, post_billing_notice
from ..pages.tools import SAVE_PAGE, card_too_large, shared_page_card
from ..prompts.tools_prompt import PAGE_CARD_TOO_LARGE
from ..runtime.pi_runtime import PiAgentRuntime
from ..runtime.port import AgentRuntime, ToolAudit
from ..tools.run import ToolRun, tool_error
from .assembly import RunAssembly
from .claim import Claim, cancel_run_locked, lock_run_thread
from .executor import AdmitRun, AuthorizeRun, PrepareRun, RunExecutor
from .pause import expire_approval_card
from .recovery import RunStarter, reconcile_runs, watch_ready_runs
from .service import RunRecord, start_after_commit
from .stuck import StuckWorkPolicy
from .tool_execution import Authorize


def billing_admission(db: Database) -> AdmitRun:
    """Cancel a claimed run while billing is on hold, before any model call (07 §4.9.4)."""

    async def admit(claim: Claim) -> bool:
        run = claim.run
        async with db.sessions.begin() as session:
            hold = await admit_run(session)
            if hold is None:
                return True
            await lock_run_thread(session, run.id)
            if await cancel_run_locked(session, run=run, reason="billing_hold") and (
                run.trigger in PERSON_TRIGGERS
            ):
                await post_billing_notice(
                    session,
                    thread_id=run.thread_id,
                    agent_id=run.agent_id,
                    reason=hold.reason,
                    stopped="run",
                    run_id=run.id,
                    hold_since=hold.since,
                )
        return False

    return admit


async def steered_by_page(db: Database, run_id: str) -> bool:
    """A page's ask that reached the run as steering taints it like one that started it."""
    async with db.sessions() as session:
        return bool(
            await session.scalar(
                text("""SELECT EXISTS (SELECT 1 FROM ln_steering s
                    JOIN ln_messages m ON m.id = s.message_id
                    WHERE s.run_id = :run AND s.claimed_at IS NOT NULL
                      AND m.client_nonce LIKE :prefix)"""),
                {"run": run_id, "prefix": PAGE_ASK_NONCE_PREFIX + "%"},
            )
        )


def approval_gate(db: Database, checker: ApprovalChecker | None = None) -> AuthorizeRun:
    """Read the run's mode and rules at each call, so a rule saved by a card applies at once."""

    def bind(claim: Claim, completed: Sequence[ToolAudit]) -> Authorize:
        run = claim.run

        async def authorize(tool: ConnectorTool, args: ToolArgs) -> GateDecision:
            async with db.sessions.begin() as session:
                target = await effective_target(session, user_id=run.user_id, space_id=run.space_id)
                mode = mode_from_preference(await load_preference(session, target))
                rules = await effective_rules(session, target)
            marked = (
                run_starts_tainted(run.trigger, run.client_nonce)
                or any(tool_result_taints_run(audit.name) or audit.outside for audit in completed)
                or await steered_by_page(db, run.id)
            )
            taint = RunTaint(marked=marked, attempt_number=claim.attempt_number)
            sites = await load_trust(db, run.id, run.prompt)
            approval = RunApproval(
                mode, rules, run.trigger, taint, run.prompt, checker=checker, sites=sites
            )
            decision = await gate_tool_call(approval, tool, args)
            if tool.connector != "builtin" or tool.name != SAVE_PAGE.name:
                return decision
            return await hold_shared_page_save(db, run, mode, tool, args, decision)

        return authorize

    return bind


async def hold_shared_page_save(
    db: Database,
    run: RunRecord,
    mode: str,
    tool: ConnectorTool,
    args: ToolArgs,
    decision: GateDecision,
) -> GateDecision:
    """A save to a page others can see asks the person unless the mode never asks; the card
    must fit, or the save is refused (05 §6.4)."""
    if not isinstance(decision, str) or mode == "never":
        return decision
    page_run = ToolRun(
        db, run.id, run.agent_id, run.space_id, run.user_id, False, thread_id=run.thread_id
    )
    async with db.sessions() as session:
        card = await shared_page_card(session, page_run, args)
    if card is None:
        return decision
    if card_too_large(card):
        return tool_error(PAGE_CARD_TOO_LARGE)
    return AskApproval(once_only=True)


@dataclass
class RunHost:
    db: Database
    starter: RunStarter
    registry: ProviderRegistry
    # The Worker's model runtime, also used by jobs that make one model call (page revisions).
    runtime: AgentRuntime

    async def start_local(self, run_id: str, wake_at: datetime | None = None) -> bool:
        return await self.starter.start(run_id, wake_at)

    async def expire_approval(self, payload: Mapping[str, Any]) -> None:
        """Job `approval_expire`: deny an unattended card nobody answered, then wake the run."""
        async with self.db.sessions.begin() as session:
            run_id = await expire_approval_card(
                session,
                run_id=payload["run_id"],
                message_id=payload["message_id"],
                effect_id=payload["effect_id"],
            )
        if run_id is not None:
            async with self.db.sessions() as session:
                await start_after_commit(session, run_id, start_local=self.start_local)

    async def serve(self, signals: PostgresSignals, stop: asyncio.Event) -> None:
        """Worker only: pick up runs no API process started and recover abandoned ones."""
        await asyncio.gather(
            watch_ready_runs(self.db, signals, self.starter, stop),
            reconcile_runs(self.db, self.starter, stop, policy=StuckWorkPolicy.from_env()),
        )

    async def close(self) -> None:
        await self.starter.close()
        await self.registry.close()


def create_run_host(
    db: Database,
    signals: PostgresSignals,
    cipher: RecordCipher,
    *,
    worker_id: str,
    prepare: PrepareRun | None = None,
    runtime: AgentRuntime | None = None,
) -> RunHost:
    registry = ProviderRegistry()
    runtime = runtime or PiAgentRuntime(registry.stream)
    starter: RunStarter | None = None

    async def start_local(run_id: str, wake_at: datetime | None) -> bool:
        assert starter is not None
        return await starter.start(run_id, wake_at)

    executor = RunExecutor(
        db,
        signals,
        runtime,
        cipher,
        worker_id=worker_id,
        prepare=prepare or RunAssembly(db, cipher).prepare,
        start_local=start_local,
        admit=billing_admission(db),
        authorize=approval_gate(db),
    )
    starter = RunStarter(db, executor.execute)
    return RunHost(db, starter, registry, runtime)
