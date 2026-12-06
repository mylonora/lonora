# Derived from Rakazo (Apache-2.0): packages/adapters/src/runs/tools/builtin-work.tool-definition.ts
"""Definitions of the routine, scratchpad and ticket tools (08 §§3.4, 5, 7)."""

from typing import Any

from lonora_contracts.agent_runtime import ConnectorTool

from ..prompts import autonomy_prompt as text
from ..prompts import work_prompt as work

ROUTINE_RUN_HIDDEN_TOOLS = frozenset({"schedule_update"})

_TIMING: dict[str, Any] = {
    "timezone": {"type": "string", "maxLength": 80, "description": text.TIMEZONE_FIELD},
    "cron": {"type": "string", "maxLength": 100, "description": text.CRON_FIELD},
    "every": {"type": "integer", "minimum": 1, "description": text.EVERY_FIELD},
    "unit": {"type": "string", "enum": ["minutes", "hours", "days"]},
    "startAt": {"type": "string", "format": "date-time", "description": text.START_AT_FIELD},
    "endAt": {"type": "string", "description": text.END_AT_FIELD},
    "runAt": {"type": "string", "format": "date-time", "description": text.RUN_AT_FIELD},
    "delayMinutes": {"type": "number", "minimum": 0, "description": text.DELAY_MINUTES_FIELD},
    "delaySeconds": {"type": "number", "minimum": 0, "description": text.DELAY_SECONDS_FIELD},
    "on": {
        "type": "object",
        "properties": {"webhook": {"type": "boolean"}},
        "description": text.ON_FIELD,
    },
}
_WATCH: dict[str, Any] = {
    "type": "object",
    "description": text.WATCH_FIELD,
    "properties": {
        "kind": {"type": "string", "enum": ["http", "market"]},
        "url": {"type": "string", "maxLength": 2000},
        "track": {"type": "array", "maxItems": 20, "items": {"type": "string", "maxLength": 200}},
        "everyMinutes": {"type": "integer", "minimum": 5, "maximum": 1440},
        "loud": {"type": "boolean"},
        "market": {"type": "object"},
    },
    "required": ["kind"],
}
_TARGET: dict[str, Any] = {
    "agent_id": {"type": "string", "maxLength": 36},
    "agent_name": {"type": "string", "maxLength": 80},
}
_CREATE: dict[str, Any] = {
    "name": {"type": "string", "minLength": 1, "maxLength": 160, "description": text.NAME_FIELD},
    "prompt": {
        "type": "string",
        "minLength": 1,
        "maxLength": 20_000,
        "description": text.PROMPT_FIELD,
    },
    "inChat": {"type": "boolean", "description": text.IN_CHAT_FIELD},
    **_TIMING,
}


def _tool(
    name: str,
    label: str,
    description: str,
    properties: dict[str, Any],
    *required: str,
    category: str = "routines",
):
    return ConnectorTool(
        name=name,
        label=label,
        connector="builtin",
        category=category,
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


def schedule_create(child_routine_offered: bool) -> ConnectorTool:
    return _tool(
        "schedule_create",
        "Create routine",
        text.schedule_create_description(child_routine_offered),
        {**_CREATE, "watch": _WATCH},
        "name",
        "prompt",
    )


SCHEDULE_UPDATE = _tool(
    "schedule_update",
    "Update routine",
    text.SCHEDULE_UPDATE_DESCRIPTION,
    {
        "routineId": {"type": "string", "maxLength": 36},
        "promptEdits": {
            "type": "array",
            "maxItems": 20,
            "description": text.PROMPT_EDITS_FIELD,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["find", "replace"],
                "properties": {
                    "find": {"type": "string", "minLength": 1},
                    "replace": {"type": "string"},
                },
            },
        },
        "active": {"type": "boolean"},
        "everyMinutes": {"type": "integer", "minimum": 5, "maximum": 1440},
        "watch": _WATCH,
        **_TIMING,
        **_TARGET,
    },
    "routineId",
)
SCHEDULE_CANCEL = _tool(
    "schedule_cancel",
    "Cancel routine",
    text.SCHEDULE_CANCEL_DESCRIPTION,
    {
        "routineId": {"type": "string", "maxLength": 36},
        "name": {"type": "string", "maxLength": 160},
        **_TARGET,
    },
)
SCHEDULE_LIST = _tool("schedule_list", "List routines", text.SCHEDULE_LIST_DESCRIPTION, _TARGET)
CREATE_CHILD_ROUTINE = _tool(
    "create_child_routine",
    "Create teammate routine",
    text.CREATE_CHILD_ROUTINE_DESCRIPTION,
    {**_CREATE, **_TARGET},
    "name",
    "prompt",
)

