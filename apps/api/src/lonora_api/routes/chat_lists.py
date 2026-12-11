from typing import Any

from fastapi import APIRouter, Depends, Request
from lonora_auth.identity import OwnerIdentity
from lonora_bus.v2_events import publish_change
from lonora_contracts.chat_lists import ChatListCreate, ChatListMembers, ChatListUpdate, ChatSection
from lonora_db.chat_lists import (
    create_chat_list,
    delete_chat_list,
    list_chat_lists,
    move_thread_to_section,
    set_members,
    update_chat_list,
)

from ..middleware.auth import require_owner, runtime

router = APIRouter(prefix="/chat-lists")


@router.get("")
async def read_lists(
    request: Request, owner: OwnerIdentity = Depends(require_owner)
) -> list[dict[str, Any]]:
    async with runtime(request).db.sessions() as session:
        return await list_chat_lists(session, owner.id)


@router.post("", status_code=201)
async def create(
    request: Request, body: ChatListCreate, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    async with runtime(request).db.sessions() as session, session.begin():
        saved = await create_chat_list(session, owner.id, body)
        await publish_change(session, [owner.id], "inbox")
        return saved


@router.put("/sections/{thread_id}")
async def move_to_section(
    request: Request,
    thread_id: str,
    body: ChatSection,
    owner: OwnerIdentity = Depends(require_owner),
) -> list[dict[str, Any]]:
    async with runtime(request).db.sessions() as session, session.begin():
        lists = await move_thread_to_section(session, owner.id, thread_id, body.list_id)
        await publish_change(session, [owner.id], "inbox")
        return lists


@router.put("/{list_id}")
async def update(
    request: Request,
    list_id: str,
    body: ChatListUpdate,
    owner: OwnerIdentity = Depends(require_owner),
) -> dict[str, Any]:
    async with runtime(request).db.sessions() as session, session.begin():
        saved = await update_chat_list(session, owner.id, list_id, body)
        await publish_change(session, [owner.id], "inbox")
        return saved


@router.delete("/{list_id}")
async def delete(
    request: Request, list_id: str, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, bool]:
    async with runtime(request).db.sessions() as session, session.begin():
        await delete_chat_list(session, owner.id, list_id)
        await publish_change(session, [owner.id], "inbox")
    return {"deleted": True}


@router.put("/{list_id}/members")
async def members(
    request: Request,
    list_id: str,
    body: ChatListMembers,
    owner: OwnerIdentity = Depends(require_owner),
) -> dict[str, Any]:
    async with runtime(request).db.sessions() as session, session.begin():
        saved = await set_members(session, owner.id, list_id, body)
        await publish_change(session, [owner.id], "inbox")
        return saved
