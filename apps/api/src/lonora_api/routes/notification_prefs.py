"""A member's push preferences in one space: finish, help and takeover (11 §8.6)."""

from fastapi import APIRouter, Depends, Query, Request
from lonora_agent.runs.thread_reads import read_preferences, write_preferences
from lonora_auth.identity import OwnerIdentity
from lonora_contracts.threads import NotificationPreferences

from ..middleware.auth import require_owner, runtime

router = APIRouter(prefix="/notifications/preferences")


@router.get("")
async def preferences(
    request: Request,
    space_id: str = Query(max_length=36),
    owner: OwnerIdentity = Depends(require_owner),
) -> NotificationPreferences:
    async with runtime(request).db.sessions() as session, session.begin():
        return await read_preferences(session, space_id, owner.id)


@router.put("")
async def update(
    request: Request,
    body: NotificationPreferences,
    space_id: str = Query(max_length=36),
    owner: OwnerIdentity = Depends(require_owner),
) -> NotificationPreferences:
    async with runtime(request).db.sessions() as session, session.begin():
        return await write_preferences(session, space_id, owner.id, body)
