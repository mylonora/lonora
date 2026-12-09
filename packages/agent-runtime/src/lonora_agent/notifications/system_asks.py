"""The system messages of a trading operation, written without a model (10 §5.3, 11 §3.5.1, §6.5).

The journal sits below this package, so under the v2 engine the API and the Worker install these
writers into it (`install_system_messages`); without them (v1) no message is written and the v1
receipt and owner cards stand. Each message is keyed by its operation, so a replay writes none.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any

from lonora_bus.event_store import append_event
from lonora_contracts.trading import OperationResolution, TradeRequest
from lonora_core.user_error import LonoraError
from lonora_db.broker_sessions import account_label
from lonora_db.execution_receipts import (
    execution_record,
    install_receipt_writer,
    posting_thread,
    receipt_facts,
)
from lonora_db.schema import ThreadRow, TradingJournalRow
from lonora_trading.limits import owned_space
from lonora_trading.operation_events import install_operation_follower
from lonora_trading.owner_controls import attest_operation
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..runs.messages import create_message
from . import push

SETTLE_TEXT = "Did this order go through?"
SETTLE_ACTIONS = (
    ("executed", "Executed"),
    ("not_executed", "Not executed"),
    ("unknown", "I don't know"),
)
# The answer on an ask the broker settled before the owner did.
SETTLED_BY_BROKER = "settled_by_broker"


def _settle_nonce(operation_id: str) -> str:
    return f"settle:{operation_id}"


def _number(value: Decimal) -> str:
    return format(value.normalize(), "f")


def _when(moment: datetime | None) -> str:
    return moment.strftime("%Y-%m-%d %H:%M UTC") if moment else "unknown"


async def post_trade_receipt(
    session: AsyncSession, row: TradingJournalRow, thread: ThreadRow
) -> None:
    """The system message of a broker-confirmed operation: broker facts only (11 §3.5.1)."""
    if thread.agent_id is None:
        return
    facts = receipt_facts(row)
    block = {
        "kind": "trade_receipt",
        "operation_id": row.operation_id,
        "account_label": await account_label(session, row.account_id),
        "symbol": facts["symbol"],
        "action": facts["action"],
        "volume": facts.get("volume"),
        "price": facts.get("price"),
        "stop_loss": facts.get("stop_loss"),
        "take_profit": facts.get("take_profit"),
        "broker_ticket": facts["ticket"],
        "executed_at": row.updated_at.isoformat(),
        "simulation": execution_record(row).get("provider") == "simulation",
    }
    await create_message(
        session,
        thread_id=thread.id,
        agent_id=thread.agent_id,
        role="system",
        blocks=[block],
        client_nonce=f"receipt:{row.operation_id}",
        automated=True,
    )


async def raise_settle_operation_ask(session: AsyncSession, row: TradingJournalRow) -> None:
    """The Settle ask of an agent's operation whose outcome is unknown, once, in the
    conversation that sent it, with one push to the owner. The owner's own orders are settled
    from the account screen."""
    if execution_record(row).get("origin") != "agent":
        return
    thread = await posting_thread(session, row)
    if thread is None or thread.agent_id is None:
        return
    nonce = _settle_nonce(row.operation_id)
    if await session.scalar(
        text("SELECT 1 FROM ln_messages WHERE thread_id = :thread AND client_nonce = :nonce"),
        dict(thread=thread.id, nonce=nonce),
    ):
        return
    request = TradeRequest.model_validate(row.request)
    summary = " ".join(
        part
        for part in (
            request.action.replace("_", " "),
            _number(request.volume) if request.volume else "",
            request.symbol,
            f"at {_number(request.price)}" if request.price else "",
        )
        if part
    )
    block = {
        "kind": "ask",
        "status": "pending",
        "text": SETTLE_TEXT,
        "detail": f"Sent {_when(row.submitted_at)}.\nLast broker check {_when(row.updated_at)}.",
        "settle_operation": {
            "operation_id": row.operation_id,
            "account_label": await account_label(session, row.account_id),
            "summary": summary,
        },
        "actions": [{"id": id, "label": label} for id, label in SETTLE_ACTIONS],
    }
    await create_message(
        session,
        thread_id=thread.id,
        agent_id=thread.agent_id,
        role="system",
        blocks=[block],
        client_nonce=nonce,
        automated=True,
    )
    await push.notify_settle(
        session,
        row.owner_id,
        thread_id=thread.id,
        operation_id=row.operation_id,
        body=f"{SETTLE_TEXT} {summary}",
    )


async def _answer_ask(
    session: AsyncSession, thread_id: str, agent_id: str, operation_id: str, answer: str
) -> None:
    """Mark the operation's Settle ask in this thread answered; nothing when it is not pending."""
    ask = (
        await session.execute(
            text("""UPDATE ln_messages
                    SET blocks = jsonb_set(jsonb_set(blocks, '{0,status}', '"answered"'),
                                           '{0,answer}', to_jsonb(CAST(:answer AS text)))
                    WHERE thread_id = :thread AND client_nonce = :nonce
                      AND blocks -> 0 ->> 'status' = 'pending'
                    RETURNING id, blocks"""),
            dict(thread=thread_id, nonce=_settle_nonce(operation_id), answer=answer),
        )
    ).one_or_none()
    if ask is not None:
        await append_event(
            session,
            thread_id=thread_id,
            agent_id=agent_id,
            kind="thread.message.updated",
            payload={"message_id": ask.id, "blocks": ask.blocks},
        )


