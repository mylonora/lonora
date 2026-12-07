"""Agent memory documents, the memory tools and history lookup (06 §6).

Run on a fresh disposable *_test database.
"""

import asyncio
import json
from datetime import UTC, datetime
from typing import Any

from alembic.config import Config
from alembic.script import ScriptDirectory
from check_trading import database
from lonora_agent.engine.tools import AgentToolResult
from lonora_agent.memory.context import load_agent_memory_context
from lonora_agent.memory.history import read_history, search_history
from lonora_agent.memory.store import MemoryOwner, MemoryRevisionConflict, MemoryStore
from lonora_agent.memory.tools import delete_shared_memory, remember
from lonora_agent.prompts.memory_prompt import (
    ARCHIVE_NOT_EDITABLE,
    INDEX_NOT_DELETABLE,
    MY_CHATS_UNAVAILABLE,
    NO_SHARED_DOCUMENT,
    SHARED_NEEDS_MEMBER,
)
from lonora_agent.runs.messages import create_message
from lonora_agent.tools.run import ToolRun
from lonora_db.personal_agent import ensure_personal_agent
from lonora_db.schema import OwnerRow, RunRow
from lonora_db.threads import conversation_thread
from sqlalchemy import text

NOW = datetime(2026, 12, 6, 22, 0, tzinfo=UTC)


def body(result: AgentToolResult) -> dict[str, Any]:
    return json.loads(result.content[0].text)  # type: ignore[union-attr]


def add(content: str, **extra: object) -> dict[str, object]:
    return {"operations": [{"action": "add", "content": content}], **extra}


