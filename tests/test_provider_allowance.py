import asyncio
import json
import subprocess
from datetime import timedelta
from math import isclose
from typing import Any, Literal

import pytest
from check_streaming import Fixture
from lonora_agent.workspace_usage import claude_window, program_windows, reported_windows
from lonora_contracts.domain import new_id, utcnow
from lonora_contracts.model_catalog import PlanUsageWindow, ProviderAccount
from lonora_contracts.usage import TokenUsage
from lonora_db.provider_accounts import account_key, put_provider_account
from lonora_db.provider_usage import current_reading, subscription_allowance, usage_key
from lonora_db.schema import SettingRow
from lonora_llm_usage.models import UsageRecord
from lonora_llm_usage.store import save_usage


@pytest.mark.asyncio
async def test_usage_reading_is_shared_backs_off_and_a_reconnect_invalidates_it() -> None:
    fixture = await Fixture().open()
    db = fixture.runtime.db
    account = ProviderAccount(
        id=new_id(),
        provider="gemini_subscription",
        name="Allowance test",
        access="subscription",
        status="connected",
    )
    moment = utcnow()
    reading = PlanUsageWindow(kind="weekly", remaining=0.25, resets_at=moment + timedelta(days=1))
    reading_started, release_read = asyncio.Event(), asyncio.Event()
    reads = 0
    failure = False

    async def read() -> list[PlanUsageWindow]:
        nonlocal reads
        reads += 1
        reading_started.set()
        await release_read.wait()
        if failure:
            raise TimeoutError()
        return [reading]

    try:
        async with db.sessions() as session, session.begin():
            await put_provider_account(session, fixture.owner, account)
        first = asyncio.create_task(
            subscription_allowance(db, fixture.owner, account, read, now=lambda: moment)
        )
        await reading_started.wait()
        during = await subscription_allowance(db, fixture.owner, account, read, now=lambda: moment)
        assert not during.windows and reads == 1
        assert during.public()["state"] == "checking"
        release_read.set()
        assert (await first).windows == [reading]
        assert (
            await subscription_allowance(db, fixture.owner, account, read, now=lambda: moment)
        ).public()["state"] == "reported"
        assert reads == 1

        failure = True
        moment += timedelta(minutes=5)
        failed = await subscription_allowance(db, fixture.owner, account, read, now=lambda: moment)
        assert failed.windows == [reading]
        assert failed.next_read == moment + timedelta(minutes=10) and reads == 2
        moment += timedelta(minutes=9)
        assert (
            await subscription_allowance(db, fixture.owner, account, read, now=lambda: moment)
        ).windows == [reading]
        assert reads == 2

        moment += timedelta(minutes=1)
        failure = False
        reading_started.clear()
        release_read.clear()
        pending = asyncio.create_task(
            subscription_allowance(db, fixture.owner, account, read, now=lambda: moment)
        )
        await reading_started.wait()
        async with db.sessions() as session, session.begin():
            rotated = account.model_copy(update={"connection_revision": 1})
            await put_provider_account(session, fixture.owner, rotated)
            assert not (await current_reading(session, fixture.owner, rotated)).windows
        release_read.set()
        assert not (await pending).windows
        assert reads == 3
    finally:
        release_read.set()
        async with db.sessions() as session, session.begin():
            for key in (
                account_key(fixture.owner, account.id),
                usage_key(fixture.owner, account.id),
            ):
                row = await session.get(SettingRow, key)
                if row is not None:
                    await session.delete(row)
        await fixture.close()


