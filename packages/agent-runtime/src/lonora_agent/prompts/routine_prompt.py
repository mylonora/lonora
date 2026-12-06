# Derived from Rakazo (Apache-2.0): packages/adapters/src/routines/routine-run.prompt.ts
# Derived from Rakazo (Apache-2.0): packages/adapters/src/routines/routine-lateness.prompt.ts
# Derived from Rakazo (Apache-2.0): packages/adapters/src/routines/routine-watch.prompt.ts
"""The notes a routine run's last user message carries (04 §3.9, 08 §3.7)."""

from datetime import datetime

from .current_time_prompt import local_date_time, utc_instant

LAST_RUN = (
    " It is the last run: the routine reaches its end date and is deleted after it, so say that it "
    "has ended when you report."
)
ALONGSIDE = (
    " It runs alongside the chat, so you see only the chat's latest messages and this routine's "
    "earlier results; search the chat's history when you need more. When an earlier result "
    "already reported something, say what changed rather than repeating it."
)


def routine_run_instruction(name: str, *, alongside_chat: bool, last_run: bool) -> str:
    text = (
        f'This is one scheduled run of your routine "{name}": do the work now, and do not '
        "schedule it again. If only the user can unblock you, ask for the specific action you "
        "need. Use ask_user if available."
    )
    return text + (LAST_RUN if last_run else "") + (ALONGSIDE if alongside_chat else "")


def _when(moment: datetime, zone: str) -> str:
    local = local_date_time(moment, zone)
    return f"{local} ({zone})" if local else f"{utc_instant(moment)} (UTC)"


def late_routine_run_instruction(due: datetime, now: datetime, zone: str) -> str:
    return (
        f"This scheduled run started late: it was due {_when(due, zone)} and started "
        f"{_when(now, zone)}. Adapt anything that depends on the time of day to the actual time, "
        "skip steps that no longer make sense, and mention the delay when it matters to the user."
    )


ROUTINE_WATCH_NOTE_START = "\n\nThis run was started because something you watch changed ("


def routine_watch_note(watched: str, detail: str | None) -> str:
    return (
        f"{ROUTINE_WATCH_NOTE_START}{watched}).\n"
        f"What changed since the last check:\n{detail or '(no detail)'}"
    )


def due_routine_handover_prompt(name: str, prompt: str) -> str:
    return f'Your scheduled task "{name}" came due. Do it now:\n\n{prompt}'