_ID = {"id": {"type": "string", "maxLength": 36}}
_PAD_FIELDS: dict[str, Any] = {
    "title": {"type": "string", "minLength": 1, "maxLength": 200},
    "notes": {"type": "string", "maxLength": 4000},
}
SCRATCHPAD_TOOLS = (
    _tool(
        "scratchpad_list",
        "List scratchpad",
        work.SCRATCHPAD_LIST,
        {"includeDone": {"type": "boolean"}},
        category="work",
    ),
    _tool(
        "scratchpad_add",
        "Add to scratchpad",
        work.SCRATCHPAD_ADD,
        {**_PAD_FIELDS, "status": {"type": "string", "enum": ["open", "parked"]}},
        "title",
        category="work",
    ),
    _tool(
        "scratchpad_update",
        "Update scratchpad item",
        work.SCRATCHPAD_UPDATE,
        {**_ID, **_PAD_FIELDS, "status": {"type": "string", "enum": ["open", "parked"]}},
        "id",
        category="work",
    ),
    _tool(
        "scratchpad_complete",
        "Complete scratchpad item",
        work.SCRATCHPAD_COMPLETE,
        _ID,
        "id",
        category="work",
    ),
    _tool(
        "scratchpad_remove",
        "Remove scratchpad item",
        work.SCRATCHPAD_REMOVE,
        _ID,
        "id",
        category="work",
    ),
)
_STATUS = {"type": "string", "enum": ["todo", "doing", "review", "blocked", "done", "closed"]}
_PRIORITY = {"type": "string", "enum": ["low", "normal", "high", "urgent"]}
_TICKET_FIELDS: dict[str, Any] = {
    "title": {"type": "string", "minLength": 1, "maxLength": 200},
    "description": {"type": "string", "maxLength": 20000},
    "priority": _PRIORITY,
    "owner_agent_id": {"type": "string", "maxLength": 36},
}
TICKET_TOOLS = (
    _tool(
        "board_tickets",
        "List tickets",
        work.BOARD_TICKETS,
        {
            "status": _STATUS,
            "archived": {"type": "boolean"},
            "owner_agent_id": {"type": "string", "maxLength": 36},
            "cursor": {"type": "string", "maxLength": 64},
        },
        category="work",
    ),
    _tool(
        "ticket_get",
        "Read ticket",
        work.TICKET_GET,
        {"ref": {"type": "string", "maxLength": 36}},
        "ref",
        category="work",
    ),
    _tool(
        "ticket_create",
        "Create ticket",
        work.TICKET_CREATE,
        _TICKET_FIELDS,
        "title",
        category="work",
    ),
    _tool(
        "ticket_update",
        "Update ticket",
        work.TICKET_UPDATE,
        {**_ID, **_TICKET_FIELDS, "status": _STATUS, "archived": {"type": "boolean"}},
        "id",
        category="work",
    ),
    _tool(
        "ticket_comment",
        "Comment on ticket",
        work.TICKET_COMMENT,
        {**_ID, "body": {"type": "string", "minLength": 1, "maxLength": 10000}},
        "id",
        "body",
        category="work",
    ),
)
