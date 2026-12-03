"""Moving a customer to the new Lonora: the agent export and the trade journal CSV
(docs/cloud/MIGRATION.md).

An archive is checked against what the new Lonora's agent import (the Rakazo-based app)
requires of an OpenClaw home, mirrored here from its files:

- packages/core/src/agent-import/archive.ts: entries stored or deflated, no ZIP64, a plain
  file type, at most 1 MiB a file and 8 MiB read in all;
- packages/contracts/src/integrations/agent-import.ts: at most 500 files of 100,000
  characters (UTF-16 code units), 4,000,000 in all, paths of at most 300 characters that end
  in ``.md`` or are a config path;
- packages/core/src/agent-import/openclaw.ts: the name and description from IDENTITY.md's
  ``- Name:`` and ``- Theme:`` lines, AGENTS.md as the working instructions, MEMORY.md,
  USER.md and ``memory/*.md`` as memory;
- packages/contracts/src/bots/bot.ts: a name of at most 80 characters, instructions of at most
  20,000;
- packages/core/src/skills/agent-skill.ts: a SKILL.md whose frontmatter has a name of at most
  80 characters and a description of at most 2,000;
- packages/adapters/src/bots/agent-import-settings.ts (openClawJob, intervalCron, validCron):
  cron/jobs.json jobs of kind ``agentTurn`` with a message, on a cron of five fields that croner
  parses (nextCronDate in packages/core/src/routines/schedule.ts) or an interval that
  intervalCron turns into one; it skips any other job;
- apps/api/src/bots/agent-import.ts: every imported routine is created with ``active: false``.

The export is read-only, so it runs on the shared database: each case makes its own agent
and removes what it added.
"""

import csv
import io
import json
import re
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from lonora_api.agent_export import (
    MAX_FILE_LENGTH,
    import_cron,
    month_documents,
    routine_files,
    units,
)
from lonora_db.schema import RoutineRow
from lonora_security.secrets import SecretScan
from test_proactive_wakes import database

CONFIG_PATHS = {"cron/jobs.json"}
SKILL_PATH = re.compile(r"^(?:\.agents/)?skills/(?:[^/]+/){1,4}SKILL\.md$")
FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n", re.S)
# Fields croner parses for any value in range: the cron check below takes only these.
PLAIN_CRON_FIELD = re.compile(r"\*(?:/\d+)?|\d+(?:-\d+)?(?:,\d+(?:-\d+)?)*")


def interval_cron(minutes: float) -> str | None:
    """intervalCron in agent-import-settings.ts."""
    if minutes != int(minutes) or minutes <= 0:
        return None
    minutes = int(minutes)
    if minutes < 60:
        return f"*/{minutes} * * * *" if 60 % minutes == 0 else None
    if minutes % 60:
        return None
    hours = minutes // 60
    if hours == 24:
        return "0 0 * * *"
    return f"0 */{hours} * * *" if hours < 24 and 24 % hours == 0 else None


def imported_cron(schedule: dict[str, Any]) -> str | None:
    """The cron openClawJob makes of a job's schedule, or None when the import skips the job."""
    if schedule["kind"] == "every":
        return interval_cron(schedule["everyMs"] / 60_000)
    fields = str(schedule.get("expr", "")).split()
    plain = len(fields) == 5 and all(PLAIN_CRON_FIELD.fullmatch(field) for field in fields)
    return " ".join(fields) if schedule["kind"] == "cron" and plain else None


