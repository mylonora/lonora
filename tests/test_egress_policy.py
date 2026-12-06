"""Broker hosts are unreachable from every server-side web path (10 §9)."""

from decimal import Decimal
from typing import Any, cast

import pytest
from lonora_adapters.brokers.relay import RelayedBroker
from lonora_adapters.mcp.transport import HttpMcpTransport
from lonora_contracts.trading import TradeRequest
from lonora_core.user_error import LonoraError
from lonora_security.egress import broker_host_denied
from lonora_security.network import validate_public_url
from lonora_security.public_http import public_address

BROKER_URL = "https://mt-client-api-v1.new-york.agiliumtrade.ai/users/current/accounts"


@pytest.mark.parametrize(
    "host",
    [
        "agiliumtrade.ai",
        "mt-client-api-v1.new-york.agiliumtrade.ai",
        "MT-CLIENT-API-V1.New-York.AgiliumTrade.AI",
        "agiliumtrade.ai.",
    ],
)
def test_broker_hosts_are_denied(host: str) -> None:
    assert broker_host_denied(host)


@pytest.mark.parametrize(
    "host", ["example.com", "notagiliumtrade.ai", "agiliumtrade.ai.example.com"]
)
def test_other_hosts_are_not_denied(host: str) -> None:
    assert not broker_host_denied(host)


@pytest.mark.asyncio
@pytest.mark.parametrize("check", [validate_public_url, public_address])
async def test_validators_refuse_broker_hosts_before_dns(check: Any) -> None:
    with pytest.raises(LonoraError) as refused:
        await check(BROKER_URL)
    assert refused.value.code == "egress_broker_denied"


@pytest.mark.asyncio
async def test_mcp_server_cannot_point_at_a_broker() -> None:
    transport = HttpMcpTransport(BROKER_URL)
    with pytest.raises(LonoraError) as refused:
        await transport.request({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert refused.value.code == "egress_broker_denied"


@pytest.mark.asyncio
async def test_relay_never_sends_an_order() -> None:
    broker = RelayedBroker(cast(Any, None), "owner", "connection")
    request = TradeRequest(
        operation_id="op", account_id="a", symbol="EURUSD", action="buy", volume=Decimal("0.01")
    )
    with pytest.raises(LonoraError) as refused:
        await broker.execute(request)
    assert refused.value.code == "broker_send_in_gateway"
