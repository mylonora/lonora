"""The outcome of operations a run may already have sent (10 §8.3): read, never resend."""

import asyncio

from lonora_adapters.brokers.base import BrokerManager
from lonora_contracts.trading import TERMINAL_STATUSES, TradeResult
from lonora_db.client import Database
from lonora_db.schema import TradingJournalRow

from .execution import receipt
from .reconciliation import OBSERVATION_TIMEOUT_SECONDS, observe_operation, settle


async def receipt_or_reconcile(
    db: Database, brokers: BrokerManager, owner_id: str, operation_ids: list[str]
) -> list[TradeResult]:
    """For each id: a terminal row's receipt; an unsettled row gets one observation pass
    (no broker mutation) and then its receipt; an id never reserved is known not sent.
    Never calls ``broker.execute``."""
    results: list[TradeResult] = []
    for operation_id in operation_ids:
        async with db.sessions() as session:
            row = await session.get(TradingJournalRow, operation_id)
        if row is None or row.owner_id != owner_id:
            results.append(
                TradeResult(
                    operation_id=operation_id, status="failed", code="operation_not_reserved"
                )
            )
            continue
        if row.status not in TERMINAL_STATUSES:
            try:
                async with asyncio.timeout(OBSERVATION_TIMEOUT_SECONDS):
                    broker = await brokers.get(owner_id, row.account_id)
                    observed = await observe_operation(broker, row)
            except Exception:
                observed = None  # An unreachable broker is no evidence either way.
            if observed is not None:
                await settle(db, operation_id, observed)
            async with db.sessions() as session:
                row = await session.get(TradingJournalRow, operation_id)
            assert row is not None
        results.append(receipt(row))
    return results
