from typing import Any

from lonora_adapter_kit.broker import BrokerAdapter
from lonora_contracts.account import AccountState

from .exposure import account_stop_exposure


async def account_snapshot(
    broker: BrokerAdapter,
    account: AccountState | None = None,
    *,
    include_stop_exposure: bool = False,
) -> dict[str, Any]:
    account = account or await broker.account()
    positions, orders = await broker.positions(), await broker.orders()
    result: dict[str, Any] = {
        "account": account.model_dump(mode="json"),
        "positions": [p.model_dump(mode="json") for p in positions],
        "orders": [o.model_dump(mode="json") for o in orders],
    }
    if include_stop_exposure:
        result["stop_exposure"] = (
            await account_stop_exposure(broker, account, positions, orders)
        ).model_dump(mode="json")
    return result
