"""v2 open work (08 §§5-7): the scratchpad's limits and prompt context, the follow-up
instruction only for a person's turn, the daily check-in (once a day, nothing but its safe
tools, parking forgotten work, backing off after a failure, idle during a billing hold), the
stuck-work overrides, and tickets (numbering, references, who wakes). No model is called.
Run on a fresh disposable *_test database.
"""

import asyncio
import json
import os
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any, cast

from alembic.config import Config
from alembic.script import ScriptDirectory
from check_billing_sync import PURCHASE_ITEM, Site, config, page
from check_v2_chat import V2Fixture, scalar
from check_v2_mcp import ENDPOINT, FakeServer, any_url
from jsonschema import Draft202012Validator
from lonora_agent.autonomy import routines, scratchpad, tickets
from lonora_agent.autonomy import tools as work_tools
from lonora_agent.autonomy.check_in import sweep_check_ins
from lonora_agent.engine.tools import AgentToolResult
from lonora_agent.models.billing.config_sync import billing_sync
from lonora_agent.prompts.work_prompt import CHECK_IN_TOOL_NOT_ALLOWED
from lonora_agent.runs.assembly import RunAssembly
from lonora_agent.runs.claim import Claim, load_run
from lonora_agent.runs.service import create_run
from lonora_agent.runs.stuck import StuckWorkPolicy
from lonora_agent.runtime.port import ToolRoute
from lonora_agent.tools.mcp.connector import McpConnector
from lonora_agent.tools.mcp.servers import create_server
from lonora_agent.tools.run import ToolRun
from lonora_security.envelope import RecordCipher
from lonora_security.secrets import SecretBox
from sqlalchemy import text

FOLLOW_UP = "Do not wait to be asked about open loops."


def body(result: Any) -> dict[str, Any]:
    return json.loads(result.content[0].text)


def check_limits() -> None:
    tools = {tool.name: tool for tool in (*work_tools.SCRATCHPAD_TOOLS, *work_tools.TICKET_TOOLS)}

    def valid(name: str, args: dict[str, Any]) -> bool:
        return bool(Draft202012Validator(tools[name].parameters).is_valid(args))  # pyright: ignore[reportUnknownMemberType]

    assert valid("scratchpad_add", {"title": "t" * 200, "notes": "n" * 4000})
    assert not valid("scratchpad_add", {"title": "t" * 201})
    assert not valid("scratchpad_add", {"title": "t", "notes": "n" * 4001})
    assert not valid("scratchpad_add", {"title": "t", "status": "done"})
    assert not valid("ticket_create", {"title": "t" * 201})
    assert not valid("ticket_comment", {"id": "x", "body": "b" * 10001})
    assert StuckWorkPolicy.from_env({}) == StuckWorkPolicy()
    policy = StuckWorkPolicy.from_env(
        {"LONORA_STUCK_WORK_NOTIFY_MS": "1000", "LONORA_STUCK_WORK_EXPIRE_MS": str(10**12)}
    )
    assert (policy.notify_after, policy.expire_after) == (60, 30 * 24 * 60 * 60)


