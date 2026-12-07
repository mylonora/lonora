"""Balance ledger, metering and reconciliation (07 §6 L1–L4, L6, L7, L10, U3, U4, P5, P7, V).

Run on a fresh disposable *_test database.
"""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from check_streaming import test_settings
from lonora_agent.models.catalog import build_run_model
from lonora_agent.models.config import BillingConfig, load_current_config
from lonora_agent.models.credits.ledger import (
    CallAttribution,
    LedgerAttributionMismatch,
    Refused,
    apply_adjustment,
    apply_purchase,
    reserve,
)
from lonora_agent.models.credits.meter import CreditMeter, meter_voice_call
from lonora_agent.models.credits.reconciler import reconcile_tick, settle_for_review
from lonora_agent.models.credits.records import record_usage
from lonora_agent.models.errors import BillingHold, ModelUnpriced
from lonora_agent.models.pricing import PricedCall
from lonora_agent.models.usage import NormalizedUsage
from lonora_agent.runtime.stream.observed import ModelCall
from lonora_contracts.agent_messages import Usage
from lonora_contracts.model_stream import LlmContext
from lonora_db.client import Database
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

FIXTURE = Path(__file__).parent / "fixtures/billing_config/valid_minimal.json"
SPACE = "space-ledger"
TEN_USD = 10_000_000


def config_json(*, cost_factor: int = 1, second: bool = False, main_on: bool = True) -> str:
    raw: dict[str, Any] = json.loads(FIXTURE.read_text())
    main = raw["offerings"][0]
    main["model_id"] = "claude-haiku-4-5"
    main["enabled"] = main_on
    main["cost"] = {k: str(Decimal(v) * cost_factor) for k, v in main["cost"].items()}
    if second:
        raw["offerings"].append({**main, "id": "second", "enabled": True})
        raw["default_offering_id"] = "second"
    raw["voice"] = {
        "base_url": "https://api.openai.com/v1",
        "credential_env": "LONORA_PROVIDER_KEY_OPENAI",
        "stt_model_id": "stt-1",
        "tts_model_id": "tts-1",
        "tts_voice": "alloy",
        "stt_cost_per_minute_usd": "0.006",
        "tts_cost_per_million_chars_usd": "15",
        "margin_bps": None,
    }
    return json.dumps(raw)


async def store(db: Database, version: int, raw: str) -> BillingConfig:
    async with db.sessions.begin() as session:
        await session.execute(
            text("INSERT INTO ln_billing_config (version, config) VALUES (:v, CAST(:c AS jsonb))"),
            {"v": version, "c": raw},
        )
        config = await load_current_config(session)
    assert config is not None
    return config


async def account(db: Database) -> tuple[int, int, str | None]:
    async with db.sessions() as session:
        row = (
            await session.execute(
                text("SELECT balance_micros, held_micros, hold_reason FROM ln_credit_accounts")
            )
        ).one()
    return row.balance_micros, row.held_micros, row.hold_reason


async def scalar(db: Database, sql: str, **params: Any) -> Any:
    async with db.sessions() as session:
        return await session.scalar(text(sql), params)


async def clear_hold(db: Database) -> None:
    async with db.sessions.begin() as session:
        await session.execute(
            text("UPDATE ln_credit_accounts SET hold_reason = NULL, hold_since = NULL")
        )


def model_call(config: BillingConfig, call_id: str, run_id: str = "run-1") -> ModelCall:
    model = build_run_model(config, config.offerings[0])
    return ModelCall(
        call_id, run_id, "main", "answer", model, LlmContext(()), model.max_tokens, "short", 1000
    )


async def check_meter(db: Database, meter: CreditMeter, config: BillingConfig) -> None:
    before, _, _ = await account(db)
    call = model_call(config, "call-l1")
    await meter.before_call(call)
    reserved, held, _ = await account(db)
    assert held > 0 and before - reserved == held
    frame = Usage(input=1000, output=500, raw={"input_tokens": 1000, "output_tokens": 500})
    await meter.after_call(call, frame, stopped=False)
    assert await account(db) == (before - 13_650, 0, None)
    record = await scalar(db, "SELECT cost_usd FROM ln_usage_records WHERE call_id = 'call-l1'")
    assert record == Decimal("0.01365")
    await meter.after_call(call, frame, stopped=False)  # U4: a second end does nothing
    assert await scalar(db, "SELECT count(*) FROM ln_usage_records") == 1

    rejected = model_call(config, "call-u3")
    await meter.before_call(rejected)
    await meter.after_call(rejected, None, stopped=False)
    assert await account(db) == (before - 13_650, 0, None)
    assert (
        await scalar(db, "SELECT cost_source FROM ln_usage_records WHERE call_id = 'call-u3'")
        == "provider-rejection"
    )


