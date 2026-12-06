"""Subscription, balance, payments and usage for the Billing screen (07 §4.15). v2 only."""

import csv
import io
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, Response
from lonora_agent.models.billing.config_sync import billing_sync
from lonora_agent.models.billing.payments import submit_payment
from lonora_agent.models.billing.subscription import Subscription, subscription_active
from lonora_agent.models.config import load_current_config
from lonora_auth.identity import OwnerIdentity
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..middleware.auth import require_owner, runtime

router = APIRouter()
NETWORK = "TRON (TRC-20)"
_MICROS = Decimal(1_000_000)
USAGE_COLUMNS = (
    "day",
    "agent_id",
    "operation_kind",
    "calls",
    "input_tokens",
    "output_tokens",
    "cost_usd",
    "legacy_estimate_usd",
)


def usd(micros: int | None) -> str | None:
    """Integer micros as a plain decimal string: 20000000 -> "20", 1500 -> "0.0015"."""
    if micros is None:
        return None
    return format((Decimal(micros) / _MICROS).normalize(), "f")


def _decimal(value: Decimal | None) -> str | None:
    return None if value is None else format(value.normalize(), "f")


async def billing_state(session: AsyncSession) -> dict[str, Any]:
    config = await load_current_config(session)
    account = (
        await session.execute(
            text("""SELECT balance_micros, held_micros, hold_reason, hold_since, config_version,
                last_sync_at FROM ln_credit_accounts WHERE id = 'customer'""")
        )
    ).one()
    sub = (
        await session.execute(
            text("""SELECT status, current_period_end, wallet, recent_payments
                FROM ln_subscription WHERE id = 'customer'""")
        )
    ).one()
    status = sub.status
    if status == "active" and not subscription_active(
        Subscription(status, sub.current_period_end), datetime.now(UTC)
    ):
        status = "expired"
    main = None if config is None else config.offering(config.role_offering_id("main"))
    return {
        "subscription": {
            "status": status,
            "current_period_end": sub.current_period_end,
            "price_usd": None if config is None else _decimal(config.subscription.price_usd),
        },
        "balance": {
            "available_usd": usd(account.balance_micros),
            "held_usd": usd(account.held_micros),
            "hold_reason": account.hold_reason,
            "hold_since": account.hold_since,
        },
        "model": None if main is None else {"display_name": main.display_name},
        "topups": []
        if config is None
        else [
            {"id": t.id, "price_usd": _decimal(t.price_usd), "credit_usd": _decimal(t.credit_usd)}
            for t in config.topups
        ],
        "payment": None if sub.wallet is None else {"wallet": sub.wallet, "network": NETWORK},
        "payments": [_payment(p) for p in sub.recent_payments],
        "config_version": account.config_version,
        "last_sync_at": account.last_sync_at,
    }


def _payment(row: dict[str, Any]) -> dict[str, Any]:
    credit = row.get("credit_micros")
    return {
        "id": row.get("id"),
        "kind": row.get("kind"),
        "option_id": row.get("option_id"),
        "price_usd": None if row.get("price_usd") is None else str(row["price_usd"]),
        "credit_usd": usd(credit) if isinstance(credit, int) else None,
        "tx": row.get("tx"),
        "status": row.get("status"),
        "reason": row.get("reason"),
        "submitted_at": row.get("submitted_at"),
        "decided_at": row.get("decided_at"),
    }


@router.get("/billing")
async def billing(request: Request, owner: OwnerIdentity = Depends(require_owner)) -> Any:
    async with runtime(request).db.sessions() as session:
        return await billing_state(session)


class PaymentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["subscription", "balance"]
    option_id: str | None = Field(default=None, max_length=64)
    tx: str = Field(max_length=80)


@router.post("/billing/payments", status_code=201)
async def payments(
    body: PaymentIn, request: Request, owner: OwnerIdentity = Depends(require_owner)
) -> dict[str, Any]:
    db = runtime(request).db
    async with db.sessions() as session:
        config = await load_current_config(session)
    payment = await submit_payment(config, body.kind, body.option_id, body.tx)
    await billing_sync(db, trigger="on_demand", holds=True)
    return {"payment": _payment(payment)}


