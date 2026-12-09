"""Billing sync with the site, payment submission and the Billing screen (07 §6 S1–S3, S5, S6, B1).

The site is a function answering from fixtures. Run on a fresh disposable *_test database.
"""

import asyncio
import json
from pathlib import Path
from typing import Any, cast

from check_streaming import test_settings
from lonora_agent.models.billing.config_sync import billing_sync
from lonora_agent.models.billing.payments import submit_payment
from lonora_agent.models.config import load_current_config
from lonora_api.app import create_app
from lonora_api.env import refuse_unsafe_billing
from lonora_api.routes.billing import UsageFilter, billing_state, usage_rows
from lonora_api.runtime import ApiRuntime
from lonora_core.user_error import LonoraError
from lonora_db.client import Database
from sqlalchemy import text

FIXTURE = Path(__file__).parent / "fixtures/billing_config/valid_minimal.json"
PURCHASE = "a" * 32
PLUS, MINUS = "b" * 32, "c" * 32
TX = "d" * 64


def config(version: int, name: str = "Lonora Main") -> dict[str, Any]:
    raw: dict[str, Any] = json.loads(FIXTURE.read_text())
    raw["offerings"][0]["model_id"] = "claude-haiku-4-5"
    raw["offerings"][0]["display_name"] = name
    raw["minimum_balance_micros"] = 1_000_000
    return {**raw, "version": version}


def page(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "ok": True,
        "subscription": {"status": "active", "current_period_end": "2099-01-31T10:00:00.000Z"},
        "config": None,
        "purchases": [],
        "adjustments": [],
        "cursor": None,
        "more": False,
        "payment": {"wallet": "Twallet", "network": "TRON (TRC-20)"},
        "payments": [],
    }
    return {**base, **over}


PURCHASE_ITEM = {
    "id": PURCHASE,
    "kind": "balance",
    "credit_micros": 20_000_000,
    "verified_at": "2026-12-04T10:00:00.000Z",
}


class Site:
    def __init__(self, answers: list[dict[str, Any] | None]) -> None:
        self.answers = answers
        self.bodies: list[dict[str, Any]] = []

    async def __call__(self, body: dict[str, Any]) -> dict[str, Any] | None:
        self.bodies.append(body)
        await asyncio.sleep(0.2)
        return self.answers.pop(0) if self.answers else page(cursor=body["purchases_after"])


async def one(db: Database, sql: str) -> Any:
    async with db.sessions() as session:
        return (await session.execute(text(sql))).one()


async def balance(db: Database) -> int:
    return (await one(db, "SELECT balance_micros FROM ln_credit_accounts")).balance_micros


async def check_config_and_purchases(db: Database) -> None:
    cursor = f"2026-12-04T10:00:00.000Z|{PURCHASE}"
    # S1: the same purchase on two pages, then again with the cursor unchanged.
    site = Site(
        [
            page(config=config(1), purchases=[PURCHASE_ITEM], cursor=cursor, more=True),
            page(purchases=[PURCHASE_ITEM], cursor=cursor),
            page(purchases=[PURCHASE_ITEM], cursor=cursor),
        ]
    )
    assert (await billing_sync(db, trigger="start", post=site)).ok
    assert site.bodies[0]["config_version"] == 0 and site.bodies[0]["purchases_after"] is None
    assert site.bodies[1]["purchases_after"] == cursor and site.bodies[1]["config_version"] == 1
    assert await balance(db) == 20_000_000
    assert (await billing_sync(db, trigger="interval", post=site)).ok
    assert await balance(db) == 20_000_000
    count = await one(
        db, "SELECT count(*) AS n FROM ln_credit_entries WHERE source LIKE 'purchase:%'"
    )
    assert count.n == 1
    account = await one(db, "SELECT config_version, purchases_cursor FROM ln_credit_accounts")
    assert (account.config_version, account.purchases_cursor) == (1, cursor)
    # B1: the subscription the site reports is stored as is and moves no money.
    sub = await one(db, "SELECT status, current_period_end, wallet FROM ln_subscription")
    assert sub.status == "active" and sub.current_period_end.year == 2099
    assert sub.wallet == "Twallet"


