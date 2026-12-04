"""Restrict public completion claims when the server lacks independent evidence."""

import json
from dataclasses import dataclass
from typing import Any, cast

from lonora_adapter_kit.types import ModelMessage
from lonora_contracts.owner_text import say

from ..runtime_notices import is_request
from ..uncertain_outcome import UNCERTAIN


def review_boundary(message: ModelMessage) -> bool:
    return is_request(message) or (
        message.context_origin == "runtime_context" and message.content.startswith("<runtime_wake>")
    )


FINANCIAL_CALLS = {"trade_execute", "trade_close_positions"}


def public_broker_ids(messages: list[ModelMessage]) -> set[str]:
    """Only exact verified broker receipt IDs, never private envelope resource IDs."""
    calls = {
        call.id: call.name
        for message in messages
        for call in message.tool_calls
        if call.name in FINANCIAL_CALLS | {"account_read"}
    }
    identities: set[str] = set()
    for message in messages:
        if message.role != "tool" or message.tool_call_id not in calls:
            continue
        try:
            raw = json.loads(message.content)
        except ValueError:
            continue
        if not isinstance(raw, dict):
            continue
        data = cast(dict[str, Any], raw)
        if calls[message.tool_call_id] == "account_read":
            for name in ("positions", "orders"):
                targets = data.get(name, [])
                if isinstance(targets, list):
                    for target in cast(list[Any], targets):
                        identity = (
                            cast(dict[str, Any], target).get("id")
                            if isinstance(target, dict)
                            else None
                        )
                        if isinstance(identity, str) and identity:
                            identities.add(identity)
            continue
        rows = data.get("results", [data])
        if not isinstance(rows, list):
            continue
        for candidate in cast(list[Any], rows):
            if not isinstance(candidate, dict):
                continue
            row = cast(dict[str, Any], candidate)
            details: Any = row.get("details", {})
            if row.get("status") != "confirmed" or not isinstance(details, dict):
                continue
            details = cast(dict[str, Any], details)
            verification: Any = details.get("verification", {})
            if (
                not isinstance(verification, dict)
                or cast(dict[str, Any], verification).get("status") != "verified"
            ):
                continue
            for identity in [
                row.get("broker_id"),
                *[details.get(key) for key in ("position_id", "order_id", "deal_id")],
            ]:
                if isinstance(identity, str) and identity:
                    identities.add(identity)
    return identities


def unverified_financial_result(messages: list[ModelMessage], locale: str) -> str | None:
    names = {
        call.id: call.name
        for message in messages
        for call in message.tool_calls
        if call.name in FINANCIAL_CALLS
    }
    # The latest owner message begins a new request, so an old unverified result
    # cannot replace an unrelated answer on a subsequent turn.
    for message in reversed(messages):
        # Runtime notices, observations and another agent's words (a steered helper
        # outcome) are not a new owner request.
        if review_boundary(message):
            break
        if message.role != "tool" or message.tool_call_id not in names:
            continue
        try:
            payload = json.loads(message.content)
        except ValueError:
            continue
        if not isinstance(payload, dict):
            continue
        data = cast(dict[str, Any], payload)
        results = data.get("results", [data])
        if not isinstance(results, list):
            continue
        pending = False
        for raw in cast(list[Any], results):
            if not isinstance(raw, dict):
                continue
            row = cast(dict[str, Any], raw)
            details = row.get("details")
            verification = (
                cast(dict[str, Any], details).get("verification")
                if isinstance(details, dict)
                else None
            )
            verified = (
                isinstance(verification, dict)
                and cast(dict[str, Any], verification).get("status") == "verified"
            )
            pending = pending or (row.get("status") == "confirmed" and not verified)
        if pending:
            return (
                "أقرّ الوسيط بالطلب، لكن التحقق المستقل من نتيجته لم يكتمل بعد. لن أكرر الإرسال."
                if locale == "ar"
                else "The broker acknowledged the request, but its resulting state is not yet independently verified. I will not resend it."
            )
    return None


@dataclass(frozen=True)
class FinancialNotice:
    call_id: str
    text: str


def unsettled_wait_result(messages: list[ModelMessage], locale: str) -> str | None:
    """Known outcome facts can replace premature claims in explicitly selected prose."""
    notice = financial_notice(messages, locale)
    return notice.text if notice else None