@pytest.mark.asyncio
async def test_account_usage_api_groups_paid_requests_and_reports_missing_subscription_data() -> (
    None
):
    fixture = await Fixture().open()
    db = fixture.runtime.db
    accounts: list[ProviderAccount] = []
    try:
        for provider in ("openai", "opencode"):
            data = await fixture.request(
                "POST",
                f"/providers/{provider}/accounts",
                {"name": provider, "access": "api_key" if provider == "openai" else "free"},
            )
            accounts.append(ProviderAccount.model_validate(data))
        first, second = (
            await fixture.agent("First usage agent"),
            await fixture.agent("Second usage agent"),
        )
        for agent, count in ((first, 1000), (second, 2000)):
            thread = await fixture.conversation(agent)
            run = await fixture.run(agent, thread)
            await save_usage(
                db,
                fixture.owner,
                agent["id"],
                thread["id"],
                UsageRecord(
                    run["id"],
                    "openai",
                    "gpt-6.2-sol",
                    TokenUsage(input_tokens=count, output_tokens=20),
                    account_id=accounts[0].id,
                ),
            )
        path = f"/providers/openai/accounts/{accounts[0].id}/usage"
        totals = await fixture.request("GET", path)
        assert totals["kind"] == "api_key"
        assert totals["today"]["requests"] == totals["month"]["requests"] == 2
        assert totals["today"]["tokens"] == 3040 and totals["today"]["cost_usd"] > 0
        one = await fixture.request("GET", path + f"?agent_id={second['id']}")
        assert one["today"]["requests"] == 1 and one["today"]["tokens"] == 2020
        original_thread = await fixture.conversation(first)
        original_run = await fixture.run(first, original_thread)
        await save_usage(
            db,
            fixture.owner,
            first["id"],
            original_thread["id"],
            UsageRecord(
                original_run["id"],
                "openai",
                "gpt-6.2-sol",
                TokenUsage(input_tokens=1500),
            ),
        )
        old_key = await fixture.request(
            "GET", f"/providers/openai/accounts/legacy/usage?agent_id={first['id']}"
        )
        assert old_key["today"]["requests"] == 1 and old_key["today"]["tokens"] == 1500
        assert (await fixture.request("GET", path))["today"]["requests"] == 2
        assert await fixture.request(
            "GET", f"/providers/opencode/accounts/{accounts[1].id}/usage"
        ) == {
            "kind": "subscription",
            "state": "unreported",
            "windows": [],
            "checked_at": None,
        }
    finally:
        async with db.sessions() as session, session.begin():
            for account in accounts:
                row = await session.get(SettingRow, account_key(fixture.owner, account.id))
                if row is not None:
                    await session.delete(row)
        await fixture.close()


@pytest.mark.asyncio
async def test_chatgpt_direct_sign_in_does_not_report_allowance() -> None:
    fixture = await Fixture().open()
    db = fixture.runtime.db
    account = ProviderAccount(
        id=new_id(),
        provider="openai_chatgpt",
        name="Direct ChatGPT sign-in",
        access="subscription",
        status="connected",
    )
    try:
        async with db.sessions() as session, session.begin():
            await put_provider_account(session, fixture.owner, account)
        for account_id in ("legacy", account.id):
            data = await fixture.request(
                "GET", f"/providers/{account.provider}/accounts/{account_id}/usage"
            )
            assert data["kind"] == "subscription"
            assert data["state"] == "unreported" and data["windows"] == []
    finally:
        async with db.sessions() as session, session.begin():
            row = await session.get(SettingRow, account_key(fixture.owner, account.id))
            if row is not None:
                await session.delete(row)
        await fixture.close()


def test_allowance_preserves_real_windows_and_refuses_unknown_numbers() -> None:
    reset = (utcnow() + timedelta(days=2)).isoformat()
    claude = claude_window({"rateLimitType": "five_hour", "status": "rejected", "resetsAt": reset})
    assert claude is not None and claude.remaining == 0
    windows = reported_windows(
        {
            "rateLimits": {
                "primary": {"usedPercent": 60, "windowDurationMins": 300, "resetsAt": reset},
                "secondary": {"usedPercent": 90, "windowDurationMins": 10080, "resetsAt": reset},
                "included": {"resetTime": reset},
            }
        }
    )
    assert [window.kind for window in windows] == ["short", "weekly"]
    assert isclose(min(window.remaining for window in windows), 0.1)


@pytest.mark.parametrize(
    ("provider", "arguments"),
    [
        (
            "gemini_subscription",
            ["--print", "/usage", "--output-format", "json", "--print-timeout", "15s"],
        ),
        ("grok_subscription", ["usage", "--json"]),
    ],
)
def test_program_allowance_calls_the_native_usage_command(
    provider: Literal["gemini_subscription", "grok_subscription"],
    arguments: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reset = utcnow() + timedelta(days=2)
    window = {"kind": "weekly", "remainingFraction": 0.3, "resetsAt": reset.isoformat()}

    def command(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        assert cmd[1:] == arguments
        assert kwargs["stdin"] == subprocess.DEVNULL
        assert "LONORA_ENCRYPTION_KEY" not in kwargs["env"]
        return subprocess.CompletedProcess(cmd, 0, json.dumps({"windows": [window]}).encode(), b"")

    monkeypatch.setattr(subprocess, "run", command)
    assert program_windows(provider) == [
        PlanUsageWindow(kind="weekly", remaining=0.3, resets_at=reset)
    ]


def test_grok_without_a_native_report_stays_unreported(monkeypatch: pytest.MonkeyPatch) -> None:
    def command(cmd: list[str], **_: Any) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(
            cmd, 1, b"", b"Error: `grok usage` can't show your plan's usage here yet."
        )

    monkeypatch.setattr(subprocess, "run", command)
    assert program_windows("grok_subscription") == []