async def check_concurrent(db: Database) -> None:
    # S2: two syncs at once against the same answer apply it once.
    item = {**PURCHASE_ITEM, "id": "e" * 32, "verified_at": "2026-12-05T10:00:00.000Z"}
    answer = page(purchases=[item], cursor=f"2026-12-05T10:00:00.000Z|{'e' * 32}")
    site = Site([answer, dict(answer)])
    before = await balance(db)
    results = await asyncio.gather(
        billing_sync(db, trigger="interval", post=site),
        billing_sync(db, trigger="on_demand", post=site),
    )
    assert all(r.ok for r in results)
    assert await balance(db) == before + 20_000_000
    assert [r.applied for r in results].count(True) == 1


async def check_adjustments(db: Database) -> None:
    # S3: a staff credit and a debit once each, with the staff actor and reason.
    before = await balance(db)
    adjustments = [
        {
            "id": PLUS,
            "micros": 5_000_000,
            "reason": "goodwill",
            "created_by": "staff@example.com",
            "created_at": "2026-12-06T10:00:00.000Z",
        },
        {
            "id": MINUS,
            "micros": -(before + 5_000_000),
            "reason": "correction",
            "created_by": "staff@example.com",
            "created_at": "2026-12-06T10:00:01.000Z",
        },
    ]
    cursor = f"2026-12-06T10:00:01.000Z|{MINUS}"
    site = Site([page(adjustments=adjustments, cursor=cursor)] * 2)
    for _ in range(2):
        assert (await billing_sync(db, trigger="interval", holds=True, post=site)).ok
    assert await balance(db) == 0
    row = await one(
        db, f"SELECT actor, reason FROM ln_credit_entries WHERE source = 'adjust:{PLUS}'"
    )
    assert (row.actor, row.reason) == ("staff@example.com", "goodwill")
    # Below the minimum of the current config: the balance hold is set.
    hold = await one(db, "SELECT hold_reason FROM ln_credit_accounts")
    assert hold.hold_reason == "balance"


async def check_refusals(db: Database) -> None:
    before = await one(db, "SELECT * FROM ln_credit_accounts")
    # A malformed answer, an unknown key and an unreachable site change nothing.
    bad_id = page(purchases=[{**PURCHASE_ITEM, "id": "not-hex"}], cursor="x")
    for answer in (bad_id, {**page(), "extra": 1}, None):
        result = await billing_sync(db, trigger="interval", post=Site([answer]))
        assert not result.ok
    assert await one(db, "SELECT * FROM ln_credit_accounts") == before
    # An invalid config keeps the stored one; a valid newer one is stored and announced (S5).
    broken = {**config(2), "margin_bps": -1}
    await billing_sync(db, trigger="interval", post=Site([page(config=broken)]))
    assert (await one(db, "SELECT config_version FROM ln_credit_accounts")).config_version == 1
    async with db.engine.connect() as listener:
        raw = await listener.get_raw_connection()
        notices: list[str] = []
        driver = raw.driver_connection
        assert driver is not None
        await driver.add_listener("billing_config", lambda *a: notices.append(a[3]))  # type: ignore[union-attr]
        await billing_sync(db, trigger="interval", post=Site([page(config=config(3, "Renamed"))]))
        await asyncio.sleep(0.3)
        assert notices == ["3"]
    async with db.sessions() as session:
        current = await load_current_config(session)
        assert current is not None and current.version == 3
        state = await billing_state(session)
    assert state["model"] == {"display_name": "Renamed"}
    assert state["subscription"]["price_usd"] == "30"
    assert state["topups"] == [{"id": "ten", "price_usd": "10", "credit_usd": "10"}]
    assert state["balance"]["hold_reason"] == "balance"


