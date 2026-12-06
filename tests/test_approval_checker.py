"""The approval checker's prompt, verdict parsing, retry and failure handling (05 §7, 14 A-7–A-9)."""

import asyncio
import json
from pathlib import Path

import pytest
from lonora_agent.approvals.checker import (
    TOO_LONG_TO_REVIEW,
    UNREADABLE_OUTPUT,
    AutoReviewRequest,
    LlmApprovalChecker,
    parse_verdict,
    redact_review_args,
    review_timeout_s,
)
from lonora_agent.approvals.rules import Rule
from lonora_agent.models.errors import BillingHold
from lonora_agent.prompts.approval_checker_prompt import build_auto_review_prompt
from lonora_contracts.agent_errors import TransientModelError

R = AutoReviewRequest
# Each expected prompt is Rakazo's buildAutoReviewPrompt output for the same request, with
# the 05 §7.5 mapping (bot -> agent, update_bot -> update_agent) applied.
GOLDEN = json.loads(
    (Path(__file__).parent / "fixtures/approval_checker_prompts.json").read_text(encoding="utf-8")
)
REQUESTS = {
    "general": R(
        "trade_execute",
        "trading",
        {"symbol": "XAUUSD", "volume": 0.1, "note": "a<b & c>d"},
        "  trade gold for me this week  ",
        ["hi", "watch gold"],
        ["acct-9"],
        "Gold desk",
        [Rule("require_approval", "connector", "trading")],
    ),
    "new_site": R(
        "web_fetch", "builtin", {"url": "https://example.com/a?q=1"}, "look it up", new_site=True
    ),
    "instruction_changes": R(
        "update_agent",
        "builtin",
        {"instructions": {"changes": "+ be brief"}},
        "x" * 2100,
        agent_description="y" * 300,
    ),
    "instruction_replace": R(
        "update_agent",
        "builtin",
        {"instructions": "New", "previousInstructions": "Old"},
        "t",
        outside_only_targets=["z"],
        agent_description="d",
    ),
    "routine_changes": R(
        "schedule_create", "builtin", {"prompt": {"changes": "- a"}}, "t", agent_description="d"
    ),
    "own_computer": R(
        "shell",
        "computer",
        {"command": "ls"},
        "t",
        ["m"],
        agent_description="d",
        own_computer_action=True,
    ),
    "memory": R(
        "remember", "builtin", {"text": "n"}, "t", agent_description="d", saved_context_write=True
    ),
}


@pytest.mark.parametrize("name", REQUESTS)
def test_prompt_matches_rakazo(name: str) -> None:
    assert build_auto_review_prompt(REQUESTS[name]) == GOLDEN[name]


def scripted(
    *replies: str | BaseException, delay: float = 0
) -> tuple[LlmApprovalChecker, list[str]]:
    prompts: list[str] = []
    queue = list(replies)

    async def complete(system: str, user: str) -> str:
        prompts.append(user)
        await asyncio.sleep(delay)
        reply = queue.pop(0)
        if isinstance(reply, BaseException):
            raise reply
        return reply

    return LlmApprovalChecker(complete, "checker-model"), prompts


def review(checker: LlmApprovalChecker, request: AutoReviewRequest = REQUESTS["general"]):
    return asyncio.run(checker.review(request))


def test_unreadable_reply_is_retried_once() -> None:
    checker, prompts = scripted(
        '```json\n{"decision":"pass"}\n```', '{"decision":"pass","reason":"Asked — gold."}'
    )
    verdict = review(checker)
    assert (verdict.decision, verdict.reason, verdict.model) == (
        "pass",
        "Asked - gold.",
        "checker-model",
    )
    assert len(prompts) == 2


def test_two_unreadable_replies_are_an_error() -> None:
    checker, prompts = scripted("sure, pass", '{"decision":"pass"} extra')
    verdict = review(checker)
    assert (verdict.decision, verdict.reason) == ("error", UNREADABLE_OUTPUT)
    assert len(prompts) == 2


@pytest.mark.parametrize(
    "text",
    [
        '{"decision":"pass","decision":"ask"}',
        '{"decision":"deny"}',
        '"pass"',
        '```\n{"decision":"pass"}\n```',
        "",
    ],
)
def test_only_a_clean_verdict_reads(text: str) -> None:
    assert parse_verdict(text) is None


def test_verdict_reason_is_cleaned() -> None:
    verdict = parse_verdict(
        ' {"decision":"ask","reason":"Pays  a\\nnew\u2013payee ' + "x" * 200 + '"} '
    )
    assert verdict is not None and verdict.decision == "ask"
    assert verdict.reason.startswith("Pays a new-payee x") and len(verdict.reason) == 160
    assert parse_verdict('{"decision":"pass","reason":3}') == parse_verdict('{"decision":"pass"}')


def test_timeout_and_model_failure_are_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LONORA_AUTO_REVIEW_TIMEOUT_MS", "200")
    checker, _ = scripted('{"decision":"pass"}', delay=1)
    assert review(checker).decision == "error"
    checker, _ = scripted(TransientModelError("down"))
    verdict = review(checker)
    assert (verdict.decision, verdict.model) == ("error", "checker-model")


def test_a_refused_payment_is_never_a_verdict() -> None:
    class BillingHold(Exception):
        pass

    checker, _ = scripted(BillingHold())
    with pytest.raises(BillingHold):
        review(checker)


def test_long_arguments_ask_without_a_call() -> None:
    checker, prompts = scripted()
    long = R("send_email", "builtin", {"body": "x" * 8_001}, "t")
    assert review(checker, long).reason == TOO_LONG_TO_REVIEW and not prompts
    checker, _ = scripted('{"decision":"pass"}')
    site = R("web_fetch", "builtin", {"url": "x" * 8_001}, "t", new_site=True)
    assert review(checker, site).decision == "pass"


def test_timeout_setting() -> None:
    assert review_timeout_s({}) == 10
    assert review_timeout_s({"LONORA_AUTO_REVIEW_TIMEOUT_MS": "2500.7"}) == 2.5
    assert review_timeout_s({"LONORA_AUTO_REVIEW_TIMEOUT_MS": "50"}) == 10
    assert review_timeout_s({"LONORA_AUTO_REVIEW_TIMEOUT_MS": "later"}) == 10


def test_arguments_are_redacted_for_review() -> None:
    args = {
        "to": "pat@example.com",
        "api_key": "k1",
        "headers": {"Cookie": "c", "X": ["abc-SECRETxyz", 1]},
        "body": "token is SECRET and SECRETS",
        "when": object(),
    }
    assert redact_review_args(args, ["SECRET", "", "CRETS"]) == {
        "to": "pat@example.com",
        "api_key": "[redacted]",
        "headers": {"Cookie": "[redacted]", "X": ["abc-[redacted]xyz", 1]},
        "body": "token is [redacted] and [redacted]",
        "when": "[unserializable]",
    }


def test_a_billing_hold_is_never_a_verdict() -> None:
    checker, prompts = scripted(BillingHold("balance"))
    with pytest.raises(BillingHold):
        review(checker)
    assert len(prompts) == 1
