"""The system notice a thread gets when a billing hold stopped something (11 §3.5.2).

No model is called and the notice is never replayed to one: the history builder skips system
messages whose blocks are only ``billing_notice``.
"""

from datetime import datetime
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession

Stopped = Literal["message", "run", "approval"]
PERSON_TRIGGERS = frozenset({"user", "follow_up", "reaction"})

# (reason, stopped) -> (i18n key, English default); the app renders its own string by key.
BILLING_NOTICE_TEXT: dict[tuple[str, str], tuple[str, str]] = {
    ("balance", "message"): (
        "billing.notice.balance",
        "Not started: your balance is too low. Top up to continue, then send your message again.",
    ),
    ("subscription", "message"): (
        "billing.notice.subscription",
        "Not started: your subscription has ended. Renew it to continue, then send your message "
        "again.",
    ),
    ("balance", "run"): (
        "billing.notice.balance.run",
        "Stopped: your balance is too low. What was already done stays done. Top up, then send "
        "your request again.",
    ),
    ("subscription", "run"): (
        "billing.notice.subscription.run",
        "Stopped: your subscription has ended. What was already done stays done. Renew it, then "
        "send your request again.",
    ),
    ("balance", "approval"): (
        "billing.notice.balance.approval",
        "Not done yet: your balance is too low. Top up, then tap Allow again.",
    ),
    ("subscription", "approval"): (
        "billing.notice.subscription.approval",
        "Not done yet: your subscription has ended. Renew it, then tap Allow again.",
    ),
}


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
    from ..runs.messages import create_message  # runs.messages reads the catalog above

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