@router.post("/billing/refresh")
async def refresh(request: Request, owner: OwnerIdentity = Depends(require_owner)) -> Any:
    db = runtime(request).db
    result = await billing_sync(db, trigger="on_demand", holds=True)
    async with db.sessions() as session:
        state = await billing_state(session)
    if result.ok:
        return state
    # The last known state still comes back, so the screen can show it.
    content = {"code": "billing_site_unavailable", **state}
    return JSONResponse(jsonable_encoder(content), 503)


class UsageFilter(BaseModel):
    start: datetime | None = None
    end: datetime | None = None
    agent_id: str | None = None
    user_id: str | None = None
    operation_kind: str | None = None


def _filter(
    start: datetime | None = Query(default=None, alias="from"),
    end: datetime | None = Query(default=None, alias="to"),
    agent_id: str | None = Query(default=None, max_length=36),
    user_id: str | None = Query(default=None, max_length=36),
    operation_kind: str | None = Query(default=None, max_length=32),
) -> UsageFilter:
    return UsageFilter(
        start=start, end=end, agent_id=agent_id, user_id=user_id, operation_kind=operation_kind
    )


async def usage_rows(session: AsyncSession, f: UsageFilter) -> list[dict[str, Any]]:
    rows = (
        await session.execute(
            text("""SELECT date_trunc('day', created_at AT TIME ZONE 'UTC')::date AS day,
                    agent_id, operation_kind, count(*) AS calls,
                    COALESCE(sum(input_tokens), 0) AS input_tokens,
                    COALESCE(sum(output_tokens), 0) AS output_tokens,
                    sum(cost_usd) FILTER (WHERE billing = 'credits') AS cost_usd,
                    sum(provider_cost_usd) FILTER (WHERE billing = 'legacy-v1')
                        AS legacy_estimate_usd
                FROM ln_usage_records
                WHERE (CAST(:start AS timestamptz) IS NULL OR created_at >= :start)
                  AND (CAST(:end AS timestamptz) IS NULL OR created_at < :end)
                  AND (CAST(:agent AS text) IS NULL OR agent_id = :agent)
                  AND (CAST(:user AS text) IS NULL OR user_id = :user)
                  AND (CAST(:kind AS text) IS NULL OR operation_kind = :kind)
                GROUP BY 1, 2, 3 ORDER BY 1, 2, 3"""),
            {
                "start": f.start,
                "end": f.end,
                "agent": f.agent_id,
                "user": f.user_id,
                "kind": f.operation_kind,
            },
        )
    ).all()
    return [
        {
            "day": row.day.isoformat(),
            "agent_id": row.agent_id,
            "operation_kind": row.operation_kind,
            "calls": row.calls,
            "input_tokens": int(row.input_tokens),
            "output_tokens": int(row.output_tokens),
            "cost_usd": _decimal(row.cost_usd),
            "legacy_estimate_usd": _decimal(row.legacy_estimate_usd),
        }
        for row in rows
    ]


@router.get("/usage")
async def usage(
    request: Request,
    f: UsageFilter = Depends(_filter),
    owner: OwnerIdentity = Depends(require_owner),
) -> dict[str, Any]:
    async with runtime(request).db.sessions() as session:
        rows = await usage_rows(session, f)
    total = sum((Decimal(r["cost_usd"]) for r in rows if r["cost_usd"] is not None), Decimal(0))
    return {"rows": rows, "total_usd": _decimal(total)}


def _cell(value: object) -> str:
    cell = "" if value is None else str(value)
    return "'" + cell if cell[:1] in ("=", "+", "-", "@") else cell


@router.get("/usage/export.csv")
async def usage_csv(
    request: Request,
    f: UsageFilter = Depends(_filter),
    owner: OwnerIdentity = Depends(require_owner),
) -> Response:
    async with runtime(request).db.sessions() as session:
        rows = await usage_rows(session, f)
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(USAGE_COLUMNS)
    for row in rows:
        writer.writerow([_cell(row[c]) for c in USAGE_COLUMNS])
    return Response(
        content=out.getvalue().encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="lonora-usage.csv"'},
    )
