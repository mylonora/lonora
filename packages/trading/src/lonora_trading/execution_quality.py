"""Deterministic final execution gate. Policies are loaded from owner settings only."""

from datetime import datetime
from decimal import Decimal
from typing import Any

from lonora_adapter_kit.broker import BrokerStateReader, MarginReader
from lonora_contracts.account import Order, Position
from lonora_contracts.domain import utcnow
from lonora_contracts.execution_quality import (
    ExecutionPolicy,
    ExecutionQuality,
    ExecutionSnapshot,
    OrderEconomics,
)
from lonora_contracts.market import Quote
from lonora_contracts.trading import TradeRequest, TradeResult
from lonora_db.client import Database
from lonora_db.transactions import SettingsRepository, execution_policy_key
from lonora_market.health import assess_account, assess_quote

from .admission import AdmissionBlocked
from .economics import broker_required_margin, broker_tick_values, modeled_pnl
from .exposure import ENTRY_ACTIONS, account_exposure, direction


def policy_key(owner_id: str, account_id: str) -> str:
    return execution_policy_key(owner_id, account_id)


async def execution_policy(db: Database, owner_id: str, account_id: str) -> ExecutionPolicy:
    async with db.sessions() as session:
        payload = await SettingsRepository().get(session, policy_key(owner_id, account_id))
    return ExecutionPolicy.model_validate(payload)


def evaluate_execution(
    request: TradeRequest,
    snapshot: ExecutionSnapshot,
    policy: ExecutionPolicy,
    *,
    planned_quote: Quote | None = None,
    now: datetime | None = None,
    economics: OrderEconomics | None = None,
) -> ExecutionQuality:
    reasons: list[str] = []
    observed_at = now or snapshot.observed_at
    account_health = assess_account(
        snapshot.account,
        account_id=request.account_id,
        now=observed_at,
        maximum_age_seconds=policy.account_max_age_seconds,
    )
    health = [account_health]
    if account_health.state != "healthy":
        reasons.append(account_health.reason_code)
    quote = snapshot.quote
    spread = quote.ask - quote.bid if quote else None
    if quote:
        quote_health = assess_quote(
            quote,
            account_id=request.account_id,
            symbol=request.symbol,
            now=observed_at,
            maximum_age_seconds=policy.quote_max_age_seconds,
        )
        health.append(quote_health)
        if quote_health.state != "healthy":
            reasons.append(quote_health.reason_code)
    planned_price = None
    drift = None
    if quote and planned_quote and request.action in {"buy", "sell"}:
        if planned_quote.symbol != request.symbol:
            reasons.append("planned_symbol_mismatch")
        planned_price = planned_quote.ask if request.action == "buy" else planned_quote.bid
        submission_price = quote.ask if request.action == "buy" else quote.bid
        drift = (submission_price - planned_price) * (1 if request.action == "buy" else -1)
    return ExecutionQuality(
        state="blocked" if reasons else "executable",
        health=health,
        reasons=reasons,
        planned_price=planned_price,
        adverse_price_drift=drift,
        observed_at=observed_at,
        spread=spread,
        exposure=account_exposure(snapshot),
        order_economics=economics,
        quote_observed_at=quote.observed_at if quote else None,
        submission_price=(
            quote.ask
            if request.action == "buy"
            else quote.bid
            if request.action == "sell"
            else None
        )
        if quote
        else None,
    )


async def order_economics(
    broker: BrokerStateReader,
    request: TradeRequest,
    snapshot: ExecutionSnapshot,
    target: Order | Position | None,
    *,
    validate_live: bool,
) -> OrderEconomics | None:
    instrument, quote, account = snapshot.instrument, snapshot.quote, snapshot.account
    if (
        instrument is None
        or quote is None
        or request.action not in ENTRY_ACTIONS | {"modify_order", "modify_position"}
    ):
        return None
    side = direction(target.side if target else request.action)
    volume = target.volume if target else request.volume
    if side == "unknown" or volume is None:
        return None
    close_price = quote.bid if side == "buy" else quote.ask
    market_entry = request.action in {"buy", "sell"}
    pending = request.action not in {"buy", "sell", "modify_position"}
    position_edit = isinstance(target, Position)
    if request.price is not None:
        entry = request.price
    elif isinstance(target, Order):
        entry = target.price
    elif position_edit:
        entry = close_price
    else:
        entry = quote.ask if side == "buy" else quote.bid
    stop = (
        None
        if request.clear_stop_loss
        else request.stop_loss or (target.stop_loss if target else None)
    )
    take_profit = (
        None
        if request.clear_take_profit
        else request.take_profit or (target.take_profit if target else None)
    )
    values = await broker_tick_values(broker, account, instrument, quote)

    def value_at(price: Decimal | None) -> Decimal | None:
        return (
            modeled_pnl(
                side=side,
                entry=entry,
                exit_price=price,
                volume=volume,
                tick_size=instrument.tick_size,
                values=values,
            )
            if price is not None
            else None
        )

    stop_pnl = value_at(stop) if stop else None
    spread_pnl = value_at(close_price) if market_entry else None
    margin = None
    if (market_entry or pending) and isinstance(broker, MarginReader):
        margin = await broker_required_margin(broker, instrument.symbol, side, volume, entry)
    result = OrderEconomics(
        currency=account.currency,
        entry_price=entry,
        modeled_stop_loss=-stop_pnl if stop_pnl is not None else None,
        modeled_take_profit=value_at(take_profit),
        immediate_spread_cost=-spread_pnl if spread_pnl is not None else None,
        standalone_required_margin=margin,
        free_margin=account.free_margin,
    )
    if validate_live:
        code = None
        if not account.currency.strip():
            code = "broker_account_currency_unavailable"
        elif stop and stop_pnl is None:
            code = "broker_stop_economics_unavailable"
        elif (market_entry or pending) and margin is None:
            code = "broker_margin_unavailable"
        elif (
            margin is not None
            and not (snapshot.positions or snapshot.orders)
            and (margin > account.free_margin)
        ):
            # Native standalone margin ignores live positions and orders. With other
            # exposure the broker alone can apply portfolio, hedge and netting offsets.
            code = "broker_free_margin_insufficient"
        if code:
            raise AdmissionBlocked(code, result.model_dump(mode="json"))
    return result


def actual_execution(
    request: TradeRequest, result: TradeResult, quality: ExecutionQuality | None
) -> dict[str, Any]:
    evidence: dict[str, Any] = {"response_received_at": utcnow().isoformat()}
    if quality:
        evidence.update(quality.model_dump(mode="json"))
    # Only broker-supplied fill fields; a pending order price is not an actual fill.
    if result.status == "confirmed" and request.action in {"buy", "sell"}:
        raw = result.details.get("price")
        try:
            fill = Decimal(str(raw)) if raw is not None else None
        except ArithmeticError:
            fill = None
        if fill is not None and fill.is_finite() and fill > 0:
            evidence["actual_fill_price"] = str(fill)
            if quality and quality.submission_price is not None:
                slippage = fill - quality.submission_price
                evidence["adverse_slippage"] = str(
                    slippage if request.action == "buy" else -slippage
                )
                evidence["slippage_unit"] = "price"
        if result.details.get("volume") is not None:
            evidence["broker_reported_volume"] = result.details["volume"]
    return evidence
