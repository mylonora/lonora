import asyncio
import faulthandler
import os
import threading
from collections.abc import AsyncGenerator, Callable, Mapping
from contextlib import asynccontextmanager
from time import monotonic
from typing import Any

from lonora_adapter_kit.tokenization import cached_encoding
from lonora_agent.autonomy.broker_events import start_broker_event_run
from lonora_agent.autonomy.check_in import SWEEP_EVERY_SECONDS, check_in_sweep
from lonora_agent.autonomy.hold import resume_after_hold
from lonora_agent.autonomy.market_watch import check_market_watches
from lonora_agent.autonomy.reconciler import RECONCILE_INTERVAL, reconcile_routines
from lonora_agent.autonomy.wake import RoutineTimers
from lonora_agent.computer.client import SupervisorClient
from lonora_agent.computer.homes import AgentHomes, home_key, home_store
from lonora_agent.computer.idle import SWEEP_SECONDS as COMPUTER_SWEEP_SECONDS
from lonora_agent.computer.idle import computer_idle
from lonora_agent.computer.service import ComputerService
from lonora_agent.models.billing.config_sync import billing_sync, load_dev_config
from lonora_agent.models.billing.hold import evaluate_hold
from lonora_agent.models.credits.ledger import lock_account
from lonora_agent.models.credits.reconciler import reconcile_tick
from lonora_agent.notifications.push import PUSH_JOB, FcmPushProvider
from lonora_agent.notifications.system_asks import install_system_messages
from lonora_agent.pages.apps import PAGE_APP_UNUSED_JOB, remove_unused_page_app
from lonora_agent.pages.checker import PageChecker
from lonora_agent.pages.revisions import PAGE_REVISE_JOB, PageReviser
from lonora_agent.runs.assembly import RunAssembly
from lonora_agent.runs.claim import Claim
from lonora_agent.runs.host import create_run_host
from lonora_agent.runs.jobs import JobRunner, PeriodicJob, run_periodic
from lonora_agent.tools.mcp.connector import McpConnector
from lonora_agent.tools.mcp.oauth import CALLBACK_PATH as MCP_CALLBACK_PATH
from lonora_agent.tools.mcp.oauth import McpOAuthBroker
from lonora_agent.voice.calls import CALL_MISSED_JOB, call_missed_job
from lonora_api.env import Settings, get_settings, refuse_unsafe_billing
from lonora_bus.signals import PostgresSignals
from lonora_db.client import Database
from lonora_gateway.service import V2_STEPS, Gateway
from lonora_logging.logger import configure_logging
from lonora_market.watchers import install_watch_checker
from lonora_security.envelope import RecordCipher
from lonora_security.secrets import SecretBox, SecretCipher
from lonora_tools.context import ToolContext
from lonora_trading.broker_events import install_broker_event_sink

from .runtime import create_gateway
from .signals import install_signals

# A Gateway whose event loop is blocked or deadlocked never exits by itself, so neither
# Docker's restart policy nor systemd's Restart=on-failure would bring it back. Past this
# long without one loop turn (above the longest legitimate synchronous section) the
# process leaves with STALL_EXIT_CODE and is restarted. That is safe: leases are fenced,
# and an uncertain send is reconciled and never resent (VISION 6.3).
STALL_SECONDS = 120.0
STALL_EXIT_CODE = 70


@asynccontextmanager
async def stall_guard(limit: float = STALL_SECONDS) -> AsyncGenerator[None]:
    """Watch the running loop from a plain thread: once the loop has not updated its
    timestamp for ``limit`` seconds, write every thread's stack and exit at once."""
    last = [monotonic()]
    stopped = threading.Event()

    async def beat() -> None:
        while True:
            last[0] = monotonic()
            await asyncio.sleep(1)

    def watch() -> None:
        while not stopped.wait(1):
            stalled = monotonic() - last[0]
            if stalled > limit:
                # Straight to stderr, without the logging lock a stuck thread may hold.
                os.write(2, f"gateway_loop_stalled seconds={stalled:.0f}\n".encode())
                faulthandler.dump_traceback(all_threads=True)
                os._exit(STALL_EXIT_CODE)

    task = asyncio.create_task(beat())
    threading.Thread(target=watch, name="lonora-stall-guard", daemon=True).start()
    try:
        yield
    finally:
        stopped.set()
        task.cancel()


async def serve() -> None:
    settings = get_settings()
    refuse_unsafe_billing(settings)
    configure_logging(settings.log_level)
    db, gateway = create_gateway(settings)
    install_signals(gateway.request_stop)
    try:
        async with stall_guard():
            # These only read hash-verified setup caches. Pay cold encoding setup
            # before readiness, never in the owner's first conversational request.
            for encoding in ("cl100k_base", "o200k_base"):
                await asyncio.to_thread(cached_encoding, encoding)
            if settings.dev_billing_config is not None and settings.billing == "dev-unmetered":
                await load_dev_config(db, str(settings.dev_billing_config))
            if settings.engine == "v2":
                await serve_v2(settings, db, gateway)
            elif settings.billing == "dev-unmetered":
                await gateway.serve()
            else:
                # Billing state syncs in every engine mode, so it is ready at cut-over.
                sync = asyncio.create_task(run_periodic(billing(db), gateway.stop))
                try:
                    await gateway.serve()
                finally:
                    sync.cancel()
                    await asyncio.gather(sync, return_exceptions=True)
    finally:
        await db.close()


