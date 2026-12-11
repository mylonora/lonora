"""v2 thread API (11 §10): protocol 2 message pages with blocks, the legacy projection the
shipped app reads, follow-up, stop, read/unread/snooze marks and notification preferences.
No model is called. Run on a fresh disposable *_test database.
"""

import asyncio
import os
from typing import Any

from alembic.config import Config
from alembic.script import ScriptDirectory
from check_billing_sync import PURCHASE_ITEM, Site, config, page
from check_v2_chat import V2Fixture, scalar
from lonora_agent.models.billing.config_sync import billing_sync
from lonora_agent.runs.messages import create_message
from lonora_agent.runs.thread_reads import UPDATE_TO_ANSWER
from lonora_contracts.threads import PROTOCOL_HEADER
from lonora_security.envelope import RecordCipher
from sqlalchemy import text

V2 = {PROTOCOL_HEADER: "2"}


async def main() -> None:
    os.environ["LONORA_PROVIDER_KEY_ANTHROPIC"] = "scripted-model-has-no-key"
    fixture = await V2Fixture().open()
    db = fixture.runtime.db
    client = fixture.client
    try:
        site = Site([page(config=config(1), purchases=[PURCHASE_ITEM], cursor="c1")])
        assert (await billing_sync(db, trigger="start", holds=True, post=site)).ok
        agent = await fixture.agent("Reader")
        thread = await fixture.conversation(agent)
        tid = thread["id"]
        migrations = ScriptDirectory.from_config(Config("packages/db/alembic.ini"))
        async with db.engine.begin() as connection:
            for revision in ("0203_users_spaces", "0212_push"):
                script = migrations.get_revision(revision)
                assert script is not None
                await connection.run_sync(script.module.backfill)
            await connection.execute(text("UPDATE ln_threads SET kind = 'chat'"))
        # Protocol 2 names the words ``text``.
        sent = await fixture.request(
            "POST", f"/threads/{tid}/messages", {"text": "Check EURUSD.", "client_nonce": "a1"}
        )
        (run_id,) = sent["run_ids"]
        cipher = RecordCipher(fixture.settings.encryption_key.get_secret_value())
        async with db.sessions.begin() as session:
            await create_message(
                session,
                thread_id=tid,
                agent_id=agent["id"],
                role="agent",
                blocks=[{"kind": "text", "text": "**Looking** now."}],
                client_nonce="r1",
                run_id=run_id,
                cipher=cipher,
                tool_history={"tools": [{"secret": "tool-history-never-read"}]},
            )
            await create_message(
                session,
                thread_id=tid,
                agent_id=agent["id"],
                role="agent",
                blocks=[{"kind": "ask", "status": "pending", "text": "Buy 0.1 lot?"}],
                client_nonce="r2",
                run_id=run_id,
            )

        # test_message_page_protocol2
        response = await client.get(f"/api/threads/{tid}/messages", headers=V2)
        assert response.status_code == 200, response.text
        assert (
            "tool-history-never-read" not in response.text and "tool_history" not in response.text
        )
        body = response.json()
        assert body["older_seq"] is None
        roles = [(m["role"], m["blocks"][0]["kind"]) for m in body["messages"]]
        assert roles == [("user", "text"), ("agent", "text"), ("agent", "ask")], roles
        user, reply, ask = body["messages"]
        assert (
            user["author_user_id"] == fixture.owner and user["blocks"][0]["text"] == "Check EURUSD."
        )
        assert reply["author_agent_id"] == agent["id"] and reply["run_id"] == run_id
        older = (
            await client.get(f"/api/threads/{tid}/messages", params={"limit": 1}, headers=V2)
        ).json()
        assert [m["id"] for m in older["messages"]] == [ask["id"]]
        assert older["older_seq"] == ask["seq"]
        before = (
            await client.get(
                f"/api/threads/{tid}/messages",
                params={"before": older["older_seq"], "limit": 1},
                headers=V2,
            )
        ).json()
        assert [m["id"] for m in before["messages"]] == [reply["id"]]
        around = (
            await client.get(
                f"/api/threads/{tid}/messages",
                params={"around": reply["seq"], "limit": 2},
                headers=V2,
            )
        ).json()
        assert [m["id"] for m in around["messages"]] == [user["id"], reply["id"]]

        # test_legacy_projection: the shipped app reads plain text and cannot answer asks.
        legacy: list[dict[str, Any]] = (await client.get(f"/api/threads/{tid}/messages")).json()
        by_id = {item["id"]: item for item in legacy}
        assert by_id[reply["id"]]["role"] == "assistant"
        assert by_id[reply["id"]]["content"] == "**Looking** now."
        assert by_id[ask["id"]]["content"] == f"Buy 0.1 lot?\n\n{UPDATE_TO_ANSWER}"
        assert by_id[ask["id"]]["rich_content"] is None

        # test_snapshot: one read to open a chat, then follow events from its cursor.
        snap = (await client.get(f"/api/threads/{tid}", headers=V2)).json()
        assert snap["thread"]["id"] == tid and snap["seq"] == ask["seq"], snap
        assert [m["id"] for m in snap["messages"]][-2:] == [reply["id"], ask["id"]]
        assert snap["members"] == [] and snap["cursor"] > 0
        assert {run["id"] for run in snap["active_runs"]} <= {run_id}
        assert "options" in (await client.get(f"/api/threads/{tid}")).json()
        replay = (await client.get(f"/api/threads/{tid}/events", headers=V2)).json()
        assert replay["events"] and {e["thread_id"] for e in replay["events"]} == {tid}
        assert replay["cursor"] >= max(e["cursor"] for e in replay["events"])
        tail = await client.get(
            f"/api/threads/{tid}/events", params={"after": replay["cursor"]}, headers=V2
        )
        assert tail.json() == {"events": [], "cursor": replay["cursor"], "more": False}

        # test_inbox: an agent's message shows in both inboxes; protocol 2 adds the state.
        (item,) = [
            i for i in (await client.get("/api/threads/inbox")).json() if i["thread_id"] == tid
        ]
        assert item["last_message"]["role"] == "assistant", item
        assert item["unread_count"] == 2, item
        (item,) = [
            i
            for i in (await client.get("/api/threads/inbox", headers=V2)).json()
            if i["thread_id"] == tid
        ]
        assert {"unread", "pending_ask", "active_run"} <= item.keys(), item

        # follow-up joins the same admission; stop cancels the thread's unfinished runs.
        follow = await client.post(f"/api/threads/{tid}/follow-up", json={"text": "Also GBPUSD."})
        assert follow.status_code == 202, follow.text
        follow_run = follow.json()["run_ids"][0]
        stopped = await fixture.request("POST", f"/threads/{tid}/stop")
        assert stopped["run_ids"] == [follow_run], stopped
        assert (
            await scalar(
                fixture,
                """SELECT count(*) FROM ln_runs WHERE thread_id = :t
                    AND status IN ('queued','leased','running','waiting_input','waiting_takeover')""",
                t=tid,
            )
            == 0
        )
        assert (
            await scalar(fixture, "SELECT error_code FROM ln_runs WHERE id = :id", id=follow_run)
            == "stopped"
        )

        # read (max-wins), unread, snooze
        await fixture.request("POST", f"/threads/{tid}/read", {"seq": ask["seq"]})
        await fixture.request("POST", f"/threads/{tid}/read", {"seq": 1})
        read = await scalar(
            fixture,
            "SELECT unread::text || ':' || last_read_seq FROM ln_thread_reads WHERE thread_id = :t",
            t=tid,
        )
        assert read == f"false:{ask['seq']}", read
        await fixture.request("POST", f"/threads/{tid}/unread")
        assert await scalar(
            fixture, "SELECT unread FROM ln_thread_reads WHERE thread_id = :t", t=tid
        )
        await fixture.request("POST", f"/threads/{tid}/snooze", {"until": "2030-01-01T00:00:00Z"})
        assert await scalar(
            fixture,
            "SELECT snoozed_until IS NOT NULL FROM ln_thread_reads WHERE thread_id = :t",
            t=tid,
        )
        inbox = (await client.get("/api/threads/inbox", headers=V2)).json()
        assert next(row for row in inbox if row["thread_id"] == tid)["snoozed_until"].startswith(
            "2030-01-01T00:00:00"
        )
        await fixture.request("POST", f"/threads/{tid}/snooze", {"until": None})
        assert await scalar(
            fixture, "SELECT snoozed_until IS NULL FROM ln_thread_reads WHERE thread_id = :t", t=tid
        )

        first = await fixture.request("POST", "/chat-lists", {"name": "Markets"})
        second = await fixture.request("POST", "/chat-lists", {"name": "Reports"})
        section = f"/chat-lists/sections/{tid}"
        await fixture.request("PUT", section, {"list_id": first["id"]})
        moved = await client.put(f"/api{section}", json={"list_id": second["id"]})
        assert moved.is_success, moved.text
        members = {row["id"]: row["thread_ids"] for row in moved.json()}
        assert members[first["id"]] == []
        assert members[second["id"]] == [tid]
        cleared = await client.put(f"/api{section}", json={"list_id": None})
        assert cleared.is_success, cleared.text
        assert all(tid not in row["thread_ids"] for row in cleared.json())

        # test_retired: the shipped app's home screens load; other retired paths answer 410.
        for path in ("/api/attention", "/api/owner-actions"):
            assert (await client.get(path)).json() == []
        for method, path in (("POST", "/api/attention/seen"), ("GET", "/api/app-opens")):
            gone = await client.request(method, path)
            assert gone.status_code == 410 and gone.json()["code"] == "endpoint_retired", gone.text
        assert (await client.get("/api/version")).json()["events_protocol"] == 2

        # notification preferences: a member's own row; another space is not found.
        space = await scalar(fixture, "SELECT space_id FROM ln_threads WHERE id = :t", t=tid)
        prefs = await fixture.request("GET", f"/notifications/preferences?space_id={space}")
        assert prefs == {"finish": True, "help": True, "takeover": True}
        changed = await client.put(
            "/api/notifications/preferences",
            params={"space_id": space},
            json={"finish": False, "help": True, "takeover": False},
        )
        assert changed.json() == {"finish": False, "help": True, "takeover": False}
        assert (
            await scalar(
                fixture,
                "SELECT finish FROM ln_notification_prefs WHERE space_id = :s AND user_id = :u",
                s=space,
                u=fixture.owner,
            )
            is False
        )
        missing = await client.get(
            "/api/notifications/preferences", params={"space_id": "no-such-space"}
        )
        assert missing.status_code == 404

        # test_retry: only a failure no tool touched; a second request gets the same run.
        async with db.sessions.begin() as session:
            await session.execute(
                text("UPDATE ln_runs SET status = 'failed', retryable = true WHERE id = :id"),
                {"id": run_id},
            )
        again = await fixture.request("POST", f"/threads/{tid}/retry", {"run_id": run_id})
        assert again["run_id"] != run_id
        assert await fixture.request("POST", f"/threads/{tid}/retry", {"run_id": run_id}) == again
        assert (
            await scalar(fixture, "SELECT run_id FROM ln_messages WHERE id = :id", id=user["id"])
            == again["run_id"]
        )
        refused = await client.post(f"/api/threads/{tid}/retry", json={"run_id": follow_run})
        assert refused.status_code == 409 and refused.json()["code"] == "run_not_retryable"

        # Protocol 2 send answers with the message, its run, seq and the event cursor.
        sent2 = await client.post(
            f"/api/threads/{tid}/messages",
            json={"text": "And gold?", "client_nonce": "a2"},
            headers=V2,
        )
        assert sent2.status_code == 202, sent2.text
        body2 = sent2.json()
        assert body2["message_id"] and body2["seq"] > ask["seq"] and body2["cursor"] > 0, body2
        print(
            "PASS v2 thread API: pages, snapshot, events, inbox, legacy projection,"
            " follow-up, stop, marks, prefs, retired paths, retry, send"
        )
    finally:
        await client.aclose()


if __name__ == "__main__":
    asyncio.run(main())
