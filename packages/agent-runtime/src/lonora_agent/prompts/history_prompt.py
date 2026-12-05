# Derived from Rakazo (Apache-2.0): packages/adapters/src/runtime/context/history-replay.prompt.ts
"""History framing used when replaying earlier turns."""

CONVERSATION_START = "[Conversation start]"
HISTORY_SCREENSHOT = "[the screenshot you took:]"


def system_note(text: str) -> str:
    return f"System note: {text}"


def unavailable_tool_note(name: str) -> str:
    return f"\n[{name} is not available to you now.]"


def omitted_image_note(ended: str, quote: str) -> str:
    note = f"[{ended} You looked at this image then; it is not kept."
    return f'{note} What you wrote next: "{quote}"]' if quote else f"{note}]"


def earlier_images_note(count: int, timestamp: str) -> str:
    label = "image" if count == 1 else "images"
    return f"[{label} from this earlier message, sent {timestamp} UTC:]"


def speaker_prompt(speaker: str | None, text: str) -> str:
    if not speaker:
        return text
    safe = " ".join(speaker.replace("[", "").replace("]", "").split())
    return f"[{safe}]: {text}" if safe else text
