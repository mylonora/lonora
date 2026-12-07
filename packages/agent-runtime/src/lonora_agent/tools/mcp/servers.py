"""MCP servers, their per-agent assignments and their sealed credentials (09 §2.4–2.5)."""

import json
import re
import uuid
from dataclasses import dataclass
from typing import Any, cast

from lonora_db.client import Database
from lonora_security.secrets import SecretBox, SecretUnreadable
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

HEADER_KIND = "mcp_header"
OAUTH_KIND = "mcp_oauth"
_SLUG = re.compile(r"[^a-z0-9]+")


@dataclass(frozen=True)
class McpServer:
    id: str
    space_id: str
    user_id: str
    slug: str
    name: str
    endpoint: str
    revision: int
    enabled: bool
    allow_all_tools: bool
    allowed_tools: tuple[str, ...]
    tools_sha256: str | None


def slugify(name: str) -> str:
    return _SLUG.sub("_", name.lower()).strip("_")[:40] or "server"


_SELECT = """SELECT s.id, s.space_id, s.user_id, s.slug, s.name, s.endpoint, s.revision,
    s.enabled, s.tools_sha256, a.agent_id IS NOT NULL AS assigned,
    COALESCE(a.allow_all_tools, true) AS allow_all_tools,
    COALESCE(a.allowed_tools, '[]'::jsonb) AS allowed_tools
    FROM ln_mcp_servers s
    LEFT JOIN ln_agent_mcp_servers a ON a.server_id = s.id AND a.agent_id = :agent
    WHERE s.space_id = :space AND s.transport = 'streamable_http'
    AND (a.agent_id IS NOT NULL OR s.all_agents)"""


def _server(row: Any) -> McpServer:
    return McpServer(
        id=row.id,
        space_id=row.space_id,
        user_id=row.user_id,
        slug=row.slug,
        name=row.name,
        endpoint=row.endpoint or "",
        revision=row.revision,
        enabled=row.enabled,
        allow_all_tools=row.allow_all_tools,
        allowed_tools=tuple(str(name) for name in cast(list[Any], row.allowed_tools)),
        tools_sha256=row.tools_sha256,
    )


async def agent_servers(session: AsyncSession, space_id: str, agent_id: str) -> list[McpServer]:
    """The servers assigned to the agent and those open to all agents; an assigned server
    wins over an all-agents one with the same slug."""
    rows = (
        await session.execute(
            text(_SELECT + " ORDER BY assigned DESC, s.slug"),
            {"space": space_id, "agent": agent_id},
        )
    ).all()
    chosen: dict[str, McpServer] = {}
    for row in rows:
        chosen.setdefault(row.slug, _server(row))
    return sorted(chosen.values(), key=lambda server: server.slug)


async def agent_server(
    session: AsyncSession, space_id: str, agent_id: str, server_id: str
) -> McpServer | None:
    """The server as the agent may use it now, re-read at call time."""
    row = (
        await session.execute(
            text(_SELECT + " AND s.id = :id"),
            {"space": space_id, "agent": agent_id, "id": server_id},
        )
    ).one_or_none()
    return None if row is None else _server(row)


async def _secret(
    session: AsyncSession, box: SecretBox, server_id: str, kind: str
) -> tuple[str, dict[str, Any]] | None:
    row = (
        await session.execute(
            text("""SELECT id, ciphertext FROM ln_secrets
                WHERE kind = :kind AND name = :name AND agent_id IS NULL"""),
            {"kind": kind, "name": server_id},
        )
    ).one_or_none()
    if row is None:
        return None
    try:
        return row.id, json.loads(box.open(row.id, row.ciphertext))
    except (SecretUnreadable, ValueError):
        return None


async def server_headers(session: AsyncSession, box: SecretBox, server_id: str) -> dict[str, str]:
    found = await _secret(session, box, server_id, HEADER_KIND)
    return {} if found is None else {str(k): str(v) for k, v in found[1].items()}


async def oauth_material(
    session: AsyncSession, box: SecretBox, server_id: str
) -> dict[str, Any] | None:
    found = await _secret(session, box, server_id, OAUTH_KIND)
    return None if found is None else found[1]