def import_view(directory: Path, agent_id: str) -> dict[str, str]:
    """The agent's archive's files, after the checks the new app's reader and upload make."""
    files: dict[str, str] = {}
    read = 0
    [archive] = directory.glob(f"*-{agent_id[:8]}.zip")
    with zipfile.ZipFile(archive) as opened:
        entries = opened.infolist()
        assert len(entries) <= 500
        for entry in entries:
            assert entry.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
            assert (entry.external_attr >> 16) & 0o170000 in (0, 0o100000)
            assert entry.file_size <= 1024 * 1024 and entry.file_size < 0xFFFFFFFF
            path = entry.filename
            assert len(path) <= 300 and not path.startswith("/") and ".." not in path.split("/")
            assert path.endswith(".md") or path in CONFIG_PATHS, path
            data = opened.read(entry)
            read += len(data)
            files[path] = data.decode()
            assert units(files[path]) <= MAX_FILE_LENGTH, path
    assert read <= 8 * 1024 * 1024
    assert sum(units(text) for text in files.values()) <= 4_000_000
    # A manifest, openclaw.json, config.yaml, SOUL.md or memories/ would change how the new
    # app maps or detects the archive.
    assert not {"manifest.json", "openclaw.json", "config.yaml", "SOUL.md"} & files.keys()
    assert not any(path.startswith("memories/") for path in files)
    return files


def identity(text: str) -> dict[str, str]:
    """IDENTITY.md's ``- Label: value`` lines, first one wins (parseOpenClawIdentity)."""
    fields: dict[str, str] = {}
    for line in text.splitlines():
        label, colon, value = line.strip().removeprefix("-").strip().partition(":")
        if colon and value.strip():
            fields.setdefault(label.strip().lower(), " ".join(value.split()))
    return fields


def skill(text: str) -> tuple[str, str]:
    found = FRONTMATTER.match(text)
    assert found, text[:80]
    head = dict(line.split(": ", 1) for line in found[1].splitlines())
    # The values are JSON strings, which YAML reads as double-quoted scalars.
    name, description = json.loads(head["name"]), json.loads(head["description"])
    assert 0 < len(name.encode("utf-16-le")) // 2 <= 80
    assert 0 < len(description.encode("utf-16-le")) // 2 <= 2000
    return name, description


async def exported(agent_id: str, directory: Path) -> dict[str, str]:
    from lonora_api.agent_export import export

    await export(directory, agent_id)
    return import_view(directory, agent_id)


async def add_messages(
    fixture: Any, thread_id: str, agent_id: str, messages: list[tuple[str, datetime, str]]
) -> int:
    """The messages after any the thread holds; returns the seq of the first one."""
    from lonora_db.schema import MessageRow
    from sqlalchemy import func, select

    async with fixture.runtime.db.sessions() as session, session.begin():
        last = await session.scalar(
            select(func.coalesce(func.max(MessageRow.seq), 0)).where(
                MessageRow.thread_id == thread_id
            )
        )
        for seq, (role, at, content) in enumerate(messages, (last or 0) + 1):
            session.add(
                MessageRow(
                    thread_id=thread_id,
                    agent_id=agent_id if role == "assistant" else None,
                    seq=seq,
                    role=role,
                    content=content,
                    created_at=at,
                )
            )
    return (last or 0) + 1


def test_a_long_month_splits_between_messages_under_the_import_limit() -> None:
    blocks = ["## Gold plan", *[f"**Owner**, 2026-03-0{day} 09:00 UTC\n\n" for day in range(1, 6)]]
    blocks[1:] = [block + "x" * 30_000 for block in blocks[1:]]
    blocks.append("**Owner**, 2026-03-07 09:00 UTC\n\n" + "y" * 150_000)

    documents = month_documents("2026-03", blocks)

    assert len(documents) == 3
    assert all(units(document) <= MAX_FILE_LENGTH for document in documents)
    assert all(
        document.startswith("# Conversations, 2026-03\n\n## Gold plan\n\n")
        for document in documents
    )
    # Every message is whole in exactly one part, and the oversize one is trimmed with a note.
    for day in range(1, 6):
        assert sum(f"2026-03-0{day} 09:00" in document for document in documents) == 1
    assert "[Trimmed here: the new app takes at most" in documents[-1]


@pytest.mark.parametrize(
    ("stored", "imported"),
    [
        ("0 7 * * MON-FRI", "0 7 * * MON-FRI"),
        ("@weekly", "0 0 * * 0"),
        ("0 7 * * 1-5 0", "0 7 * * 1-5"),
        ("0 7 * * 1-5 30", None),
        ("0/15 * * * *", None),
        ("0 22-2 * * *", None),
        ("0 */25 * * *", None),
        ("R R * * *", None),
    ],
)
def test_a_cron_keeps_its_times_in_the_new_app_or_is_left_to_recreate(
    stored: str, imported: str | None
) -> None:
    """Checked once against croner 10.0.1, the new app's parser: each kept cron fires when
    croniter fired the stored one, and croner refuses the others' syntax."""
    assert import_cron(stored) == imported


