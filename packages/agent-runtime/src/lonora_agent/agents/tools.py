"""Definitions of the agent, subagent, agent-message and group tools (08 §§2, 11-13)."""

from typing import Any

from lonora_contracts.agent_runtime import ConnectorTool

from ..prompts import agents_prompt as text
from .instructions import AGENT_INSTRUCTIONS_MAX_LENGTH
from .tool_definitions import AGENT_DESCRIPTION_MAX_LENGTH, AGENT_NAME_MAX_LENGTH

INTENTS = ("request", "result", "question", "status", "fyi")
FLEET_SETTING_TOOLS = frozenset({"create_group", "update_group", "archive_agent"})
# Tools a helper never sees (08 §11.4); schedule_* and create_child_routine are removed too.
SUBAGENT_HIDDEN_TOOLS = frozenset(
    {
        "run_subagent",
        "create_agent",
        "archive_agent",
        "message_user",
        "request_takeover",
        "update_agent",
        "schedule_create",
        "schedule_update",
        "schedule_cancel",
        "schedule_list",
        "create_child_routine",
        "message_agent",
        "handoff_to_agent",
        "post_to_group",
        "create_group",
        "update_group",
    }
)
_ID: dict[str, Any] = {"type": "string", "maxLength": 36}
_NAME: dict[str, Any] = {"type": "string", "minLength": 1, "maxLength": AGENT_NAME_MAX_LENGTH}
_MESSAGE: dict[str, Any] = {"type": "string", "minLength": 1}
_IDS: dict[str, Any] = {"type": "array", "maxItems": 10, "items": _ID}


def _tool(name: str, label: str, description: str, properties: dict[str, Any], *required: str):
    return ConnectorTool(
        name=name,
        label=label,
        connector="builtin",
        category="agents",
        execution_mode="sequential",
        consequential=False,
        mutates_money=False,
        description=description,
        parameters={
            "type": "object",
            "additionalProperties": False,
            "properties": properties,
            **({"required": list(required)} if required else {}),
        },
    )


CREATE_AGENT = _tool(
    "create_agent",
    "Create agent",
    text.CREATE_AGENT,
    {
        "name": {**_NAME, "description": text.CREATE_AGENT_NAME},
        "description": {
            "type": "string",
            "maxLength": AGENT_DESCRIPTION_MAX_LENGTH,
            "description": text.CREATE_AGENT_DESCRIPTION,
        },
        "instructions": {
            "type": "string",
            "maxLength": AGENT_INSTRUCTIONS_MAX_LENGTH,
            "description": text.CREATE_AGENT_INSTRUCTIONS,
        },
        "prompt": {"type": "string", "maxLength": 20_000, "description": text.CREATE_AGENT_PROMPT},
    },
    "name",
)
ARCHIVE_AGENT = _tool(
    "archive_agent",
    "Archive agent",
    text.ARCHIVE_AGENT,
    {"agent_id": _ID, "confirm_name": _NAME},
    "confirm_name",
)
LIST_AGENTS = _tool("list_agents", "List agents", text.LIST_AGENTS, {"agent_id": _ID})
RUN_SUBAGENT = _tool(
    "run_subagent",
    "Run subagent",
    text.RUN_SUBAGENT,
    {
        "name": {**_NAME, "description": text.RUN_SUBAGENT_NAME},
        "task": {
            "type": "string",
            "minLength": 1,
            "maxLength": 20_000,
            "description": text.RUN_SUBAGENT_TASK,
        },
        "instructions": {
            "type": "string",
            "maxLength": 8_000,
            "description": text.RUN_SUBAGENT_INSTRUCTIONS,
        },
    },
    "name",
    "task",
)
MESSAGE_AGENT = _tool(
    "message_agent",
    "Message agent",
    text.MESSAGE_AGENT,
    {
        "agent_id": _ID,
        "confirm_name": _NAME,
        "message": _MESSAGE,
        "intent": {"type": "string", "enum": list(INTENTS)},
    },
    "agent_id",
    "confirm_name",
    "message",
)
HANDOFF_TO_AGENT = _tool(
    "handoff_to_agent",
    "Hand off",
    text.HANDOFF_TO_AGENT,
    {"agent_id": _ID, "confirm_name": _NAME, "message": _MESSAGE, "group_id": _ID},
    "agent_id",
    "confirm_name",
    "message",
)
_GROUP_TARGET: dict[str, Any] = {"group_id": _ID, "group_name": _NAME}
CREATE_GROUP = _tool(
    "create_group",
    "Create group",
    text.CREATE_GROUP,
    {
        "name": _NAME,
        "agent_ids": _IDS,
        "agent_names": {"type": "array", "maxItems": 10, "items": _NAME},
    },
    "name",
)
UPDATE_GROUP = _tool(
    "update_group",
    "Update group",
    text.UPDATE_GROUP,
    {**_GROUP_TARGET, "name": _NAME, "add_agent_ids": _IDS, "remove_agent_ids": _IDS},
)
POST_TO_GROUP = _tool(
    "post_to_group",
    "Post to group",
    text.POST_TO_GROUP,
    {**_GROUP_TARGET, "message": {**_MESSAGE, "maxLength": 8_000}},
    "message",
)