def billing(db: Database, *, holds: bool = False) -> PeriodicJob:
    async def sync() -> None:
        await billing_sync(db, trigger="interval", holds=holds)

    return PeriodicJob("billing_sync", 60, sync)


def computer_service(settings: Settings, db: Database) -> ComputerService | None:
    """Agents' computers, where a computer supervisor is configured (09 §6)."""
    if not os.environ.get("LONORA_COMPUTER_SUPERVISOR_TOKEN") and settings.env != "dev":
        return None
    client = SupervisorClient.from_env()
    key = home_key(settings.encryption_key.get_secret_value())
    return ComputerService(db, client, AgentHomes(db, client, home_store(), key))


def billing_hold_check(db: Database) -> PeriodicJob:
    """Set or switch the hold without a sync, e.g. when the subscription period ends."""

    async def check() -> None:
        async with db.sessions.begin() as session:
            await lock_account(session)
            await evaluate_hold(session, after_sync=False)

    return PeriodicJob("billing_hold_check", 60, check)


async def serve_v2(settings: Settings, db: Database, gateway: Gateway) -> None:
    """Serve the v2 run lanes and keyed jobs beside the v1 Gateway's maintenance steps."""
    # Market watches and broker events start v2 runs (08 §4.3, 10 §10.4); a confirmed or
    # uncertain operation posts its receipt or Settle ask (11 §3.5.1, §6.5).
    install_watch_checker(check_market_watches)
    install_broker_event_sink(start_broker_event_run)
    install_system_messages()
    signals = PostgresSignals(db.engine.url)
    cipher = RecordCipher(settings.encryption_key.get_secret_value())

    def trading_context(owner_id: str, claim: Claim) -> Callable[[str], ToolContext]:
        # The `trading` tools reach the owner's brokers through this Worker's gateway (10 §1.5).
        context = gateway.service(owner_id).tool_context(
            claim.run.agent_id, claim.run.thread_id, claim.lease, gateway.root
        )
        return context.for_call

    box = SecretBox(settings.encryption_key.get_secret_value())
    oauth = McpOAuthBroker(db, box, settings.allowed_origin.rstrip("/") + MCP_CALLBACK_PATH)
    computers = computer_service(settings, db)
    checker = PageChecker()
    host = create_run_host(
        db,
        signals,
        cipher,
        worker_id=gateway.identity,
        prepare=RunAssembly(
            db,
            cipher,
            trading=trading_context,
            secrets=box,
            mcp=McpConnector(db, box, oauth=oauth),
            computers=computers,
            searxng_url=settings.searxng_url,
            browser_url=settings.browser_url,
            page_checker=checker,
            page_objects=home_store(),
            artifact_root=settings.artifact_root,
        ).prepare,
    )

    async def reconcile() -> None:
        await reconcile_tick(db)

    async def resume(payload: Mapping[str, Any]) -> None:
        await resume_after_hold(db, payload)

    async def cancel_run_work(payload: Mapping[str, Any]) -> None:
        if computers is not None:
            await computers.cancel_run_work(str(payload["computer_id"]), str(payload["run_id"]))

    async def sleep_computers() -> None:
        if computers is not None:
            await computer_idle(computers, db, gateway.identity)

    async def push_disabled(payload: Mapping[str, Any]) -> None:
        return None

    push_send = (
        FcmPushProvider(
            db,
            SecretCipher(settings.encryption_key.get_secret_value()),
            settings.fcm_project_id,
            settings.fcm_service_account_file,
        )
        if settings.fcm_project_id and settings.fcm_service_account_file
        else push_disabled
    )
    # Billing, resume and page jobs register their handlers here as their steps land.
    jobs = JobRunner(
        db,
        signals,
        {
            "approval_expire": host.expire_approval,
            "resume_after_hold": resume,
            "computer_cancel_run_work": cancel_run_work,
            PAGE_APP_UNUSED_JOB: lambda payload: remove_unused_page_app(db, payload),
            PAGE_REVISE_JOB: PageReviser(db, host.runtime, checker, box),
            PUSH_JOB: push_send,
            CALL_MISSED_JOB: lambda payload: call_missed_job(db, payload),
        },
        worker_id=gateway.identity,
        periodic=[
            PeriodicJob("credit_reconcile", 60, reconcile),
            PeriodicJob("routine_reconcile", RECONCILE_INTERVAL, lambda: reconcile_routines(db)),
            PeriodicJob("check_in_sweep", SWEEP_EVERY_SECONDS, lambda: check_in_sweep(db)),
            PeriodicJob("computer_idle", COMPUTER_SWEEP_SECONDS, sleep_computers),
        ]
        + (
            []
            if settings.billing == "dev-unmetered"
            else [billing(db, holds=True), billing_hold_check(db)]
        ),
    )
    try:
        await asyncio.gather(
            gateway.serve(V2_STEPS),
            host.serve(signals, gateway.stop),
            jobs.serve(gateway.stop),
            RoutineTimers(db).serve(gateway.stop),
        )
    finally:
        await host.close()
        await signals.close()


def main() -> None:
    asyncio.run(serve())


if __name__ == "__main__":
    main()
