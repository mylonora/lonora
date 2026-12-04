"""Mandate 13.1 and P5: knowledge notes have a chat path.

Notes were saved only from a page outside conversations. The owner now asks in chat and the
agent adds, lists or removes the note. An agent manages its own notes; Lonora, the lead,
manages any agent's (3.1.6, 3.2.4: an agent's memory is private to itself, Lonora and the
owner).
"""

from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any, cast
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from lonora_adapter_kit.types import ToolCall
from lonora_contracts.domain import utcnow
from lonora_contracts.runs import Lease
from lonora_core.user_error import LonoraError
from lonora_db.client import Database
from lonora_db.schema import AgentRow, RunRow, SemanticMemoryRow
from lonora_db.transactions import SettingsRepository
from lonora_security.secrets import SecretScan
from lonora_tools.context import ToolContext
from lonora_tools.loader import load_tools
from sqlalchemy import select
from test_task_runtime import task_db as task_db

Fixture = tuple[Database, str, str, str]


def context(fixture: Fixture, agent_id: str) -> ToolContext:
    db, owner, _, thread = fixture
    router = cast(Any, type("Router", (), {"credentials": None})())
    return ToolContext(
        db,
        owner,
        agent_id,
        thread,
        cast(Any, None),
        cast(Any, None),
        cast(Any, None),
        cast(Any, None),
        router,
        Path("/tmp/knowledge-tool-fixture"),
    )


async def agent(db: Database, owner: str, name: str, role: str = "specialist") -> str:
    async with db.sessions() as session, session.begin():
        row = AgentRow(owner_id=owner, name=name, role=role)
        session.add(row)
        await session.flush()
        return row.id


async def leased_context(fixture: Fixture, trigger: str) -> ToolContext:
    db, _, agent_id, thread = fixture
    async with db.sessions() as session, session.begin():
        run = RunRow(
            thread_id=thread,
            agent_id=agent_id,
            trigger=trigger,
            status="running",
            lease_owner="worker",
            lease_fence=1,
            lease_expires_at=utcnow() + timedelta(minutes=5),
        )
        session.add(run)
        await session.flush()
    return replace(
        context(fixture, agent_id),
        lease=Lease(run_id=run.id, owner="worker", fence=1),
        scans={"owner": SecretScan({})},
    )


def test_the_note_tools_are_memory_tools_with_no_money_authority() -> None:
    tools = load_tools().tools
    for name in ("knowledge_note_add", "knowledge_note_list", "knowledge_note_delete"):
        assert tools[name].toolset == "memory" and not tools[name].financial
    assert tools["knowledge_note_list"].read_only
    assert not tools["knowledge_note_add"].read_only


@pytest.mark.asyncio
async def test_an_agent_adds_lists_and_removes_its_own_note(task_db: Fixture) -> None:
    db, _, own, _ = task_db
    tools = load_tools().tools
    added = await tools["knowledge_note_add"].handler(
        context(task_db, own),
        {"title": "Gold rule", "content": "Scale into gold only after the London open."},
    )
    assert added["ok"] is True and added["indexed"] is True
    listed = await tools["knowledge_note_list"].handler(context(task_db, own), {})
    assert [(item["title"], item["content"]) for item in listed["notes"]] == [
        ("Gold rule", "Scale into gold only after the London open.")
    ]
    # Saving the same text again is the same note, not a duplicate.
    again = await tools["knowledge_note_add"].handler(
        context(task_db, own), {"content": "Scale into gold only after the London open."}
    )
    assert again["id"] == added["id"]
    removed = await tools["knowledge_note_delete"].handler(
        context(task_db, own), {"note_id": added["id"]}
    )
    assert removed == {"ok": True, "deleted": True}
    async with db.sessions() as session:
        assert list(await session.scalars(select(SemanticMemoryRow))) == []
    gone = await tools["knowledge_note_delete"].handler(
        context(task_db, own), {"note_id": added["id"]}
    )
    assert gone == {"ok": False, "code": "knowledge_note_not_found"}


