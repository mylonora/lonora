"""v2 agents, subagents, agent messages and groups (08 §§2, 11-13): idempotent creation, exact
names, the teammate directory, private helper results returned once, the hop cap, automatic
answers, group mentions and handoffs, and the billing hold on returns."""

import asyncio
import os
from types import SimpleNamespace
from typing import Any, cast

from alembic.config import Config
from alembic.script import ScriptDirectory
from check_billing_sync import PURCHASE_ITEM, Site, config, page
from check_v2_chat import V2Fixture, scalar
from check_v2_work import body
from jsonschema import Draft202012Validator
from lonora_agent.agents import groups, messages, service, subagents
from lonora_agent.agents import tools as agent_tools
from lonora_agent.agents.outcomes import return_pending_outcomes, return_run_outcome
from lonora_agent.agents.returns import HELPER_RESULT_LIMIT
from lonora_agent.models.billing.config_sync import billing_sync
from lonora_agent.prompts import agents_prompt
from lonora_agent.prompts.reply_prompt import (
    GROUP_UNADDRESSED_REPLY_GUIDANCE,
    messages_mode_reply_guidance,
)
from lonora_agent.runs.assembly import RunAssembly
from lonora_agent.runs.claim import Claim, cancel_run_locked, load_run
from lonora_agent.runs.service import create_run
from lonora_agent.tools import conversation
from lonora_agent.tools.run import ToolRun
from lonora_security.envelope import RecordCipher
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB

AGENT_TOOLS = (
    agent_tools.CREATE_AGENT,
    agent_tools.ARCHIVE_AGENT,
    agent_tools.LIST_AGENTS,
    agent_tools.RUN_SUBAGENT,
    agent_tools.MESSAGE_AGENT,
    agent_tools.HANDOFF_TO_AGENT,
    agent_tools.CREATE_GROUP,
    agent_tools.UPDATE_GROUP,
    agent_tools.POST_TO_GROUP,
)


def said(result: Any) -> str:
    return result.content[0].text


def check_schemas() -> None:
    for tool in AGENT_TOOLS:
        Draft202012Validator.check_schema(tool.parameters)
        fields = set(tool.parameters["properties"])
        assert not fields & {"role", "template", "model_provider", "model_id"}, tool.name


