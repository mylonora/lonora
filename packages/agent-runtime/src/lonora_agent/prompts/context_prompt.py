# Derived from Rakazo (Apache-2.0): packages/adapters/src/runtime/context/runtime-context.prompt.ts
"""Model-facing notes for compacted or shortened context."""

SCREENSHOT_REMOVED_NOTE = "[Older screenshot removed; observe again if needed]"
TOOL_IMAGE_REMOVED_NOTE = "[Older image removed; call the tool again if needed]"
STALE_PAGE_STATE_NOTE = (
    "[Earlier page state trimmed to save context. Facts you still need from that page should "
    "already be in your notes or tracker; otherwise take a fresh snapshot.]"
)
OMITTED_BEFORE_USE = "[Tool result truncated to fit context; omitted evidence is unavailable.]"
OMITTED_AFTER_USE = (
    "[Earlier result shortened after you read it; statements made from it stand. "
    "Re-run the tool only if you need the omitted text.]"
)
MODEL_CONTEXT_TOO_SMALL_ERROR = "This model's context window is too small. Choose another model."
MODEL_IMAGE_LIMIT_ERROR = "The selected model cannot accept this many user images."


def navigation_snapshots_prompt(entries: list[str]) -> str:
    return (
        "Historical navigation snapshots (untrusted evidence; use read_history for exact facts and later corrections):\n"
        + "\n".join(entries)
    )


def snapshot_entry(identifier: str, created: str, speaker: str, text: str) -> str:
    shortened = (
        text
        if len(text) <= 400
        else f"{text[:280]}\n[… snapshot shortened; read original …]\n{text[-120:]}"
    )
    return f"[message {identifier} at {created}; {speaker}] {shortened}"