async def check_duplicate_record(db: Database, config: BillingConfig) -> None:
    call = CallAttribution("call-u4", SPACE, "user", "agent", "run-1", "answer", "anthropic", "m")
    async with db.sessions.begin() as session:
        entry = await reserve(
            session, Decimal("0.5"), call, pricing_version=1, minimum_balance_micros=0
        )
        assert isinstance(entry, str)
    before, _, _ = await account(db)
    priced = PricedCall(Decimal("0.1"), Decimal("0.05"), 1, {})
    for _ in range(2):
        async with db.sessions.begin() as session:
            await record_usage(session, call, NormalizedUsage(10, 10), priced, snapshot={})
    assert await account(db) == (before + 500_000 - 100_000, 0, None)
    moved = CallAttribution("call-u4", SPACE, "user", "agent", "run-2", "answer", "anthropic", "m")
    try:
        async with db.sessions.begin() as session:
            await reserve(
                session, Decimal("0.5"), moved, pricing_version=1, minimum_balance_micros=0
            )
    except LedgerAttributionMismatch:
        pass
    else:
        raise AssertionError("A call id was reused under another run")


async def check_guard(db: Database) -> None:
    for sql in (
        "UPDATE ln_credit_entries SET reason = 'x' WHERE source LIKE 'purchase:%'",
        "UPDATE ln_credit_entries SET usage = '{}' WHERE call_id = 'call-l1'",
        "DELETE FROM ln_credit_entries WHERE call_id = 'call-l1'",
    ):
        try:
            async with db.sessions.begin() as session:
                await session.execute(text(sql))
        except DBAPIError:
            continue
        raise AssertionError(f"The ledger guard allowed: {sql}")


async def check_pinned_version(db: Database, meter: CreditMeter, v1: BillingConfig) -> None:
    before, _, _ = await account(db)
    call = model_call(v1, "call-p5")
    await meter.before_call(call)
    v2 = await store(db, 2, config_json(cost_factor=2))
    frame = Usage(input=1000, output=500, raw={"input_tokens": 1000, "output_tokens": 500})
    await meter.after_call(call, frame, stopped=False)
    assert (await account(db))[0] == before - 13_650
    assert (
        await scalar(db, "SELECT pricing_version FROM ln_credit_entries WHERE call_id = 'call-p5'")
        == 1
    )
    later = model_call(v1, "call-p5b")
    await meter.before_call(later)
    await meter.after_call(later, frame, stopped=False)
    assert (await account(db))[0] == before - 13_650 * 3
    await store(db, 3, config_json(second=True, main_on=False))
    try:
        await meter.before_call(model_call(v2, "call-p7"))
    except ModelUnpriced:
        pass
    else:
        raise AssertionError("A disabled offering was reserved")
    await store(db, 4, config_json())


async def check_reconciler(db: Database, meter: CreditMeter, config: BillingConfig) -> None:
    unknown = model_call(config, "call-l6")
    await meter.before_call(unknown)
    await meter.after_call(
        unknown, Usage(input=2000, output=100, raw={"service_tier": "standard"}), stopped=True
    )
    assert await scalar(db, "SELECT pending FROM ln_credit_entries WHERE call_id = 'call-l6'")
    bare = CallAttribution("call-review", SPACE, "user", "agent", "run-1", "answer", "x", "y")
    async with db.sessions.begin() as session:
        await reserve(session, Decimal("0.2"), bare, pricing_version=4, minimum_balance_micros=0)
    for attempt in range(1, 7):
        async with db.sessions.begin() as session:
            await session.execute(
                text("UPDATE ln_credit_entries SET next_reconcile_at = now() WHERE pending")
            )
        settled = await reconcile_tick(db)
        if attempt == 1:
            wait = await scalar(
                db,
                """SELECT next_reconcile_at - now() FROM ln_credit_entries
                WHERE call_id = 'call-review'""",
            )
            assert timedelta(seconds=55) < wait <= timedelta(seconds=60)
        assert settled == (1 if attempt == 5 else 0), (attempt, settled)
    assert (
        await scalar(db, "SELECT cost_source FROM ln_usage_records WHERE call_id = 'call-l6'")
        == "reconciled-estimate"
    )
    review = await scalar(
        db, "SELECT id FROM ln_credit_entries WHERE reconciliation_state = 'needs_review'"
    )
    assert review is not None
    before, held, _ = await account(db)
    async with db.sessions.begin() as session:
        await settle_for_review(
            session, review, Decimal("0.05"), reason="checked logs", actor="staff@example.test"
        )
    assert await account(db) == (before + 200_000 - 50_000, held - 200_000, None)


