# Derived from Rakazo (Apache-2.0): packages/core/src/runs/stuck-work.ts
"""System messages for work that has waited too long."""


def stuck_work_stopped(status: str) -> str:
    if status == "waiting_takeover":
        return "Stopped. This was still waiting for you on the screen."
    return "Stopped. This stayed queued without starting."


TAKEOVER_EXPIRED_RESULT = "The screen takeover expired."
STEERING_CONTINUATION_PROMPT = "Respond to the user's steering context."
