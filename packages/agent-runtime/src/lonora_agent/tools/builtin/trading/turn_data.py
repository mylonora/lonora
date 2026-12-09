"""Unresolved operations as turn data (10 §5.2): told at run start and after trading results."""

from typing import Any

from lonora_db.broker_sessions import BrokerSessionRepository
from lonora_trading.journal import unresolved_operations
from sqlalchemy.ext.asyncio import AsyncSession

from ....prompts.market_prompt import unresolved_operations_note as note_text


def account_label(row: Any) -> str:
    """How the user knows an account: its login and server once observed."""
    identity: dict[str, Any] = row.state.get("broker_identity") or {}
    login, server = identity.get("login"), identity.get("server")
    return f"{login} ({server})" if login and server else str(login or row.id)


async def unresolved_operations_note(session: AsyncSession, owner_id: str) -> str | None:
    operations = await unresolved_operations(session, owner_id)
    if not operations:
        return None
    labels = {
        row.id: account_label(row)
        for row in await BrokerSessionRepository().list(session, owner_id)
    }
    return note_text(
        [
            (
                str(labels.get(item["account_id"], item["account_id"])),
                str(item["action"]),
                str(item["volume"]),
                str(item["symbol"]),
                item["operation_id"],
            )
            for item in operations
        ]
    )
