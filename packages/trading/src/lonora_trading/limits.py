"""The owner's trading limits (10 §7): the only trading-specific restriction, set by the owner.

The door reads them fresh before every agent send; the owner's own orders and closes, and
every risk-reducing request, are never limited.
"""

import logging
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from lonora_contracts.account import AccountState
from lonora_contracts.domain import new_id
from lonora_contracts.execution_quality import ExecutionSnapshot
from lonora_contracts.trading import TradeRequest, TradingLimits
from lonora_core.user_error import LonoraError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .exposure import ENTRY_ACTIONS, account_exposure

log = logging.getLogger("lonora.trading.limits")
LIMIT_FIELDS = tuple(TradingLimits.model_fields)


@dataclass(frozen=True)
class LimitVerdict:
    code: str | None  # None: within limits
    evidence: dict[str, Any]


@dataclass(frozen=True)
class AccountLimits:
    limits: TradingLimits
    timezone: str  # the space owner's: the daily loss counts from their midnight


def amount(value: Decimal) -> str:
    return format(value.normalize(), "f")


def daily_loss(account: AccountState, realized_today: Decimal) -> Decimal:
    floating = account.equity - account.balance
    return max(Decimal(0), -(realized_today + floating))


def evaluate_limits(
    request: TradeRequest,
    snapshot: ExecutionSnapshot,
    limits: TradingLimits | None,
    *,
    reducing: bool,
    realized_today: Decimal,
) -> LimitVerdict:
    """Pure: the first limit the request would break, if any (10 §7.3)."""
    if limits is None or reducing:
        return LimitVerdict(None, {})
    if limits.allowed_symbols is not None and request.symbol not in limits.allowed_symbols:
        return LimitVerdict(
            "trading_limit_symbol",
            {"symbol": request.symbol, "allowed_symbols": limits.allowed_symbols},
        )
    volume = request.volume if request.action in ENTRY_ACTIONS else None
    if limits.max_lots_per_order is not None and volume is not None:
        if volume > limits.max_lots_per_order:
            return LimitVerdict(
                "trading_limit_order_lots",
                {"max": amount(limits.max_lots_per_order), "volume": amount(volume)},
            )
    if limits.max_open_lots is not None and volume is not None:
        buckets = account_exposure(snapshot).buckets
        total = sum((b.position_volume + b.pending_volume for b in buckets), volume)
        if total > limits.max_open_lots:
            return LimitVerdict(
                "trading_limit_open_lots",
                {"max": amount(limits.max_open_lots), "total": amount(total)},
            )
    if limits.max_daily_loss is not None:
        loss = daily_loss(snapshot.account, realized_today)
        if loss >= limits.max_daily_loss:
            return LimitVerdict(
                "trading_limit_daily_loss",
                {
                    "max": amount(limits.max_daily_loss),
                    "loss": amount(loss),
                    "currency": snapshot.account.currency,
                },
            )
    return LimitVerdict(None, {})


_SELECT = """SELECT l.space_id, l.trading_account_id, l.max_lots_per_order, l.max_open_lots,
    l.max_daily_loss, l.allowed_symbols, l.updated_at, u.timezone
    FROM ln_trading_limits l
    JOIN ln_spaces s ON s.id = l.space_id
    JOIN ln_users u ON u.id = s.owner_user_id"""


def _limits(row: Any) -> TradingLimits:
    return TradingLimits(
        max_lots_per_order=row.max_lots_per_order,
        max_open_lots=row.max_open_lots,
        max_daily_loss=row.max_daily_loss,
        allowed_symbols=list(row.allowed_symbols) if row.allowed_symbols is not None else None,
    )


async def account_limits(session: AsyncSession, account_id: str) -> AccountLimits | None:
    row = (
        await session.execute(
            text(_SELECT + " WHERE l.trading_account_id = :account"), {"account": account_id}
        )
    ).first()
    return AccountLimits(_limits(row), row.timezone) if row is not None else None


