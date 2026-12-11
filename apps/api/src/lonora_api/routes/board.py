"""The person's board on v2 (08 §7): the app's Tasks tab reads and changes the space's tickets
with the same functions as an agent's ticket tools. Model-free, so it works during a hold;
assigning a ticket to an agent wakes it, and that run follows the hold like any other."""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request
from lonora_agent.autonomy.tickets import (
    COMMENT_MAX,
    DESCRIPTION_MAX,
    TITLE_MAX,
    Person,
    TicketError,
    comment_ticket,
    create_ticket,
    get_ticket,
    list_tickets,
    newest_outputs,
    pin_outputs,
    ticket_story,
    ticket_view,
    update_ticket,
)
from lonora_auth.identity import OwnerIdentity
from lonora_core.user_error import LonoraError
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from ..middleware.auth import require_owner, runtime

router = APIRouter()

Status = Literal["todo", "doing", "review", "blocked", "done", "closed"]
Priority = Literal["low", "normal", "high", "urgent"]


class NewTicket(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=TITLE_MAX)
    description: str = Field(default="", max_length=DESCRIPTION_MAX)
    priority: Priority | None = None
    agent_id: str | None = Field(default=None, max_length=36)
    origin_thread_id: str | None = Field(default=None, min_length=1, max_length=36)


class TicketChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=TITLE_MAX)
    description: str | None = Field(default=None, max_length=DESCRIPTION_MAX)
    status: Status | None = None
    priority: Priority | None = None
    archived: bool | None = None
    agent_id: str | None = Field(default=None, max_length=36)


class Pins(BaseModel):
    model_config = ConfigDict(extra="forbid")
    outputs: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(max_length=100)


class NewComment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    body: str = Field(min_length=1, max_length=COMMENT_MAX)


async def _person(request: Request, owner: OwnerIdentity) -> Person:
    db = runtime(request).db
    async with db.sessions() as session:
        space = await session.scalar(
            text("""SELECT id FROM ln_spaces WHERE owner_user_id = :user AND kind = 'personal'
                ORDER BY created_at LIMIT 1"""),
            {"user": owner.id},
        )
    if space is None:
        raise LonoraError("space_not_found", 404)
    return Person(db=db, space_id=str(space), user_id=owner.id)


def _refused(error: TicketError) -> LonoraError:
    return LonoraError(error.code, error.status)


@router.get("/board/tickets")
async def board(
    request: Request,
    status: Status | None = None,
    agent_id: str | None = None,
    archived: bool = False,
    cursor: str | None = None,
    owner: OwnerIdentity = Depends(require_owner),
) -> dict[str, Any]:
    person = await _person(request, owner)
    rows, next_cursor = await list_tickets(
        person, status=status, archived=archived, owner_agent_id=agent_id, cursor=cursor
    )
    newest = await newest_outputs(person, rows)
    return {
        "tickets": [
            {**ticket_view(row), "outputs": [newest[row.id]] if row.id in newest else []}
            for row in rows
        ],
        "cursor": next_cursor,
    }


@router.post("/board/tickets", status_code=201)
async def add(
    request: Request, body: NewTicket, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    person = await _person(request, owner)
    if body.origin_thread_id is not None:
        async with person.db.sessions() as session:
            thread = await session.scalar(
                text("SELECT id FROM ln_threads WHERE id = :id AND space_id = :space"),
                {"id": body.origin_thread_id, "space": person.space_id},
            )
        if thread is None:
            raise LonoraError("thread_not_found", 404)
    try:
        row = await create_ticket(
            person,
            body.title,
            description=body.description,
            priority=body.priority,
            owner_agent_id=body.agent_id,
            origin_thread_id=body.origin_thread_id,
        )
    except TicketError as error:
        raise _refused(error) from None
    return ticket_view(row)


@router.get("/board/tickets/{ref}")
async def read(
    request: Request, ref: str, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    person = await _person(request, owner)
    try:
        row, comments = await get_ticket(person, ref)
    except TicketError as error:
        raise _refused(error) from None
    outputs, timeline = await ticket_story(person, row, comments)
    return {**ticket_view(row), "comments": comments, "outputs": outputs, "timeline": timeline}


@router.patch("/board/tickets/{ref}")
async def change(
    request: Request, ref: str, body: TicketChange, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    changes = body.model_dump(exclude_none=True)
    if "agent_id" in changes:
        changes["owner_agent_id"] = changes.pop("agent_id")
    try:
        row = await update_ticket(await _person(request, owner), ref, changes)
    except TicketError as error:
        raise _refused(error) from None
    return ticket_view(row)


@router.put("/board/tickets/{ref}/pins")
async def pins(
    request: Request, ref: str, body: Pins, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    try:
        row = await pin_outputs(await _person(request, owner), ref, body.outputs)
    except TicketError as error:
        raise _refused(error) from None
    return ticket_view(row)


@router.post("/board/tickets/{ref}/comments", status_code=201)
async def comment(
    request: Request, ref: str, body: NewComment, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    try:
        comment_id, _ = await comment_ticket(await _person(request, owner), ref, body.body)
    except TicketError as error:
        raise _refused(error) from None
    return {"id": comment_id}
