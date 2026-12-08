"""Order and account changes of connector `trading` on the v2 path.

The gate already decided whether the call may run (05); the door (`ExecutionService.execute`)
still decides whether it is sent: lease, journal, stale target, price drift, limits (10 §3).
"""

from decimal import Decimal
from typing import Any

from lonora_contracts.agent_errors import RunHistoryWriteError
from lonora_contracts.blocks import TradeOrderFacts
from lonora_contracts.domain import utcnow
from lonora_contracts.trading import (
    TERMINAL_STATUSES,
    ApprovalFacts,
    TradeAnnotation,
    TradeRequest,
    TradeResult,
    TradingLimits,
    judgment_label,
    target_key,
)
from lonora_core.user_error import LonoraError, ToolRefusal
from lonora_db.broker_sessions import BrokerSessionRepository
from lonora_db.schema import EffectReceiptRow, TradingJournalRow
from lonora_session.idempotency import stable_id
from lonora_tools.symbols import canonical_broker_symbol, order_symbol
from lonora_tools.trade import management_snapshot
from lonora_trading.broker_manage import deploy, disconnect, set_enabled
from lonora_trading.idempotency import operation_id
from lonora_trading.limits import account_limits
from lonora_trading.manual_activity import material_state
from lonora_trading.receipts import receipt_or_reconcile

from ....approvals import effects
from ....runs.claim import require_active_lease
from ....runtime.port import CardSummary, ClaimedEffect
from .errors import limit_message

ORDER_SIZE_HINT = (
    "This contract takes sizes from {minimum} to {maximum} in steps of {step}. Nothing was sent."
)
LIMITS_APPLY = "Limits still apply when you allow this: {limits}"
OUTCOME_UNKNOWN_HINT = (
    "Outcome still unknown for {ids}; it is being reconciled. Do not send it again."
)
PRICE_DRIFTED_HINT = (
    "The price moved outside the tolerance since the user approved this. Nothing was sent."
)
SECRET_ENTRY_UNAVAILABLE = {
    "error": "secret_entry_unavailable",
    "message": "Entering a broker password or token in the app is not available yet. "
    "Nothing was changed.",
}
ACTION_WORDS = {
    "buy": "buy",
    "sell": "sell",
    "buy_limit": "buy limit",
    "sell_limit": "sell limit",
    "buy_stop": "buy stop",
    "sell_stop": "sell stop",
    "close_position": "close",
    "modify_position": "change",
    "cancel_order": "cancel order",
    "modify_order": "change order",
}
CLEARABLE = ("clear_stop_loss", "clear_take_profit")


async def _hold_lease(session: Any, context: Any) -> None:
    """The attempt still owns the run; a cancel or a newer attempt has moved its fence."""
    try:
        await require_active_lease(session, context.lease)
    except RunHistoryWriteError:
        raise LonoraError("stale_lease", 409) from None


def _approval(effect: ClaimedEffect) -> ApprovalFacts:
    facts = effect.card_facts or {}
    return ApprovalFacts(
        source=effect.source,
        answered_at=utcnow() if effect.source == "person" else None,
        reference_quote=facts.get("reference_quote"),
        approved_targets=facts.get("approved_targets") or {},
    )


async def _account(context: Any, account_id: str) -> tuple[str, bool]:
    """How the owner knows the account, and whether it is a simulation account."""
    async with context.db.sessions() as session:
        try:
            row = await BrokerSessionRepository().get(session, context.owner_id, account_id)
        except LonoraError:
            return account_id, False
    identity: dict[str, Any] = row.state.get("broker_identity") or {}
    login, server = identity.get("login"), identity.get("server")
    label = f"{login} ({server})" if login and server else str(login or account_id)
    return label, row.payload.get("provider") == "simulation"


