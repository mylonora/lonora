"""What the model reads when the owner's limits stopped an order (10 §7.4, verbatim)."""

from typing import Any, cast

LIMIT_MESSAGES = {
    "trading_limit_symbol": (
        "Nothing was sent. The user's limit for this account allows only these symbols: "
        "{list}. Only the user can change this limit, in the app."
    ),
    "trading_limit_order_lots": (
        "Nothing was sent. The user's limit for this account is {max} lots per order; this "
        "order was {volume}. Only the user can change this limit, in the app."
    ),
    "trading_limit_open_lots": (
        "Nothing was sent. The user's limit for this account is {max} open lots including "
        "pending orders; this order would make {total}. Only the user can change this "
        "limit, in the app."
    ),
    "trading_limit_daily_loss": (
        "Nothing was sent. Today's loss on this account ({loss} {currency}) has reached the "
        "user's daily limit of {max} {currency}. Closing or protecting positions still works. "
        "Only the user can change this limit, in the app."
    ),
}


def limit_message(result: dict[str, Any]) -> str | None:
    """The text for a send the door refused at a limit, from the evidence it recorded."""
    template = LIMIT_MESSAGES.get(str(result.get("code")))
    evidence = result.get("details", {}).get("limit_block")
    if template is None or not isinstance(evidence, dict):
        return None
    facts = dict(cast(dict[str, Any], evidence))
    facts["list"] = ", ".join(facts.get("allowed_symbols") or [])
    try:
        return template.format(**facts)
    except KeyError:
        return None
