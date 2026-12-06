"""Endpoints the v2 server no longer serves (11 §10.2): 410 ``endpoint_retired``. The two
home-screen reads of the shipped app answer an empty list so it still loads (11 §10.3).

compat-shim(after v0.3.0): the next release deletes this table, and the paths then 404.
"""

from typing import Any

from fastapi import APIRouter
from lonora_core.user_error import LonoraError

router = APIRouter()

METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE"]
RETIRED = (
    "/owner-actions",
    "/owner-actions/{rest:path}",
    "/providers/openai_chatgpt/sign-out",
    "/trading/approvals",
    "/trading/approvals/{rest:path}",
    "/attention",
    "/attention/{rest:path}",
    "/app-opens",
    "/app-opens/{rest:path}",
    "/threads/{thread_id}/messages/{message_id}/ui-state/{part}/unlock",
    "/runs/{run_id}/resume",
    "/events/stream",
    "/voice/sessions",
    "/voice/sessions/{rest:path}",
    "/voice/cancel-initialization",
    "/voice/status",
    "/voice/incoming",
    "/voice/incoming/{rest:path}",
    "/agents/notifications",
    "/agents/{agent_id}/notifications",
    "/chat-lists",
    "/chat-lists/{rest:path}",
    "/agent-goals",
    "/agent-goals/{rest:path}",
    "/tasks",
    "/tasks/{rest:path}",
    "/watches",
    "/watches/{rest:path}",
    "/agents/{agent_id}/account-authorities",
    "/agents/{agent_id}/account-authorities/{rest:path}",
    "/account-authorities/{rest:path}",
)


@router.get("/attention")
@router.get("/owner-actions")
async def nothing_waiting() -> list[Any]:
    return []


async def retired() -> None:
    raise LonoraError("endpoint_retired", 410)


for path in RETIRED:
    router.add_api_route(path, retired, methods=METHODS, include_in_schema=False)