async def checks() -> None:
    db = database()
    async with db.sessions() as session, session.begin():
        owner = OwnerRow(email="memory@example.test", password_hash="not-a-fixture-login")
        session.add(owner)
        await session.flush()
        agent = await ensure_personal_agent(session, owner.id)
        thread = await conversation_thread(session, owner.id, agent.id)
        run = RunRow(thread_id=thread.id, agent_id=agent.id, trigger="user")
        session.add(run)
        await session.flush()
        owner_id, agent_id, thread_id, run_id = owner.id, agent.id, thread.id, run.id
    tenancy = ScriptDirectory.from_config(Config("packages/db/alembic.ini")).get_revision(
        "0203_users_spaces"
    )
    assert tenancy is not None
    async with db.engine.begin() as connection:
        await connection.run_sync(tenancy.module.backfill)
    async with db.sessions() as session:
        space_id = await session.scalar(
            text("SELECT space_id FROM ln_agents WHERE id = :a"), {"a": agent_id}
        )
    assert space_id is not None
    store = MemoryStore()
    bot = MemoryOwner(space_id, "bot", agent_id)

    # Optimistic versions: of two writers from one version, exactly one wins.
    async def write(content: str, expected: int) -> str:
        try:
            async with db.sessions.begin() as session:
                await store.commit(
                    session, bot, "topics/race.md", content, expected,
                    source_run_id=run_id, source_thread_id=thread_id,
                )  # fmt: skip
            return "saved"
        except MemoryRevisionConflict:
            return "conflict"

    assert sorted(await asyncio.gather(write("a", 0), write("b", 0))) == ["conflict", "saved"]
    assert sorted(await asyncio.gather(write("c", 1), write("d", 1))) == ["conflict", "saved"]
    async with db.sessions() as session:
        (race,) = await store.read(session, bot, "topics/race.md")
        revisions = await session.scalar(
            text("SELECT count(*) FROM ln_memory_document_revisions WHERE document_id = :d"),
            {"d": race.id},
        )
    assert race.version == 2 and revisions == 2

    # remember: unknown paths fall back to MEMORY.md, entries carry the user's date,
    # concurrent calls re-read and all land.
    tool = ToolRun(db, run_id, agent_id, space_id, owner_id, helper=False,
                   thread_id=thread_id, time_zone="Asia/Damascus")  # fmt: skip
    saved = body(await remember(tool, add("Trades gold", path="topics/none.md"), NOW))
    assert saved["path"] == "MEMORY.md" and saved["version"] == 1
    results = await asyncio.gather(*(remember(tool, add(f"Fact {n}"), NOW) for n in range(3)))
    assert all(not result.is_error for result in results)
    async with db.sessions() as session:
        (index,) = await store.read(session, bot, "MEMORY.md")
    assert "Trades gold (saved 2026-12-07)" in index.content and index.version == 4
    assert all(f"Fact {n} (saved 2026-12-07)" in index.content for n in range(3))
    again = body(await remember(tool, add("Trades gold"), NOW))
    assert again["already_saved"] == ["Trades gold (saved 2026-12-07)"]

    # Shared memory needs a member's run; ARCHIVE.md is never edited.
    stranger = ToolRun(db, run_id, agent_id, space_id, "someone-else", helper=False)
    assert body(await remember(stranger, add("x", shared=True)))["error"] == SHARED_NEEDS_MEMBER
    assert not (await remember(tool, add("Team rule", shared=True), NOW)).is_error
    async with db.sessions.begin() as session:
        await store.commit(session, bot, "ARCHIVE.md", "old\n", 0,
                           source_run_id=None, source_thread_id=None)  # fmt: skip
    archived = body(await remember(tool, add("x", path="ARCHIVE.md"), NOW))
    assert archived["error"] == ARCHIVE_NOT_EDITABLE

    # Before a run, ended entries move to ARCHIVE.md and the rest is rendered.
    ended = {"action": "add", "content": "Away", "until": "2026-12-01"}
    assert not (await remember(tool, {"operations": [ended]}, NOW)).is_error
    rendered, plan = await load_agent_memory_context(
        db, store, space_id=space_id, agent_id=agent_id, now=NOW, run_id=run_id
    )
    assert rendered is not None and "Away" not in rendered and "Team rule" in rendered
    assert [(use.scope, use.path) for use in plan.documents][:1] == [("bot", "MEMORY.md")]
    async with db.sessions() as session:
        (archive,) = await store.read(session, bot, "ARCHIVE.md")
    assert "Away (saved 2026-12-07, ends 2026-12-01)" in archive.content

    # delete_shared_memory keeps the index and reports a missing document.
    shared = MemoryOwner(space_id, "shared", None)
    async with db.sessions.begin() as session:
        await store.commit(session, shared, "topics/team.md", "t\n", 0,
                           source_run_id=None, source_thread_id=None)  # fmt: skip
    assert body(await delete_shared_memory(tool, {"path": "MEMORY.md"}))["error"] == (
        INDEX_NOT_DELETABLE
    )
    assert body(await delete_shared_memory(tool, {"path": "topics/team.md"})) == {
        "deleted": "topics/team.md"
    }
    gone = body(await delete_shared_memory(tool, {"path": "topics/team.md"}))
    assert gone["error"] == NO_SHARED_DOCUMENT

    # History: keywords must all match one message; other chats need a direct run.
    async with db.sessions.begin() as session:
        for number, (role, words) in enumerate(
            [("user", "Open gold at 2400"), ("agent", "Gold order placed"),
             ("user", "What about silver"), ("agent", "Silver is quiet")]
        ):  # fmt: skip
            await create_message(
                session, thread_id=thread_id, agent_id=agent_id, role=role,  # type: ignore[arg-type]
                blocks=[{"kind": "text", "text": words}], client_nonce=f"h{number}",
                user_id=owner_id if role == "user" else None,
            )  # fmt: skip
    found = body(await search_history(tool, {"query": "gold order"}))
    (group,) = found["results"]
    assert [m["author"] for m in group["messages"]] == ["you"]
    both = body(await search_history(tool, {"queries": ["silver", "2400"]}))
    hits = both["results"][0]["messages"]
    assert [m["matched_query_indexes"] for m in hits] == [[0], [0], [1]]
    paged = body(await search_history(tool, {"kinds": ["user_messages"], "limit": 1}))
    assert paged["next_search"] == {"kinds": ["user_messages"], "limit": 1, "offset": 1}
    mine = body(await search_history(tool, {"query": "gold", "scope": "my_chats"}))
    assert mine["error"] == MY_CHATS_UNAVAILABLE
    target = group["messages"][0]["message_id"]
    around = body(await read_history(tool, {"message_id": target, "limit": 3}))
    texts = [m["text"] for m in around["messages"]]
    assert texts == ["Open gold at 2400", "Gold order placed", "What about silver"]
    other = body(await read_history(tool, {"message_id": target, "thread_id": "elsewhere"}))
    assert "not available" in str(other["error"])
    print("agent memory checks passed")


if __name__ == "__main__":
    asyncio.run(checks())