async def check_payments(db: Database) -> None:
    async with db.sessions() as session:
        current = await load_current_config(session)
    calls: list[dict[str, Any]] = []

    def site(status: int, body: dict[str, Any]) -> Any:
        async def answer(request: dict[str, Any]) -> tuple[int, dict[str, Any]] | None:
            calls.append(request)
            return status, body

        return answer

    async def refused(code: str, *, settings: Any = current, **kwargs: Any) -> None:
        try:
            await submit_payment(settings, **kwargs)
        except LonoraError as error:
            assert error.code == code, error.code
        else:
            raise AssertionError(code)

    # S6: local checks never reach the site; the site's refusals pass through by code.
    ok = site(200, {"ok": True, "payment": {"id": "p", "status": "submitted"}})
    await refused("tx", kind="balance", option_id="ten", tx="0xnope", site=ok)
    await refused("option", kind="balance", option_id="nope", tx=TX, site=ok)
    await refused("option", kind="subscription", option_id="ten", tx=TX, site=ok)
    await refused("no_config", settings=None, kind="subscription", option_id=None, tx=TX, site=ok)
    assert calls == []
    await refused(
        "tx_used", kind="balance", option_id="ten", tx=TX, site=site(409, {"error": "tx_used"})
    )
    await refused(
        "billing_site_unavailable", kind="balance", option_id="ten", tx=TX, site=site(502, {})
    )
    before = await balance(db)
    payment = await submit_payment(current, "balance", "ten", "0x" + TX.upper(), site=ok)
    assert payment["status"] == "submitted" and calls[-1]["tx"] == TX
    assert calls[-1] == {"op": "payment_submit", "kind": "balance", "tx": TX, "option_id": "ten"}
    assert await balance(db) == before


async def check_usage(db: Database) -> None:
    async with db.sessions.begin() as session:
        for call, billing, cost, provider in (
            ("u1", "credits", "0.5", "0.3"),
            ("u2", "credits", "0.25", "0.1"),
            ("u3", "legacy-v1", None, "0.7"),
        ):
            await session.execute(
                text("""INSERT INTO ln_usage_records (id, call_id, space_id, agent_id, provider,
                    model, billing, cost_usd, provider_cost_usd, input_tokens, output_tokens)
                    VALUES (:id, :call, 's', 'agent', 'anthropic', 'm', :billing,
                        CAST(:cost AS numeric), CAST(:provider AS numeric), 10, 5)"""),
                {"id": call, "call": call, "billing": billing, "cost": cost, "provider": provider},
            )
        rows = await usage_rows(session, UsageFilter(agent_id="agent"))
    assert len(rows) == 1
    assert (rows[0]["calls"], rows[0]["cost_usd"], rows[0]["legacy_estimate_usd"]) == (
        3,
        "0.75",
        "0.7",
    )
    assert "provider_cost_usd" not in rows[0]


def check_dev_unmetered() -> None:
    # C7: unmetered calls start only in development.
    for env, exits in (("production", True), (None, True), ("dev", False)):
        settings = test_settings().model_copy(update={"billing": "dev-unmetered", "env": env})
        try:
            refuse_unsafe_billing(settings)
        except SystemExit as stop:
            assert exits and stop.code == 78
        else:
            assert not exits


async def check_routes() -> None:
    # Under v2 billing replaces the provider, model and old usage screens (07 §4.15).
    for engine, present, absent in (
        ("v2", "/api/billing", "/api/providers"),
        ("v1", "/api/providers", "/api/billing"),
    ):
        app = create_app(test_settings().model_copy(update={"engine": engine}))
        paths = set(app.openapi()["paths"])
        await cast(ApiRuntime, app.state.runtime).close()
        assert present in paths and absent not in paths, engine
        assert ("/api/usage/summary" in paths) == (engine == "v1")


async def main() -> None:
    db = Database.connect(test_settings().database_url)
    try:
        await check_config_and_purchases(db)
        await check_concurrent(db)
        await check_adjustments(db)
        await check_refusals(db)
        await check_payments(db)
        await check_usage(db)
        await check_routes()
        check_dev_unmetered()
        print("PASS billing sync, purchases once, adjustments, config versions, payments and usage")
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
