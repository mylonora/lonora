from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from lonora_agent.notifications.system_asks import answer_settle_ask
from lonora_agent.runs.pause import answer_run, answer_secret, refused_on_hold
from lonora_agent.runs.service import start_after_commit
from lonora_agent.runs.thread_reads import (
    inbox_state,
    mark_thread_read,
    mark_thread_unread,
    retry_thread_run,
    snooze_thread,
    stop_thread,
    thread_snapshot,
)
from lonora_auth.identity import OwnerIdentity
from lonora_bus.v2_events import publish_change, thread_events
from lonora_contracts.domain import ThreadCreate, ThreadOptions
from lonora_contracts.runs import AskAnswer, AskSecretValue
from lonora_contracts.thread_prefs import (
    ReadCursor,
    ThreadPrefsBulkUpdate,
    ThreadPrefsUpdate,
    ThreadSettings,
)
from lonora_contracts.threads import RunRef, Snooze
from lonora_core.user_error import LonoraError
from lonora_db.authority_lock import authority_lock
from lonora_db.inbox import inbox_projection
from lonora_db.management_task import ensure_management_task
from lonora_db.obligations import prepare_delete
from lonora_db.schema import AgentRow
from lonora_db.thread_prefs import (
    clear_history,
    hidden_floor,
    mark_read,
    read_all,
    set_thread_settings,
    thread_settings,
    update_prefs,
    update_prefs_bulk,
)
from lonora_db.threads import (
    create_thread,
    list_threads,
    return_questions,
    set_thread_options,
    thread_data,
)
from lonora_db.transactions import owned_thread
from lonora_security.envelope import RecordCipher
from lonora_security.secrets import SecretBox

from ..middleware.auth import require_owner, runtime
from ..protocol import protocol_2

router = APIRouter(prefix="/threads")

# Fixed paths first: FastAPI matches routes in declaration order.


@router.get("/inbox")
async def inbox(
    request: Request, owner: OwnerIdentity = Depends(require_owner)
) -> list[dict[str, Any]]:
    async with runtime(request).db.sessions() as session:
        items = await inbox_projection(session, owner.id)
        if protocol_2(request):
            state = await inbox_state(session, owner.id, [item["thread_id"] for item in items])
            items = [{**item, **state.get(item["thread_id"], {})} for item in items]
        return items


@router.post("/read-all")
async def read_every_thread(
    request: Request, owner: OwnerIdentity = Depends(require_owner)
) -> list[dict[str, Any]]:
    async with runtime(request).db.sessions() as session, session.begin():
        return await read_all(session, owner.id)


@router.post("/prefs")
async def update_many_prefs(
    request: Request, body: ThreadPrefsBulkUpdate, owner: OwnerIdentity = Depends(require_owner)
) -> list[dict[str, Any]]:
    async with runtime(request).db.sessions() as session, session.begin():
        return await update_prefs_bulk(session, owner.id, body)