def test_routines_past_one_import_file_go_to_recreate() -> None:
    at = datetime(2026, 3, 2, 7, tzinfo=UTC)
    routines = [
        RoutineRow(
            id=f"routine-{index:02d}",
            title=f"Brief {index}",
            prompt=f"Brief {index}. " + "x" * 7_900,
            cron="0 7 * * 1-5",
            timezone="UTC",
            enabled=True,
            next_run_at=at,
        )
        for index in range(20)
    ]
    notes: list[str] = []

    jobs, recreate = routine_files(routines, SecretScan({}), notes)

    assert jobs is not None and units(jobs) <= MAX_FILE_LENGTH
    kept = {job["name"] for job in json.loads(jobs)["jobs"]}
    left = {f"Brief {index}" for index in range(20)} - kept
    assert kept and left
    assert all(f"## {name}\n\ncron 0 7 * * 1-5 (UTC)\n\nBrief" in recreate for name in left)
    assert sum("as cron/jobs.json is full" in note for note in notes) == len(left)


@pytest.mark.asyncio
async def test_an_agent_exports_as_an_archive_the_new_app_imports_with_routines_paused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    database()
    from check_streaming import Fixture
    from lonora_contracts.routines import RoutineCreate
    from lonora_db.routines import create_routine
    from lonora_db.schema import AgentRow, MemoryRow, SkillRow, ThreadPrefsRow

    fixture = await Fixture().open()
    try:
        agent = await fixture.agent("Gold desk")
        thread = await fixture.conversation(agent)
        async with fixture.runtime.db.sessions() as session, session.begin():
            row = await session.get(AgentRow, agent["id"])
            assert row is not None
            row.title, row.description = "Swing trader", "Trades gold on the four-hour chart."
            row.instructions = "Trade only with a stop loss.\nRisk one percent per trade."
            memory = await session.get(MemoryRow, agent["id"])
            assert memory is not None
            memory.content = "The owner prefers short replies in Arabic."
            start = datetime.now(UTC)
            session.add_all(
                SkillRow(
                    owner_id=fixture.owner,
                    agent_id=agent["id"],
                    payload=payload,
                    created_at=start + timedelta(seconds=index),
                )
                for index, payload in enumerate(
                    (
                        {
                            "name": "risk-check",
                            "content": "# Risk check\n\nSize every order to one percent.",
                            "enabled": True,
                            "manifest": {"id": "risk-check", "description": "Sizes an order."},
                        },
                        {"name": "Morning brief", "content": "Summarise the night.\n\nBe short."},
                        {"name": "old-habit", "content": "Never used.", "enabled": False},
                        # Their folders collide, one with the -2 an earlier skill already took.
                        {"name": "Strategy 2", "content": "Second strategy."},
                        {"name": "Strategy", "content": "First strategy."},
                        {"name": "strategy", "content": "Lower-case strategy."},
                        {
                            "name": "news-scan",
                            "content": "---\nname: news-scan\ndescription: Scans the news.\n"
                            "---\n\nScan.",
                        },
                    )
                )
            )
            routines = [
                await create_routine(session, fixture.owner, agent["id"], request)
                for request in (
                    RoutineCreate(
                        title="Daily brief",
                        prompt="Write the morning brief.",
                        cron="0 7 * * 1-5",
                        timezone="Asia/Riyadh",
                    ),
                    RoutineCreate(prompt="Check the open positions.", interval_seconds=3600),
                    RoutineCreate(prompt="Review the week.", cron="0 18 * * 5", enabled=False),
                    RoutineCreate(prompt="Reset the daily limits.", cron="@daily"),
                    RoutineCreate(prompt="Plan the week ahead.", interval_seconds=7 * 86_400),
                    RoutineCreate(prompt="Scan the news.", interval_seconds=5_400),
                    RoutineCreate(prompt="Rebalance.", interval_seconds=2 * 86_400),
                    RoutineCreate(
                        prompt="Remind me about NFP.", run_at=datetime.now(UTC) + timedelta(days=1)
                    ),
                )
            ]
            weekly = routines[4].next_run_at.astimezone(UTC)
        first = await add_messages(
            fixture,
            thread["id"],
            agent["id"],
            [
                ("user", datetime(2026, 1, 10, 9, tzinfo=UTC), "Cleared by the owner."),
                ("user", datetime(2026, 1, 15, 9, tzinfo=UTC), "What is the plan for gold?"),
                ("assistant", datetime(2026, 1, 15, 9, 1, tzinfo=UTC), "Buy dips above 2000."),
                ("tool", datetime(2026, 1, 15, 9, 2, tzinfo=UTC), "Tool output."),
                ("user", datetime(2026, 2, 3, 10, tzinfo=UTC), "Close half at 2050."),
                ("assistant", datetime(2026, 2, 3, 10, 1, tzinfo=UTC), "Closed half."),
            ],
        )
        async with fixture.runtime.db.sessions() as session, session.begin():
            prefs = await session.get(
                ThreadPrefsRow, {"owner_id": fixture.owner, "thread_id": thread["id"]}
            )
            if prefs is None:
                prefs = ThreadPrefsRow(owner_id=fixture.owner, thread_id=thread["id"])
                session.add(prefs)
            prefs.hidden_before_seq = first

        files = await exported(agent["id"], tmp_path)

        fields = identity(files["IDENTITY.md"])
        assert fields["name"] == agent["name"] and len(fields["name"]) <= 80
        assert fields["theme"] == "Swing trader: Trades gold on the four-hour chart."
        assert files["AGENTS.md"] == "Trade only with a stop loss.\nRisk one percent per trade."
        assert files["MEMORY.md"] == "The owner prefers short replies in Arabic."
        skills = {path: skill(text) for path, text in files.items() if SKILL_PATH.match(path)}
        assert skills == {
            "skills/risk-check/SKILL.md": ("risk-check", "Sizes an order."),
            "skills/morning-brief/SKILL.md": ("Morning brief", "Summarise the night."),
            "skills/strategy-2/SKILL.md": ("Strategy 2", "Second strategy."),
            "skills/strategy/SKILL.md": ("Strategy", "First strategy."),
            "skills/strategy-3/SKILL.md": ("strategy", "Lower-case strategy."),
            "skills/news-scan/SKILL.md": ("news-scan", "Scans the news."),
        }
        assert "Size every order to one percent." in files["skills/risk-check/SKILL.md"]
        assert files["skills/news-scan/SKILL.md"] == (
            '---\nname: "news-scan"\ndescription: "Scans the news."\n---\n\nScan.'
        )

        jobs = json.loads(files["cron/jobs.json"])["jobs"]
        assert [job["enabled"] for job in jobs] == [False] * 5
        assert all(
            job["payload"]["kind"] == "agentTurn" and job["payload"]["message"] for job in jobs
        )
        assert all(0 < len(job["name"]) <= 80 for job in jobs)
        assert all(imported_cron(job["schedule"]) for job in jobs)
        schedules = {job["payload"]["message"]: job["schedule"] for job in jobs}
        assert schedules == {
            "Write the morning brief.": {
                "kind": "cron",
                "expr": "0 7 * * 1-5",
                "tz": "Asia/Riyadh",
            },
            "Check the open positions.": {"kind": "every", "everyMs": 3_600_000},
            "Review the week.": {"kind": "cron", "expr": "0 18 * * 5", "tz": "UTC"},
            "Reset the daily limits.": {"kind": "cron", "expr": "0 0 * * *", "tz": "UTC"},
            # At the minute, hour and weekday of its next run here.
            "Plan the week ahead.": {
                "kind": "cron",
                "expr": f"{weekly.minute} {weekly.hour} * * {weekly.isoweekday() % 7}",
                "tz": "UTC",
            },
        }
        recreate = files["memory/routines-to-recreate.md"]
        printed = capsys.readouterr().out
        for prompt, schedule in (
            ("Scan the news.", "every 1:30:00 from "),
            ("Rebalance.", "every 2 days, 0:00:00 from "),
            ("Remind me about NFP.", "once at "),
        ):
            assert f"## {prompt}\n\n{schedule}" in recreate and f"\n\n{prompt}\n" in recreate
            assert f"routine {prompt!r}, {schedule}" in printed

        january = files["memory/conversations-2026-01.md"]
        february = files["memory/conversations-2026-02.md"]
        assert january.startswith("# Conversations, 2026-01\n\n## ")
        assert "What is the plan for gold?" in january and "Buy dips above 2000." in january
        assert f"**{agent['name']}**, 2026-01-15 09:01 UTC" in january
        assert "Close half at 2050." in february and "Close half" not in january
        transcript = "".join(text for path, text in files.items() if path.startswith("memory/"))
        assert "Tool output." not in transcript and "Cleared by the owner." not in transcript
    finally:
        await fixture.close()