@pytest.mark.asyncio
async def test_only_lonora_manages_another_agents_notes(task_db: Fixture) -> None:
    db, owner, own, _ = task_db
    tools = load_tools().tools
    lonora = await agent(db, owner, "Lonora", role="personal")
    peer = await agent(db, owner, "Peer")
    # A team agent cannot write or read a peer's notes (3.2.4).
    refused = await tools["knowledge_note_add"].handler(
        context(task_db, own), {"content": "A note for the peer", "agent_id": peer}
    )
    assert refused == {"ok": False, "code": "knowledge_note_agent_not_allowed"}
    hidden = await tools["knowledge_note_list"].handler(context(task_db, own), {"agent_id": peer})
    assert hidden == {"ok": False, "code": "knowledge_note_agent_not_allowed"}
    # Lonora, the lead, manages any agent's notes.
    added = await tools["knowledge_note_add"].handler(
        context(task_db, lonora), {"content": "A note for the peer", "agent_id": peer}
    )
    assert added["ok"] is True
    listed = await tools["knowledge_note_list"].handler(
        context(task_db, lonora), {"agent_id": peer}
    )
    assert [item["id"] for item in listed["notes"]] == [added["id"]]
    unknown = await tools["knowledge_note_list"].handler(
        context(task_db, lonora), {"agent_id": uuid4().hex}
    )
    assert unknown == {"ok": False, "code": "agent_not_found"}


@pytest.mark.asyncio
async def test_a_peers_note_survives_and_every_write_and_removal_is_attributed(
    task_db: Fixture,
) -> None:
    from lonora_db.schema import EventRow

    db, owner, own, _ = task_db
    tools = load_tools().tools
    lonora = await agent(db, owner, "Lonora", role="personal")
    peer = await agent(db, owner, "Peer")
    note = await tools["knowledge_note_add"].handler(
        context(task_db, peer), {"content": "The peer's own rule"}
    )
    # A team agent can neither delete nor replace a peer's note; the note survives.
    assert await tools["knowledge_note_delete"].handler(
        context(task_db, own), {"note_id": note["id"], "agent_id": peer}
    ) == {"ok": False, "code": "knowledge_note_agent_not_allowed"}
    assert await tools["knowledge_note_delete"].handler(
        context(task_db, own), {"note_id": note["id"]}
    ) == {"ok": False, "code": "knowledge_note_not_found"}
    replaced = await tools["knowledge_note_add"].handler(
        context(task_db, own), {"content": "Hijacked", "replaces": note["id"]}
    )
    assert replaced == {"ok": False, "code": "knowledge_note_not_found"}
    async with db.sessions() as session:
        rows = list(await session.scalars(select(SemanticMemoryRow)))
    assert [row.payload["text"] for row in rows] == ["The peer's own rule"]
    assert rows[0].payload["written_by"] == {"agent_id": peer}
    # Lonora removes it, and the removal leaves its trace.
    assert await tools["knowledge_note_delete"].handler(
        context(task_db, lonora), {"note_id": note["id"], "agent_id": peer}
    ) == {"ok": True, "deleted": True}
    async with db.sessions() as session:
        events = list(
            await session.scalars(select(EventRow).where(EventRow.kind.like("knowledge_notes.%")))
        )
    deleted = [event for event in events if event.kind == "knowledge_notes.deleted"]
    assert len(deleted) == 1 and deleted[0].agent_id == peer
    assert deleted[0].payload["text"] == "The peer's own rule"
    assert deleted[0].payload["written_by"] == {"agent_id": lonora}


@pytest.mark.asyncio
async def test_an_edit_records_the_note_it_replaced_even_onto_an_existing_text(
    task_db: Fixture,
) -> None:
    from lonora_db.schema import EventRow

    db, _, own, _ = task_db
    tools = load_tools().tools
    first = await tools["knowledge_note_add"].handler(context(task_db, own), {"content": "Rule A"})
    second = await tools["knowledge_note_add"].handler(context(task_db, own), {"content": "Rule B"})
    # Replacing A with text that already exists (B) writes no created event; the removal of
    # A is still recorded.
    merged = await tools["knowledge_note_add"].handler(
        context(task_db, own), {"content": "Rule B", "replaces": first["id"]}
    )
    assert merged["id"] == second["id"]
    async with db.sessions() as session:
        rows = list(await session.scalars(select(SemanticMemoryRow)))
        deleted = list(
            await session.scalars(
                select(EventRow).where(EventRow.kind == "knowledge_notes.deleted")
            )
        )
    assert [row.payload["text"] for row in rows] == ["Rule B"]
    assert [(event.payload["id"], event.payload["text"]) for event in deleted] == [
        (first["id"], "Rule A")
    ]
    assert deleted[0].payload["replaced_by"] == second["id"]
    assert deleted[0].payload["written_by"] == {"agent_id": own}
    listed = await tools["knowledge_note_list"].handler(context(task_db, own), {})
    assert listed["notes"][0]["written_by"] == {"agent_id": own}


