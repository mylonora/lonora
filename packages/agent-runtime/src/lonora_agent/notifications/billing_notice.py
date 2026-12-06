"""The system notice a thread gets when a billing hold stopped something (11 §3.5.2).

No model is called and the notice is never replayed to one: the history builder skips system
messages whose blocks are only ``billing_notice``.
"""

from datetime import datetime
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession

from ..runs.messages import create_message

Stopped = Literal["message", "run", "approval"]
PERSON_TRIGGERS = frozenset({"user", "follow_up", "reaction"})


def _nonce(stopped: Stopped, run_id: str | None, hold_since: datetime) -> str:
    since = f"{hold_since.timestamp():.6f}"
    if stopped == "message":
        return f"billing:{since}:message"  # one per thread per hold
    if stopped == "run":
        return f"billing:{run_id}:run"
    return f"billing:{run_id}:approval:{since}"


async def post_billing_notice(
    session: AsyncSession,
    *,
    thread_id: str,
    agent_id: str,
    reason: str,
    stopped: Stopped,
    run_id: str | None,
    hold_since: datetime,
) -> str:
    """One system message in the thread, idempotent by its nonce; returns its id."""
    return await create_message(
        session,
        thread_id=thread_id,
        agent_id=agent_id,
        role="system",
        blocks=[{"kind": "billing_notice", "reason": reason, "stopped": stopped, "run_id": run_id}],
        client_nonce=_nonce(stopped, run_id, hold_since),
        run_id=run_id,
        automated=True,
    )