@pytest.mark.asyncio
async def test_no_stored_value_or_key_shaped_text_reaches_the_archive(tmp_path: Path) -> None:
    database()
    from check_streaming import Fixture
    from lonora_adapters.storage.broker_secrets import BrokerSecrets
    from lonora_adapters.storage.secret_store import EncryptedSecretStore
    from lonora_contracts.routines import RoutineCreate
    from lonora_db.routines import create_routine
    from lonora_db.schema import AgentRow, MemoryRow, SecretRow
    from sqlalchemy import delete

    fixture = await Fixture().open()
    db, key = fixture.runtime.db, fixture.settings.encryption_key.get_secret_value()
    workspace, password = "ws-" + uuid4().hex, "pw-" + uuid4().hex
    names = {
        "workspace": "EXPORT_" + uuid4().hex[:8].upper(),
        "broker": "metaapi_password:" + str(uuid4()),
    }
    # Built here so no key-shaped literal sits in the source.
    keys = [
        "gh" + "p_" + "A1b2C3d4" * 5,
        "sk-" + "proj-" + "4fQ9xL2mN7pR8sT1vW3yZ6bC",
        "-----BEGIN " + "PRIVATE KEY-----\nMIIEvQIBADANBg\n-----END " + "PRIVATE KEY-----",
    ]
    text = f"Use {workspace} and {password}. Keys: " + " ".join(keys)
    try:
        agent = await fixture.agent("Keys")
        thread = await fixture.conversation(agent)
        await EncryptedSecretStore(db, key, fixture.owner).write(
            names["workspace"], workspace, "workspace"
        )
        await BrokerSecrets(db, key, fixture.owner).write({names["broker"]: password})
        async with db.sessions() as session, session.begin():
            row = await session.get(AgentRow, agent["id"])
            memory = await session.get(MemoryRow, agent["id"])
            assert row is not None and memory is not None
            row.instructions = text
            row.description = fixture.settings.bootstrap_token.get_secret_value()
            memory.content = text
            await create_routine(
                session, fixture.owner, agent["id"], RoutineCreate(prompt=text, cron="0 9 * * *")
            )
        await add_messages(
            fixture, thread["id"], agent["id"], [("user", datetime(2026, 3, 1, tzinfo=UTC), text)]
        )

        files = await exported(agent["id"], tmp_path)

        values = [workspace, password, *keys, fixture.settings.bootstrap_token.get_secret_value()]
        values.append(key)
        for path, content in files.items():
            assert not [value for value in values if value in content], path
            assert "-----BEGIN" not in content and "MIIEvQIBADANBg" not in content, path
        assert f"[secret:{names['workspace']}]" in files["AGENTS.md"]
        assert f"[secret:broker:{names['broker']}]" in files["MEMORY.md"]
        assert files["AGENTS.md"].count("[redacted]") == len(keys)
        assert "[redacted]" in files["cron/jobs.json"]
        assert "[redacted]" in files["memory/conversations-2026-03.md"]
    finally:
        async with db.sessions() as session, session.begin():
            await session.execute(delete(SecretRow).where(SecretRow.name.in_(names.values())))
        await fixture.close()