async def _order(context: Any, args: dict[str, Any]) -> tuple[TradeRequest, TradeAnnotation, Any]:
    """The request a `trade_execute` call names, exactly as v1 derives it (same operation id)."""
    args = dict(args)
    args.pop("operation_id", None)
    annotation = TradeAnnotation(
        reason=str(args.pop("reason", "") or ""),
        tolerance=args.pop("tolerance", None),
        label=judgment_label(str(args.pop("label", "") or "")),
    )
    key = args.pop("key", None)
    if args.get("thesis_id") is None:
        args.pop("thesis_id", None)
    for field in CLEARABLE:
        if args.get(field) is False:
            args.pop(field)
    broker = None
    managing = args.get("position_id") or args.get("order_id")
    if args.get("symbol") and args.get("account_id"):
        broker = await context.brokers.get(context.owner_id, str(args["account_id"]))
        # A new order names the catalogue's exact symbol; an exit names its ticket's own.
        args["symbol"] = await (canonical_broker_symbol if managing else order_symbol)(
            broker, str(args["symbol"])
        )
    args["operation_id"] = operation_id(context.lease.run_id, context.agent_id, args, key)
    return TradeRequest.model_validate(args), annotation, broker


async def _require_size(broker: Any, request: TradeRequest) -> None:
    """A new order's size must fit the contract; the door's own check still decides."""
    try:
        instrument = await broker.instrument(request.symbol)
        size = Decimal(str(request.volume))
    except Exception:
        return
    minimum, maximum, step = instrument.volume_min, instrument.volume_max, instrument.volume_step
    if minimum <= size <= maximum and (size - minimum) % step == 0:
        return
    raise ToolRefusal(
        "volume_out_of_range" if not minimum <= size <= maximum else "volume_step_mismatch",
        details={
            "class": "input",
            "retryable": False,
            "hint": ORDER_SIZE_HINT.format(minimum=minimum, maximum=maximum, step=step),
        },
    )


async def _send(
    context: Any,
    request: TradeRequest,
    effect: ClaimedEffect,
    expected: dict[str, Any] | None,
    annotation: TradeAnnotation | None = None,
) -> dict[str, Any]:
    async def current() -> None:
        # A cancelled or superseded attempt has lost its fence: nothing is sent for it.
        async with context.db.sessions() as session, session.begin():
            await _hold_lease(session, context)

    try:
        result = await context.trading.execute(
            context.owner_id,
            request,
            context.lease,
            authorization=current,
            expected_target=expected,
            annotation=annotation,
            approval=_approval(effect),
            effect_key=effect.key,
            origin="agent",
        )
    except LonoraError as error:
        hint = PRICE_DRIFTED_HINT if error.code == "approval_price_drifted" else None
        result = TradeResult(
            operation_id=request.operation_id,
            status="failed",
            code=error.code,
            details={"hint": hint} if hint else {},
        )
    data = result.model_dump(mode="json")
    if message := limit_message(data):
        data["details"]["hint"] = message
    return data


async def execute_order(
    context: Any, args: dict[str, Any], effect: ClaimedEffect
) -> dict[str, Any]:
    request, annotation, broker = await _order(context, args)
    async with context.db.sessions() as session:
        recorded = await session.get(TradingJournalRow, request.operation_id) is not None
    opening = not (request.position_id or request.order_id)
    if broker is not None and opening and request.volume is not None and not recorded:
        await _require_size(broker, request)
    expected = await management_snapshot(context, [request])
    await _annotate(context, effect, [request])
    return await _send(context, request, effect, expected.get(target_key(request)), annotation)


def _close_set_key(run_id: str, effect_key: str) -> str:
    return "trade-close-set:" + stable_id(run_id, "approval:" + effect_key)


async def _annotate(context: Any, effect: ClaimedEffect, requests: list[TradeRequest]) -> None:
    """Record the operation ids before the door, so an uncertain call is reconciled by them
    and never sent again (10 §8.2)."""
    async with context.db.sessions() as session, session.begin():
        await _hold_lease(session, context)
        await effects.annotate(
            session, effect.key, {"operation_ids": [r.operation_id for r in requests]}
        )


