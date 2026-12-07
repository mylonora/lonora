# Derived from Rakazo (Apache-2.0): packages/adapters/src/tools/builtin-work.tool-definition.ts
"""`call_user` and `end_call` (11 §12.1)."""

from typing import Any

from lonora_contracts.agent_runtime import ConnectorTool

END_CALL_TITLE_MAX = 40
END_CALL_FAREWELL_MAX = 160
CALL_REASON_MAX = 120
CALL_OPENING_MAX = 240


def _tool(name: str, label: str, description: str, properties: dict[str, Any]) -> ConnectorTool:
    return ConnectorTool(
        name=name,
        label=label,
        connector="builtin",
        category="voice",
        execution_mode="sequential",
        consequential=False,
        mutates_money=False,
        description=description,
        parameters={
            "type": "object",
            "additionalProperties": False,
            "properties": properties,
            "required": list(properties),
        },
    )


END_CALL = _tool(
    "end_call",
    "End call",
    "End the current voice call. Call this when the user asks to hang up or end the call, or the "
    "conversation is clearly finished. Your farewell is spoken as the call ends, so do not also "
    "say goodbye in text; finish any remaining work in chat afterwards.",
    {
        "title": {
            "type": "string",
            "minLength": 1,
            "maxLength": END_CALL_TITLE_MAX,
            "description": 'What the call was about, 2-5 words, e.g. "AI stack flow". Max 40 chars.',
        },
        "farewell": {
            "type": "string",
            "minLength": 1,
            "maxLength": END_CALL_FAREWELL_MAX,
            "description": "One short sentence spoken as you hang up. Max 160 chars.",
        },
    },
)
CALL_USER = _tool(
    "call_user",
    "Call user",
    "Ring the user's devices for a voice call. Use when the user asked you to call them, or when "
    "you have reminded them about the same thing three times and they have not replied. Your "
    "opening is spoken the moment they answer, then the conversation continues on the call. If "
    "they miss or decline it, the chat shows a missed call. Never call for routine updates a "
    "message can carry.",
    {
        "reason": {"type": "string", "minLength": 1, "maxLength": CALL_REASON_MAX},
        "opening": {"type": "string", "minLength": 1, "maxLength": CALL_OPENING_MAX},
    },
)

CALLS_DISABLED = "Phone calls are not enabled on this installation."
CALL_COOLDOWN = (
    "You called the user less than two minutes ago in this chat; wait before calling again."
)
NOT_ON_A_CALL = "You are not on a voice call right now."
NO_CALL_CHAT = "This run has no chat to call from."
