# Derived from Rakazo (Apache-2.0): packages/runtime/src/integrations/connect-app.ts
"""`connect_app` over Lonora's own integration kinds (09 §3). A pending connection is the
row the app shows as its connect card; the person finishes the flow in the app."""

import re
import uuid
from typing import Any

from lonora_contracts.agent_runtime import ConnectorTool
from sqlalchemy import text

from ..engine.tools import AgentToolResult
from ..prompts import mcp_prompt as words
from .run import ToolRun, tool_result

# The v1 integration kinds (09#6); a broker connection is never one of them (10).
CONNECTABLE_APPS = {
    "brave_search": "Brave Search",
    "economic_calendar": "Economic calendar",
    "news_feed": "News feed",
    "telegram": "Telegram",
    "telegram_account": "Telegram account",
    "webhook": "Webhook",
}
_WORDS = re.compile(r"[^a-z0-9]+")

CONNECT_APP = ConnectorTool(
    name="connect_app",
    label="connect app",
    description=words.CONNECT_APP,
    parameters={
        "type": "object",
        "properties": {
            "app": {
                "type": "string",
                "minLength": 1,
                "maxLength": 100,
                "description": words.CONNECT_APP_APP,
            }
        },
        "required": ["app"],
        "additionalProperties": False,
    },
    execution_mode="sequential",
    connector="builtin",
    category="integrations",
    consequential=False,
    mutates_money=False,
)


def _key(value: str) -> str:
    return _WORDS.sub("", value.lower())


def match_app(app: str) -> str | None:
    wanted = _key(app)
    for kind, name in CONNECTABLE_APPS.items():
        if wanted in (_key(kind), _key(name)):
            return kind
    return None


async def connect_app(run: ToolRun, args: dict[str, Any]) -> AgentToolResult:
    kind = match_app(str(args["app"]))
    if kind is None:
        return tool_result({"status": "unknown_app", "apps": list(CONNECTABLE_APPS.values())})
    async with run.db.sessions.begin() as session:
        user_id = run.user_id or await session.scalar(
            text("SELECT owner_user_id FROM ln_spaces WHERE id = :id"), {"id": run.space_id}
        )
        status = await session.scalar(
            text("""SELECT status FROM ln_connections WHERE space_id = :space AND user_id = :user
                AND connector_id = :kind ORDER BY status = 'connected' DESC LIMIT 1 FOR UPDATE"""),
            {"space": run.space_id, "user": user_id, "kind": kind},
        )
        legacy = await session.scalar(
            text("""SELECT 1 FROM ln_integrations WHERE space_id = :space
                AND payload->>'type' = :kind AND payload->>'enabled' = 'true' LIMIT 1"""),
            {"space": run.space_id, "kind": kind},
        )
        if status == "connected" or legacy:
            return tool_result({"status": "connected", "app": CONNECTABLE_APPS[kind]})
        if status != "pending":
            await session.execute(
                text("""INSERT INTO ln_connections (id, space_id, user_id, connector_id, provider,
                        display_name, status, metadata)
                    VALUES (:id, :space, :user, :kind, 'lonora', :name, 'pending',
                        jsonb_build_object('thread_id', CAST(:thread AS text)))"""),
                {
                    "id": str(uuid.uuid4()),
                    "space": run.space_id,
                    "user": user_id,
                    "kind": kind,
                    "name": CONNECTABLE_APPS[kind],
                    "thread": run.thread_id,
                },
            )
    return tool_result({"status": "pending", "app": CONNECTABLE_APPS[kind]})
