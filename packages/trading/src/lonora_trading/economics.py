"""Broker units for pricing protected risk and checking available margin."""

import asyncio
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal, localcontext
from typing import Literal, NamedTuple

from lonora_adapter_kit.broker import BrokerStateReader, InstrumentCatalog, MarginReader
from lonora_contracts.account import AccountState
from lonora_contracts.domain import utcnow
from lonora_contracts.market import Instrument, Quote
from lonora_core.user_error import LonoraError
from lonora_market.health import assess_quote

FOREX_MODES = frozenset({"SYMBOL_CALC_MODE_FOREX", "SYMBOL_CALC_MODE_FOREX_NO_LEVERAGE"})
LINEAR_MODES = FOREX_MODES | {
    "SYMBOL_CALC_MODE_CFD",
    "SYMBOL_CALC_MODE_CFDINDEX",
    "SYMBOL_CALC_MODE_CFDLEVERAGE",
    "SYMBOL_CALC_MODE_EXCH_STOCKS",
    "SYMBOL_CALC_MODE_EXCH_STOCKS_MOEX",
}


class TickValues(NamedTuple):
    loss: Decimal | None
    profit: Decimal | None


def tick_values(
    instrument: Instrument,
    quote: Quote,
    currency: str,
    *,
    conversion: Quote | None = None,
    inverse: bool = False,
) -> TickValues:
    loss = quote.loss_tick_value if quote.tick_value_basis == "account_currency_per_lot" else None
    profit = (
        quote.profit_tick_value if quote.tick_value_basis == "account_currency_per_lot" else None
    )
    loss = loss if loss is not None and loss.is_finite() and loss > 0 else None
    profit = profit if profit is not None and profit.is_finite() and profit > 0 else None
    contract = instrument.contract_size
    if (
        (loss is not None and profit is not None)
        or instrument.price_calculation_mode not in LINEAR_MODES
        or contract is None
        or instrument.profit_currency is None
        or (instrument.profit_currency != currency and conversion is None)
    ):
        return TickValues(loss, profit)
    if any(not bounded_positive(value) for value in (contract, instrument.tick_size)):
        return TickValues(loss, profit)
    with localcontext() as context:
        context.prec = 512
        unit = instrument.tick_size * contract
        if conversion is None:
            return TickValues(loss or unit, profit or unit)
        if inverse:
            # A liability costs the inverse bid; proceeds realize the inverse ask.
            context.prec = 64
            context.rounding = ROUND_CEILING
            liability = loss or unit / conversion.bid
            context.rounding = ROUND_FLOOR
            return TickValues(liability, profit or unit / conversion.ask)
        return TickValues(loss or unit * conversion.ask, profit or unit * conversion.bid)


def bounded_positive(value: Decimal) -> bool:
    return (
        value.is_finite()
        and value > 0
        and abs(value.adjusted()) <= 128
        and len(value.as_tuple().digits) <= 512
    )


async def broker_tick_values(
    broker: BrokerStateReader, account: AccountState, instrument: Instrument, quote: Quote
) -> TickValues:
    values = tick_values(instrument, quote, account.currency)
    currency = instrument.profit_currency
    if (
        all(value is not None for value in values)
        or not isinstance(broker, InstrumentCatalog)
        or instrument.price_calculation_mode not in LINEAR_MODES
        or instrument.contract_size is None
        or not currency
        or currency == account.currency
        or not account.currency.strip()
    ):
        return values
    try:
        async with asyncio.timeout(5):
            candidates = await broker.instruments()
            for pair in sorted(candidates, key=lambda value: value.symbol):
                if pair.price_calculation_mode not in FOREX_MODES or {
                    pair.base_currency,
                    pair.profit_currency,
                } != {currency, account.currency}:
                    continue
                try:
                    conversion = await broker.quote(pair.symbol)
                except LonoraError:
                    continue
                health = assess_quote(
                    conversion,
                    account_id=account.id,
                    symbol=pair.symbol,
                    now=utcnow(),
                    maximum_age_seconds=60,
                )
                if health.healthy and all(
                    bounded_positive(v) for v in (conversion.bid, conversion.ask)
                ):
                    return tick_values(
                        instrument,
                        quote,
                        account.currency,
                        conversion=conversion,
                        inverse=pair.base_currency == account.currency,
                    )
    except (LonoraError, TimeoutError):
        pass
    return values


def modeled_pnl(
    *,
    side: Literal["buy", "sell"],
    entry: Decimal,
    exit_price: Decimal,
    volume: Decimal,
    tick_size: Decimal,
    values: TickValues,
) -> Decimal | None:
    """Account-currency P&L rounded against the position to observable ticks."""
    if any(not bounded_positive(value) for value in (entry, exit_price, volume, tick_size)):
        return None
    with localcontext() as context:
        context.prec = 512
        change = (exit_price - entry) * (1 if side == "buy" else -1)
        if not change:
            return Decimal(0)
        losing = change < 0
        value = values.loss if losing else values.profit
        if value is None or not bounded_positive(value):
            return None
        ticks = (abs(change) / tick_size).to_integral_value(
            rounding=ROUND_CEILING if losing else ROUND_FLOOR
        )
        return ticks * value * volume * (-1 if losing else 1)


async def broker_required_margin(
    broker: MarginReader, symbol: str, side: Literal["buy", "sell"], volume: Decimal, price: Decimal
) -> Decimal | None:
    try:
        async with asyncio.timeout(10):
            margin = await broker.required_margin(symbol, side, volume, price)
    except (LonoraError, TimeoutError):
        return None
    return margin if margin is not None and margin.is_finite() and margin >= 0 else None
