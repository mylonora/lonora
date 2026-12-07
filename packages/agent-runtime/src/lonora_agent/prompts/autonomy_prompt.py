# Derived from Rakazo (Apache-2.0): packages/adapters/src/runs/tools/builtin-work.tool-definition.ts
# Derived from Rakazo (Apache-2.0): packages/adapters/src/runs/tools/schedule-tools.ts
"""Descriptions and messages of the routine tools (08 §3.4)."""

SCHEDULE_CREATE_USE = (
    "Use it for anything that should happen later or repeatedly without the user asking again: "
    "a reminder at a time (runAt, delayMinutes or delaySeconds), a recurring job (cron, or every "
    "with unit), or a watch that starts a run only when something changes. Write the prompt as "
    "concrete steps for the run that fires, since that run sees only the prompt and recent "
    "messages. Check schedule_list first and update an existing routine instead of creating a "
    "duplicate."
)
CHILD_CLAUSE = " one in a teammate's area goes on it with create_child_routine."


def schedule_create_description(child_routine_offered: bool) -> str:
    lead = "Create a reminder or recurring job for this agent;"
    return f"{lead}{CHILD_CLAUSE if child_routine_offered else ''} {SCHEDULE_CREATE_USE}"


NAME_FIELD = "Short label shown in Routines."
PROMPT_FIELD = (
    "Concrete steps for when the schedule fires. The run sees this prompt, not this chat, so "
    "include every detail it needs."
)
TIMEZONE_FIELD = "IANA time zone for cron and the times given; defaults to the user's."
IN_CHAT_FIELD = "Run as a turn in this chat."
CRON_FIELD = "Five-field cron expression, in wall time of timezone."
EVERY_FIELD = "Repeat every this many units (at least one minute)."
START_AT_FIELD = "ISO time the repetition starts from."
END_AT_FIELD = "ISO time after which the routine stops and is deleted."
RUN_AT_FIELD = "ISO time of a one-time run."
DELAY_MINUTES_FIELD = "Run once this many minutes from now."
DELAY_SECONDS_FIELD = "Run once this many seconds from now."
ON_FIELD = "Event triggers: webhook starts a run when the agent's webhook is called."
WATCH_FIELD = (
    "Start a run only when something changes, checked without the model. kind http: GET an "
    "https url (no headers, body or redirects) every everyMinutes (default 15) and start a "
    "run when the response changes; track names the JSON fields to compare. loud posts a line "
    "after each check. kind market: model-free price, indicator, position, account, calendar "
    "or dynamic check from the trading connector; set the fields of the market object, not "
    "everyMinutes."
)

SCHEDULE_UPDATE_DESCRIPTION = (
    "Change one of your routines: its prompt (with promptEdits), its timing, its end date, or "
    "whether it is active. Read it with schedule_list first."
)
PROMPT_EDITS_FIELD = (
    "Edits applied in order; each find must occur exactly once in the current prompt."
)
SCHEDULE_CANCEL_DESCRIPTION = (
    "Cancel and delete a routine by routineId or exact name. Use it when a follow-up is no longer "
    "needed."
)
SCHEDULE_LIST_DESCRIPTION = "List this agent's routines, active and inactive, with their timing."
CREATE_CHILD_ROUTINE_DESCRIPTION = (
    "Create a routine on a teammate in this space, named by agent_id or exact agent_name, for "
    "recurring work in its area. It takes the same timing fields as schedule_create, without "
    "watches."
)

DUPLICATE_ROUTINE = (
    'An active routine named "{name}" ({id}) is already scheduled. Do not create it again; update '
    "or cancel it to change it."
)
ROUTINE_CAP = "This agent already has 50 active routines. Cancel one before adding another."
ONE_TIME_END = "A one-time routine ends once it runs."
END_NEEDS_REPEAT = "Only a repeating schedule or a watch can have an end date."
END_WITH_EVENTS = "A routine with webhook, Git, chat or email triggers can't have an end date."
MISSED_NEEDS_TIME = "This one-time routine was missed. Give it a new time to run it again."
UNSUPPORTED_EVENT = "Only the webhook trigger is supported."
ONE_TIMING = "Give exactly one timing: cron, every, runAt, delayMinutes, delaySeconds or a watch."
WATCH_TIMING = "A watch cannot be combined with cron, every or startAt."
IN_CHAT_REQUIRED = "Say whether the routine runs in this chat with inChat."
PAST_RUN_AT = "runAt is in the past."
END_BEFORE_START = "The end date is before the first run."
INVALID_CRON = "The cron expression is not valid."
INVALID_TIMEZONE = "The time zone is not a valid IANA name."
ROUTINE_NOT_FOUND = "No routine matches."
AGENT_NOT_FOUND = "No agent in this space matches."
PROMPT_EDIT_NOT_FOUND = "A promptEdits find does not occur in the prompt: {find}"
PROMPT_EDIT_AMBIGUOUS = "A promptEdits find occurs more than once in the prompt: {find}"
WATCH_KIND_UNAVAILABLE = "Watching {kind} is not available yet; use an http or market watch."
WATCH_URL_REQUIRED = "An http watch needs an https url."
WATCH_MARKET_REQUIRED = "A market watch needs its market object."
WATCH_NOT_MARKET = "This routine is not a market watch."
ROUTINE_ENDED = 'Your routine "{name}" reached its end date and was deleted.'
ROUTINE_FAILURE_PAUSED = (
    'Your routine "{name}" failed {count} times in a row and is paused. Fix it and turn it back on '
    "with schedule_update."
)

# Posted in the routine's chat by a model-free watch check (08 §4.2), never by a run.
WATCH_BASELINE = "{name} routine: watching for changes"
WATCH_NO_CHANGE = "{name} routine: no changes"
WATCH_HTTP_FAILED = "The **{name}** routine's HTTPS check failed: {detail}. I'll keep checking."
WATCH_PAUSED = (
    "I paused the **{name}** routine because its change check failed: {reason}\n\n"
    "Reply here and I'll help fix it."
)