async def save_server_secret(
    session: AsyncSession,
    box: SecretBox,
    *,
    server_id: str,
    space_id: str,
    owner_agent_id: str,
    kind: str,
    value: dict[str, Any],
    generation: int | None = None,
) -> bool:
    """Seal one server credential to its row. With ``generation``, write only if the stored
    material still carries it (a concurrent refresh wins; the caller rereads)."""
    row = (
        await session.execute(
            text("""SELECT id, ciphertext FROM ln_secrets WHERE kind = :kind AND name = :name
                AND agent_id IS NULL FOR UPDATE"""),
            {"kind": kind, "name": server_id},
        )
    ).one_or_none()
    if generation is not None and row is not None:
        try:
            stored: dict[str, Any] = json.loads(box.open(row.id, row.ciphertext))
        except (SecretUnreadable, ValueError):
            stored = {}
        if stored.get("generation") != generation:
            return False
    record_id = row.id if row is not None else str(uuid.uuid4())
    sealed = box.seal(record_id, json.dumps(value).encode())
    if row is not None:
        await session.execute(
            text("""UPDATE ln_secrets SET ciphertext = :sealed, cipher_version = 2,
                updated_at = now() WHERE id = :id"""),
            {"id": record_id, "sealed": sealed},
        )
    else:
        await session.execute(
            text("""INSERT INTO ln_secrets (id, owner_id, space_id, kind, name, ciphertext,
                    cipher_version, updated_at)
                SELECT :id, owner_id, :space, :kind, :name, :sealed, 2, now()
                FROM ln_agents WHERE id = :agent"""),
            {
                "id": record_id,
                "space": space_id,
                "agent": owner_agent_id,
                "kind": kind,
                "name": server_id,
                "sealed": sealed,
            },
        )
    return True


async def create_server(
    session: AsyncSession,
    *,
    space_id: str,
    user_id: str,
    agent_id: str,
    name: str,
    endpoint: str,
    header_names: list[str],
    assign_to_self: bool,
) -> tuple[str, str]:
    """A new enabled server, assigned to the agent or open to all; slug kept unique."""
    taken = set(
        (
            await session.scalars(
                text("SELECT slug FROM ln_mcp_servers WHERE space_id = :space AND user_id = :user"),
                {"space": space_id, "user": user_id},
            )
        ).all()
    )
    base = slug = slugify(name)
    count = 1
    while slug in taken:
        count += 1
        slug = f"{base}_{count}"
    server_id = str(uuid.uuid4())
    await session.execute(
        text("""INSERT INTO ln_mcp_servers (id, space_id, user_id, slug, name, transport,
                endpoint, headers, enabled, all_agents)
            VALUES (:id, :space, :user, :slug, :name, 'streamable_http', :endpoint, :headers,
                true, :all)""").bindparams(bindparam("headers", type_=JSONB)),
        {
            "id": server_id,
            "space": space_id,
            "user": user_id,
            "slug": slug,
            "name": name,
            "endpoint": endpoint,
            "headers": header_names,
            "all": not assign_to_self,
        },
    )
    if assign_to_self:
        await session.execute(
            text("""INSERT INTO ln_agent_mcp_servers (agent_id, server_id, user_id)
                VALUES (:agent, :id, :user)"""),
            {"agent": agent_id, "id": server_id, "user": user_id},
        )
    return server_id, slug


async def remove_server(session: AsyncSession, server_id: str) -> None:
    """The server, its assignments and OAuth sessions (by cascade) and its credentials."""
    await session.execute(
        text("DELETE FROM ln_secrets WHERE kind IN (:header, :oauth) AND name = :name"),
        {"header": HEADER_KIND, "oauth": OAUTH_KIND, "name": server_id},
    )
    await session.execute(text("DELETE FROM ln_mcp_servers WHERE id = :id"), {"id": server_id})


async def bump_revision(session: AsyncSession, server_id: str) -> None:
    await session.execute(
        text("UPDATE ln_mcp_servers SET revision = revision + 1 WHERE id = :id"), {"id": server_id}
    )


async def record_discovery(
    db: Database, server_id: str, *, error: str | None, tools_sha256: str | None = None
) -> int | None:
    """Store the health check; a changed tool-schema hash bumps the revision, so an approval
    given for the old tools no longer executes. Returns the current revision."""
    async with db.sessions.begin() as session:
        return await session.scalar(
            text("""UPDATE ln_mcp_servers SET health_status = :status,
                    health_checked_at = now(), health_error = :error,
                    revision = revision + CASE WHEN CAST(:hash AS text) IS NOT NULL
                        AND tools_sha256 IS NOT NULL AND tools_sha256 <> :hash THEN 1 ELSE 0 END,
                    tools_sha256 = COALESCE(CAST(:hash AS text), tools_sha256)
                WHERE id = :id RETURNING revision"""),
            {
                "id": server_id,
                "status": "error" if error else "ok",
                "error": error,
                "hash": tools_sha256,
            },
        )
