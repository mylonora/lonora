"""v2 push (11 §8.7): which runs notify whom, preferences, mute and snooze, the billing push
once per transition with no thread, and the FCM job against a fake transport. No model is
called. Run on a fresh disposable *_test database.
"""

import asyncio
import json
import os
from pathlib import Path
from typing import Any, cast

import httpx
from alembic.config import Config
from alembic.script import ScriptDirectory
from check_billing_sync import PURCHASE_ITEM, Site, config, page
from check_v2_chat import V2Fixture, scalar
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from lonora_agent.models.billing.config_sync import billing_sync
from lonora_agent.models.billing.hold import HoldState, notify_owner
from lonora_agent.notifications.push import (
    DATA_MAX_BYTES,
    PUSH_JOB,
    FcmPushProvider,
    notify_run,
)
from lonora_agent.runs.claim import load_run
from lonora_agent.runs.service import RunRecord
from lonora_contracts.domain import new_id, utcnow
from lonora_security.secrets import SecretCipher
from sqlalchemy import text

FCM = "f" * 40 + ":" + "A" * 120
PHONE = "phone-0123456789abcdef"


async def jobs(fixture: V2Fixture) -> list[dict[str, Any]]:
    async with fixture.runtime.db.sessions() as session:
        rows = (
            await session.execute(
                text("""SELECT key, result FROM ln_effect_receipts
                    WHERE key LIKE 'job:push:%' ORDER BY key""")
            )
        ).all()
    return [{"key": row.key, **dict(row.result)} for row in rows]


async def clear(fixture: V2Fixture) -> None:
    async with fixture.runtime.db.sessions.begin() as session:
        await session.execute(text("DELETE FROM ln_effect_receipts WHERE key LIKE 'job:push:%'"))


async def pushed(fixture: V2Fixture, run: RunRecord, kind: Any, **update: Any) -> list[str]:
    """Who a notice of this kind reaches, by delivery data, for the run changed by ``update``."""
    await clear(fixture)
    async with fixture.runtime.db.sessions.begin() as session:
        await notify_run(
            session,
            run.model_copy(update=update),
            kind,
            body="**Done:** the report is ready.",
            delivery_id=f"{kind}:{new_id()}",
        )
    return [job["key"] for job in await jobs(fixture)]


