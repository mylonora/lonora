"""Turn-based voice and calls (11 §12.4): one utterance in, one reply out, and the call's
ring, answer and end. There is no realtime audio and no voice session."""

import base64
import binascii
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from lonora_agent.models.billing.hold import current_billing_hold
from lonora_agent.voice.calls import (
    answer_call,
    confirm_call,
    decline_call,
    end_call_row,
    find_call,
    release_call,
)
from lonora_agent.voice.speech import SPEAK_MAX_CHARS, TRANSCRIBE_MAX_BYTES, speak, transcribe
from lonora_auth.identity import OwnerIdentity
from lonora_core.user_error import LonoraError
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..middleware.auth import require_owner, runtime

router = APIRouter()


class TranscribeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    audio_base64: str = Field(min_length=1, max_length=(TRANSCRIBE_MAX_BYTES * 4) // 3 + 4)
    mime_type: str = Field(min_length=1, max_length=80)
    language: str | None = Field(default=None, max_length=16)
    call_id: str | None = Field(default=None, max_length=64)
    duration_ms: int | None = Field(default=None, ge=0)


class SpeakBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=SPEAK_MAX_CHARS)
    voice: str | None = Field(default=None, max_length=40)
    call_id: str | None = Field(default=None, max_length=64)


class AnswerKey(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer_key: str = Field(min_length=8, max_length=64)


class CallEnd(BaseModel):
    model_config = ConfigDict(extra="forbid")
    duration_seconds: int = Field(ge=0, le=24 * 3600)


async def _space(session: AsyncSession, user_id: str, call_id: str | None) -> str:
    """The space a speech call is charged to: the call's own, else the person's own space."""
    if await current_billing_hold(session) is not None:
        raise LonoraError("billing_hold", 409)
    if call_id:
        return (await find_call(session, call_id, user_id, lock=False)).space_id
    space = await session.scalar(
        text("""SELECT id FROM ln_spaces WHERE owner_user_id = :user AND kind = 'personal'
            ORDER BY created_at LIMIT 1"""),
        {"user": user_id},
    )
    if space is None:
        raise LonoraError("space_not_found", 404)
    return str(space)


@router.post("/voice/transcribe")
async def voice_transcribe(
    request: Request, body: TranscribeBody, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    db = runtime(request).db
    async with db.sessions() as session:
        space_id = await _space(session, owner.id, body.call_id)
    try:
        audio = base64.b64decode(body.audio_base64, validate=True)
    except binascii.Error:
        raise LonoraError("voice_audio_invalid", 400) from None
    words = await transcribe(
        db,
        space_id=space_id,
        user_id=owner.id,
        audio=audio,
        mime_type=body.mime_type,
        language=body.language,
        duration_ms=body.duration_ms,
    )
    return {"text": words}


@router.post("/voice/speak")
async def voice_speak(
    request: Request, body: SpeakBody, owner: OwnerIdentity = Depends(require_owner)
) -> Response:
    db = runtime(request).db
    async with db.sessions() as session:
        space_id = await _space(session, owner.id, body.call_id)
    audio, voice = await speak(
        db, space_id=space_id, user_id=owner.id, text=body.text, voice_id=body.voice
    )
    return Response(audio, media_type="audio/mpeg", headers={"x-voice-id": voice})


@router.post("/calls/{call_id}/answer")
async def call_answer(
    request: Request, call_id: str, body: AnswerKey, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    async with runtime(request).db.sessions.begin() as session:
        return {"call": await answer_call(session, call_id, owner.id, body.answer_key)}


@router.post("/calls/{call_id}/confirm")
async def call_confirm(
    request: Request, call_id: str, body: AnswerKey, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    async with runtime(request).db.sessions.begin() as session:
        return {"call": await confirm_call(session, call_id, owner.id, body.answer_key)}


@router.post("/calls/{call_id}/release")
async def call_release(
    request: Request, call_id: str, body: AnswerKey, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    async with runtime(request).db.sessions.begin() as session:
        return {"call": await release_call(session, call_id, owner.id, body.answer_key)}


@router.post("/calls/{call_id}/decline")
async def call_decline(
    request: Request, call_id: str, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    async with runtime(request).db.sessions.begin() as session:
        return {"call": await decline_call(session, call_id, owner.id)}


@router.post("/calls/{call_id}/end")
async def call_end(
    request: Request, call_id: str, body: CallEnd, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    async with runtime(request).db.sessions.begin() as session:
        return {"call": await end_call_row(session, call_id, owner.id, body.duration_seconds)}