@router.get("/settings")
async def read_settings(
    request: Request, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    async with runtime(request).db.sessions() as session:
        return (await thread_settings(session, owner.id)).model_dump()


@router.put("/settings")
async def write_settings(
    request: Request, body: ThreadSettings, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    async with runtime(request).db.sessions() as session, session.begin():
        return (await set_thread_settings(session, owner.id, body)).model_dump()


@router.get("")
async def threads(
    request: Request, agent_id: str | None = None, owner: OwnerIdentity = Depends(require_owner)
) -> list[dict[str, Any]]:
    async with runtime(request).db.sessions() as session:
        return [thread_data(row) for row in await list_threads(session, owner.id, agent_id)]


@router.post("", status_code=201)
async def create(
    request: Request, body: ThreadCreate, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    async with runtime(request).db.sessions() as session, session.begin():
        return thread_data(await create_thread(session, owner.id, body))


@router.get("/{thread_id}")
async def thread(
    request: Request, thread_id: str, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    async with runtime(request).db.sessions() as session:
        data = thread_data(thread := await owned_thread(session, owner.id, thread_id))
        if not protocol_2(request):
            return data
        floor = await hidden_floor(session, owner.id, thread.id)
        return {"thread": data, **await thread_snapshot(session, owner.id, thread.id, floor=floor)}


@router.get("/{thread_id}/events")
async def events(
    request: Request,
    thread_id: str,
    after: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=200),
    owner: OwnerIdentity = Depends(require_owner),
) -> dict[str, Any]:
    async with runtime(request).db.sessions() as session:
        await owned_thread(session, owner.id, thread_id)
        return await thread_events(session, owner.id, thread_id, after, limit)


@router.delete("/{thread_id}")
async def delete(
    request: Request, thread_id: str, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, bool]:
    async with runtime(request).db.sessions() as session, session.begin():
        candidate = await owned_thread(session, owner.id, thread_id)
        if candidate.agent_id:
            # Grants signed here are revoked: take the agent's authority lock before the
            # thread lock, in the same order as deleting the agent.
            await authority_lock(session, candidate.agent_id)
        thread = await owned_thread(session, owner.id, thread_id, lock=True)
        # Refused while a trade from this conversation is uncertain; otherwise its
        # grants and Super Bot requests are settled, and the records survive.
        handover = await prepare_delete(session, owner.id, thread_id=thread_id)
        await return_questions(session, thread_id)
        await session.delete(thread)
        # A Full agent whose grant was revoked here gets its own continuous task (4.5)
        # once the conversation is gone: it reports to the agent's oldest remaining
        # direct conversation, or a new one when none is left.
        await session.flush()
        for agent_id in handover:
            await ensure_management_task(session, owner.id, agent_id)
    return {"deleted": True}


@router.post("/{thread_id}/answer")
async def answer_ask(
    thread_id: str, body: AskAnswer, request: Request, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, str]:
    """Answer a v2 run's pending ask; approval cards take `allow`, `always` or `deny`. An answer
    with no run is the owner's answer on a Settle ask (11 §6.5): an attestation, no run resumes."""
    rt = runtime(request)
    if rt.settings.engine != "v2":
        raise LonoraError("run_not_found", 404)
    if body.run_id is None:
        async with rt.db.sessions() as session, session.begin():
            await owned_thread(session, owner.id, thread_id)
            await answer_settle_ask(
                session,
                user_id=owner.id,
                thread_id=thread_id,
                message_id=body.message_id,
                answer=body.answer,
            )
        return {}
    cipher = RecordCipher(rt.settings.encryption_key.get_secret_value())
    async with rt.db.sessions() as session:
        async with session.begin():
            refused = await refused_on_hold(
                session,
                thread_id=thread_id,
                run_id=body.run_id,
                message_id=body.message_id,
                user_id=owner.id,
                answer=body.answer,
            )
        if refused:
            raise LonoraError("billing_hold", 409)
        async with session.begin():
            run_id = await answer_run(
                session,
                thread_id=thread_id,
                run_id=body.run_id,
                message_id=body.message_id,
                user_id=owner.id,
                answer=body.answer,
                cipher=cipher,
            )
        await start_after_commit(session, run_id)
    return {"run_id": run_id}


@router.post("/{thread_id}/retry", status_code=202)
async def retry(
    thread_id: str, body: RunRef, request: Request, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, str]:
    """Retry a failed reply that no tool had touched (03 §7.15)."""
    async with runtime(request).db.sessions() as session:
        async with session.begin():
            await owned_thread(session, owner.id, thread_id)
            run_id = await retry_thread_run(session, thread_id, body.run_id)
        await start_after_commit(session, run_id)
    return {"run_id": run_id}


@router.post("/{thread_id}/secret")
async def answer_secret_ask(
    thread_id: str,
    body: AskSecretValue,
    request: Request,
    owner: OwnerIdentity = Depends(require_owner),
) -> dict[str, str]:
    """Save the value typed into a run's `request_secret` ask and resume the run."""
    rt = runtime(request)
    if rt.settings.engine != "v2":
        raise LonoraError("run_not_found", 404)
    key = rt.settings.encryption_key.get_secret_value()
    async with rt.db.sessions() as session:
        async with session.begin():
            refused = await refused_on_hold(
                session,
                thread_id=thread_id,
                run_id=body.run_id,
                message_id=body.message_id,
                user_id=owner.id,
                answer="secret",
            )
        if refused:
            raise LonoraError("billing_hold", 409)
        async with session.begin():
            run_id = await answer_secret(
                session,
                thread_id=thread_id,
                run_id=body.run_id,
                message_id=body.message_id,
                user_id=owner.id,
                value=body.value.get_secret_value(),
                cipher=RecordCipher(key),
                box=SecretBox(key),
            )
        await start_after_commit(session, run_id)
    return {"run_id": run_id}


@router.put("/{thread_id}/options")
async def options(
    request: Request,
    thread_id: str,
    body: ThreadOptions,
    owner: OwnerIdentity = Depends(require_owner),
) -> dict[str, Any]:
    """Per-chat options (Q33): ``web_search`` makes the agent gather sources first."""
    async with runtime(request).db.sessions() as session, session.begin():
        return thread_data(await set_thread_options(session, owner.id, thread_id, body))


@router.post("/{thread_id}/read")
async def read(
    request: Request,
    thread_id: str,
    body: ReadCursor,
    owner: OwnerIdentity = Depends(require_owner),
) -> dict[str, Any]:
    async with runtime(request).db.sessions() as session, session.begin():
        marked = await mark_read(session, owner.id, thread_id, body.seq)
        await mark_thread_read(session, thread_id, owner.id, body.seq)
        return marked


@router.post("/{thread_id}/unread")
async def unread(
    request: Request, thread_id: str, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, bool]:
    async with runtime(request).db.sessions() as session, session.begin():
        await owned_thread(session, owner.id, thread_id)
        await mark_thread_unread(session, thread_id, owner.id)
    return {"ok": True}


@router.post("/{thread_id}/snooze")
async def snooze(
    request: Request,
    thread_id: str,
    body: Snooze,
    owner: OwnerIdentity = Depends(require_owner),
) -> dict[str, bool]:
    """Holds completion pushes until ``until`` (null clears it); questions still come."""
    async with runtime(request).db.sessions() as session, session.begin():
        thread = await owned_thread(session, owner.id, thread_id)
        if body.until is not None and thread.group_id is None and thread.agent_id is not None:
            agent = await session.get(AgentRow, thread.agent_id)
            if agent is not None and agent.role == "personal":
                raise LonoraError("personal_thread_snooze", 409)
        await snooze_thread(session, thread_id, owner.id, body.until)
        await publish_change(session, [owner.id], "inbox")
    return {"ok": True}


@router.post("/{thread_id}/stop")
async def stop(
    request: Request, thread_id: str, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    """Stop the agent's work in this chat: every unfinished run and its helpers."""
    async with runtime(request).db.sessions() as session, session.begin():
        await owned_thread(session, owner.id, thread_id)
        stopped = await stop_thread(session, thread_id)
    return {"ok": True, "run_ids": stopped}


@router.patch("/{thread_id}/prefs")
async def prefs(
    request: Request,
    thread_id: str,
    body: ThreadPrefsUpdate,
    owner: OwnerIdentity = Depends(require_owner),
) -> dict[str, Any]:
    async with runtime(request).db.sessions() as session, session.begin():
        return await update_prefs(session, owner.id, thread_id, body)


@router.post("/{thread_id}/clear")
async def clear(
    request: Request, thread_id: str, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    """«مسح»: hide the history for the owner; the thread, grants, journal and agent stay."""
    async with runtime(request).db.sessions() as session, session.begin():
        return await clear_history(session, owner.id, thread_id)
