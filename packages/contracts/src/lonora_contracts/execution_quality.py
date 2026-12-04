"""Server-owned execution policy and measured, broker-neutral evidence."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import AwareDatetime, Field

from .account import AccountState, Order, Position
from .domain import Contract
from .market import Instrument, Quote
from .market_health import HealthSnapshot


class ExecutionPolicy(Contract):
    quote_max_age_seconds: int = Field(default=60, ge=1, le=60)
    account_max_age_seconds: int = Field(default=60, ge=1, le=60)


class ExposureBucket(Contract):
    symbol: str
    direction: Literal["buy", "sell", "unknown"]
    position_volume: Decimal = Decimal(0)
    pending_volume: Decimal = Decimal(0)
    positions: int = 0
    orders: int = 0
    unprotected_positions: int = 0


class ExposureSnapshot(Contract):
    account_id: str
    observed_at: datetime
    currency: str
    equity: Decimal
    margin: Decimal
    free_margin: Decimal
    buckets: list[ExposureBucket]
    # A single quote's tick values cannot value the entire cross-symbol portfolio.
    # Never add raw lots across unrelated symbols or label them monetary risk.
    notional: None = None
    monetary_stop_risk: None = None


class ExecutionSnapshot(Contract):
    account: AccountState
    positions: list[Position]
    orders: list[Order]
    quote: Quote | None = None
    instrument: Instrument | None = None
    observed_at: datetime


class StopExposure(Contract):
    currency: str
    observed_at: datetime
    open_positions: Decimal | None
    pending_orders: Decimal | None
    gross_stop_loss: Decimal | None
    unpriced_positions: int
    unpriced_orders: int


class OrderEconomics(Contract):
    currency: str
    entry_price: Decimal
    modeled_stop_loss: Decimal | None = None
    modeled_take_profit: Decimal | None = None
    immediate_spread_cost: Decimal | None = None
    standalone_required_margin: Decimal | None = None
    free_margin: Decimal


class ExecutionQuality(Contract):
    state: Literal["executable", "revalidate", "blocked", "expired", "invalidated"]
    reasons: list[str] = Field(default_factory=list)
    observed_at: datetime
    spread: Decimal | None = None
    spread_reference: Decimal | None = None
    liquidity: Literal["unknown"] = "unknown"
    health: list[HealthSnapshot] = Field(default_factory=list[HealthSnapshot])
    submission_price: Decimal | None = None
    planned_price: Decimal | None = None
    adverse_price_drift: Decimal | None = None
    quote_observed_at: datetime | None = None
    exposure: ExposureSnapshot
    order_economics: OrderEconomics | None = None


class PerformanceRead(Contract):
    """Narrow your results to one account or symbol, group them, and choose the window."""

    account_id: str | None = None
    symbol: str | None = None
    group_by: Literal["label", "symbol", "session", "side", "label_symbol"] = "label"
    # Closes at or after this instant (with its time zone); no window when absent.
    since: AwareDatetime | None = None
    # team: every agent's closes; for Lonora, per agent and the owner's own tickets.
    scope: Literal["own", "team"] = "own"
