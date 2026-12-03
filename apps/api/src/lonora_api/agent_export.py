"""Moving a customer to the new Lonora (docs/cloud/MIGRATION.md): what leaves this installation.

``lonora-api --export DIR`` writes one archive per agent (``--agent ID``: that agent only) and
the trade journal as ``trade-journal.csv``. An archive has the layout of an OpenClaw home, the
one agent-import layout of the new app that carries skills and memory documents: IDENTITY.md
(name and description), AGENTS.md (instructions), MEMORY.md (the agent's memory), USER.md (the
owner profile every agent reads), skills/<name>/SKILL.md, cron/jobs.json (the routines; the
import creates every one paused), memory/routines-to-recreate.md (the routines the new app has
no schedule for) and memory/conversations-YYYY-MM.md (its conversations, one document per
month, the newest kept when the import's limits are reached). No credential goes
in: each value this installation stores is replaced by its name, and text shaped like a key
by ``[redacted]``. It only reads: the agents in one read-only transaction, the stored values
through their stores.
"""

import asyncio
import csv
import json
import os
import re
import zipfile
from datetime import UTC, timedelta
from pathlib import Path
from typing import Any, cast

from lonora_adapters.brokers.hosted_provisioning import KEY
from lonora_adapters.storage.broker_secrets import BrokerSecrets
from lonora_adapters.storage.secret_store import EncryptedSecretStore
from lonora_agent.skills.document import skill_document
from lonora_core.user_error import LonoraError
from lonora_db.agents import list_agents
from lonora_db.broker_sessions import BrokerSessionRepository
from lonora_db.cli_tokens import owner_cli_tokens
from lonora_db.client import Database
from lonora_db.memory import memory_view
from lonora_db.owner import get_owner
from lonora_db.owner_profile import read_owner_profile
from lonora_db.schema import (
    AgentRow,
    BrokerSessionRow,
    MemoryRow,
    MessageRow,
    RoutineRow,
    SecretRow,
    SkillRow,
    ThreadPrefsRow,
    ThreadRow,
    TradingJournalRow,
)
from lonora_db.secrets import BROKER
from lonora_security.secrets import SHORTEST_SECRET, SecretScan
from lonora_trading.journal import journal_data
from pydantic import SecretStr
from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession

from .env import Settings, get_settings

# The new app's import limits (its packages/contracts/src/integrations/agent-import.ts and
# bots/bot.ts, and packages/core/src/agent-import/archive.ts), in UTF-16 code units as it counts.
MAX_FILES = 500
MAX_FILE_LENGTH = 100_000
MAX_TOTAL_LENGTH = 4_000_000
MAX_READ_BYTES = 8 * 1024 * 1024
MAX_INSTRUCTIONS = 20_000
MAX_NAME = 80
MAX_SKILL_DESCRIPTION = 2_000
# The shapes the new app's import flags (packages/core/src/agent-import/credentials.ts), as
# JavaScript reads them; a private key goes with its body. The generic shapes count only
# when the value after the prefix looks random.
KEY_SHAPES = tuple(
    re.compile(pattern, re.A)
    for pattern in (
        r"\bgh[pousr]_[A-Za-z0-9]{36,}",
        r"\bgithub_pat_[A-Za-z0-9_]{22,}",
        r"\bxox[abposr]-[A-Za-z0-9-]{10,}",
        r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b",
        r"\bAIza[0-9A-Za-z_-]{35}(?![0-9A-Za-z_-])",
        r"\bglpat-[A-Za-z0-9_-]{20,}",
        r"\bhf_[A-Za-z0-9]{30,}",
        r"\b[rs]k_live_[A-Za-z0-9]{20,}",
        r"(?s)-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----(?:.*?-----END [A-Z0-9 ]*PRIVATE KEY-----|.*)",
    )
)
GENERIC_SHAPES = (
    re.compile(r"(?<![\w-])sk-(?:ant-(?:api\d\d-)?|or-v1-|proj-)?([A-Za-z0-9_-]{20,})", re.A),
    re.compile(r"(?<![A-Za-z0-9_])bearer\s+([A-Za-z0-9._~+/-]{24,}=*)", re.I),
)
JOURNAL_COLUMNS = (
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
# What croniter, which runs the routines here, reads a macro as.
CRON_MACROS = {
    "@yearly": "0 0 1 1 *",
    "@annually": "0 0 1 1 *",
    "@monthly": "0 0 1 * *",
    "@weekly": "0 0 * * 0",
    "@daily": "0 0 * * *",
    "@midnight": "0 0 * * *",
    "@hourly": "0 * * * *",
}
CRON_NAMES = {
    **{day: str(number) for number, day in enumerate("sun mon tue wed thu fri sat".split())},
    **{
        month: str(number)
        for number, month in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)
    },
}
DAY = 86_400
RECREATE = "memory/routines-to-recreate.md"


