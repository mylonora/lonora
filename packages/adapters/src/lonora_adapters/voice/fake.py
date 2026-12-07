class ScriptedSpeech:
    def __init__(self, transcript: str, audio: bytes):
        self.transcript, self.audio = transcript, audio

    async def transcribe(
        self,
        audio: bytes,
        model: str,
        *,
        media_type: str = "audio/wav",
        language: str | None = None,
    ) -> str:
        return self.transcript

    async def synthesize(
        self, text: str, model: str, voice: str = "alloy", *, response_format: str = "wav"
    ) -> bytes:
        return self.audio