async def main() -> None:
    check_limits()
    os.environ["LONORA_PROVIDER_KEY_ANTHROPIC"] = "scripted-model-has-no-key"
    fixture = await V2Fixture().open()
    db = fixture.runtime.db
    assembly = RunAssembly(db, RecordCipher(fixture.settings.encryption_key.get_secret_value()))
    try:
        site = Site([page(config=config(1), purchases=[PURCHASE_ITEM], cursor="c1")])
        assert (await billing_sync(db, trigger="start", holds=True, post=site)).ok
        lead = await fixture.agent("Lead")
        builder = await fixture.agent("Builder")
        threads = {
            agent["id"]: (await fixture.conversation(agent))["id"] for agent in (lead, builder)
        }
        tenancy = ScriptDirectory.from_config(Config("packages/db/alembic.ini")).get_revision(
            "0203_users_spaces"
        )
        assert tenancy is not None
        async with db.engine.begin() as connection:
            await connection.run_sync(tenancy.module.backfill)
            await connection.execute(text("UPDATE ln_threads SET kind = 'chat'"))
        space, user = (
            await scalar(fixture, "SELECT space_id FROM ln_agents WHERE id = :id", id=lead["id"]),
            await scalar(fixture, "SELECT user_id FROM ln_space_members WHERE role = 'owner'"),
        )
        tool_run = ToolRun(
            db=db,
            run_id="none",
            agent_id=lead["id"],
            space_id=space,
            user_id=user,
            helper=False,
            thread_id=threads[lead["id"]],
        )

        async def prepared(trigger: str, nonce: str, chosen: RunAssembly = assembly) -> Any:
            async with db.sessions.begin() as session:
                run = await create_run(
                    session,
                    thread_id=threads[lead["id"]],
                    agent_id=lead["id"],
                    user_id=user,
                    trigger=cast(Any, trigger),
                    prompt="Hello",
                    source_message_id=None,
                    client_nonce=nonce,
                )
                record = await load_run(session, run.id)
            return await chosen.prepare(cast(Claim, SimpleNamespace(run=record)))

        # Scratchpad: items are the agent's own, the prompt carries the open ones.
        item = body(await scratchpad.scratchpad_add(tool_run, {"title": "Send the deck"}))["item"]
        other = body(await scratchpad.scratchpad_add(tool_run, {"title": "Book <room>"}))["item"]
        await scratchpad.scratchpad_complete(tool_run, {"id": other["id"]})
        mine = body(await scratchpad.scratchpad_list(tool_run, {}))["items"]
        assert [entry["title"] for entry in mine] == ["Send the deck"], mine
        theirs = ToolRun(**{**tool_run.__dict__, "agent_id": builder["id"]})
        assert "error" in body(await scratchpad.scratchpad_complete(theirs, {"id": item["id"]}))

        person = await prepared("user", "work-user")
        assert FOLLOW_UP in person.instructions and "Send the deck" in person.prompt
        assert "scratchpad_add" in {tool.name for tool in person.tools}
        routine = await prepared("routine", "work-routine")
        assert FOLLOW_UP not in routine.instructions
        assert "Send the deck" in routine.instructions and "Send the deck" not in routine.prompt
        assert "create_agent" in routine.unavailable_tools, routine.unavailable_tools

        # Trading tools in the Worker: with no account all are found with find_tool (09 §1).
        trading = RunAssembly(assembly.db, assembly.cipher, trading=lambda _o, _c: lambda _i: None)
        offered = await prepared("user", "work-trading", trading)
        listed = {tool.name for tool in offered.tools}
        assert {"find_tool", "use_tool", "read_tool_result", "scratchpad_add"} <= listed
        assert "trade_execute" not in listed and "trade_execute" in offered.deferred_tools
        assert [tool.name for tool in await offered.search_tools("buy")][0] == "trade_execute"
        assert offered.summarize_call is not None and offered.reconcile_call is not None

        # MCP servers in the Worker: offered by their own names, routed and carded (09 §2).
        box = SecretBox(fixture.settings.encryption_key.get_secret_value())
        async with db.sessions.begin() as session:
            server_id, _ = await create_server(
                session, space_id=space, user_id=user, agent_id=lead["id"], name="Linear",
                endpoint=ENDPOINT, header_names=[], assign_to_self=True,
            )  # fmt: skip
        mcp = McpConnector(db, box, client=FakeServer().client, check_url=any_url)
        offered = await prepared("user", "work-mcp", RunAssembly(db, assembly.cipher, mcp=mcp))
        listed = {tool.name for tool in offered.tools}
        assert {"mcp__linear__get_issue", "mcp__linear__create_issue"} <= listed, listed
        create = next(tool for tool in offered.tools if tool.name == "mcp__linear__create_issue")
        assert offered.summarize_call is not None and offered.execute_tool is not None
        card = await offered.summarize_call(create, {}, "key")
        assert card is not None and card.facts == {"server_id": server_id, "revision": 1}
        called = cast(
            AgentToolResult,
            await offered.execute_tool(
                "mcp__linear__get_issue", {}, "x", ToolRoute("mcp"), cast(Any, None)
            ),
        )
        assert "called get_issue" in str(called.content), called

        # Check-in: stale open work gets one check-in a day that can do nothing but ask.
        now = datetime.now(UTC)
        async with db.sessions.begin() as session:
            await session.execute(
                text("UPDATE ln_scratchpad_items SET updated_at = :at WHERE id = :id"),
                {"at": now - timedelta(hours=13), "id": item["id"]},
            )
            assert await sweep_check_ins(session, now) == 1
            assert await sweep_check_ins(session, now) == 0
        check_in = await scalar(
            fixture, "SELECT id FROM ln_runs WHERE client_nonce LIKE 'strategic-initiative:%'"
        )
        assert "Send the deck" in await scalar(
            fixture, "SELECT prompt FROM ln_runs WHERE id = :id", id=check_in
        )
        async with db.sessions() as session:
            record = await load_run(session, check_in)
        request = await assembly.prepare(cast(Claim, SimpleNamespace(run=record)))
        assert [tool.name for tool in request.tools] == [
            "ask_user"
        ] and FOLLOW_UP not in request.instructions
        assert request.execute_tool is not None
        refused = cast(
            AgentToolResult,
            await request.execute_tool(
                "trade_execute", {}, "x", ToolRoute("trading"), cast(Any, None)
            ),
        )
        assert refused.is_error and CHECK_IN_TOOL_NOT_ALLOWED in str(refused.content)

        # A failed check-in waits a week, unless the failure was the billing hold.
        tomorrow = now + timedelta(days=1, minutes=5)
        async with db.sessions.begin() as session:
            await session.execute(
                text("UPDATE ln_runs SET status = 'failed', error_code = 'x' WHERE id = :id"),
                {"id": check_in},
            )
            assert await sweep_check_ins(session, tomorrow) == 0
            await session.execute(
                text("UPDATE ln_runs SET error_code = 'billing_hold' WHERE id = :id"),
                {"id": check_in},
            )
            assert await sweep_check_ins(session, tomorrow) == 1

        # Work untouched for two weeks is parked, unless a pending follow-up names it.
        later = now + timedelta(days=15)
        followed = body(await scratchpad.scratchpad_add(tool_run, {"title": "Chase the quote"}))
        created = await routines.schedule_create(
            tool_run,
            {"name": "Quote", "prompt": "Check the quote.", "delayMinutes": 60, "inChat": True},
        )
        routine_id = body(created)["routineId"]
        async with db.sessions.begin() as session:
            await session.execute(
                text("UPDATE ln_scratchpad_items SET notes = :notes WHERE id = :id"),
                {"notes": f"follow-up {routine_id}", "id": followed["item"]["id"]},
            )
            await sweep_check_ins(session, later)
            statuses = dict(
                (await session.execute(text("SELECT title, status FROM ln_scratchpad_items"))).all()
            )
        assert statuses["Send the deck"] == "parked", statuses
        assert statuses["Chase the quote"] == "open", statuses

        # No check-in starts while billing is on hold.
        async with db.sessions.begin() as session:
            await session.execute(
                text("UPDATE ln_scratchpad_items SET status = 'open', updated_at = :at"),
                {"at": later - timedelta(days=1)},
            )
            await session.execute(
                text("UPDATE ln_credit_accounts SET hold_reason = 'balance', hold_since = now()")
            )
            assert await sweep_check_ins(session, later + timedelta(days=2)) == 0
            await session.execute(
                text("UPDATE ln_credit_accounts SET hold_reason = NULL, hold_since = NULL")
            )

        # Tickets: numbered per board, found by reference; only another owner wakes.
        first = body(await tickets.ticket_create(tool_run, {"title": "Draft the plan"}))
        second = body(
            await tickets.ticket_create(tool_run, {"title": "Review", "owner_agent_id": lead["id"]})
        )
        assert (first["ticket"]["ref"], second["ticket"]["ref"]) == ("LON-1", "LON-2"), second
        assert body(await tickets.ticket_get(tool_run, {"ref": "lon-2"}))["ticket"]["title"] == (
            "Review"
        )
        assert "error" in body(await tickets.ticket_get(tool_run, {"ref": "LON-9"}))
        wakes = "SELECT count(*) FROM ln_runs WHERE trigger = 'tickets'"
        assert await scalar(fixture, wakes) == 0
        moved = {"id": "LON-1", "owner_agent_id": builder["id"]}
        await tickets.ticket_update(tool_run, moved)
        await tickets.ticket_update(tool_run, {"id": "LON-1", "status": "doing"})
        assert await scalar(fixture, wakes) == 1
        assert (
            await scalar(fixture, "SELECT agent_id FROM ln_runs WHERE trigger = 'tickets'")
            == builder["id"]
        )

        # The person's board (the Tasks tab): a ticket given to an agent wakes it, the comment
        # names the person, closing sets the completion time, and refusals are client errors.
        board = fixture.client
        ticket = {
            "title": "Check the hedge",
            "agent_id": builder["id"],
            "origin_thread_id": threads[lead["id"]],
        }
        refused = await board.post(
            "/api/board/tickets", json={**ticket, "origin_thread_id": "unavailable-thread"}
        )
        assert refused.status_code == 404, refused.text
        answer = await board.post("/api/board/tickets", json=ticket)
        assert answer.status_code == 201, answer.text
        added = answer.json()
        assert (added["ref"], added["created_by_user_id"]) == ("LON-3", user), added
        assert await scalar(fixture, wakes) == 2
        mine = await board.get("/api/board/tickets", params={"agent_id": builder["id"]})
        assert [row["ref"] for row in mine.json()["tickets"]] == ["LON-3", "LON-1"], mine.text
        origins = [(r["origin_thread_id"], r["origin_run_id"]) for r in mine.json()["tickets"]]
        assert origins == [(threads[lead["id"]], None), (threads[lead["id"]], "none")], origins
        note = await board.post("/api/board/tickets/LON-3/comments", json={"body": "Demo only"})
        assert note.status_code == 201, note.text
        author = "SELECT author_user_id FROM ln_ticket_comments WHERE body = 'Demo only'"
        assert await scalar(fixture, author) == user
        closed = (await board.patch("/api/board/tickets/lon-3", json={"status": "closed"})).json()
        assert closed["status"] == "closed" and closed["completed_at"], closed
        assert (await board.get("/api/board/tickets/LON-99")).status_code == 404
        assert (await board.patch("/api/board/tickets/LON-3", json={})).status_code == 422
        stranger = {"title": "Who?", "agent_id": "nobody"}
        assert (await board.post("/api/board/tickets", json=stranger)).status_code == 422

        # Rename: a new title is kept; an empty or overlong one is refused.
        renamed = await board.patch("/api/board/tickets/LON-3", json={"title": "Hedge check"})
        assert renamed.json()["title"] == "Hedge check", renamed.text
        for title in ("", "x" * 201):
            refused = await board.patch("/api/board/tickets/LON-3", json={"title": title})
            assert refused.status_code == 422, refused.text

        # The ticket's story: what its wake run posted, and what happened, newest first.
        quiet = (await board.get("/api/board/tickets/LON-3")).json()
        assert (quiet["outputs"], [e["kind"] for e in quiet["timeline"]]) == ([], ["comment"])
        async with db.sessions.begin() as session:
            run_id, thread_id = (
                await session.execute(
                    text("SELECT id, thread_id FROM ln_runs WHERE client_nonce LIKE :nonce"),
                    {"nonce": f"ticket:{added['id']}:%"},
                )
            ).one()
            blocks: list[dict[str, Any]] = [
                {"kind": "text", "text": "Done"},
                {"kind": "page", "page_id": "page-1", "version": 2, "title": "Hedge report"},
                {"kind": "chart", "name": "Exposure", "spec": {}, "data": []},
            ]
            await session.execute(
                text("""UPDATE ln_runs SET status = 'completed',
                    started_at = now() - interval '2 minutes', finished_at = now() WHERE id = :id"""),
                {"id": run_id},
            )
            await session.execute(
                text("""INSERT INTO ln_messages (id, thread_id, seq, role, content, attachment_ids,
                        created_at, blocks, run_id)
                    SELECT 'story-message', :thread, coalesce(max(seq), 0) + 1, 'assistant', '', '[]', now(),
                        CAST(:blocks AS jsonb), :run FROM ln_messages WHERE thread_id = :in_thread"""),
                {
                    "thread": thread_id,
                    "in_thread": thread_id,
                    "blocks": json.dumps(blocks),
                    "run": run_id,
                },
            )
            await session.execute(
                text("""INSERT INTO ln_external_effects (id, key, run_id, space_id, tool,
                        connector, args_hash, state, request, approval_source, approval_message_id,
                        created_at)
                    SELECT 'story-effect', 'story-effect', id, space_id, 'send_email', 'mail', 'h',
                        'approved', '{}', 'person', 'story-message', now() - interval '1 minute'
                    FROM ln_runs WHERE id = :run"""),
                {"run": run_id},
            )
        story = (await board.get("/api/board/tickets/LON-3")).json()
        assert [(o["kind"], o["title"], o["message_id"]) for o in story["outputs"]] == [
            ("chart", "Exposure", "story-message"),
            ("page", "Hedge report", "story-message"),
        ], story["outputs"]
        assert story["outputs"][1]["id"] == "page-1", story["outputs"]
        # The list carries each ticket's newest output, for its thumbnail.
        listed = (await board.get("/api/board/tickets")).json()["tickets"]
        by_ref = {ticket["ref"]: ticket["outputs"] for ticket in listed}
        assert by_ref["LON-3"] == story["outputs"][:1], by_ref
        assert all(outputs == [] for ref, outputs in by_ref.items() if ref != "LON-3"), by_ref
        # Pins live on the ticket, without moving its version or update time.
        pinned = await board.put("/api/board/tickets/LON-3/pins", json={"outputs": ["page-1"]})
        assert pinned.json()["pinned_outputs"] == ["page-1"], pinned.text
        assert pinned.json()["version"] == story["version"], pinned.text
        assert pinned.json()["updated_at"] == story["updated_at"], pinned.text
        assert (await board.get("/api/board/tickets/LON-3")).json()["pinned_outputs"] == ["page-1"]
        assert (
            await board.put("/api/board/tickets/LON-99/pins", json={"outputs": []})
        ).status_code == 404
        kinds = [event["kind"] for event in story["timeline"]]
        assert set(kinds) == {
            "comment",
            "run_started",
            "run_done",
            "approval_asked",
            "approval_approved",
        }, kinds
        times = [event["at"] for event in story["timeline"]]
        assert times == sorted(times, reverse=True), times
        print(
            "PASS v2 work: scratchpad limits and context, follow-ups on a person's turn, "
            "daily check-in guard/backoff/parking/hold, stuck-work overrides, ticket refs and wakes, the person's board, rename and the ticket's story"
        )
    finally:
        await fixture.client.aclose()


if __name__ == "__main__":
    asyncio.run(main())
