"""Read-only broker-unit sizing; an estimate cannot authorize execution."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import Field, model_validator

from .domain import Contract
from .market import Instrument


class PositionSizingRequest(Contract):
    account_id: str = Field(min_length=1, max_length=80)
    symbol: str = Field(min_length=1, max_length=80)
    side: Literal["buy", "sell"]
    risk_budget: Decimal = Field(gt=0)
    currency: str = Field(min_length=1, max_length=80)
    stop_loss: Decimal = Field(gt=0)


class PositionCalc(PositionSizingRequest):
    """market_position_size: `size` is the sizing estimate; the other calculations are
    read-only economics (10 §6.4). Each asks only for the fields it uses."""

    calculate: Literal["size", "pnl", "margin", "tick_values"] = "size"
    side: Literal["buy", "sell"] | None = None  # type: ignore[assignment]
    risk_budget: Decimal | None = Field(default=None, gt=0)  # type: ignore[assignment]
    currency: str | None = Field(default=None, min_length=1, max_length=80)  # type: ignore[assignment]
    stop_loss: Decimal | None = Field(default=None, gt=0)  # type: ignore[assignment]
    entry: Decimal | None = Field(default=None, gt=0)
    exit_price: Decimal | None = Field(default=None, gt=0)
    volume: Decimal | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def _fields_of_calculation(self) -> "PositionCalc":
        needed = {
            "size": ("side", "risk_budget", "currency", "stop_loss"),
            "pnl": ("side", "entry", "exit_price", "volume"),
            "margin": ("side", "volume"),
            "tick_values": (),
        }[self.calculate]
        missing = [name for name in needed if getattr(self, name) is None]
        if missing:
            raise ValueError(f"calculate={self.calculate} needs {', '.join(missing)}")
        return self


class PositionSizingResult(Contract):
    account_id: str
    currency: str
    symbol: str
    side: Literal["buy", "sell"]
    risk_budget: Decimal = Field(gt=0)
    entry: Decimal = Field(gt=0)
    stop_loss: Decimal = Field(gt=0)
    volume: Decimal = Field(gt=0)
    modeled_stop_loss: Decimal = Field(gt=0)
    per_lot_stop_loss: Decimal = Field(gt=0)
    tick_size: Decimal = Field(gt=0)
    loss_tick_value: Decimal = Field(gt=0)
    tick_value_basis: Literal["account_currency_per_lot"] = "account_currency_per_lot"
    quote_at: datetime
    account_at: datetime
    observed_at: datetime
    source: str
    instrument: Instrument
    execution_authorized: Literal[False] = False
    exclusions: tuple[str, ...] = ("gaps", "slippage", "commission", "swap", "margin_validation")
