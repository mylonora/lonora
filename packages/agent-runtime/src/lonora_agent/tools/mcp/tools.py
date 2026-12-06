# Derived from Rakazo (Apache-2.0): packages/adapters/src/tools/builtin-conversation.tool-definition.ts
"""`add_mcp_server` and `remove_mcp_server` (09 §2.4). Both wait for the person's approval;
a credential is named by a saved secret, never written into the call."""

from collections.abc import Awaitable, Callable
from typing import Any

from lonora_contracts.agent_runtime import ConnectorTool
from lonora_core.user_error import LonoraError
from lonora_security.secrets import SecretBox, SecretUnreadable
from sqlalchemy import text

from ...engine.tools import AgentToolResult
from ...prompts import mcp_prompt as words
from ..run import ToolRun, tool_error, tool_result
from ..secrets import agent_secrets
from . import servers
from .transport import check_endpoint

Handler = Callable[[ToolRun, dict[str, Any]], Awaitable[AgentToolResult]]
HEADER_NAME = r"^[A-Za-z0-9-]{1,64}$"


def _tool(name: str, description: str, parameters: dict[str, Any]) -> ConnectorTool:
    return ConnectorTool(
        name=name,
        label=name.replace("_", " "),
        description=description,
        parameters=parameters,
        execution_mode="sequential",
        connector="builtin",
        category="integrations",
        consequential=True,
        mutates_money=False,
    )


ADD_MCP_SERVER = _tool(
    "add_mcp_server",
    words.ADD_MCP_SERVER,
    {
        "type": "object",
        "properties": {
            "name": {
                "type": "string",
                "minLength": 1,
                "maxLength": 80,
                "description": words.ADD_MCP_SERVER_NAME,
            },
            "transport": {
                "type": "string",
                "enum": ["streamable_http"],
                "description": words.ADD_MCP_SERVER_TRANSPORT,
            },
            "endpoint": {
                "type": "string",
                "maxLength": 2048,
                "description": words.ADD_MCP_SERVER_ENDPOINT,
            },
            "headers": {
                "type": "object",
                "propertyNames": {"pattern": HEADER_NAME},
                "additionalProperties": {"type": "string", "maxLength": 1024},
                "maxProperties": 10,
                "description": words.ADD_MCP_SERVER_HEADERS,
            },
            "secret": {
                "type": "object",
                "properties": {
                    "header": {"type": "string", "pattern": HEADER_NAME},
                    "name": {"type": "string", "maxLength": 64},
                },
                "required": ["header", "name"],
                "additionalProperties": False,
                "description": words.ADD_MCP_SERVER_SECRET,
            },
            "assign_to_self": {"type": "boolean", "description": words.ADD_MCP_SERVER_ASSIGN},
        },
        "required": ["name", "endpoint"],
        "additionalProperties": False,
    },
)
REMOVE_MCP_SERVER = _tool(
    "remove_mcp_server",
    words.REMOVE_MCP_SERVER,
    {
        "type": "object",
        "properties": {
            "name": {"type": "string", "maxLength": 80, "description": words.REMOVE_MCP_SERVER_NAME}
        },
        "required": ["name"],
        "additionalProperties": False,
    },
)


def mcp_server_handlers(box: SecretBox) -> dict[str, Handler]:
    async def add_mcp_server(run: ToolRun, args: dict[str, Any]) -> AgentToolResult:
        try:
            endpoint = check_endpoint(str(args["endpoint"]))
        except LonoraError as error:
            return tool_error(error.code)
        values = {str(k): str(v) for k, v in dict(args.get("headers") or {}).items()}
        async with run.db.sessions.begin() as session:
            existing = await session.scalar(
                text("SELECT slug FROM ln_mcp_servers WHERE space_id = :space AND endpoint = :e"),
                {"space": run.space_id, "e": endpoint},
            )
            if existing:
                return tool_error(words.SERVER_EXISTS.format(slug=existing))
            secret = args.get("secret")
            if secret:
                saved = {
                    item.name: item
                    for item in await agent_secrets(session, run.space_id, run.agent_id)
                }.get(str(secret["name"]))
                if saved is None:
                    return tool_error(words.SECRET_UNKNOWN.format(name=secret["name"]))
                try:
                    value = box.open(saved.id, saved.sealed).decode()
                except SecretUnreadable:
                    return tool_error(words.SECRET_UNKNOWN.format(name=secret["name"]))
                header = str(secret["header"])
                values[header] = f"Bearer {value}" if header.lower() == "authorization" else value
            user_id = run.user_id or await session.scalar(
                text("SELECT owner_user_id FROM ln_spaces WHERE id = :id"), {"id": run.space_id}
            )
            server_id, slug = await servers.create_server(
                session,
                space_id=run.space_id,
                user_id=str(user_id),
                agent_id=run.agent_id,
                name=str(args["name"]),
                endpoint=endpoint,
                header_names=sorted(values),
                assign_to_self=bool(args.get("assign_to_self", True)),
            )
            if values:
                await servers.save_server_secret(
                    session,
                    box,
                    server_id=server_id,
                    space_id=run.space_id,
                    owner_agent_id=run.agent_id,
                    kind=servers.HEADER_KIND,
                    value=values,
                )
        return tool_result(
            {"result": words.SERVER_ADDED.format(name=args["name"], slug=slug), "slug": slug}
        )

    async def remove_mcp_server(run: ToolRun, args: dict[str, Any]) -> AgentToolResult:
        name = str(args["name"])
        async with run.db.sessions.begin() as session:
            row = (
                await session.execute(
                    text("""SELECT s.id, s.name FROM ln_mcp_servers s
                        LEFT JOIN ln_agent_mcp_servers a
                            ON a.server_id = s.id AND a.agent_id = :agent
                        WHERE s.space_id = :space AND (a.agent_id IS NOT NULL OR s.all_agents)
                        AND (lower(s.name) = lower(:name) OR s.slug = :name)
                        ORDER BY a.agent_id IS NULL LIMIT 1"""),
                    {"space": run.space_id, "agent": run.agent_id, "name": name},
                )
            ).one_or_none()
            if row is None:
                return tool_error(words.SERVER_UNKNOWN.format(name=name))
            await servers.remove_server(session, row.id)
        return tool_result({"result": words.SERVER_REMOVED.format(name=row.name)})

    return {"add_mcp_server": add_mcp_server, "remove_mcp_server": remove_mcp_server}