async def settle_ask(session: AsyncSession, row: TradingJournalRow, answer: str) -> None:
    """Mark the operation's Settle ask answered, in the transaction that settled it."""
    thread = await posting_thread(session, row)
    if thread is not None and thread.agent_id is not None:
        await _answer_ask(session, thread.id, thread.agent_id, row.operation_id, answer)


async def follow_operation(session: AsyncSession, row: TradingJournalRow) -> None:
    """After a journal transition: raise the Settle ask of a new uncertainty; when the broker
    settles one before the owner does, mark its ask answered (`settled_by_broker`)."""
    if row.status == "ambiguous":
        await raise_settle_operation_ask(session, row)
    elif row.status in {"confirmed", "failed"} and execution_record(row).get("origin") == "agent":
        await settle_ask(session, row, SETTLED_BY_BROKER)


async def answer_settle_ask(
    session: AsyncSession, *, user_id: str, thread_id: str, message_id: str, answer: str
) -> None:
    """The owner's answer on a Settle ask: attested, never resent (10 §5.3). Executed and Not
    executed settle the operation and the ask; I don't know keeps both open. Always allowed,
    also during a billing hold: no model runs."""
    ask = (
        await session.execute(
            text("SELECT agent_id, blocks FROM ln_messages WHERE id = :id AND thread_id = :thread"),
            dict(id=message_id, thread=thread_id),
        )
    ).one_or_none()
    block: dict[str, Any] = ask.blocks[0] if ask is not None and ask.blocks else {}
    if ask is None or block.get("kind") != "ask" or not block.get("settle_operation"):
        raise LonoraError("ask_not_found", 404)
    if block.get("status") != "pending":
        raise LonoraError("ask_not_answerable", 409)
    if answer not in {action for action, _ in SETTLE_ACTIONS}:
        raise LonoraError("ask_choice_invalid", 400)
    operation_id = block["settle_operation"]["operation_id"]
    row = await session.get(TradingJournalRow, operation_id)
    if row is None or row.owner_id != user_id:
        raise LonoraError("operation_not_found", 404)
    await owned_space(session, user_id, row.account_id)
    # The journal row is locked before the ask is written, as in every other path.
    await attest_operation(
        session,
        user_id,
        operation_id,
        OperationResolution.model_validate({"outcome": answer}),
        {"kind": "user", "user_id": user_id, "via": "ask_block"},
    )
    if answer != "unknown":
        await _answer_ask(session, thread_id, ask.agent_id, operation_id, answer)


def install_system_messages() -> None:
    """Under the v2 engine: the journal posts a confirmed operation's receipt and follows an
    uncertain one's Settle ask."""
    install_receipt_writer(post_trade_receipt)
    install_operation_follower(follow_operation)
