"""Financial regression selection for the v1 to v2 transformation."""

from fnmatch import fnmatchcase

import pytest

# docs/transformation/10_NATIVE_TRADING_INTEGRATION.md §14.1
FINANCIAL_TESTS = (
    "test_backtesting_excluded.py",
    "test_broker_connect.py",
    "test_broker_connection_identity.py",
    "test_broker_effect_verification.py",
    "test_broker_manage.py",
    "test_broker_relay.py",
    "test_broker_secret_boundary.py",
    "test_chart_*.py",
    "test_closed_trades.py",
    "test_execution_quality.py",
    "test_execution_receipts.py",
    "test_execution_records.py",
    "test_financial_admission.py",
    "test_market_*.py",
    "test_metaapi_*.py",
    "test_position_sizing.py",
    "test_preflight_identity.py",
    "test_tool_execution_core.py",
    "test_tool_loop_execution.py",
    "test_trade_identity.py",
    "test_trade_r.py",
    "test_trade_symbol_strictness.py",
    "test_trading_readiness.py",
    "test_uncertain_outcome.py",
    "test_wait_update_financial_truth.py",
    "test_workspace_service.py",
    # Additional financial and security coverage listed in 12 §11.3.
    "test_auth_rate_limit.py",
    "test_hosted_provisioning.py",
    "test_instrument_resolution.py",
    "test_manual_activity.py",
    "test_public_http.py",
    "test_realized.py",
    "test_secret_redaction.py",
)


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if any(fnmatchcase(item.path.name, pattern) for pattern in FINANCIAL_TESTS):
            item.add_marker(pytest.mark.financial)
