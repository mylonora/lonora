import hashlib
import json
import logging
from time import perf_counter
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from lonora_agent.agents.groups import admit_group_message, group_members
from lonora_agent.models.billing.hold import HoldState, current_billing_hold
from lonora_agent.notifications.billing_notice import post_billing_notice
from lonora_agent.runs.service import start_after_commit
from lonora_agent.runs.steering import admit_message
from lonora_auth.identity import OwnerIdentity
from lonora_contracts.domain import MessageCreate
from lonora_db.genui_submit import decorate, expire_submits, unlock_card
from lonora_db.messages import history, history_around, messages_data, send_message
from lonora_db.reactions import owner_reaction
from lonora_db.thread_prefs import consumed, consumed_seq, hidden_floor, steered_message_ids
from lonora_db.transactions import owned_thread
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..middleware.auth import require_owner, runtime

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
) -> list[dict[str, Any]]:
    """The owner's view of the history: nothing before the «مسح» cursor; ``around`` centres
    the page on one message (a search hit); owner messages carry ``consumed``."""
    async with runtime(request).db.sessions() as session, session.begin():
        floor = await hidden_floor(session, owner.id, thread_id)
        # Rule L, settled lazily on read: a submission not started in 30 minutes expires.
        await owned_thread(session, owner.id, thread_id)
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


async def _admit_v2(
    session: AsyncSession,
    owner_id: str,
    thread_id: str,
    result: dict[str, Any],
    hold: HoldState | None,
) -> list[str]:
    """Start the thread agent's run, or the group members' runs, for a v2 message; during a
    billing hold the message is stored with a notice instead (07 §4.11.3, 08 §13.4)."""
    message = result["message"]
    # The message was written by the shared store; give it its v2 author, space and blocks.
    thread = (
        await session.execute(
            text("""UPDATE ln_messages m SET space_id = t.space_id, author_kind = 'user',
                    author_user_id = :owner, blocks = CAST(:blocks AS jsonb)
                FROM ln_threads t WHERE m.id = :id AND t.id = m.thread_id
                RETURNING t.agent_id, t.kind, t.group_id"""),
            {
                "id": message["id"],
                "owner": owner_id,
                "blocks": json.dumps([{"kind": "text", "text": message["content"]}]),
            },
        )
    ).one()
    agent_id = thread.agent_id
    if agent_id is None and thread.kind == "group" and thread.group_id is not None:
        members = await group_members(session, thread.group_id)
        agent_id = members[0].id if members and hold is not None else None
        if hold is None:
            runs = await admit_group_message(
                session,
                thread_id=thread_id,
                user_id=owner_id,
                message_id=message["id"],
                content=message["content"],
            )
            return await _record_runs(session, result, [run.id for run in runs])
    if agent_id is None:
        return []
    if hold is not None:
        await post_billing_notice(
            session,
            thread_id=thread_id,
            agent_id=agent_id,
            reason=hold.reason,
            stopped="message",
            run_id=None,
            hold_since=hold.since,
        )
        return []
    run = await admit_message(
        session,
        thread_id=thread_id,
        agent_id=agent_id,
        user_id=owner_id,
        message_id=message["id"],
        prompt=message["content"],
    )
    return await _record_runs(session, result, [] if run is None else [run.id])


async def _record_runs(
    session: AsyncSession, result: dict[str, Any], run_ids: list[str]
) -> list[str]:
    if not run_ids:
        return []
    result["run_ids"] = run_ids
    await session.execute(
        text("UPDATE ln_effect_receipts SET result = CAST(:result AS json) WHERE key = :key"),
        {"key": "message:" + result["message"]["id"], "result": json.dumps({"run_ids": run_ids})},
    )
    return run_ids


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
                started_runs = await _admit_v2(session, owner.id, thread_id, result, hold)
            if hold is not None:
                result["billing_hold"] = hold.reason
        for run_id in started_runs:
            await start_after_commit(session, run_id)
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
