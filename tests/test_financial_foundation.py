"""Run the standalone financial fixtures through pytest's financial marker."""

import os
import sys
from pathlib import Path

import pytest
from run_foundation_checks import run_isolated
from sqlalchemy.engine import make_url

# The workspace Docker acceptance needs a server image and a root loop mount. Its
# offline egress tests are selected separately by the financial marker.
CHECKS = (
    "check_account_recovery.py",
    "check_agent_market.py",
    "check_bound_market.py",
    "check_broker_connection_backfill_race.py",
    "check_broker_connection_uniqueness.py",
    "check_broker_discovery.py",
    "check_broker_history.py",
    "check_broker_orders.py",
    "check_broker_recovery.py",
    "check_close_wake.py",
    "check_execution_quality.py",
    "check_execution_receipts.py",
    "check_execution_receipts_migration.py",
    "check_execution_recovery.py",
    "check_market_analysis.py",
    "check_market_health.py",
    "check_market_runtime.py",
    "check_market_structure.py",
    "check_metaapi_adapter.py",
    "check_metaapi_discovery.py",
    "check_metaapi_transport.py",
    "check_owner_trades.py",
    "check_pending_orders.py",
    "check_position_sizing.py",
    "check_settle_card_migration.py",
    "check_trading.py",
    *(p.name for p in sorted(Path(__file__).parent.glob("check_chart_*.py"))),
)


@pytest.mark.financial
@pytest.mark.parametrize("check", CHECKS)
def test_financial_foundation(check: str) -> None:
    url = os.environ.get("LONORA_DATABASE_URL")
    if not url:
        pytest.skip("Financial integrations need a disposable PostgreSQL server.")
    run_isolated(make_url(url), [sys.executable, f"tests/{check}"])
