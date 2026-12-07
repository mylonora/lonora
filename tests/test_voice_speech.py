"""What a recording is charged for, and which call a spoken message belongs to (11 §12.4)."""

import io
import wave

import pytest
from lonora_agent.voice.calls import call_id_of
from lonora_agent.voice.speech import audio_seconds
from lonora_core.user_error import LonoraError


def wav(seconds: float, rate: int = 16_000) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as clip:
        clip.setnchannels(1)
        clip.setsampwidth(2)
        clip.setframerate(rate)
        clip.writeframes(b"\0\0" * int(seconds * rate))
    return buffer.getvalue()


def test_a_wav_is_charged_for_its_header_length_whatever_the_app_says() -> None:
    assert audio_seconds(wav(3), "audio/wav", duration_ms=60_000) == 3


def test_a_compressed_clip_cannot_claim_more_than_its_bytes_hold() -> None:
    assert audio_seconds(b"x" * 5_000, "audio/mp4", duration_ms=2_000) == 2
    assert audio_seconds(b"x" * 5_000, "audio/mp4", duration_ms=600_000) == 5
    assert audio_seconds(b"x" * 8_000, "audio/mp4", duration_ms=None) == 2


def test_a_broken_wav_is_refused() -> None:
    with pytest.raises(LonoraError):
        audio_seconds(b"RIFF....", "audio/wav", None)


def test_only_a_call_nonce_names_a_call() -> None:
    call = "6f1c2a1e-1b2c-4d5e-8f90-0123456789ab"
    assert call_id_of(f"call:{call}:9b1d") == call
    assert call_id_of(f"message:{call}") is None and call_id_of(None) is None