@pytest.mark.asyncio
async def test_the_trade_journal_exports_as_csv(tmp_path: Path) -> None:
    database()
    from check_streaming import Fixture
    from lonora_api.agent_export import JOURNAL_COLUMNS
    from lonora_db.schema import BrokerSessionRow, TradingJournalRow
    from sqlalchemy import delete

    fixture = await Fixture().open()
    connection = str(uuid4())
    opened, closed = "export-" + str(uuid4()), "export-" + str(uuid4())
    try:
        agent = await fixture.agent("Journal")
        at = datetime(2026, 4, 2, 8, 30, tzinfo=UTC)
        async with fixture.runtime.db.sessions() as session, session.begin():
            session.add(
                BrokerSessionRow(
                    id=connection,
                    owner_id=fixture.owner,
                    payload={"provider": "simulation", "account_id": connection, "enabled": True},
                    state={"broker_identity": {"login": "51234567", "server": "Demo-Server"}},
                )
            )
            execution = {"details": {"execution": {"agent_id": agent["id"]}}}
            session.add_all(
                [
                    TradingJournalRow(
                        operation_id=opened,
                        owner_id=fixture.owner,
                        account_id=connection,
                        request_hash="0" * 64,
                        request={
                            "action": "buy",
                            "symbol": "XAUUSD",
                            "volume": "0.10",
                            "stop_loss": "1990",
                            "take_profit": "2050",
                        },
                        status="confirmed",
                        result={"broker_id": "9001", **execution},
                        submitted_at=at,
                        updated_at=at,
                    ),
                    TradingJournalRow(
                        operation_id=closed,
                        owner_id=fixture.owner,
                        account_id=connection,
                        request_hash="1" * 64,
                        request={
                            "action": "close_position",
                            "symbol": "XAUUSD",
                            "position_id": "9001",
                        },
                        status="rejected",
                        result={"code": "market_closed", **execution},
                        submitted_at=at + timedelta(hours=1),
                        updated_at=at + timedelta(hours=1),
                    ),
                ]
            )

        await exported(agent["id"], tmp_path)

        raw = (tmp_path / "trade-journal.csv").read_bytes()
        assert raw.startswith(b"\xef\xbb\xbf")
        rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
        assert (
            tuple(rows[0])
            == JOURNAL_COLUMNS
            == (
                "submitted_at",
                "updated_at",
                "account",
                "agent",
                "action",
                "symbol",
                "volume",
                "price",
                "stop_loss",
                "take_profit",
                "position_id",
                "order_id",
                "status",
                "broker_id",
                "code",
                "operation_id",
            )
        )
        mine = [
            dict(zip(rows[0], row, strict=True)) for row in rows[1:] if row[-1] in (opened, closed)
        ]
        assert [row["operation_id"] for row in mine] == [opened, closed]
        assert mine[0] == {
            "submitted_at": at.isoformat(),
            "updated_at": at.isoformat(),
            "account": "51234567 @ Demo-Server",
            "agent": agent["name"],
            "action": "buy",
            "symbol": "XAUUSD",
            "volume": "0.10",
            "price": "",
            "stop_loss": "1990",
            "take_profit": "2050",
            "position_id": "",
            "order_id": "",
            "status": "confirmed",
            "broker_id": "9001",
            "code": "",
            "operation_id": opened,
        }
        assert (mine[1]["action"], mine[1]["position_id"], mine[1]["status"], mine[1]["code"]) == (
            "close_position",
            "9001",
            "rejected",
            "market_closed",
        )
    finally:
        async with fixture.runtime.db.sessions() as session, session.begin():
            await session.execute(
                delete(TradingJournalRow).where(
                    TradingJournalRow.operation_id.in_((opened, closed))
                )
            )
            await session.execute(delete(BrokerSessionRow).where(BrokerSessionRow.id == connection))
        await fixture.close()