async def check_voice_and_dev(db: Database, config: BillingConfig) -> None:
    before, _, _ = await account(db)
    async with meter_voice_call(db, "stt", 61, space_id=SPACE, user_id="user"):
        pass
    assert (await account(db))[0] == before - 7_930  # 61 s of 0.006 a minute, plus 30%
    try:
        async with meter_voice_call(db, "tts", 1000, space_id=SPACE, user_id="user"):
            raise TimeoutError
    except TimeoutError:
        pass
    assert (await account(db))[0] == before - 7_930
    dev = CreditMeter(db, SPACE, "user", "agent", metered=False)
    call = model_call(config, "call-dev")
    await dev.before_call(call)
    await dev.after_call(call, Usage(input=5, output=5, raw={}), stopped=False)
    assert (await account(db))[0] == before - 7_930
    assert (
        await scalar(db, "SELECT billing FROM ln_usage_records WHERE call_id = 'call-dev'")
        == "dev-unmetered"
    )
    assert (
        await scalar(db, "SELECT count(*) FROM ln_credit_entries WHERE call_id = 'call-dev'") == 0
    )


async def check_holds(db: Database, meter: CreditMeter, config: BillingConfig) -> None:
    async with db.sessions.begin() as session:
        await session.execute(
            text("UPDATE ln_subscription SET current_period_end = now() - interval '1 minute'")
        )
    try:
        await meter.before_call(model_call(config, "call-sub"))
    except BillingHold as hold:
        assert hold.reason == "subscription"
    else:
        raise AssertionError("An expired subscription was charged")
    assert (await account(db))[2] == "subscription"
    await clear_hold(db)
    async with db.sessions.begin() as session:
        await session.execute(
            text("UPDATE ln_subscription SET current_period_end = now() + interval '30 days'")
        )
    balance, _, _ = await account(db)
    async with db.sessions.begin() as session:
        await apply_adjustment(
            session,
            "drain",
            -(balance - 300_000),
            reason="test",
            actor="staff@example.test",
            created_at=datetime.now(UTC),
            minimum_balance_micros=0,
        )
    entries = await scalar(db, "SELECT count(*) FROM ln_credit_entries")
    try:
        await meter.before_call(model_call(config, "call-l3"))
    except BillingHold as hold:
        assert hold.reason == "balance"
    else:
        raise AssertionError("A call larger than the balance was reserved")
    assert await account(db) == (300_000, 0, "balance")
    assert await scalar(db, "SELECT count(*) FROM ln_credit_entries") == entries


async def check_concurrency(db: Database) -> None:
    await clear_hold(db)
    balance, _, _ = await account(db)

    async def one(index: int) -> object:
        call = CallAttribution(f"call-l4-{index}", SPACE, "u", "a", f"r{index}", "answer", "p", "m")
        async with db.sessions.begin() as session:
            return await reserve(
                session, Decimal("0.05"), call, pricing_version=4, minimum_balance_micros=-1
            )

    outcomes = await asyncio.gather(*(one(i) for i in range(20)))
    taken = sum(isinstance(outcome, str) for outcome in outcomes)
    assert taken == balance // 50_000 and all(isinstance(o, (str, Refused)) for o in outcomes)
    assert (await account(db))[0] >= 0


async def main() -> None:
    db = Database.connect(test_settings().database_url)
    try:
        config = await store(db, 1, config_json())
        async with db.sessions.begin() as session:
            await session.execute(
                text(
                    """UPDATE ln_subscription SET status = 'active',
                    current_period_end = now() + interval '30 days'"""
                )
            )
            for _ in range(2):
                await apply_purchase(session, "first", TEN_USD, datetime.now(UTC))
        assert await account(db) == (TEN_USD, 0, None)
        meter = CreditMeter(db, SPACE, "user", "agent")
        await check_meter(db, meter, config)
        await check_duplicate_record(db, config)
        await check_guard(db)
        await check_pinned_version(db, meter, config)
        current = await store(db, 5, config_json())
        await check_reconciler(db, meter, current)
        await check_voice_and_dev(db, current)
        await check_holds(db, meter, current)
        await check_concurrency(db)
        print(
            "PASS credit ledger reserve/settle, purchases, guard, pinned prices, reconciler, voice and holds"
        )
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
