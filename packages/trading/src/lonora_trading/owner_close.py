"""The owner's own position close, one position or all of them (10 §3.8).

No run, no approval gate, no model call and no billing check: the owner is the actor and
the journal is the duplicate barrier. Every close still goes through the trading door.
"""

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from lonora_adapters.brokers.base import BrokerManager
from lonora_contracts.trading import TradeRequest, TradeResult
from lonora_core.user_error import LonoraError
from lonora_db.client import Database
from lonora_db.schema import EffectReceiptRow, TradingJournalRow
from lonora_session.idempotency import stable_id
from sqlalchemy.dialects.postgresql import insert

from .execution import receipt

log = logging.getLogger("lonora.trading.owner_close")


@dataclass(frozen=True)
class OwnerTradingContext:
    db: Database
    brokers: BrokerManager
    owner_id: str
    space_id: str
    # The owner's send: the relay for MetaApi accounts, else the door in this process.
    send: Callable[[TradeRequest], Awaitable[TradeResult]]


def owner_close_operation_id(
    space_id: str, account_id: str, position_id: str, client_nonce: str
) -> str:
    return stable_id(space_id, f"owner-close:{account_id}:{position_id}:{client_nonce}")


def owner_close_set_id(space_id: str, account_id: str, client_nonce: str) -> str:
    return stable_id(space_id, f"owner-close-all:{account_id}:{client_nonce}")


def owner_close_set_operation_id(set_id: str, position_id: str) -> str:
    return stable_id(set_id, "close:" + position_id)


async def close_position(
    ctx: OwnerTradingContext, account_id: str, position_id: str, client_nonce: str
) -> TradeResult:
    log.info(
        "trading.owner_close.requested",
        extra={"account_id": account_id, "position_id": position_id, "client_nonce": client_nonce},
    )
    operation = owner_close_operation_id(ctx.space_id, account_id, position_id, client_nonce)
    return await _close(ctx, account_id, position_id, operation, None)


async def close_all(
    ctx: OwnerTradingContext, account_id: str, symbol: str | None, client_nonce: str
) -> dict[str, Any]:
    set_id = owner_close_set_id(ctx.space_id, account_id, client_nonce)
    log.info(
        "trading.owner_close.requested",
        extra={"account_id": account_id, "set_id": set_id, "client_nonce": client_nonce},
    )
    tickets = await _frozen_set(ctx, account_id, symbol, "owner-close-set:" + set_id)
    # One ticket at a time; a failed or uncertain close never holds back the others.
    results = [
        await _close(
            ctx,
            account_id,
            ticket["position_id"],
            owner_close_set_operation_id(set_id, ticket["position_id"]),
            ticket["symbol"],
        )
        for ticket in tickets
    ]
    return {"set_id": set_id, "results": results}


async def _frozen_set(
    ctx: OwnerTradingContext, account_id: str, symbol: str | None, key: str
) -> list[dict[str, str]]:
    """The tickets of the first call; a repeat never adds a position opened since."""
    async with ctx.db.sessions() as session:
        frozen = await session.get(EffectReceiptRow, key)
    if frozen is None:
        broker = await ctx.brokers.get(ctx.owner_id, account_id)
        tickets = [
            {"position_id": p.id, "symbol": p.symbol}
            for p in sorted(await broker.positions(), key=lambda p: p.id)
            if symbol is None or p.symbol == symbol
        ]
        async with ctx.db.sessions() as session, session.begin():
            await session.execute(
                insert(EffectReceiptRow)
                .values(key=key, result={"tickets": tickets})
                .on_conflict_do_nothing(index_elements=["key"])
            )
            frozen = await session.get(EffectReceiptRow, key)
        assert frozen is not None
    return frozen.result["tickets"]


async def _close(
    ctx: OwnerTradingContext,
    account_id: str,
    position_id: str,
    operation_id: str,
    symbol: str | None,
) -> TradeResult:
    if known := await _journal_receipt(ctx, operation_id):
        return known  # A retry or "check result": nothing is read from or sent to the broker.
    if symbol is None:
        broker = await ctx.brokers.get(ctx.owner_id, account_id)
        position = next((p for p in await broker.positions() if p.id == position_id), None)
        if position is None:
            return _not_sent(operation_id, "position_not_found")
        symbol = position.symbol
    request = TradeRequest(
        account_id=account_id,
        operation_id=operation_id,
        action="close_position",
        symbol=symbol,
        position_id=position_id,
    )
    try:
        return await ctx.send(request)
    except LonoraError as error:
        # Once the door reserved it, the journal holds the truth; otherwise nothing was sent.
        return await _journal_receipt(ctx, operation_id) or _not_sent(operation_id, error.code)


async def _journal_receipt(ctx: OwnerTradingContext, operation_id: str) -> TradeResult | None:
    async with ctx.db.sessions() as session:
        row = await session.get(TradingJournalRow, operation_id)
    return receipt(row) if row is not None and row.owner_id == ctx.owner_id else None


def _not_sent(operation_id: str, code: str) -> TradeResult:
    return TradeResult(
        operation_id=operation_id, status="failed", code=code, details={"send_state": "not_sent"}
    )