def financial_notice(
    messages: list[ModelMessage], locale: str, *, automatic: bool = False
) -> FinancialNotice | None:
    """Summarize the latest unsettled operation using its actual result and call identity.

    Only an uncertain financial effect warrants automatic disclosure. Definitive
    failures can be reported in a selected reply if they matter to the owner.
    """
    names = {
        call.id: call.name
        for message in messages
        for call in message.tool_calls
        if call.name in FINANCIAL_CALLS
    }
    unknown = say(
        locale,
        "The request outcome could not be confirmed. I will check the broker account before any resend.",
        "تعذر تأكيد نتيجة الطلب؛ سأتحقق من حساب الوسيط قبل أي إعادة إرسال.",
    )
    for message in reversed(messages):
        # Runtime notices, observations and another agent's words are not a new owner
        # request.
        if review_boundary(message):
            break
        call_id = message.tool_call_id
        if message.role != "tool" or call_id is None or call_id not in names:
            continue
        try:
            raw = json.loads(message.content)
        except ValueError:
            return FinancialNotice(call_id, unknown)
        if not isinstance(raw, dict):
            return FinancialNotice(call_id, unknown)
        data = cast(dict[str, Any], raw)
        rows = data.get("results", [data])
        if not isinstance(rows, list) or not rows:
            return FinancialNotice(call_id, unknown)
        rows = cast(list[Any], rows)
        unsettled: list[dict[str, Any]] = []
        for candidate in rows:
            if not isinstance(candidate, dict):
                return FinancialNotice(call_id, unknown)
            row = cast(dict[str, Any], candidate)
            details: Any = row.get("details", {})
            verification: Any = (
                cast(dict[str, Any], details).get("verification", {})
                if isinstance(details, dict)
                else {}
            )
            if (
                row.get("status") != "confirmed"
                or not isinstance(verification, dict)
                or cast(dict[str, Any], verification).get("status") != "verified"
            ):
                unsettled.append(row)
        if not unsettled:
            return FinancialNotice(call_id, unknown) if data.get("ok") is False else None
        if automatic and not any(
            str(row.get("status")) in UNCERTAIN | {"confirmed", "pending"}
            or str(row.get("code")) in UNCERTAIN
            for row in unsettled
        ):
            return None
        if len(rows) == 1 and unsettled[0].get("status") == "confirmed":
            text = unverified_financial_result(messages, locale)
            return FinancialNotice(call_id, text or unknown)
        if len(rows) != 1:
            text = say(
                locale,
                "Not all trading outcomes are confirmed. I will check the account state before any resend.",
                "لم تتأكد جميع نتائج طلبات التداول؛ سأتحقق من حالة الحساب قبل أي إعادة إرسال.",
            )
            return FinancialNotice(call_id, text)
        result = unsettled[0]
        status = result.get("status")
        if status in {"failed", "rejected"} and str(result.get("code")) not in UNCERTAIN:
            reason = _known_financial_failure(result.get("code"), locale)
            text = say(locale, "The request was not executed", "لم يُنفّذ الطلب") + (
                ": " + reason if reason else "."
            )
            return FinancialNotice(call_id, text)
        if status == "ambiguous":
            text = say(
                locale,
                "The request outcome is uncertain. I will check the broker account before any resend.",
                "نتيجة الطلب غير محسومة؛ سأتحقق من حساب الوسيط قبل أي إعادة إرسال.",
            )
            return FinancialNotice(call_id, text)
        return FinancialNotice(call_id, unknown)
    return None


def _known_financial_failure(code: Any, locale: str) -> str | None:
    # Only documented server/broker codes select these safe human descriptions.
    # Arbitrary provider descriptions may contain credentials or account IDs.
    causes = {
        "INVALID_VOLUME": (
            "حجم التداول غير مقبول لدى الوسيط.",
            "the trading volume is invalid for the broker.",
        ),
        "INVALID_TRADE_VOLUME": (
            "حجم التداول غير مقبول لدى الوسيط.",
            "the trading volume is invalid for the broker.",
        ),
        "MARKET_CLOSED": ("السوق مغلق.", "the market is closed."),
        "INVALID_STOPS": (
            "مستويات وقف الخسارة أو جني الربح غير مقبولة.",
            "the stop-loss or take-profit levels are invalid.",
        ),
        "NO_MONEY": ("الرصيد المتاح غير كافٍ.", "available funds are insufficient."),
        "NOT_ENOUGH_MONEY": ("الرصيد المتاح غير كافٍ.", "available funds are insufficient."),
    }
    name = str(code or "").upper().removeprefix("TRADE_RETCODE_").removeprefix("ERR_")
    cause = causes.get(name)
    return say(locale, cause[1], cause[0]) if cause else None