async def main() -> None:
    os.environ["LONORA_PROVIDER_KEY_ANTHROPIC"] = "scripted-model-has-no-key"
    fixture = await V2Fixture().open()
    db = fixture.runtime.db
    try:
        site = Site([page(config=config(1), purchases=[PURCHASE_ITEM], cursor="c1")])
        assert (await billing_sync(db, trigger="start", holds=True, post=site)).ok
        agent = await fixture.agent("Pusher")
        thread = await fixture.conversation(agent)
        migrations = ScriptDirectory.from_config(Config("packages/db/alembic.ini"))
        async with db.engine.begin() as connection:
            for revision in ("0203_users_spaces", "0212_push"):
                script = migrations.get_revision(revision)
                assert script is not None
                await connection.run_sync(script.module.backfill)
            await connection.execute(text("UPDATE ln_threads SET kind = 'chat'"))
        registered = await fixture.client.put(
            f"/api/push/devices/{PHONE}",
            json={
                "provider": "fcm",
                "token": FCM,
                "platform": "android",
                "presentation": "android_sender",
                "app_version": "2.0.0",
            },
        )
        assert registered.status_code == 200, registered.text
        device = await scalar(
            fixture, "SELECT provider || ':' || user_id || ':' || app_version FROM ln_push_devices"
        )
        assert device == f"fcm:{fixture.owner}:2.0.0", device
        sent = await fixture.request(
            "POST",
            f"/threads/{thread['id']}/messages",
            {"content": "Run the report.", "client_nonce": "push-1"},
        )
        async with db.sessions() as session:
            run = await load_run(session, sent["run_ids"][0])
        assert run is not None
        space = run.space_id
        # A second member of the space, without a phone.
        member = new_id()
        async with db.sessions.begin() as session:
            await session.execute(
                text("""INSERT INTO ln_users (id, email, name, created_at)
                    VALUES (:id, :email, 'Member', now())"""),
                {"id": member, "email": f"{member}@example.com"},
            )
            await session.execute(
                text("""INSERT INTO ln_space_members (space_id, user_id, role)
                    VALUES (:space, :user, 'member')"""),
                {"space": space, "user": member},
            )
        phone = await scalar(fixture, "SELECT token_hash FROM ln_push_devices")

        def phones(keys: list[str]) -> list[str]:
            return [key.rsplit(":", 1)[1] for key in keys]

        # test_notify_kinds_by_trigger
        assert phones(await pushed(fixture, run, "completion")) == [phone]
        assert phones(await pushed(fixture, run, "failure")) == [phone]
        assert phones(await pushed(fixture, run, "help")) == [phone]
        for trigger in ("helper", "tickets", "created"):
            assert await pushed(fixture, run, "completion", trigger=trigger) == [], trigger
        for trigger in ("helper", "tickets"):
            assert await pushed(fixture, run, "failure", trigger=trigger) == [], trigger
        assert phones(await pushed(fixture, run, "failure", trigger="created")) == [phone]
        assert phones(await pushed(fixture, run, "help", trigger="tickets")) == [phone]
        # A failure the billing hold caused is never pushed: the hold pushed once.
        assert await pushed(fixture, run, "failure", error_code="billing_hold") == []
        # test_completion_goes_to_all_members_help_to_run_user: the member's run still
        # announces its reply to the owner; its question goes to the member alone.
        assert phones(await pushed(fixture, run, "completion", user_id=member)) == [phone]
        assert await pushed(fixture, run, "help", user_id=member) == []
        assert (
            await pushed(fixture, run, "completion", user_id=member, trigger="agent_message") == []
        )
        # test_muted_thread_suppresses_completion_not_help
        async with db.sessions.begin() as session:
            await session.execute(
                text("""INSERT INTO ln_thread_prefs (owner_id, thread_id, muted, updated_at)
                    VALUES (:o, :t, true, now()) ON CONFLICT (owner_id, thread_id)
                    DO UPDATE SET muted = true"""),
                {"o": fixture.owner, "t": thread["id"]},
            )
        assert await pushed(fixture, run, "completion") == []
        assert phones(await pushed(fixture, run, "help")) == [phone]
        async with db.sessions.begin() as session:
            await session.execute(text("UPDATE ln_thread_prefs SET muted = false"))
            # test_prefs_disable_finish: finish covers completion and failure only.
            await session.execute(
                text("""UPDATE ln_notification_prefs SET finish = false
                    WHERE space_id = :s AND user_id = :u"""),
                {"s": space, "u": fixture.owner},
            )
        assert await pushed(fixture, run, "completion") == []
        assert await pushed(fixture, run, "failure") == []
        assert phones(await pushed(fixture, run, "takeover")) == [phone]
        async with db.sessions.begin() as session:
            await session.execute(text("UPDATE ln_notification_prefs SET finish = true"))
            # A snoozed thread holds completions only.
            await session.execute(
                text("""INSERT INTO ln_thread_reads (thread_id, user_id, space_id, snoozed_until)
                    VALUES (:t, :u, :s, now() + interval '1 hour')"""),
                {"t": thread["id"], "u": fixture.owner, "s": space},
            )
        assert await pushed(fixture, run, "completion") == []
        assert phones(await pushed(fixture, run, "help")) == [phone]
        async with db.sessions.begin() as session:
            await session.execute(text("DELETE FROM ln_thread_reads"))

        path = f"/agents/{agent['id']}"
        assert (await fixture.request("GET", path))["notifications_enabled"] is True
        assert (await fixture.request("PATCH", path, {"notifications_enabled": False}))[
            "notifications_enabled"
        ] is False
        assert (await fixture.request("GET", path))["notifications_enabled"] is False
        listed = cast(list[dict[str, Any]], (await fixture.client.get("/api/agents")).json())
        assert (
            next(row for row in listed if row["id"] == agent["id"])["notifications_enabled"]
            is False
        )
        assert await pushed(fixture, run, "completion") == []
        assert await pushed(fixture, run, "help") == []
        assert phones(await pushed(fixture, run, "takeover")) == [phone]
        assert (await fixture.request("PATCH", path, {"notifications_enabled": True}))[
            "notifications_enabled"
        ] is True

        # test_fcm_payload_limits_and_collapse_key / test_no_reasoning_in_push_body
        await clear(fixture)
        async with db.sessions.begin() as session:
            await notify_run(
                session,
                run,
                "completion",
                body="# Report\n" + "Long *answer* with sk-ant-" + "x" * 40 + " " + "y" * 900,
                delivery_id="completion:limits",
            )
        (job,) = await jobs(fixture)
        assert job["kind"] == PUSH_JOB
        message = job["payload"]["message"]
        data = message["data"]
        assert len(data["body"]) <= 180 and "#" not in data["body"] and "*" not in data["body"]
        assert "sk-ant-" + "x" * 40 not in data["body"]
        assert data["title"].endswith("finished") and len(data["title"]) <= 100
        assert len(json.dumps(data).encode()) <= DATA_MAX_BYTES
        assert all(isinstance(value, str) for value in data.values())
        assert message["android"] == {
            "priority": "NORMAL",
            "collapse_key": thread["id"],
            "ttl": "86400s",
        }
        # test_push_idempotent_per_delivery: the same notice again adds nothing.
        async with db.sessions.begin() as session:
            await notify_run(
                session, run, "completion", body="again", delivery_id="completion:limits"
            )
        assert len(await jobs(fixture)) == 1

        # test_billing_push_once_per_transition / _resumed_once / _has_no_thread
        await clear(fixture)
        since = utcnow()
        async with db.sessions.begin() as session:
            await session.execute(
                text(
                    "UPDATE ln_notification_prefs SET finish = false, help = false, takeover = false"
                )
            )
            for _ in range(2):
                await notify_owner(session, "billing.hold.balance", HoldState("balance", since))
        billing = await jobs(fixture)
        assert [job["key"].rsplit(":", 1)[1] for job in billing] == [phone], billing
        data = billing[0]["payload"]["message"]["data"]
        assert "thread_id" not in data and data["hold_reason"] == "balance"
        assert data["kind"] == "billing" and data["key"] == "billing.hold.balance"
        android = billing[0]["payload"]["message"]["android"]
        assert android["collapse_key"] == "billing" and android["priority"] == "HIGH"
        async with db.sessions.begin() as session:
            await notify_owner(
                session, "billing.hold.subscription", HoldState("subscription", since)
            )
        assert len(await jobs(fixture)) == 2

        # The FCM job: sent with the phone's token; an unregistered token removes the phone;
        # a server error is retried by the job runner.
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        account = Path(os.environ.get("TMPDIR", "/tmp")) / f"fcm-{new_id()}.json"
        account.write_text(
            json.dumps(
                {
                    "client_email": "push@example.iam.gserviceaccount.com",
                    "token_uri": "https://oauth2.example.test/token",
                    "private_key": key.private_bytes(
                        serialization.Encoding.PEM,
                        serialization.PrivateFormat.PKCS8,
                        serialization.NoEncryption(),
                    ).decode(),
                }
            )
        )
        sends: list[dict[str, Any]] = []
        answers = [httpx.Response(200, json={"name": "ok"})]

        def transport(request: httpx.Request) -> httpx.Response:
            if request.url.host == "oauth2.example.test":
                return httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
            sends.append(json.loads(request.content))
            return answers.pop(0)

        provider = FcmPushProvider(
            db,
            SecretCipher(fixture.settings.encryption_key.get_secret_value()),
            "lonora-test",
            account,
            client=httpx.AsyncClient(transport=httpx.MockTransport(transport)),
        )
        payload = (await jobs(fixture))[0]["payload"]
        await provider(payload)
        assert sends[0]["message"]["token"] == FCM
        answers.append(httpx.Response(503))
        try:
            await provider(payload)
        except RuntimeError:
            pass
        else:
            raise AssertionError("a server error is retried")
        answers.append(
            httpx.Response(
                404,
                json={
                    "error": {
                        "status": "NOT_FOUND",
                        "details": [{"errorCode": "UNREGISTERED"}],
                    }
                },
            )
        )
        await provider(payload)
        # test_unregistered_token_deleted
        assert (
            await scalar(
                fixture, "SELECT count(*) FROM ln_push_devices WHERE owner_id = :o", o=fixture.owner
            )
            == 0
        )
        account.unlink()
        print("PASS v2 push: kinds by trigger, recipients, mute, prefs, snooze, limits, billing")
    finally:
        await fixture.client.aclose()


if __name__ == "__main__":
    asyncio.run(main())
