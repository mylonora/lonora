"""Account-wide broker exposure, by exact symbol and modeled loss at stop prices."""

import asyncio
from decimal import Decimal, localcontext
from typing import Literal

from lonora_adapter_kit.broker import BrokerStateReader
from lonora_contracts.account import AccountState, Order, Position
from lonora_contracts.domain import utcnow
from lonora_contracts.execution_quality import (
    ExecutionSnapshot,
    ExposureBucket,
    ExposureSnapshot,
    StopExposure,
)
from lonora_contracts.market import Instrument, Quote
from lonora_core.user_error import LonoraError
from lonora_market.health import assess_account, assess_quote

from .economics import TickValues, broker_tick_values, modeled_pnl

ENTRY_ACTIONS = {"buy", "sell", "buy_limit", "sell_limit", "buy_stop", "sell_stop"}


def direction(side: str) -> Literal["buy", "sell", "unknown"]:
    side = side.removeprefix("ORDER_TYPE_").casefold()
    return "buy" if side.startswith("buy") else "sell" if side.startswith("sell") else "unknown"


def account_exposure(snapshot: ExecutionSnapshot) -> ExposureSnapshot:
    buckets: dict[tuple[str, str], ExposureBucket] = {}
    for position in snapshot.positions:
        side = direction(position.side)
        key = position.symbol, side
        bucket = buckets.setdefault(
            key,
            ExposureBucket(symbol=position.symbol, direction=side),
        )
        bucket.position_volume += position.volume
        bucket.positions += 1
        bucket.unprotected_positions += int(position.stop_loss is None)
    for order in snapshot.orders:
        side = direction(order.side)
        key = order.symbol, side
        bucket = buckets.setdefault(
            key,
            ExposureBucket(symbol=order.symbol, direction=side),
        )
        bucket.pending_volume += order.volume
        bucket.orders += 1
    return ExposureSnapshot(
        account_id=snapshot.account.id,
        observed_at=snapshot.observed_at,
        currency=snapshot.account.currency,
        equity=snapshot.account.equity,
        margin=snapshot.account.margin,
        free_margin=snapshot.account.free_margin,
        buckets=[buckets[key] for key in sorted(buckets)],
    )


async def account_stop_exposure(
    broker: BrokerStateReader, account: AccountState, positions: list[Position], orders: list[Order]
) -> StopExposure:
    """Positions use liquidation quotes; pending orders use their proposed entries."""
    resources: dict[str, tuple[Instrument, Quote, TickValues]] = {}
    read_slots = asyncio.Semaphore(4)

    async def read(symbol: str) -> None:
        async with read_slots:
            try:
                instrument, quote = await asyncio.gather(
                    broker.instrument(symbol), broker.quote(symbol)
                )
                if instrument.symbol == symbol and quote.symbol == symbol:
                    resources[symbol] = (
                        instrument,
                        quote,
                        await broker_tick_values(broker, account, instrument, quote),
                    )
            except LonoraError:
                pass

    symbols = {ticket.symbol for ticket in (*positions, *orders) if ticket.stop_loss is not None}
    try:
        async with asyncio.timeout(8), asyncio.TaskGroup() as group:
            for symbol in sorted(symbols):
                group.create_task(read(symbol))
    except TimeoutError:
        pass  # Keep complete reads and mark the remaining tickets as unpriced.
    now = utcnow()
    account_healthy = assess_account(
        account, account_id=account.id, now=now, maximum_age_seconds=60
    ).healthy and bool(account.currency.strip())
    current = {
        symbol: (instrument, quote, values)
        for symbol, (instrument, quote, values) in resources.items()
        if assess_quote(
            quote, account_id=account.id, symbol=symbol, now=now, maximum_age_seconds=60
        ).healthy
    }

    def at_stop(ticket: Position | Order) -> Decimal | None:
        market = current.get(ticket.symbol)
        side = direction(ticket.side)
        if not account_healthy or market is None or ticket.stop_loss is None or side == "unknown":
            return None
        instrument, quote, values = market
        entry = (
            ticket.price
            if isinstance(ticket, Order)
            else (quote.bid if side == "buy" else quote.ask)
        )
        pnl = modeled_pnl(
            side=side,
            entry=entry,
            exit_price=ticket.stop_loss,
            volume=ticket.volume,
            tick_size=instrument.tick_size,
            values=values,
        )
        # A crossed stop has no reliable modeled liquidation value.
        return -pnl if pnl is not None and pnl < 0 else None

    position_losses = [at_stop(position) for position in positions]
    order_losses = [at_stop(order) for order in orders]
    missing_positions = position_losses.count(None)
    missing_orders = order_losses.count(None)
    with localcontext() as context:
        context.prec = 512
        position_total = (
            None
            if missing_positions
            else sum((loss for loss in position_losses if loss is not None), Decimal(0))
        )
        order_total = (
            None
            if missing_orders
            else sum((loss for loss in order_losses if loss is not None), Decimal(0))
        )
        aggregate = (
            position_total + order_total
            if position_total is not None and order_total is not None
            else None
        )
    return StopExposure(
        currency=account.currency,
        observed_at=now,
        open_positions=position_total,
        pending_orders=order_total,
        gross_stop_loss=aggregate,
        unpriced_positions=missing_positions,
        unpriced_orders=missing_orders,
    )