async def _close_set(context: Any, args: dict[str, Any], effect_key: str) -> list[TradeRequest]:
    """The ticket set of one call, frozen the first time it is read (by the card or the
    run), so a replay never extends it to positions opened later (10 §8.4)."""
    key = _close_set_key(context.lease.run_id, effect_key)
    async with context.db.sessions() as session:
        frozen = await session.get(EffectReceiptRow, key)
    if frozen is not None:
        return [TradeRequest.model_validate(item) for item in frozen.result["requests"]]
    broker = await context.brokers.get(context.owner_id, args["account_id"])
    positions = await broker.positions()
    symbol = args.get("symbol")
    if symbol is not None and not any(p.symbol == symbol for p in positions):
        symbol = await order_symbol(broker, symbol)
    requests = [
        TradeRequest(
            account_id=args["account_id"],
            symbol=p.symbol,
            action="close_position",
            position_id=p.id,
            operation_id=stable_id(context.lease.run_id, "close:" + effect_key + ":" + p.id),
        )
        for p in sorted(positions, key=lambda p: p.id)
        if symbol is None or p.symbol == symbol
    ]
    async with context.db.sessions() as session, session.begin():
        await _hold_lease(session, context)
        stored = await session.get(EffectReceiptRow, key)
        if stored is not None:
            # A concurrent read of this call froze its set first: that set stands.
            return [TradeRequest.model_validate(item) for item in stored.result["requests"]]
        session.add(
            EffectReceiptRow(
                key=key, result={"requests": [r.model_dump(mode="json") for r in requests]}
            )
        )
    return requests


async def close_positions(
    context: Any, args: dict[str, Any], effect: ClaimedEffect
) -> dict[str, Any]:
    requests = await _close_set(context, args, effect.key)
    if not requests:
        return {"results": [], "code": "no_positions"}
    expected = await management_snapshot(context, requests)
    await _annotate(context, effect, requests)
    # Each ticket is its own operation: a failed or uncertain close never holds back the rest.
    return {
        "results": [
            await _send(context, request, effect, expected.get(target_key(request)))
            for request in requests
        ]
    }


async def manage_broker(
    context: Any, args: dict[str, Any], effect: ClaimedEffect
) -> dict[str, Any]:
    action, account_id = args["action"], args["account_id"]
    if action in {"enable", "disable"}:
        return await set_enabled(
            context.db, context.brokers, context.owner_id, account_id, action == "enable"
        )
    if action == "deploy":
        return await deploy(context.db, context.brokers, context.owner_id, account_id)
    if action == "disconnect":
        return await disconnect(context.db, context.brokers, context.owner_id, account_id)
    return SECRET_ENTRY_UNAVAILABLE


async def connect_broker(
    context: Any, args: dict[str, Any], effect: ClaimedEffect
) -> dict[str, Any]:
    return SECRET_ENTRY_UNAVAILABLE


def _price(value: Any) -> str:
    return str(Decimal(str(value)).normalize())


def _order_facts(request: TradeRequest, label: str, simulation: bool) -> TradeOrderFacts | None:
    """The facts of a new order, for the card's header (11 §6.2); changes and closes have none."""
    side, _, kind = request.action.partition("_")
    if side not in {"buy", "sell"} or request.volume is None:
        return None
    return TradeOrderFacts(
        account_label=label,
        symbol=request.symbol,
        side="buy" if side == "buy" else "sell",
        volume=request.volume,
        order_type=kind or "market",
        entry=request.price,
        stop_loss=request.stop_loss,
        take_profit=request.take_profit,
        simulation=simulation,
    )


