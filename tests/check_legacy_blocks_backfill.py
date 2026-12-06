"""The v1 message backfill keeps every word (P-8) and the v1 rich content is exported
(11 §3.6, test_backfill_preserves_text). Run on a fresh disposable *_test database."""

import asyncio
import io
import json
from typing import Any

from alembic.config import Config
from alembic.script import ScriptDirectory
from check_streaming import test_settings
from check_tenancy_migration import OWNER, SPACE, seed
from lonora_db.client import Database
from lonora_db.migrations_support.legacy_blocks import (
    backfill_message_blocks,
    write_legacy_rich_content,
)
from lonora_db.schema import ThreadRow
from sqlalchemy import text

THREAD = "legacy-thread"
CARD: dict[str, Any] = {
    "v": 2,
    "kind": "info",
    "title": "Plan",
    "fallback": "Buy the dip",
    "facts": {},
}
ROWS: list[tuple[str, str, str, dict[str, Any] | None, dict[str, Any] | None, str]] = [
    ("m1", "user", "Hello", None, None, "owner"),
    (
        "m2",
        "assistant",
        "Buy the dip",
        {"version": 1, "parts": [{"type": "ui", "document": CARD}]},
        None,
        "owner",
    ),
    ("m3", "user", "Confirm", None, {"part": 0, "values": {"lots": 1}}, "ui_submit"),
    ("m4", "tool", "{}", None, None, "owner"),
    (
        "m5",
        "system",
        "",
        {"version": 1, "parts": [{"type": "call", "missed": True}]},
        None,
        "owner",
    ),
]


async def main() -> None:
    db = Database.connect(test_settings().database_url)
    try:
        await seed(db)
        async with db.sessions() as session, session.begin():
            session.add(ThreadRow(id=THREAD, owner_id=OWNER, agent_id="legacy-agent"))
        tenancy = ScriptDirectory.from_config(Config("packages/db/alembic.ini")).get_revision(
            "0203_users_spaces"
        )
        assert tenancy is not None
        async with db.engine.begin() as conn:
            await conn.run_sync(tenancy.module.backfill)
            await conn.execute(
                text("UPDATE ln_threads SET space_id = :space WHERE id = :id"),
                {"id": THREAD, "space": SPACE},
            )
            for seq, (mid, role, content, rich, submit, origin) in enumerate(ROWS, 1):
                await conn.execute(
                    text(
                        """INSERT INTO ln_messages (id, thread_id, agent_id, space_id, seq, role,
                            content, rich_content, ui_submit, origin, attachment_ids, mentions,
                            created_at) VALUES (:id, :thread, 'legacy-agent', :space, :seq,
                            :role, :content, CAST(:rich AS JSON), CAST(:submit AS JSON),
                            :origin, '[]', '{}', now())"""
                    ),
                    {
                        "id": mid,
                        "thread": THREAD,
                        "space": SPACE,
                        "seq": seq,
                        "role": role,
                        "content": content,
                        "rich": json.dumps(rich) if rich else None,
                        "submit": json.dumps(submit) if submit else None,
                        "origin": origin,
                    },
                )
        async with db.engine.begin() as conn:
            report = await conn.run_sync(backfill_message_blocks, batch=2)
            assert (report.converted, report.unpreserved) == (4, [])
            again = await conn.run_sync(backfill_message_blocks)
            assert (again.converted, again.unpreserved) == (0, [])
            rows = {
                row.id: row
                for row in await conn.execute(
                    text(
                        """SELECT id, role, blocks, author_kind, author_agent_id, automated
                        FROM ln_messages WHERE thread_id = :thread"""
                    ),
                    {"thread": THREAD},
                )
            }
            assert rows["m1"].blocks == [{"kind": "text", "text": "Hello"}]
            assert (rows["m2"].role, rows["m2"].author_kind) == ("agent", "agent")
            assert rows["m2"].author_agent_id == "legacy-agent"
            assert rows["m2"].blocks == [{"kind": "text", "text": "**Plan**\nBuy the dip"}]
            assert (rows["m3"].author_kind, rows["m3"].automated) == ("user", True)
            assert rows["m4"].blocks is None
            assert rows["m5"].blocks == [{"kind": "meta", "text": "Missed call"}]
            assert rows["m5"].author_kind == "system"

            out = io.StringIO()
            assert await conn.run_sync(write_legacy_rich_content, out, space_id=SPACE) == 3
            exported = [json.loads(line) for line in out.getvalue().splitlines()]
            assert [r["message_id"] for r in exported] == ["m2", "m3", "m5"]
            assert exported[1]["ui_submit"] == {"part": 0, "values": {"lots": 1}}
            assert set(exported[0]) == {
                "message_id",
                "thread_id",
                "created_at",
                "rich_content",
                "ui_submit",
                "ui_state",
            }
            other = io.StringIO()
            assert await conn.run_sync(write_legacy_rich_content, other, space_id="other") == 0
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
