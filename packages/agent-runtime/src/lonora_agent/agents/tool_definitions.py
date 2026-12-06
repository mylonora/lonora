# Derived from Rakazo (Apache-2.0): packages/adapters/src/runs/tools/builtin-fleet.tool-definition.ts
"""The `update_agent` tool and the texts its handler returns (06 §8.2)."""

from lonora_contracts.agent_runtime import ConnectorTool

AGENT_NAME_MAX_LENGTH = 80
AGENT_DESCRIPTION_MAX_LENGTH = 240
INSTRUCTIONS_PAGE = 8_000

UPDATE_AGENT_DESCRIPTION = (
    "Read or change your own settings. Call with no fields to read them; read another agent's "
    "with list_agents. Long instructions come in pages; follow instructions_next_offset before "
    "replacing them. If a read comes back with context_truncated, it was shortened: say so, do "
    "not rewrite. Pass fields to change them, only when the user asks; setting your name, "
    "description and first instructions when you have none is fine. Never claim a change "
    "without calling this."
)
INSTRUCTIONS_FIELD = (
    "Your private operating instructions, replaced as a whole: include what should stay. Read "
    "every page before replacing them."
)

INSTRUCTIONS_CHANGED = "Instructions changed; review the current instructions first."
RESTORE_NEEDS_REVIEW = "Review the current instructions before restoring."
VERSION_UNAVAILABLE = "Instruction version is unavailable or too large."
INSTRUCTIONS_OWN_CALL = "Change your instructions in their own call."
READ_INSTRUCTIONS_FIRST = "Read your current instructions with update_agent first."
INSTRUCTIONS_HAVE_CREDENTIALS = "Instructions cannot contain credentials."
INSTRUCTIONS_NOT_FROM_HELPER = (
    "Subagents cannot change instructions; ask the agent that started you."
)
INSTRUCTIONS_NOT_A_MEMBER = "Only a member of this space can have your instructions changed."
INSTRUCTIONS_TOO_LONG = "Instructions are limited to 20000 characters."
UPDATED_BY_AGENT = "Updated by the agent"

UPDATE_AGENT = ConnectorTool(
    name="update_agent",
    label="Update agent",
    connector="builtin",
    category="agents",
    execution_mode="sequential",
    consequential=False,
    mutates_money=False,
    description=UPDATE_AGENT_DESCRIPTION,
    parameters={
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "name": {
                "type": "string",
                "minLength": 1,
                "maxLength": AGENT_NAME_MAX_LENGTH,
                "description": "Your name, shown in the chat header and the agent list.",
            },
            "description": {
                "type": "string",
                "maxLength": AGENT_DESCRIPTION_MAX_LENGTH,
                "description": "One line teammates see about what you do.",
            },
            "color": {
                "type": "string",
                "pattern": "^#[0-9a-fA-F]{6}$",
                "description": "Your avatar color as a hex value like #7c83fd.",
            },
            "instructions": {"type": "string", "description": INSTRUCTIONS_FIELD},
            "instructions_offset": {
                "type": "integer",
                "minimum": 0,
                "description": "Where the next page of your instructions starts.",
            },
            "reason": {
                "type": "string",
                "maxLength": 200,
                "description": "A few words on why the instructions change.",
            },
            "daily_check_ins": {
                "type": "boolean",
                "description": "Whether you check in once a day.",
            },
            "notify_on_finish": {
                "type": "boolean",
                "description": "Whether the user is notified when you finish a reply.",
            },
            "read_aloud": {
                "type": "boolean",
                "description": "Whether your replies are read aloud.",
            },
            "voice": {
                "type": "string",
                "maxLength": 40,
                "description": "The voice your replies are read aloud in.",
            },
            "disable_tools": {
                "type": "array",
                "items": {"type": "string", "maxLength": 64},
                "maxItems": 64,
                "description": "Built-in tools to turn off; the whole list is replaced.",
            },
        },
    },
)