def units(value: str) -> int:
    return len(value.encode("utf-16-le")) // 2


def clip(value: str, limit: int) -> str:
    """At most ``limit`` code units, never half a character."""
    return value.encode("utf-16-le")[: 2 * limit].decode("utf-16-le", "ignore")


def fit(value: str, limit: int = MAX_FILE_LENGTH) -> str:
    if units(value) <= limit:
        return value
    note = f"\n\n[Trimmed here: the new app takes at most {limit:,} characters.]\n"
    return clip(value, limit - units(note)) + note


def one_line(value: str) -> str:
    return " ".join(value.split())


def slug(value: str, fallback: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")[:60] or fallback


def random_looking(value: str) -> bool:
    return (
        bool(re.search(r"[A-Za-z]", value) and re.search(r"[0-9]", value)) and len(set(value)) > 4
    )


def redact(value: str) -> str:
    for pattern in GENERIC_SHAPES:
        value = pattern.sub(
            lambda found: "[redacted]" if random_looking(found[1]) else found[0], value
        )
    for pattern in KEY_SHAPES:
        value = pattern.sub("[redacted]", value)
    return value


def scrubbed(scan: SecretScan, values: list[str]) -> list[str]:
    return [redact(value) for value in scan.texts(values)]


async def stored_secrets(
    db: Database, session: AsyncSession, owner_id: str, settings: Settings
) -> dict[str, str]:
    """Every credential this installation holds, by the name its marker shows: the stored
    values the scan of workspace output replaces, the broker values (the MetaApi token and
    broker passwords), the agents' CLI tokens and the installation's own keys. A value given
    to a workspace command is left out: it reaches only workspace output, which no archive
    carries."""
    key = settings.encryption_key.get_secret_value()
    values = await EncryptedSecretStore(db, key, owner_id).scanned_values()
    broker = BrokerSecrets(db, key, owner_id)
    rows = await session.execute(
        select(SecretRow.id, SecretRow.name).where(
            SecretRow.owner_id == owner_id, SecretRow.scope == BROKER
        )
    )
    for secret_id, name in rows:
        values[f"broker:{name}"] = await broker.read(secret_id)
    tokens = await owner_cli_tokens(session, key, owner_id)
    values.update({f"LONORA_AGENT_TOKEN:{index}": token for index, token in enumerate(tokens)})
    for name, setting in settings:
        if isinstance(setting, SecretStr):
            values[name] = setting.get_secret_value()
    values["database_password"] = make_url(settings.database_url).password or ""
    values["broker_provisioner_key"] = os.environ.get(KEY, "")
    return {name: value for name, value in values.items() if len(value) >= SHORTEST_SECRET}


def month_documents(month: str, blocks: list[str]) -> list[str]:
    """A month's headings and messages as documents of at most MAX_FILE_LENGTH, split between
    messages; a part that starts inside a conversation repeats its heading."""
    head = f"# Conversations, {month}"
    parts: list[list[str]] = []
    size = 0
    heading = ""
    for block in blocks:
        if block.startswith("## "):
            heading = block
        if not parts or size + 2 + units(block) > MAX_FILE_LENGTH:
            parts.append([heading] if heading and heading != block else [])
            size = units(head) + 1 + sum(2 + units(item) for item in parts[-1])
            block = fit(block, MAX_FILE_LENGTH - size - 2)
        parts[-1].append(block)
        size += 2 + units(block)
    return [head + "".join("\n\n" + item for item in part) + "\n" for part in parts]


async def conversations(
    session: AsyncSession, agent: AgentRow, names: dict[str, str], scan: SecretScan
) -> list[tuple[str, list[str]]]:
    """(YYYY-MM, its documents) for the agent's own conversations, oldest month first: the
    owner's messages and the agents' replies, never tool or system text, nor what the owner
    cleared («مسح»)."""
    rows = (
        await session.execute(
            select(
                MessageRow.thread_id,
                ThreadRow.title,
                MessageRow.role,
                MessageRow.agent_id,
                MessageRow.content,
                MessageRow.created_at,
            )
            .join(ThreadRow, ThreadRow.id == MessageRow.thread_id)
            .outerjoin(
                ThreadPrefsRow,
                (ThreadPrefsRow.thread_id == ThreadRow.id)
                & (ThreadPrefsRow.owner_id == ThreadRow.owner_id),
            )
            .where(
                ThreadRow.agent_id == agent.id,
                ThreadRow.purpose == "conversation",
                MessageRow.role.in_(("user", "assistant")),
                MessageRow.seq > func.coalesce(ThreadPrefsRow.hidden_before_seq, 0),
            )
            .order_by(MessageRow.created_at, MessageRow.thread_id, MessageRow.seq)
        )
    ).all()
    months: dict[str, list[str]] = {}
    previous = ("", "")
    for thread_id, title, role, speaker, content, at in rows:
        if not content.strip():
            continue
        month = at.strftime("%Y-%m")
        if (month, thread_id) != previous:
            months.setdefault(month, []).append(f"## {one_line(title) or 'Conversation'}")
            previous = (month, thread_id)
        who = "Owner" if role == "user" else names.get(speaker or "", agent.name)
        months.setdefault(month, []).append(
            f"**{who}**, {at.strftime('%Y-%m-%d %H:%M')} UTC\n\n{content.strip()}"
        )
    return [
        (month, month_documents(month, scrubbed(scan, blocks)))
        for month, blocks in sorted(months.items())
    ]


def import_cron(expression: str) -> str | None:
    """The cron as the new app takes it, firing when croniter fired it here, or None. The new
    app takes five fields that croner parses (nextCronDate in its
    packages/core/src/routines/schedule.ts), and croner refuses what croniter reads in a step
    from one value (0/15), a range that wraps (22-2), a step longer than its field (*/25
    hours) and a random value (R)."""
    fields = CRON_MACROS.get(expression.strip().lower(), expression).split()
    if len(fields) == 6 and fields[5] == "0":  # croniter's sixth field is the second
        fields = fields[:5]
    if len(fields) != 5:
        return None
    for field, size in zip(fields, (60, 24, 31, 12, 7), strict=True):
        # Names become numbers; any other word, which croner refuses, fails the check below.
        numbers = re.sub(r"[a-z]{3}", lambda name: CRON_NAMES.get(name[0], "!"), field.lower())
        if (
            re.search(r"[^\d*,/?#lw-]|(?:^|,)\d+/", numbers)
            or any(int(low) > int(high) for low, high in re.findall(r"(\d+)-(\d+)", numbers))
            or any(int(step) > size for step in re.findall(r"/(\d+)", numbers))
        ):
            return None
    return " ".join(fields)


def clock_interval(seconds: int) -> bool:
    """Whether the new app's import turns the interval into a cron (intervalCron in its
    packages/adapters/src/bots/agent-import-settings.ts): whole minutes that divide an hour,
    or whole hours that divide a day."""
    minutes, rest = divmod(seconds, 60)
    if rest:
        return False
    if minutes < 60:
        return 60 % minutes == 0
    return minutes % 60 == 0 and 24 % (minutes // 60) == 0


def import_schedule(routine: RoutineRow) -> dict[str, Any] | None:
    """The routine's schedule in cron/jobs.json, or None when the new app has none like it."""
    if routine.cron:
        cron = import_cron(routine.cron)
        return {"kind": "cron", "expr": cron, "tz": routine.timezone} if cron else None
    seconds = routine.interval_seconds
    if seconds in (DAY, 7 * DAY):
        # The times it runs here: an interval counts from its next run, in UTC.
        at = routine.next_run_at.astimezone(UTC)
        weekday = "*" if seconds == DAY else at.isoweekday() % 7
        return {"kind": "cron", "expr": f"{at.minute} {at.hour} * * {weekday}", "tz": "UTC"}
    if seconds and clock_interval(seconds):
        return {"kind": "every", "everyMs": seconds * 1000}
    return None


def described(routine: RoutineRow) -> str:
    at = f"{routine.next_run_at.astimezone(UTC):%Y-%m-%d %H:%M} UTC"
    if routine.cron:
        return f"cron {routine.cron} ({routine.timezone})"
    if routine.interval_seconds:
        return f"every {timedelta(seconds=routine.interval_seconds)} from {at}"
    return f"once at {at}"


def jobs_file(jobs: list[dict[str, Any]]) -> str:
    return json.dumps({"jobs": jobs}, ensure_ascii=False, indent=2) + "\n"


def routine_files(
    routines: list[RoutineRow], scan: SecretScan, notes: list[str]
) -> tuple[str | None, str]:
    """cron/jobs.json, where the import creates every routine paused, and the routines it
    cannot take, as a memory document to recreate them from: those the new app has no
    schedule for, and those past what one import file holds (a larger file fails the whole
    import)."""
    jobs: list[dict[str, Any]] = []
    left: list[str] = []
    for routine in routines:
        name, prompt = scrubbed(scan, [routine.title or routine.prompt, routine.prompt.strip()])
        name = clip(one_line(name), MAX_NAME) or "Routine"
        if not routine.enabled:
            notes.append(f"routine {name!r} is off in old Lonora")
        schedule = import_schedule(routine)
        job = {
            "id": routine.id,
            "name": name,
            "enabled": False,
            "schedule": schedule,
            "payload": {"kind": "agentTurn", "message": prompt},
        }
        if schedule and units(jobs_file([*jobs, job])) <= MAX_FILE_LENGTH:
            jobs.append(job)
        elif not schedule and routine.run_at and routine.last_run_at:
            notes.append(f"routine {name!r} ran once already and was left out")
        else:
            full = ", as cron/jobs.json is full," if schedule else ""
            notes.append(f"routine {name!r}, {described(routine)}{full} goes to {RECREATE}")
            left.append(f"## {name}\n\n{described(routine)}\n\n{prompt}")
    head = (
        "# Routines to recreate\n\nOld Lonora ran these, and the import could not schedule "
        "them. Recreate the ones still wanted.\n\n"
    )
    return (jobs_file(jobs) if jobs else None, head + "\n\n".join(left) + "\n" if left else "")


async def agent_files(
    session: AsyncSession, agent: AgentRow, names: dict[str, str], profile: str, scan: SecretScan
) -> tuple[dict[str, str], list[str]]:
    """The archive's files by path, and what the operator should know about them."""
    files: dict[str, str] = {}
    notes: list[str] = []

    def put(path: str, value: str, limit: int = MAX_FILE_LENGTH) -> None:
        kept = fit(value, limit)
        if kept != value:
            notes.append(f"{path} was trimmed to {limit:,} characters")
        if kept.strip():
            files[path] = kept

    memory = await session.get(MemoryRow, agent.id)
    about = ": ".join(part for part in (agent.title.strip(), agent.description.strip()) if part)
    name, about, instructions, own_memory = scrubbed(
        scan, [agent.name, about, agent.instructions, memory_view(memory.content) if memory else ""]
    )
    identity = f"# IDENTITY.md\n\n- Name: {clip(one_line(name), MAX_NAME)}\n"
    put("IDENTITY.md", identity + (f"- Theme: {one_line(about)}\n" if about.strip() else ""))
    put("AGENTS.md", instructions, MAX_INSTRUCTIONS)
    put("MEMORY.md", own_memory)
    put("USER.md", profile)

    used: set[str] = set()
    skills = await session.scalars(
        select(SkillRow).where(SkillRow.agent_id == agent.id).order_by(SkillRow.created_at)
    )
    for row in skills:
        payload = row.payload
        manifest = cast(dict[str, Any], payload.get("manifest") or {})
        identity = str(payload.get("name", ""))
        # Old Lonora reads the description from a frontmatter in the content, which the new
        # head replaces; a skill whose frontmatter it refuses never loads there.
        try:
            stated, content = skill_document(str(payload.get("content", "")), identity)
        except LonoraError:
            stated, content = "", ""
        skill, description, content = scrubbed(
            scan,
            [
                identity,
                stated
                or str(manifest.get("description") or content.strip().split("\n")[0].lstrip("# ")),
                content,
            ],
        )
        if payload.get("enabled") is False:
            notes.append(f"skill {skill!r} is off in old Lonora and was left out")
            continue
        if not content.strip():
            notes.append(f"skill {skill!r} never loads in old Lonora and was left out")
            continue
        folder = base = slug(skill, "skill")
        number = 1
        while folder in used:
            number += 1
            folder = f"{base}-{number}"
        used.add(folder)
        # A JSON string is a YAML double-quoted scalar.
        name_field = json.dumps(clip(one_line(skill), MAX_NAME), ensure_ascii=False)
        summary = clip(one_line(description) or one_line(skill), MAX_SKILL_DESCRIPTION)
        head = (
            f"---\nname: {name_field}\n"
            f"description: {json.dumps(summary, ensure_ascii=False)}\n---\n\n"
        )
        put(f"skills/{folder}/SKILL.md", head + content)
        if row.state.get("package"):
            notes.append(f"skill {skill!r}: its package files stay in old Lonora")

    routines = await session.scalars(
        select(RoutineRow).where(RoutineRow.agent_id == agent.id).order_by(RoutineRow.next_run_at)
    )
    jobs, recreate = routine_files(list(routines), scan, notes)
    if jobs:
        files["cron/jobs.json"] = jobs
    put(RECREATE, recreate)

    count = len(files)
    length = sum(units(value) for value in files.values())
    size = sum(len(value.encode()) for value in files.values())
    months = await conversations(session, agent, names, scan)
    for index, (month, documents) in enumerate(reversed(months)):
        count += len(documents)
        length += sum(units(document) for document in documents)
        size += sum(len(document.encode()) for document in documents)
        if count > MAX_FILES or length > MAX_TOTAL_LENGTH or size > MAX_READ_BYTES:
            left_out = len(months) - index
            notes.append(f"{left_out} month(s) of conversations up to {month} were left out")
            break
        for part, document in enumerate(documents, 1):
            suffix = f"-{part:02d}" if len(documents) > 1 else ""
            files[f"memory/conversations-{month}{suffix}.md"] = document
    return files, notes


def account_label(row: BrokerSessionRow) -> str:
    """The account as its owner knows it: login @ server, once the broker reported them."""
    identity = cast(dict[str, Any], row.state.get("broker_identity") or {})
    login, server = identity.get("login"), identity.get("server")
    return f"{login} @ {server}" if login and server else row.id


async def write_journal(
    session: AsyncSession, owner_id: str, path: Path, names: dict[str, str]
) -> int:
    connections = await BrokerSessionRepository().all_connections(session, owner_id)
    accounts = {row.id: account_label(row) for row in connections}
    rows = sorted(
        await session.scalars(
            select(TradingJournalRow).where(TradingJournalRow.owner_id == owner_id)
        ),
        key=lambda row: (row.submitted_at or row.updated_at, row.operation_id),
    )
    # With its byte order mark, a spreadsheet reads the Arabic names as UTF-8.
    with path.open("w", newline="", encoding="utf-8-sig") as out:
        writer = csv.writer(out)
        writer.writerow(JOURNAL_COLUMNS)
        for row in rows:
            data = journal_data(row)
            writer.writerow(
                [
                    data["submitted_at"],
                    data["updated_at"],
                    accounts.get(row.account_id, row.account_id),
                    names.get(data["agent_id"] or "", ""),
                    *(row.request.get(column) for column in JOURNAL_COLUMNS[4:12]),
                    row.status,
                    row.result.get("broker_id"),
                    row.result.get("code"),
                    row.operation_id,
                ]
            )
    return len(rows)


def write_archive(path: Path, files: dict[str, str]) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(files):
            archive.writestr(name, files[name])


async def export(directory: Path, agent_id: str | None = None) -> None:
    settings = get_settings()
    db = Database.connect(settings.database_url)
    try:
        async with db.sessions() as session:
            await session.execute(text("SET TRANSACTION READ ONLY"))
            owner = await get_owner(session)
            if owner is None:
                raise SystemExit("This installation has no owner.")
            agents = await list_agents(session, owner.id)
            chosen = [agent for agent in agents if agent_id in (None, agent.id)]
            if not chosen:
                raise SystemExit(f"No agent {agent_id}.")
            names = {agent.id: agent.name for agent in agents}
            scan = SecretScan(await stored_secrets(db, session, owner.id, settings))
            profile = await read_owner_profile(session, owner.id)
            [profile_text] = scrubbed(scan, [profile.content if profile else ""])
            await asyncio.to_thread(directory.mkdir, mode=0o700, parents=True, exist_ok=True)
            for agent in chosen:
                files, notes = await agent_files(session, agent, names, profile_text, scan)
                path = directory / f"{slug(agent.name, 'agent')}-{agent.id[:8]}.zip"
                write_archive(path, files)
                print(f"{path}: {agent.name}, {len(files)} files")
                for note in notes:
                    print(f"  note: {note}")
            journal = directory / "trade-journal.csv"
            print(f"{journal}: {await write_journal(session, owner.id, journal, names)} trades")
    finally:
        await db.close()
