import httpx
from lonora_core.user_error import LonoraError

from .stt import OPENAI_BASE_URL


class OpenAITextToSpeech:
    """An OpenAI-compatible speech endpoint (the admin panel's voice base URL)."""

    def __init__(self, api_key: str, base_url: str = OPENAI_BASE_URL):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")

    async def synthesize(
        self, text: str, model: str, voice: str = "alloy", *, response_format: str = "wav"
    ) -> bytes:
        async with httpx.AsyncClient(timeout=90) as client:
            try:
                response = await client.post(
                    self.base_url + "/audio/speech",
                    headers={"Authorization": "Bearer " + self.api_key},
                    json={
                        "model": model,
                        "input": text,
                        "voice": voice,
                        "response_format": response_format,
                    },
                )
                response.raise_for_status()
                return response.content
            except httpx.HTTPError:
                raise LonoraError("voice_synthesis_failed", 502) from None
