import hashlib
import logging
from time import perf_counter
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from lonora_agent.models.billing.hold import current_billing_hold
from lonora_agent.runs.service import start_after_commit
from lonora_agent.runs.thread_reads import legacy_projection, message_page
from lonora_agent.voice.calls import call_id_of
from lonora_auth.identity import OwnerIdentity
from lonora_bus.v2_events import current_v2_cursor
from lonora_contracts.domain import MessageCreate
from lonora_contracts.threads import FollowUp
from lonora_db.genui_submit import decorate, expire_submits, unlock_card
from lonora_db.messages import history, history_around, messages_data, send_message
from lonora_db.reactions import owner_reaction
from lonora_db.thread_prefs import consumed, consumed_seq, hidden_floor, steered_message_ids
from lonora_db.transactions import owned_thread

from ..middleware.auth import require_owner, runtime
from ..protocol import protocol_2
from ..v2_admission import admit_v2

router = APIRouter()
log = logging.getLogger("lonora.chat")


@router.get("/threads/{thread_id}/messages")
async def messages(
    request: Request,
    thread_id: str,
    limit: int = Query(default=100, ge=1, le=200),
    before: int | None = None,
    around: int | None = Query(default=None, ge=1),
    owner: OwnerIdentity = Depends(require_owner),
) -> Any:
    """The owner's view of the history: nothing before the «مسح» cursor; ``around`` centres
    the page on one message (a search hit); owner messages carry ``consumed``. A protocol 2
    client reads ``{messages, older_seq}`` with blocks (11 §10.1)."""
    async with runtime(request).db.sessions() as session, session.begin():
        floor = await hidden_floor(session, owner.id, thread_id)
        await owned_thread(session, owner.id, thread_id)
        if protocol_2(request):
            page = await message_page(
                session, thread_id, floor=floor, limit=limit, before=before, around=around
            )
            return page.model_dump(mode="json")
        # Rule L, settled lazily on read: a submission not started in 30 minutes expires.
        await expire_submits(session, thread_id)
        rows = (
            await history_around(session, owner.id, thread_id, around, limit, floor=floor)
            if around is not None
            else await history(session, owner.id, thread_id, limit, before, floor=floor)
        )
        items = await messages_data(session, rows)
        await decorate(session, thread_id, list(rows), items)
        started = await consumed_seq(session, thread_id)
        steered = await steered_message_ids(
            session, [item["id"] for item in items if item["role"] == "user"]
        )
        for item in items:
            item["consumed"] = consumed(item, started, steered)
        if runtime(request).settings.engine == "v2":
            await legacy_projection(session, items)
        return items


@router.post("/threads/{thread_id}/messages/{message_id}/ui-state/{part}/unlock")
async def unlock(
    request: Request,
    thread_id: str,
    message_id: str,
    part: int,
    owner: OwnerIdentity = Depends(require_owner),
) -> dict[str, Any]:
    """«تعديل»: unlock a sent card; a submission whose Run has not started is cancelled in
    the same transaction and marked superseded (docs/genui.md §7, rule N; Q21)."""
    async with runtime(request).db.sessions() as session, session.begin():
        thread = await owned_thread(session, owner.id, thread_id, lock=True)
        return await unlock_card(session, owner.id, thread, message_id, part)


@router.put("/threads/{thread_id}/messages/{message_id}/reactions/{emoji}")
async def react(
    request: Request,
    thread_id: str,
    message_id: str,
    emoji: str,
    owner: OwnerIdentity = Depends(require_owner),
) -> dict[str, Any]:
    """The owner's one quick reaction (Q26, Q28); it replaces a previous one."""
    async with runtime(request).db.sessions() as session, session.begin():
        return await owner_reaction(session, owner.id, thread_id, message_id, emoji)


@router.delete("/threads/{thread_id}/messages/{message_id}/reactions")
async def unreact(
    request: Request,
    thread_id: str,
    message_id: str,
    owner: OwnerIdentity = Depends(require_owner),
) -> dict[str, Any]:
    async with runtime(request).db.sessions() as session, session.begin():
        return await owner_reaction(session, owner.id, thread_id, message_id, None)


@router.post("/threads/{thread_id}/follow-up", status_code=202)
async def follow_up(
    request: Request,
    thread_id: str,
    body: FollowUp,
    owner: OwnerIdentity = Depends(require_owner),
) -> dict[str, Any]:
    """Words for the agent at work: they steer its running run, else start one (03)."""
    message = MessageCreate(content=body.text, client_nonce=body.client_nonce)
    return await send(request, thread_id, message, owner)


@router.post("/threads/{thread_id}/messages", status_code=202)
async def send(
    request: Request,
    thread_id: str,
    body: MessageCreate,
    owner: OwnerIdentity = Depends(require_owner),
) -> dict[str, Any]:
    started = perf_counter()
    rt = runtime(request)
    v2 = rt.settings.engine == "v2"
    started_runs: list[str] = []
    async with rt.db.sessions() as session:
        async with session.begin():
            hold = await current_billing_hold(session) if v2 else None
            result = await send_message(session, owner.id, thread_id, body, admit=not v2)
            if v2 and not result["deduplicated"]:
                # A spoken turn keeps its call nonce, so the run knows it is on a call (11 §12.4).
                spoken = body.client_nonce if call_id_of(body.client_nonce) else None
                started_runs = await admit_v2(
                    session, owner.id, thread_id, result, hold, run_nonce=spoken
                )
            if hold is not None:
                result["billing_hold"] = hold.reason
        for run_id in started_runs:
            await start_after_commit(session, run_id)
        if protocol_2(request):
            # Read after the commit, so the cursor covers the message's own events.
            cursor = await current_v2_cursor(session, owner.id)
            result |= {
                "message_id": result["message"]["id"],
                "run_id": next(iter(result["run_ids"]), None),
                "seq": result["message"]["seq"],
                "cursor": cursor,
            }
    duration = round((perf_counter() - started) * 1000, 2)
    request.state.message_db_ms = duration
    # Correlate admission with the existing request/run IDs; user-controlled
    # text, credentials and the raw arbitrary nonce never enter diagnostics.
    nonce = hashlib.sha256(body.client_nonce.encode()).hexdigest()[:16]
    log.info(
        "message_ack message_id=%s nonce_hash=%s runs=%s duplicate=%s db_ms=%.2f",
        result["message"]["id"],
        nonce,
        ",".join(result["run_ids"]),
        result["deduplicated"],
        duration,
    )
    return result
