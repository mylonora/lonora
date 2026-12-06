"""Submit a subscription month or a top-up transfer to the site for staff to verify (07 §4.10.4).

This never writes the ledger: the balance changes only when the verified purchase arrives
through ``billing_sync``.
"""

import re
from collections.abc import Awaitable, Callable
from typing import Any, Literal, cast

from lonora_core.user_error import LonoraError

from ..config import BillingConfig
from .config_sync import site_answer

PaymentKind = Literal["subscription", "balance"]
SiteAnswer = Callable[[dict[str, Any]], Awaitable[tuple[int, dict[str, Any]] | None]]
_TX = re.compile(r"^[0-9a-f]{64}$")
_SITE_ERRORS = {
    "tx": 400,
    "option": 400,
    "tx_used": 409,
    "no_wallet": 409,
    "no_config": 409,
    "rate_limited": 429,
}


def normalize_tx(tx: str) -> str:
    value = tx.strip().lower().removeprefix("0x")
    if not _TX.fullmatch(value):
        raise LonoraError("tx", 400)
    return value


async def submit_payment(
    config: BillingConfig | None,
    kind: PaymentKind,
    option_id: str | None,
    tx: str,
    *,
    site: SiteAnswer = site_answer,
) -> dict[str, Any]:
    """The payment the site recorded, or the site's refusal under the same code."""
    if config is None:
        raise LonoraError("no_config", 409)
    if kind == "balance":
        if not any(topup.id == option_id for topup in config.topups):
            raise LonoraError("option", 400)
    elif option_id is not None:
        raise LonoraError("option", 400)
    body: dict[str, Any] = {"op": "payment_submit", "kind": kind, "tx": normalize_tx(tx)}
    if option_id is not None:
        body["option_id"] = option_id
    answer = await site(body)
    if answer is None or answer[0] >= 500:
        raise LonoraError("billing_site_unavailable", 503)
    status, data = answer
    payment = data.get("payment")
    if status == 200 and isinstance(payment, dict):
        return cast(dict[str, Any], payment)
    error = data.get("error")
    if isinstance(error, str) and error in _SITE_ERRORS:
        raise LonoraError(error, _SITE_ERRORS[error])
    raise LonoraError("billing_site_unavailable", 503)
