"""`lonora-admin`: staff tools run on the host with `docker exec` (07 §4.16).

Only for model credit holds the reconciler could not settle; a balance changes otherwise only
through the admin panel's adjustments.
"""

import argparse
import asyncio
import json
import sys
from decimal import Decimal, InvalidOperation

from lonora_agent.models.credits.ledger import MICROS
from lonora_agent.models.credits.reconciler import settle_for_review
from lonora_db.client import Database
from sqlalchemy import text

from .env import get_settings


def _usd(micros: int | None) -> str | None:
    return None if micros is None else str(Decimal(micros) / MICROS)


async def holds(db: Database, needs_review: bool) -> list[dict[str, object]]:
    async with db.sessions() as session:
        rows = await session.execute(
            text(
                """SELECT id, call_id, run_id, offering_id, amount_micros, reconciliation_state,
                    reconciliation_attempts, created_at
                FROM ln_credit_entries
                WHERE pending AND (NOT :review OR reconciliation_state = 'needs_review')
                ORDER BY created_at"""
            ),
            {"review": needs_review},
        )
        return [
            {
                "entry_id": row.id,
                "call_id": row.call_id,
                "run_id": row.run_id,
                "offering_id": row.offering_id,
                "reserved_usd": _usd(-row.amount_micros),
                "state": row.reconciliation_state,
                "attempts": row.reconciliation_attempts,
                "created_at": row.created_at.isoformat(),
            }
            for row in rows
        ]


async def balance(db: Database) -> dict[str, object]:
    async with db.sessions() as session:
        row = (
            await session.execute(
                text(
                    """SELECT balance_micros, held_micros, hold_reason, config_version,
                        last_sync_at FROM ln_credit_accounts WHERE id = 'customer'"""
                )
            )
        ).one()
    return {
        "available_usd": _usd(row.balance_micros),
        "held_usd": _usd(row.held_micros),
        "hold_reason": row.hold_reason,
        "config_version": row.config_version,
        "last_sync_at": None if row.last_sync_at is None else row.last_sync_at.isoformat(),
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="lonora-admin")
    credits = parser.add_subparsers(dest="area", required=True).add_parser("credits")
    actions = credits.add_subparsers(dest="action", required=True)
    listing = actions.add_parser("holds", help="pending model credit holds")
    listing.add_argument("--needs-review", action="store_true")
    settle = actions.add_parser("settle", help="settle one hold awaiting review")
    settle.add_argument("entry_id")
    settle.add_argument("usd")
    settle.add_argument("--reason", required=True)
    settle.add_argument("--actor", required=True, help="the staff email")
    actions.add_parser("balance", help="the balance, holds and last sync")
    return parser


async def run(args: argparse.Namespace, db: Database) -> object:
    if args.action == "holds":
        return await holds(db, args.needs_review)
    if args.action == "balance":
        return await balance(db)
    try:
        charge = Decimal(args.usd)
    except InvalidOperation as error:
        raise ValueError("usd must be a decimal amount") from error
    async with db.sessions.begin() as session:
        await settle_for_review(
            session, args.entry_id, charge, reason=args.reason, actor=args.actor
        )
    return {"settled": args.entry_id, "charge_usd": str(charge)}


def main(argv: list[str] | None = None) -> None:
    args = _parser().parse_args(argv)

    async def go() -> object:
        db = Database.connect(get_settings().database_url)
        try:
            return await run(args, db)
        finally:
            await db.close()

    try:
        result = asyncio.run(go())
    except (LookupError, ValueError) as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(2) from None
    print(json.dumps(result, indent=2))