async def realized_today(
    session: AsyncSession, owner_id: str, account_id: str, timezone: str
) -> Decimal:
    """Realized P&L of the account's trades closed since the space owner's midnight."""
    value = await session.scalar(
        text("""SELECT COALESCE(SUM(realized_pnl), 0) FROM ln_closed_trades
            WHERE owner_id = :owner AND account_id = :account
            AND closed_at >= date_trunc('day', now() AT TIME ZONE :tz) AT TIME ZONE :tz"""),
        {"owner": owner_id, "account": account_id, "tz": timezone},
    )
    return Decimal(value or 0)


async def agent_limits(
    session: AsyncSession, owner_id: str, account_id: str, account: AccountState
) -> dict[str, Any] | None:
    """What account_read shows the agent: the limits and today's loss counted against them."""
    stored = await account_limits(session, account_id)
    if stored is None:
        return None
    realized = await realized_today(session, owner_id, account_id, stored.timezone)
    return limits_data(stored.limits, daily_loss(account, realized))


def limits_data(limits: TradingLimits, used: Decimal | None = None) -> dict[str, Any]:
    data = limits.model_dump(mode="json")
    if used is not None:
        data["daily_loss_used"] = amount(used)
    return data


async def space_limits(session: AsyncSession, user_id: str) -> list[dict[str, Any]]:
    """Every account's limits in the spaces this user owns."""
    rows = await session.execute(
        text(
            _SELECT
            + """ JOIN ln_space_members m ON m.space_id = l.space_id
            AND m.user_id = :user AND m.role = 'owner' ORDER BY l.trading_account_id"""
        ),
        {"user": user_id},
    )
    return [
        {
            "account_id": row.trading_account_id,
            "space_id": row.space_id,
            **limits_data(_limits(row)),
        }
        for row in rows
    ]


async def save_limits(
    session: AsyncSession, space_id: str, account_id: str, user_id: str, limits: TradingLimits
) -> None:
    before = await account_limits(session, account_id)
    await session.execute(
        text("""INSERT INTO ln_trading_limits (id, space_id, trading_account_id,
                max_lots_per_order, max_open_lots, max_daily_loss, allowed_symbols, updated_by)
            VALUES (:id, :space, :account, :lots, :open, :loss, :symbols, :user)
            ON CONFLICT (space_id, trading_account_id) DO UPDATE SET
                max_lots_per_order = EXCLUDED.max_lots_per_order,
                max_open_lots = EXCLUDED.max_open_lots,
                max_daily_loss = EXCLUDED.max_daily_loss,
                allowed_symbols = EXCLUDED.allowed_symbols,
                updated_by = EXCLUDED.updated_by, updated_at = now()"""),
        {
            "id": new_id(),
            "space": space_id,
            "account": account_id,
            "lots": limits.max_lots_per_order,
            "open": limits.max_open_lots,
            "loss": limits.max_daily_loss,
            "symbols": limits.allowed_symbols,
            "user": user_id,
        },
    )
    _audit(account_id, user_id, before, limits)


async def remove_limits(
    session: AsyncSession, space_id: str, account_id: str, user_id: str
) -> None:
    before = await account_limits(session, account_id)
    await session.execute(
        text(
            "DELETE FROM ln_trading_limits WHERE space_id = :space AND trading_account_id = :account"
        ),
        {"space": space_id, "account": account_id},
    )
    _audit(account_id, user_id, before, None)


def _audit(
    account_id: str, user_id: str, before: AccountLimits | None, after: TradingLimits | None
) -> None:
    log.info(
        "trading.limits.changed",
        extra={
            "account_id": account_id,
            "user_id": user_id,
            "before": limits_data(before.limits) if before else None,
            "after": limits_data(after) if after else None,
        },
    )


async def owned_space(session: AsyncSession, user_id: str, account_id: str) -> str:
    """The account's space, else the user's personal space, and only when this user owns
    it: members cannot change limits or trade from the owner's controls."""
    space = await session.scalar(
        text("""SELECT m.space_id FROM ln_space_members m
            WHERE m.user_id = :user AND m.role = 'owner' AND m.space_id = COALESCE(
                (SELECT space_id FROM ln_broker_sessions WHERE id = :account),
                (SELECT id FROM ln_spaces WHERE owner_user_id = :user AND kind = 'personal'))"""),
        {"user": user_id, "account": account_id},
    )
    if space is None:
        raise LonoraError("space_owner_required", 403)
    return space
