"""Signing in to an MCP server (09 §2.4): the person opens the returned URL; the provider
sends them back to the callback, whose `state` is the only key to the pending session."""

from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import PlainTextResponse
from lonora_agent.tools.mcp.oauth import CALLBACK_PATH, McpOAuthBroker
from lonora_auth.identity import OwnerIdentity
from lonora_core.user_error import LonoraError
from lonora_security.secrets import SecretBox
from sqlalchemy import text

from ..middleware.auth import require_owner, runtime

router = APIRouter(prefix="/mcp", tags=["mcp"])


def oauth_broker(request: Request) -> McpOAuthBroker:
    rt = runtime(request)
    return McpOAuthBroker(
        rt.db,
        SecretBox(rt.settings.encryption_key.get_secret_value()),
        rt.settings.allowed_origin.rstrip("/") + CALLBACK_PATH,
    )


@router.post("/servers/{server_id}/sign-in")
async def sign_in(
    server_id: str, request: Request, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    rt = runtime(request)
    async with rt.db.sessions() as session:
        member = await session.scalar(
            text("""SELECT 1 FROM ln_mcp_servers s JOIN ln_space_members m
                ON m.space_id = s.space_id WHERE s.id = :id AND m.user_id = :user"""),
            {"id": server_id, "user": owner.id},
        )
    if not member:
        raise LonoraError("mcp_server_not_found", 404)
    begun = await oauth_broker(request).begin(server_id, user_id=owner.id, agent_id=None)
    return {"url": begun.url, "expires_at": begun.expires_at.isoformat()}


@router.get("/oauth/callback", response_class=PlainTextResponse)
async def callback(request: Request, state: str, code: str) -> str:
    await oauth_broker(request).complete(state, code)
    return "Connected. You can return to Lonora."
