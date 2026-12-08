"""A sizing estimate is read-only and never creates an execution proposal."""

import asyncio
from typing import Any

from lonora_adapter_kit.broker import MarginReader
from lonora_contracts.position_sizing import PositionCalc, PositionSizingRequest
from lonora_trading.economics import broker_required_margin, broker_tick_values, modeled_pnl
from lonora_trading.position_sizing import position_size

from .base import Tool
from .context import ToolContext
from .symbols import order_symbol


async def size(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    request = PositionCalc.model_validate(args)
    # An estimate is a read: any owned account and symbol (the broker lookup checks ownership).
    broker = await context.brokers.get(context.owner_id, request.account_id)
    symbol = await order_symbol(broker, request.symbol)
    if request.calculate == "size":
        fields = request.model_dump(exclude={"calculate", "entry", "exit_price", "volume"})
        sizing = PositionSizingRequest.model_validate({**fields, "symbol": symbol})
        return (await position_size(broker, sizing)).model_dump(mode="json")
    instrument = await broker.instrument(symbol)
    account, quote = await asyncio.gather(broker.account(), broker.quote(symbol))
    result: dict[str, Any] = {
        "account_id": request.account_id,
        "symbol": symbol,
        "currency": account.currency,
        "calculate": request.calculate,
    }
    if request.calculate == "margin":
        assert request.side is not None and request.volume is not None
        price = request.entry or (quote.ask if request.side == "buy" else quote.bid)
        margin = (
            await broker_required_margin(broker, symbol, request.side, request.volume, price)
            if isinstance(broker, MarginReader)
            else None
        )
        return {**result, "price": str(price), "volume": str(request.volume), "margin": margin}
    values = await broker_tick_values(broker, account, instrument, quote)
    result.update(
        tick_size=str(instrument.tick_size),
        loss_tick_value=values.loss,
        profit_tick_value=values.profit,
    )
    if request.calculate == "tick_values":
        return result
    assert request.side and request.entry and request.exit_price and request.volume
    pnl = modeled_pnl(
        side=request.side,
        entry=request.entry,
        exit_price=request.exit_price,
        volume=request.volume,
        tick_size=instrument.tick_size,
        values=values,
    )
    return {**result, "pnl": pnl}


def tools() -> list[Tool]:
    return [
        Tool(
            "market_position_size",
            "Broker-unit calculations for one exact symbol, all read-only. calculate=size "
            "(default) estimates a broker-valid market volume from risk_budget and an explicit "
            "stop_loss using fresh broker tick values; currency must exactly match the account "
            "currency, including cent units, with no FX conversion; it includes spread but "
            "excludes gaps, slippage, commissions, swap and margin, and is not a maximum-loss "
            "guarantee. calculate=pnl models the account-currency result of side, volume, entry "
            "and exit_price, rounded against the position to whole ticks. calculate=margin asks "
            "the broker for the margin of side and volume at entry (default: the current quote). "
            "calculate=tick_values returns the per-lot loss and profit value of one tick in "
            "account currency. A value the broker cannot give is null. Nothing is sent.",
            PositionCalc,
            size,
            read_only=True,
        )
    ]