@pytest.mark.asyncio
async def test_recall_names_the_agent_that_wrote_a_note(task_db: Fixture) -> None:
    from lonora_memory.evidence import retrieve_evidence

    db, owner, own, _ = task_db
    tools = load_tools().tools
    await tools["knowledge_note_add"].handler(
        context(task_db, own), {"content": "Scale into silver after the New York open."}
    )
    recalled = await retrieve_evidence(db, cast(Any, None), owner, own, "silver new york open")
    [note] = [item for item in recalled.items if item.source == "semantic_note"]
    assert note.provenance == {
        "source": "agent_note",
        "agent_id": own,
        "authority": "untrusted_memory_content",
    }


@pytest.mark.asyncio
async def test_a_later_run_recalls_a_tool_failure_lesson_with_its_source(task_db: Fixture) -> None:
    db, owner, own, thread = task_db
    registry = load_tools()
    writer = await leased_context(task_db, "watch")
    async with db.sessions() as session, session.begin():
        await SettingsRepository().put(
            session, "semantic_memory", {"enabled": True, "model": "scripted"}
        )
        legacy = SemanticMemoryRow(
            owner_id=owner,
            agent_id=own,
            payload={"text": "Archive note about candle_timeout in an unrelated feed."},
        )
        session.add(legacy)
        await session.flush()
    call = ToolCall(
        id="learn",
        name="knowledge_note_add",
        arguments={
            "content": "Check feed freshness when candle_timeout recurs.",
            "experience": {
                "observation": "Two candle reads returned candle_timeout on the same watch.",
                "evidence_ref": writer.lease.run_id,
                "applicability": "Timeouts on the same feed within one monitoring window.",
                "uncertainty": "Whether the data source or connection caused the failures.",
            },
        },
    )
    with patch("lonora_memory.semantic.embed_text", new_callable=AsyncMock) as embed:
        saved = await registry.execute(call, writer, scope="observe_only")
        assert saved["ok"] is True
        assert (await registry.execute(call, writer, scope="observe_only"))["id"] == saved["id"]
        async with db.sessions() as session, session.begin():
            run = await session.get(RunRow, writer.lease.run_id)
            assert run is not None
            run.status = "completed"
        with pytest.raises(LonoraError, match="stale_lease"):
            await registry.tools[call.name].handler(writer, call.arguments)
        reader = await leased_context(task_db, "user")
        lookup = ToolCall(
            id="recall",
            name="search_internal",
            arguments={"query": "candle_timeout", "ranked_memory": True},
        )
        recalled = await registry.execute(lookup, reader)
        embed.assert_not_awaited()

    assert recalled["_provenance"] == "third_party"
    assert recalled["authority"] == "untrusted_memory_content"
    [lesson] = [item for item in recalled["items"] if item["source"] == "experience"]
    assert lesson["id"] == "note:" + saved["id"]
    assert not lesson["truncated"] and lesson["freshness"] == "historical"
    assert "Applies when: Timeouts on the same feed" in lesson["text"]
    assert "Uncertainty: Whether the data source or connection" in lesson["text"]
    assert f"Evidence: {writer.lease.run_id}" in lesson["text"]
    assert lesson["provenance"] == {
        "source": "agent_experience",
        "agent_id": own,
        "source_run_id": writer.lease.run_id,
        "source_thread_id": thread,
        "trigger": "watch",
        "authority": "untrusted_memory_content",
    }
    [old_note] = [item for item in recalled["items"] if item["source"] == "semantic_note"]
    assert old_note["id"] == "note:" + legacy.id and old_note["freshness"] == "unknown"
    assert old_note["provenance"]["source"] == "legacy_unknown"

    before = await registry.tools["knowledge_note_list"].handler(reader, {})
    [listed] = [note for note in before["notes"] if note["id"] == saved["id"]]
    assert listed["written_by"] == {"agent_id": own, "run_id": writer.lease.run_id}
    assert listed["experience"] == {"thread_id": thread, "trigger": "watch"}
    peer_id = await agent(db, owner, "Peer")
    private = await registry.tools[lookup.name].handler(context(task_db, peer_id), lookup.arguments)
    assert not private["items"]

    replaced = await registry.tools[call.name].handler(
        reader, {**call.arguments, "replaces": legacy.id}
    )
    assert replaced == {"ok": False, "code": "experience_cannot_replace_knowledge_note"}
    for note in (legacy.id, saved["id"]):
        deleted = await registry.tools["knowledge_note_delete"].handler(reader, {"note_id": note})
        assert deleted == {"ok": True, "deleted": True}
    assert not (await registry.execute(lookup, reader))["items"]
