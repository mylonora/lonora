"""The billing hold: set, admission, refused Allow, failed run, clear (07 §6 H1, H3, H4, H6, H8).

Run on a fresh disposable *_test database.
"""

import asyncio
from typing import Any

from check_billing_sync import PURCHASE_ITEM, Site, config, page
from check_streaming import test_settings
from check_v2_approval_cards import Fixture
from check_v2_run_creation import OWNER, enqueue, populate
from lonora_agent.models.billing.config_sync import billing_sync
from lonora_agent.models.billing.hold import evaluate_hold
from lonora_agent.models.credits.ledger import lock_account
from lonora_agent.models.errors import BillingHold
from lonora_agent.runs.claim import Claim, load_run
from lonora_agent.runs.executor import RunExecutor
from lonora_agent.runs.host import billing_admission
from lonora_agent.runs.pause import refused_on_hold
from lonora_agent.runs.service import RunTrigger
from lonora_agent.runtime.pi_runtime import PiAgentRuntime
from lonora_agent.runtime.port import AgentRunRequest
from lonora_bus.signals import PostgresSignals
from lonora_db.client import Database
from lonora_security.envelope import RecordCipher
from sqlalchemy import text


async def rows(db: Database, sql: str, **params: Any) -> list[Any]:
    async with db.sessions() as session:
        return list((await session.execute(text(sql), params)).all())


async def hold_reason(db: Database) -> str | None:
    return (await rows(db, "SELECT hold_reason FROM ln_credit_accounts"))[0].hold_reason


async def notices(db: Database, run_id: str | None = None) -> list[str]:
    found = await rows(
        db,
        """SELECT blocks->0->>'stopped' AS stopped FROM ln_messages
           WHERE role = 'system' AND blocks->0->>'kind' = 'billing_notice'
             AND run_id IS NOT DISTINCT FROM :run ORDER BY seq""",
        run=run_id,
    )
    return [row.stopped for row in found]


async def queued(db: Database, nonce: str, trigger: RunTrigger = "user") -> str:
    async with db.sessions.begin() as session:
        return (await enqueue(session, nonce, trigger=trigger)).id


async def status(db: Database, run_id: str) -> tuple[str, str | None]:
    async with db.sessions() as session:
        run = await load_run(session, run_id)
        assert run is not None
        return run.status, run.error_code


def executor(db: Database, fixture: Fixture, *, admit: bool, prepare: Any) -> RunExecutor:
    return RunExecutor(
        db,
        fixture.signals,
        PiAgentRuntime(fixture.stream),
        fixture.cipher,
        worker_id="fixture-hold",
        prepare=prepare,
        admit=billing_admission(db) if admit else None,
    )


async def never(_claim: Claim) -> AgentRunRequest:
    raise AssertionError("a held run reached the model")


async def check_hold(db: Database, fixture: Fixture) -> None:
    card_run, card_id, _block = await fixture.start("hold-card")
    waiting = await queued(db, "hold-queued")
    background = await queued(db, "hold-routine", trigger="routine")
    low = page(config=config(1))  # active subscription, balance 0 at the 1 USD minimum

    # H8: without hold evaluation (v1) the sync stores state and sets nothing.
    assert (await billing_sync(db, trigger="start", post=Site([low]))).ok
    assert await hold_reason(db) is None and (await status(db, waiting))[0] == "queued"

    # H1: queued runs are cancelled; only a person's run gets a notice; one notification.
    assert (await billing_sync(db, trigger="interval", holds=True, post=Site([page()]))).ok
    assert await hold_reason(db) == "balance"
    assert await status(db, waiting) == ("cancelled", "billing_hold")
    assert await status(db, background) == ("cancelled", "billing_hold")
    assert await notices(db, waiting) == ["run"] and await notices(db, background) == []
    async with db.sessions.begin() as session:
        await lock_account(session)
        await evaluate_hold(session, after_sync=False)
    marks = await rows(db, "SELECT key FROM ln_effect_receipts WHERE key LIKE 'billing:billing.%'")
    assert len(marks) == 1 and marks[0].key.startswith("billing:billing.hold.balance:")

    # Admission: a run that slips through is cancelled before any model call.
    slipped = await queued(db, "hold-slipped")
    await executor(db, fixture, admit=True, prepare=never).execute(slipped)
    assert await status(db, slipped) == ("cancelled", "billing_hold")
    assert await notices(db, slipped) == ["run"]

    # H3: Allow is refused with one notice per run and hold; Deny is always applied.
    async with db.sessions.begin() as session:
        for _ in range(2):
            assert await refused_on_hold(
                session,
                thread_id=(await load_run(session, card_run)).thread_id,  # type: ignore[union-attr]
                run_id=card_run,
                message_id=card_id,
                user_id=OWNER,
                answer="allow",
            )
    assert await notices(db, card_run) == ["approval"]
    async with db.sessions.begin() as session:
        assert not await refused_on_hold(
            session,
            thread_id=(await load_run(session, card_run)).thread_id,  # type: ignore[union-attr]
            run_id=card_run,
            message_id=card_id,
            user_id=OWNER,
            answer="deny",
        )
    assert fixture.sent == []

    # H4: a running run that meets the hold at a reservation fails and keeps its thread notice.
    async def refused(_claim: Claim) -> AgentRunRequest:
        raise BillingHold("balance")

    running = await queued(db, "hold-running")
    await executor(db, fixture, admit=False, prepare=refused).execute(running)
    assert await status(db, running) == ("failed", "billing_hold")
    assert await notices(db, running) == ["run"]

    # H6: a sync without new money keeps a balance hold; one with a purchase clears it.
    async with db.sessions.begin() as session:
        await session.execute(text("UPDATE ln_credit_accounts SET balance_micros = 5000000"))
    assert (await billing_sync(db, trigger="interval", holds=True, post=Site([page()]))).ok
    assert await hold_reason(db) == "balance"
    bought = page(purchases=[PURCHASE_ITEM], cursor="2026-12-04T10:00:00.000Z|" + "a" * 32)
    assert (await billing_sync(db, trigger="interval", holds=True, post=Site([bought]))).ok
    assert await hold_reason(db) is None
    jobs = await rows(
        db, "SELECT key FROM ln_effect_receipts WHERE key LIKE '%resume_after_hold:%'"
    )
    assert len(jobs) == 1

    # The subscription ending sets the stronger hold without a sync.
    async with db.sessions.begin() as session:
        await session.execute(text("UPDATE ln_subscription SET current_period_end = now()"))
        await lock_account(session)
        await evaluate_hold(session, after_sync=False)
    assert await hold_reason(db) == "subscription"


async def main() -> None:
    settings = test_settings()
    db = Database.connect(settings.database_url)
    signals = PostgresSignals(db.engine.url)
    cipher = RecordCipher(settings.encryption_key.get_secret_value())
    try:
        await populate(db)
        await check_hold(db, Fixture(db, signals, cipher))
        print("PASS billing hold: set, admission, refused Allow, failed run, clear")
    finally:
        await signals.close()
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
