"""Turn-based speech for calls: transcribe one utterance, speak one reply (11 §12.4).

Both are model calls charged to the prepaid balance at the admin panel's voice rates
(07 §4.14): the price is reserved before the provider call and settled after it. During a
billing hold, or when the reservation is refused, nothing reaches the provider.
"""

import io
import os
import wave
from collections.abc import Callable
from typing import Protocol

from lonora_adapters.voice.stt import OpenAISpeechToText
from lonora_adapters.voice.tts import OpenAITextToSpeech
from lonora_core.user_error import LonoraError
from lonora_db.client import Database

from ..models.billing.hold import dev_unmetered
from ..models.config import VoiceConfig, load_current_config
from ..models.credits.meter import meter_voice_call
from ..models.errors import BillingHold, ModelNotConfigured

TRANSCRIBE_MAX_BYTES = 10 * 1024 * 1024
SPEAK_MAX_CHARS = 4_000
# A compressed recording of unknown length is charged as if it ran at this bitrate at most.
_MIN_BYTES_PER_SECOND = 1_000
_DEFAULT_BYTES_PER_SECOND = 4_000


class SpeechToText(Protocol):
    async def transcribe(
        self, audio: bytes, model: str, *, media_type: str = ..., language: str | None = ...
    ) -> str: ...


class TextToSpeech(Protocol):
    async def synthesize(
        self, text: str, model: str, voice: str = ..., *, response_format: str = ...
    ) -> bytes: ...


def audio_seconds(audio: bytes, mime_type: str, duration_ms: int | None) -> float:
    """How long the recording runs: a WAV header says so exactly; otherwise the app's own
    measure, never more than the bytes could hold at a speech bitrate."""
    if mime_type in ("audio/wav", "audio/x-wav", "audio/wave"):
        try:
            with wave.open(io.BytesIO(audio), "rb") as clip:
                return max(clip.getnframes() / clip.getframerate(), 0.1)
        except (wave.Error, EOFError, ZeroDivisionError):
            raise LonoraError("voice_audio_invalid", 400) from None
    ceiling = len(audio) / _MIN_BYTES_PER_SECOND
    if duration_ms is not None and duration_ms > 0:
        return max(min(duration_ms / 1000, ceiling), 0.1)
    return max(len(audio) / _DEFAULT_BYTES_PER_SECOND, 0.1)


async def _voice(db: Database) -> tuple[VoiceConfig, str]:
    async with db.sessions() as session:
        config = await load_current_config(session)
    if config is None or config.voice is None:
        raise LonoraError("voice_not_configured", 503)
    key = os.environ.get(config.voice.credential_env)
    if not key:
        raise LonoraError("voice_not_configured", 503)
    return config.voice, key


async def transcribe(
    db: Database,
    *,
    space_id: str,
    user_id: str,
    audio: bytes,
    mime_type: str,
    language: str | None,
    duration_ms: int | None = None,
    stt: Callable[[str, str], SpeechToText] = OpenAISpeechToText,
) -> str:
    if not audio or len(audio) > TRANSCRIBE_MAX_BYTES:
        raise LonoraError("voice_audio_too_large" if audio else "voice_audio_invalid", 400)
    mime = mime_type.split(";")[0].strip().lower()
    if not mime.startswith("audio/"):
        raise LonoraError("voice_audio_invalid", 400)
    voice, key = await _voice(db)
    seconds = audio_seconds(audio, mime, duration_ms)
    try:
        async with meter_voice_call(
            db, "stt", seconds, space_id=space_id, user_id=user_id, metered=not dev_unmetered()
        ):
            try:
                text = await stt(key, voice.base_url).transcribe(
                    audio, voice.stt_model_id, media_type=mime, language=language
                )
            except Exception:
                # The reservation settles at zero; the provider's words stay out of the answer.
                raise LonoraError("voice_transcription_failed", 502) from None
    except BillingHold:
        raise LonoraError("billing_hold", 409) from None
    except ModelNotConfigured:
        raise LonoraError("voice_not_configured", 503) from None
    return text.strip()


async def speak(
    db: Database,
    *,
    space_id: str,
    user_id: str,
    text: str,
    voice_id: str | None,
    tts: Callable[[str, str], TextToSpeech] = OpenAITextToSpeech,
) -> tuple[bytes, str]:
    words = text.strip()
    if not words or len(words) > SPEAK_MAX_CHARS:
        raise LonoraError("voice_text_invalid", 400)
    voice, key = await _voice(db)
    chosen = voice_id or voice.tts_voice
    try:
        async with meter_voice_call(
            db, "tts", len(words), space_id=space_id, user_id=user_id, metered=not dev_unmetered()
        ):
            try:
                audio = await tts(key, voice.base_url).synthesize(
                    words, voice.tts_model_id, chosen, response_format="mp3"
                )
            except Exception:
                raise LonoraError("voice_speech_failed", 502) from None
    except BillingHold:
        raise LonoraError("billing_hold", 409) from None
    except ModelNotConfigured:
        raise LonoraError("voice_not_configured", 503) from None
    return audio, chosen
