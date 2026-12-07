# Derived from Rakazo (Apache-2.0): packages/core/src/calls/call-session.ts
"""A call's state lives in its `call_request` block (11 §12.4): ringing, answered, declined or
missed. Every change rewrites the block and appends `thread.message.updated`."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, cast

from lonora_bus.event_store import append_event
from lonora_core.user_error import LonoraError
from lonora_db.client import Database
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

CALL_RING_SECONDS = 45
CALL_COOLDOWN_SECONDS = 120
CALL_FAREWELL_TIMEOUT_SECONDS = 20
CALL_MISSED_JOB = "call_missed"
_CALL_NONCE = re.compile(r"^call:([0-9a-fA-F-]{8,64}):")


def call_id_of(client_nonce: str | None) -> str | None:
    """The call a spoken message belongs to: its nonce is `call:<callId>:<uuid>`."""
    match = _CALL_NONCE.match(client_nonce or "")
    return match.group(1) if match else None


def request_nonce(call_id: str) -> str:
    return f"call:{call_id}:request"


@dataclass(frozen=True, slots=True)
class CallRequest:
    message_id: str
    thread_id: str
    agent_id: str
    space_id: str
    blocks: list[dict[str, Any]]

    @property
    def block(self) -> dict[str, Any]:
        return next(block for block in self.blocks if block.get("kind") == "call_request")


async def find_call(
    session: AsyncSession, call_id: str, user_id: str | None, *, lock: bool = True
) -> CallRequest:
    """The call's request message, in a thread the user may read; locked for the change."""
    row = (
        await session.execute(
            text(f"""SELECT m.id, m.thread_id, m.agent_id, m.space_id, m.blocks
                FROM ln_messages m JOIN ln_threads t ON t.id = m.thread_id
                WHERE m.client_nonce = :nonce
                  AND (CAST(:user AS text) IS NULL OR EXISTS (
                      SELECT 1 FROM ln_space_members s
                      WHERE s.space_id = t.space_id AND s.user_id = :user))
                {"FOR UPDATE OF m" if lock else ""}"""),
            {"nonce": request_nonce(call_id), "user": user_id},
        )
    ).one_or_none()
    if row is None:
        raise LonoraError("call_not_found", 404)
    return CallRequest(
        row.id, row.thread_id, row.agent_id, row.space_id, cast(list[dict[str, Any]], row.blocks)
    )


async def _write(session: AsyncSession, call: CallRequest, **changes: Any) -> dict[str, Any]:
    blocks = [
        {**block, **changes} if block.get("kind") == "call_request" else block
        for block in call.blocks
    ]
    await session.execute(
        text("UPDATE ln_messages SET blocks = :blocks WHERE id = :id").bindparams(
            bindparam("blocks", type_=JSONB)
        ),
        {"blocks": blocks, "id": call.message_id},
    )
    await append_event(
        session,
        thread_id=call.thread_id,
        agent_id=call.agent_id,
        kind="thread.message.updated",
        payload={"message_id": call.message_id, "blocks": blocks},
    )
    return next(block for block in blocks if block.get("kind") == "call_request")


def _expired(block: dict[str, Any], now: datetime) -> bool:
    return datetime.fromisoformat(str(block["expires_at"]).replace("Z", "+00:00")) <= now


async def answer_call(
    session: AsyncSession, call_id: str, user_id: str, answer_key: str
) -> dict[str, Any]:
    """The first device to answer holds the call; the same key answering again is a no-op."""
    call = await find_call(session, call_id, user_id)
    block = call.block
    if block["status"] == "answered":
        if block.get("answer_key") == answer_key:
            return block
        raise LonoraError("call_answered_elsewhere", 409)
    if block["status"] != "ringing" or _expired(block, datetime.now(UTC)):
        raise LonoraError("call_not_ringing", 409)
    return await _write(session, call, status="answered", answer_key=answer_key)


async def confirm_call(
    session: AsyncSession, call_id: str, user_id: str, answer_key: str
) -> dict[str, Any]:
    call = await find_call(session, call_id, user_id)
    block = call.block
    if block["status"] != "answered" or block.get("answer_key") != answer_key:
        raise LonoraError("call_answered_elsewhere", 409)
    if block.get("answer_confirmed"):
        return block
    return await _write(session, call, answer_confirmed=True)


async def release_call(
    session: AsyncSession, call_id: str, user_id: str, answer_key: str
) -> dict[str, Any]:
    """A device that answered but could not start gives the call back while it still rings."""
    call = await find_call(session, call_id, user_id)
    block = call.block
    if (
        block["status"] != "answered"
        or block.get("answer_key") != answer_key
        or block.get("answer_confirmed")
    ):
        return block
    if _expired(block, datetime.now(UTC)):
        return await _write(session, call, status="missed", answer_key=None)
    return await _write(session, call, status="ringing", answer_key=None)


async def decline_call(session: AsyncSession, call_id: str, user_id: str) -> dict[str, Any]:
    call = await find_call(session, call_id, user_id)
    if call.block["status"] != "ringing":
        return call.block
    return await _write(session, call, status="declined")


async def end_call_row(
    session: AsyncSession, call_id: str, user_id: str, duration_seconds: int
) -> dict[str, Any]:
    call = await find_call(session, call_id, user_id)
    if call.block["status"] != "answered":
        return call.block
    return await _write(session, call, duration_seconds=max(0, duration_seconds))


async def mark_missed(session: AsyncSession, call_id: str) -> None:
    """The ring timer: a call nobody answered by its end is missed."""
    try:
        call = await find_call(session, call_id, None)
    except LonoraError:
        return
    if call.block["status"] == "ringing" and _expired(call.block, datetime.now(UTC)):
        await _write(session, call, status="missed")


async def call_missed_job(db: Database, payload: Mapping[str, Any]) -> None:
    async with db.sessions.begin() as session:
        await mark_missed(session, str(payload["call_id"]))