async def order_card(context: Any, args: dict[str, Any]) -> CardSummary:
    """Built from the resolved request, never from the model's prose (10 §2.3)."""
    request, annotation, broker = await _order(context, args)
    label, simulation = await _account(context, request.account_id)
    volume = f" {_price(request.volume)}" if request.volume is not None else ""
    title = (
        f"Allow trade: {ACTION_WORDS[request.action]}{volume} {request.symbol} "
        f'on account "{label}"?'
    )
    facts: dict[str, Any] = {}
    quote = None
    try:
        quote = await broker.quote(request.symbol) if broker is not None else None
    except Exception:
        quote = None
    if quote is not None:
        facts["reference_quote"] = {"bid": str(quote.bid), "ask": str(quote.ask)}
    if request.position_id or request.order_id:
        try:
            targets = await management_snapshot(context, [request])
        except Exception:
            targets = {}
        facts["approved_targets"] = {k: v for k, v in targets.items() if v is not None}
    async with context.db.sessions() as session:
        stored = await account_limits(session, request.account_id)
    limits = _limits_line(stored.limits) if stored is not None else None
    if order := _order_facts(request, label, simulation):
        # The header shows the order and the detail is the agent's own words alone (11 §6.2), so
        # what the server says about limits goes with the question.
        return CardSummary(
            f"{title} {limits}" if limits else title,
            (annotation.reason,) if annotation.reason else (),
            facts,
            order,
        )
    lines = [f"Action: {ACTION_WORDS[request.action]}", f"Symbol: {request.symbol}"]
    for name, value in (
        ("Volume", request.volume),
        ("Price", request.price),
        ("Stop loss", request.stop_loss),
        ("Take profit", request.take_profit),
    ):
        if value is not None:
            lines.append(f"{name}: {_price(value)}")
    lines.append(f"Account: {label}")
    if quote is not None:
        lines.append(f"Quote when asked: bid {_price(quote.bid)}, ask {_price(quote.ask)}")
    else:
        lines.append("Quote when asked: unavailable")
    if annotation.reason:
        lines.append(f"Agent's reason: {annotation.reason}")
    if limits:
        lines.append(limits)
    return CardSummary(title, tuple(lines), facts)


def _limits_line(limits: TradingLimits) -> str | None:
    parts = [
        f"{_price(limits.max_lots_per_order)} lots per order"
        if limits.max_lots_per_order is not None
        else "",
        f"{_price(limits.max_open_lots)} open lots" if limits.max_open_lots is not None else "",
        f"daily loss {_price(limits.max_daily_loss)}" if limits.max_daily_loss is not None else "",
        "symbols " + ", ".join(limits.allowed_symbols)
        if limits.allowed_symbols is not None
        else "",
    ]
    shown = [part for part in parts if part]
    return LIMITS_APPLY.format(limits="; ".join(shown)) if shown else None


async def close_card(context: Any, args: dict[str, Any], effect_key: str) -> CardSummary:
    requests = await _close_set(context, args, effect_key)
    label, _ = await _account(context, args["account_id"])
    broker = await context.brokers.get(context.owner_id, args["account_id"])
    held = {p.id: p for p in await broker.positions()}
    on = f" on {args['symbol']}" if args.get("symbol") else ""
    lines: list[str] = []
    targets: dict[str, Any] = {}
    for request in requests:
        position = held.get(str(request.position_id))
        if position is None:
            lines.append(f"{request.position_id} {request.symbol}: already closed")
            continue
        targets[target_key(request)] = material_state(position)
        profit = f", P&L {_price(position.profit)}" if position.profit is not None else ""
        lines.append(
            f"{position.id} {position.side} {_price(position.volume)} {position.symbol}{profit}"
        )
    title = f'Allow closing {len(requests)} position(s){on} on account "{label}"?'
    return CardSummary(title, tuple(lines), {"approved_targets": targets})


async def reconcile(
    context: Any, name: str, operation_ids: list[str]
) -> tuple[dict[str, Any], bool]:
    """The receipts of an uncertain order or close set; settled when all are final (10 §8.3)."""
    receipts = await receipt_or_reconcile(
        context.db, context.brokers, context.owner_id, operation_ids
    )
    results: list[dict[str, Any]] = []
    for result in receipts:
        data = result.model_dump(mode="json")
        if message := limit_message(data):
            data["details"]["hint"] = message
        results.append(data)
    body: dict[str, Any] = (
        results[0] if name == "trade_execute" and len(results) == 1 else {"results": results}
    )
    unresolved = [r.operation_id for r in receipts if r.status not in TERMINAL_STATUSES]
    if unresolved:
        body["hint"] = OUTCOME_UNKNOWN_HINT.format(ids=", ".join(unresolved))
    return body, not unresolved