async def main() -> None:
    check_schemas()
    os.environ["LONORA_PROVIDER_KEY_ANTHROPIC"] = "scripted-model-has-no-key"
    fixture = await V2Fixture().open()
    db = fixture.runtime.db
    assembly = RunAssembly(db, RecordCipher(fixture.settings.encryption_key.get_secret_value()))
    try:
        site = Site([page(config=config(1), purchases=[PURCHASE_ITEM], cursor="c1")])
        assert (await billing_sync(db, trigger="start", holds=True, post=site)).ok
        lead = await fixture.agent("Lead")
        thread = (await fixture.conversation(lead))["id"]
        tenancy = ScriptDirectory.from_config(Config("packages/db/alembic.ini")).get_revision(
            "0203_users_spaces"
        )
        assert tenancy is not None
        async with db.engine.begin() as connection:
            await connection.run_sync(tenancy.module.backfill)
            await connection.execute(text("UPDATE ln_threads SET kind = 'chat'"))
            await connection.execute(
                text("UPDATE ln_agents SET settings = '{\"fleet_management\": true}'")
            )
        space = await scalar(
            fixture, "SELECT space_id FROM ln_agents WHERE id = :id", id=lead["id"]
        )
        user = await scalar(fixture, "SELECT user_id FROM ln_space_members WHERE role = 'owner'")

        async def started(
            agent_id: str, thread_id: str, trigger: str, nonce: str, source: str | None = None
        ) -> str:
            async with db.sessions.begin() as session:
                run = await create_run(
                    session,
                    thread_id=thread_id,
                    agent_id=agent_id,
                    user_id=user,
                    trigger=cast(Any, trigger),
                    prompt="Hello",
                    source_message_id=source,
                    client_nonce=nonce,
                )
                await session.execute(
                    text("UPDATE ln_runs SET status = 'running' WHERE id = :id"), {"id": run.id}
                )
            return run.id

        async def prepared(run_id: str) -> Any:
            async with db.sessions() as session:
                record = await load_run(session, run_id)
            return await assembly.prepare(cast(Claim, SimpleNamespace(run=record)))

        def as_run(run_id: str, agent_id: str, thread_id: str, trigger: str, call: str) -> ToolRun:
            return ToolRun(
                db=db,
                run_id=run_id,
                agent_id=agent_id,
                space_id=space,
                user_id=user,
                helper=trigger == "helper",
                thread_id=thread_id,
                trigger=trigger,
                call_id=call,
            )

        async def finish(run_id: str, result: str | None, status: str = "completed") -> None:
            async with db.sessions.begin() as session:
                await session.execute(
                    text("""UPDATE ln_runs SET status = :status, result = :result,
                        finished_at = now() WHERE id = :id"""),
                    {"id": run_id, "status": status, "result": result},
                )
                await return_run_outcome(session, run_id)

        # create_agent: the call id makes a retry return the same agent; a prompt starts it.
        lead_run = await started(lead["id"], thread, "user", "agents-1")
        creating = as_run(lead_run, lead["id"], thread, "user", "call-create")
        args = {"name": "Scout", "description": "Finds news.", "prompt": "Find today's news."}
        scout = body(await service.create_agent(creating, args))
        again = body(await service.create_agent(creating, {**args, "name": "Other"}))
        assert again["agent_id"] == scout["agent_id"], again
        rows = await scalar(
            fixture,
            """SELECT (SELECT count(*) FROM ln_agents WHERE spawn_key = 'call-create')
                + (SELECT count(*) FROM ln_computers WHERE agent_id = :id AND state = 'stopped')
                + (SELECT count(*) FROM ln_agent_homes WHERE agent_id = :id)""",
            id=scout["agent_id"],
        )
        assert rows == 3, rows
        spawn = await scalar(
            fixture,
            "SELECT trigger || ' ' || client_nonce FROM ln_runs WHERE agent_id = :id",
            id=scout["agent_id"],
        )
        assert spawn == "created spawn:call-create", spawn
        listed = body(await service.list_agents(creating, {}))["agents"]
        flags = {entry["name"]: (entry["createdByMe"], entry["you"]) for entry in listed}
        assert flags["Scout"] == (True, False) and flags[lead["name"]] == (False, True), listed

        # The directory lists teammates without the shared-computer sentence.
        request = await prepared(lead_run)
        names = {tool.name for tool in request.tools}
        assert {"create_agent", "message_agent", "run_subagent", "create_group"} <= names, names
        assert "Scout" in request.instructions and "Team Computer" not in request.instructions
        async with db.sessions.begin() as session:
            await session.execute(
                text("UPDATE ln_agents SET settings = '{\"fleet_management\": false}'")
            )
        hidden = {tool.name for tool in (await prepared(lead_run)).tools}
        assert not hidden & {"create_group", "update_group", "archive_agent"}, hidden

        # message_user posts once per call, cut to its cap; the agent's reply mode is read.
        assert {"ask_user", "message_user"} <= names, names
        update = as_run(lead_run, lead["id"], thread, "user", "progress-1")
        for _ in range(2):
            await conversation.message_user(update, {"message": "Checking " + "x" * 600})
        posted = await scalar(
            fixture,
            "SELECT array_agg(blocks->0->>'text') FROM ln_messages WHERE client_nonce = :n",
            n=f"user-progress:{lead_run}:progress-1",
        )
        assert [len(item) for item in posted] == [500], posted
        for mode, shown in (("messages", True), ("chat", False)):
            async with db.sessions.begin() as session:
                await session.execute(
                    text("UPDATE ln_agents SET settings = settings || :mode").bindparams(
                        bindparam("mode", type_=JSONB)
                    ),
                    {"mode": {"reply_mode": mode}},
                )
            guided = messages_mode_reply_guidance() in (await prepared(lead_run)).instructions
            assert guided == shown, mode

        # run_subagent: hidden helper thread, a card in the chat, at most four at once.
        helper_ids: list[str] = []
        for number in range(5):
            delegating = as_run(lead_run, lead["id"], thread, "user", f"helper-{number}")
            result = await subagents.run_subagent(
                delegating, {"name": f"H{number}", "task": "Count the files."}
            )
            if number == 4:
                assert result.is_error and "4 subagents" in said(result), result
            else:
                helper_ids.append(
                    await scalar(
                        fixture,
                        "SELECT id FROM ln_runs WHERE client_nonce = :n",
                        n=f"background-helper:helper-{number}",
                    )
                )
        kinds = await scalar(
            fixture,
            """SELECT string_agg(DISTINCT t.kind, ',') FROM ln_runs r
                JOIN ln_threads t ON t.id = r.thread_id WHERE r.trigger = 'helper'""",
        )
        assert kinds == "helper", kinds
        helper_request = await prepared(helper_ids[0])
        helper_tools = {tool.name for tool in helper_request.tools}
        assert not helper_tools & agent_tools.SUBAGENT_HIDDEN_TOOLS, helper_tools
        refused = await subagents.run_subagent(
            as_run(helper_ids[0], lead["id"], thread, "helper", "x"), {"name": "N", "task": "t"}
        )
        assert agents_prompt.SUBAGENT_CANNOT_DELEGATE in said(refused)

        # A finished helper wakes the parent once, privately, framed and truncated.
        async with db.sessions.begin() as session:
            await session.execute(
                text("""UPDATE ln_runs SET status = 'completed', result = :result
                    WHERE id = :id"""),
                {"id": helper_ids[0], "result": "<b>" + "x" * 20_000},
            )

        async def returned() -> None:
            async with db.sessions.begin() as session:
                await return_run_outcome(session, helper_ids[0])

        await asyncio.gather(returned(), returned())
        result_prompt = await scalar(
            fixture,
            "SELECT prompt FROM ln_runs WHERE client_nonce = :n",
            n=f"helper-result:{helper_ids[0]}",
        )
        assert '<helper_result from="H0" status="completed">' in result_prompt
        assert "x" * HELPER_RESULT_LIMIT not in result_prompt and "<b>" not in result_prompt
        assert (
            await scalar(fixture, "SELECT count(*) FROM ln_runs WHERE trigger = 'helper_result'")
            == 1
        )
        card = await scalar(
            fixture,
            "SELECT blocks FROM ln_messages WHERE client_nonce = :n",
            n=f"subagent:{helper_ids[0]}",
        )
        assert card[0]["status"] == "completed", card

        # The billing hold: a cancelled helper settles failed with no result run; a completed
        # helper's return waits for the hold to end.
        async with db.sessions.begin() as session:
            record = await load_run(session, helper_ids[1])
            assert record is not None
            await cancel_run_locked(session, run=record, reason="billing_hold")
            await session.execute(
                text("UPDATE ln_credit_accounts SET hold_reason = 'balance', hold_since = now()")
            )
        card = await scalar(
            fixture,
            "SELECT blocks FROM ln_messages WHERE client_nonce = :n",
            n=f"subagent:{helper_ids[1]}",
        )
        assert card[0]["error"] == agents_prompt.HELPER_HOLD_STOPPED, card
        await finish(helper_ids[2], "done")
        results = "SELECT count(*) FROM ln_runs WHERE trigger = 'helper_result'"
        assert await scalar(fixture, results) == 1
        async with db.sessions.begin() as session:
            await session.execute(
                text("UPDATE ln_credit_accounts SET hold_reason = NULL, hold_since = NULL")
            )
            await return_pending_outcomes(session)
            await return_pending_outcomes(session)
        assert await scalar(fixture, results) == 2

        # message_agent: exact name, 8000 characters, a request's answer returns once.
        scout_thread = scout["thread_id"]
        sending = as_run(lead_run, lead["id"], thread, "user", "msg-1")
        wrong = await messages.message_agent(
            sending, {"agent_id": scout["agent_id"], "confirm_name": "scout", "message": "Hi"}
        )
        assert agents_prompt.AGENT_NAME_MISMATCH in said(wrong)
        long = await messages.message_agent(
            sending,
            {"agent_id": scout["agent_id"], "confirm_name": "Scout", "message": "y" * 8001},
        )
        assert agents_prompt.AGENT_MESSAGE_TOO_LONG.format(length=8001, limit=8000) in str(
            long.content
        )
        foreign = await messages.message_agent(
            sending, {"agent_id": "missing", "confirm_name": "Scout", "message": "Hi"}
        )
        assert agents_prompt.AGENT_NOT_FOUND in said(foreign)
        await messages.message_agent(
            sending,
            {"agent_id": scout["agent_id"], "confirm_name": "Scout", "message": "Any news?"},
        )
        asked = await scalar(
            fixture,
            "SELECT id FROM ln_runs WHERE client_nonce = :n",
            n=f"agent-message:{lead_run}:msg-1",
        )
        await finish(asked, "Markets are calm.")
        await finish(asked, "Markets are calm.")
        answer = await scalar(
            fixture,
            "SELECT count(*) || ' ' || max(thread_id) FROM ln_runs WHERE client_nonce = :n",
            n=f"auto-outcome:{asked}",
        )
        assert answer == f"1 {thread}", answer

        # The hop cap: a run woken at hop 100 can still answer, but not ask further.
        async with db.sessions.begin() as session:
            await session.execute(
                text("""UPDATE ln_messages SET blocks = jsonb_set(blocks, '{0,hop}', '100')
                    WHERE client_nonce = :n"""),
                {"n": f"agent-message:{lead_run}:msg-1"},
            )
            await session.execute(
                text("UPDATE ln_runs SET status = 'running' WHERE id = :id"), {"id": asked}
            )
        deep = as_run(asked, scout["agent_id"], scout_thread, "agent_message", "deep")
        capped = await messages.message_agent(
            deep, {"agent_id": lead["id"], "confirm_name": lead["name"], "message": "More?"}
        )
        assert agents_prompt.AGENT_MESSAGE_HOPS_EXHAUSTED in said(capped)
        answering = await messages.message_agent(
            deep,
            {
                "agent_id": lead["id"],
                "confirm_name": lead["name"],
                "message": "Calm.",
                "intent": "result",
            },
        )
        assert not answering.is_error, answering

        # Groups: 2 to 10 members; unaddressed messages wake all, mentions only those named.
        group_run = as_run(lead_run, lead["id"], thread, "user", "group")
        too_small = await groups.create_group(
            group_run, {"name": "Desk", "agent_ids": [lead["id"]]}
        )
        assert agents_prompt.GROUP_SIZE in said(too_small)
        desk = body(
            await groups.create_group(
                group_run, {"name": "Desk", "agent_ids": [lead["id"], scout["agent_id"]]}
            )
        )
        sent = await fixture.request(
            "POST",
            f"/threads/{desk['thread_id']}/messages",
            {"content": "Morning all", "client_nonce": "g1"},
        )
        assert len(sent["run_ids"]) == 2, sent
        unaddressed = await prepared(sent["run_ids"][0])
        assert GROUP_UNADDRESSED_REPLY_GUIDANCE in unaddressed.instructions
        assert "message_agent" not in {tool.name for tool in unaddressed.tools}
        named = await fixture.request(
            "POST",
            f"/threads/{desk['thread_id']}/messages",
            {"content": "@scout check", "client_nonce": "g2"},
        )
        (only,) = named["run_ids"]
        assert (
            await scalar(fixture, "SELECT agent_id FROM ln_runs WHERE id = :id", id=only)
            == (scout["agent_id"])
        )
        addressed = await prepared(only)
        assert GROUP_UNADDRESSED_REPLY_GUIDANCE not in addressed.instructions
        assert "[User]: Morning all" in str(addressed.history) or any(
            item.speaker == "User" for item in addressed.history
        )
        runs_before = await scalar(fixture, "SELECT count(*) FROM ln_runs")
        await groups.post_to_group(group_run, {"group_id": desk["group_id"], "message": "FYI"})
        assert await scalar(fixture, "SELECT count(*) FROM ln_runs") == runs_before
        handing = as_run(lead_run, lead["id"], thread, "user", "hand")
        mismatch = await groups.handoff_to_agent(
            handing,
            {
                "agent_id": scout["agent_id"],
                "confirm_name": "Scot",
                "message": "Go",
                "group_id": desk["group_id"],
            },
        )
        assert agents_prompt.AGENT_NAME_MISMATCH in said(mismatch)
        await groups.handoff_to_agent(
            handing,
            {
                "agent_id": scout["agent_id"],
                "confirm_name": "Scout",
                "message": "Go",
                "group_id": desk["group_id"],
            },
        )
        handoff = await scalar(
            fixture,
            "SELECT trigger || ' ' || thread_id FROM ln_runs WHERE client_nonce = :n",
            n=f"handoff:{lead_run}:hand",
        )
        assert handoff == f"user {desk['thread_id']}", handoff

        # archive_agent: exact name; routines pause and come back on restore.
        async with db.sessions.begin() as session:
            await session.execute(
                text("""UPDATE ln_agents SET settings = '{"fleet_management": true}'""")
            )
        archiving = as_run(lead_run, lead["id"], thread, "user", "archive")
        mismatched = await service.archive_agent(
            archiving, {"agent_id": scout["agent_id"], "confirm_name": "SCOUT"}
        )
        assert agents_prompt.ARCHIVE_NAME_MISMATCH in said(mismatched)
        await service.archive_agent(
            archiving, {"agent_id": scout["agent_id"], "confirm_name": "Scout"}
        )
        archived = await scalar(
            fixture,
            """SELECT archived_at IS NOT NULL AND NOT EXISTS (SELECT 1 FROM ln_runs
                WHERE agent_id = :id AND status IN ('queued','running','leased'))
                FROM ln_agents WHERE id = :id""",
            id=scout["agent_id"],
        )
        assert archived, archived
        print(
            "PASS v2 agents: idempotent create, directory, fleet setting, subagent limit and "
            "private once-only results, hold on returns, message limits, hops and auto-answers, "
            "group mentions, posts and handoffs, archive by exact name"
        )
    finally:
        await fixture.client.aclose()


if __name__ == "__main__":
    asyncio.run(main())
