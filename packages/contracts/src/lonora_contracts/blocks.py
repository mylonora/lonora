"""Message blocks: the one rich surface of a v2 message (11 §3.3-§3.5).

Rakazo's block union, snake_case on the wire, plus two system-authored Lonora kinds:
``trade_receipt`` and ``billing_notice``. The server writes blocks strictly (``validate_blocks``);
stored JSON is read leniently, and a kind this version does not know is kept as it is.
"""

# Derived from Rakazo (Apache-2.0): packages/contracts/src/threads/message-blocks.ts

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal, cast

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, TypeAdapter

from .pages import PAGE_TITLE_MAX_LENGTH

MAX_TEXT = 100_000
MAX_CHART_ROWS = 5_000
MAX_APPROVAL_DETAIL = 4_000
MESSAGE_PAGE_SIZE = 100
# Only server code may write these, in a system message (11 §3.5).
SYSTEM_KINDS = frozenset({"trade_receipt", "billing_notice"})

# (reason, stopped) -> (i18n key, English default); the app renders its own string by key.
BILLING_NOTICE_TEXT: dict[tuple[str, str], tuple[str, str]] = {
    ("balance", "message"): (
        "billing.notice.balance",
        "Not started: your balance is too low. Top up to continue, then send your message again.",
    ),
    ("subscription", "message"): (
        "billing.notice.subscription",
        "Not started: your subscription has ended. Renew it to continue, then send your message "
        "again.",
    ),
    ("balance", "run"): (
        "billing.notice.balance.run",
        "Stopped: your balance is too low. What was already done stays done. Top up, then send "
        "your request again.",
    ),
    ("subscription", "run"): (
        "billing.notice.subscription.run",
        "Stopped: your subscription has ended. What was already done stays done. Renew it, then "
        "send your request again.",
    ),
    ("balance", "approval"): (
        "billing.notice.balance.approval",
        "Not done yet: your balance is too low. Top up, then tap Allow again.",
    ),
    ("subscription", "approval"): (
        "billing.notice.subscription.approval",
        "Not done yet: your subscription has ended. Renew it, then tap Allow again.",
    ),
}

Text = Annotated[str, Field(max_length=MAX_TEXT)]


class _Block(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _OpenBlock(BaseModel):
    """A kind whose fields belong to the feature that writes it; checked by kind only."""

    model_config = ConfigDict(extra="allow")


class TextBlock(_Block):
    kind: Literal["text"]
    text: Text
    peer_inline: Literal[True] | None = None


class CardLine(_Block):
    k: str
    v: str


class CardBlock(_Block):
    kind: Literal["card"]
    lines: list[CardLine]


class AskAction(_Block):
    id: str
    label: str
    outcome: Literal["created", "cancelled"] | None = None


class TradeOrderFacts(_Block):
    account_label: str
    symbol: str
    side: Literal["buy", "sell"]
    volume: Decimal
    order_type: str
    entry: Decimal | None = None
    stop_loss: Decimal | None = None
    take_profit: Decimal | None = None
    simulation: bool = False


class SettleOperation(_Block):
    operation_id: str
    account_label: str
    summary: str


class AskBlock(_Block):
    kind: Literal["ask"]
    text: Text
    detail: Annotated[str, Field(max_length=MAX_APPROVAL_DETAIL)] | None = None
    detail_format: Literal["text", "code"] | None = None
    actions: list[AskAction] | None = None
    approval_effect_id: str | None = None
    outgoing_draft: dict[str, Any] | None = None
    instruction_update: dict[str, Any] | None = None
    settings_update: dict[str, Any] | None = None
    routine_update: dict[str, Any] | None = None
    input: Literal["text", "secret"] | None = None
    purpose: str | None = None
    credential: dict[str, Any] | None = None
    one_time_code: dict[str, Any] | None = None
    login_fields: list[str] | None = None
    site: str | None = None
    trade_order: TradeOrderFacts | None = None
    settle_operation: SettleOperation | None = None
    status: Literal["pending", "answered"] | None = None
    answer: str | None = None
    answer_message_id: str | None = None
    dismissed: Literal[True] | None = None
    expired: Literal[True] | None = None
    remembered: Literal[False] | None = None


class MetaBlock(_Block):
    kind: Literal["meta"]
    text: Text


class SubagentBlock(_Block):
    kind: Literal["subagent"]
    name: str
    run_id: str
    status: Literal["running", "completed", "failed"]
    error: str | None = None


class HandoffBlock(_Block):
    kind: Literal["handoff"]
    to_agent_id: str
    to_name: str
    text: Text


class AgentMessageSentBlock(_Block):
    kind: Literal["agent_message_sent"]
    to_agent_id: str
    to_name: str
    intent: str
    text: Text


class AgentMessageReceivedBlock(_Block):
    kind: Literal["agent_message_received"]
    from_agent_id: str
    from_name: str
    from_thread_id: str | None = None
    intent: str
    hop: int
    text: Text


class ImageBlock(_Block):
    kind: Literal["image"]
    artifact_id: str
    name: str
    mime_type: str


class FileBlock(_Block):
    kind: Literal["file"]
    artifact_id: str
    name: str
    mime_type: str


class ChartBlock(_Block):
    kind: Literal["chart"]
    name: str
    spec: dict[str, Any]
    data: Annotated[list[dict[str, Any]], Field(max_length=MAX_CHART_ROWS)]


class CallRequestBlock(_Block):
    kind: Literal["call_request"]
    call_id: str
    reason: str
    opening: str
    status: Literal["ringing", "answered", "declined", "missed"]
    expires_at: datetime
    answer_key: str | None = None
    answer_confirmed: bool | None = None
    duration_seconds: int | None = None


class VoiceCallBlock(_Block):
    kind: Literal["voice_call"]
    call_id: str | None = None
    title: str
    farewell: str
    duration_seconds: int | None = None


class PageBlock(_Block):
    kind: Literal["page"]
    page_id: str
    version: PositiveInt
    title: Annotated[str, Field(max_length=PAGE_TITLE_MAX_LENGTH)]


class McpAppCsp(_Block):
    connect_domains: list[str] | None = None
    resource_domains: list[str] | None = None


class AppBlock(_Block):
    kind: Literal["app"]
    artifact_id: str
    server: Annotated[str, Field(max_length=200)]
    tool: Annotated[str, Field(max_length=200)]
    tool_arguments: dict[str, Any]
    tool_result: dict[str, Any]
    csp: McpAppCsp | None = None
    prefers_border: bool | None = None


class TradeReceiptBlock(_Block):
    kind: Literal["trade_receipt"]
    operation_id: str
    account_label: str
    symbol: str
    action: str
    volume: Decimal | None
    price: Decimal | None
    stop_loss: Decimal | None
    take_profit: Decimal | None
    broker_ticket: str | None
    executed_at: datetime
    simulation: bool = False


class BillingNoticeBlock(_Block):
    kind: Literal["billing_notice"]
    reason: Literal["balance", "subscription"]
    stopped: Literal["message", "run", "approval"]
    run_id: str | None = None


class ChoiceBlock(_OpenBlock):
    kind: Literal["choice"]


class AppConnectBlock(_OpenBlock):
    kind: Literal["app_connect"]


class ComputerBlock(_OpenBlock):
    kind: Literal["computer"]


class FeedbackReceiptBlock(_OpenBlock):
    kind: Literal["feedback_receipt"]


class RoutineEventBlock(_OpenBlock):
    kind: Literal["routine_event"]


class DeliveryBlock(_OpenBlock):
    kind: Literal["delivery"]


class ProgressBlock(_OpenBlock):
    kind: Literal["progress"]


class StepsBlock(_OpenBlock):
    kind: Literal["steps"]


class SkillDraftBlock(_OpenBlock):
    kind: Literal["skill_draft"]


class McpApprovalBlock(_OpenBlock):
    kind: Literal["mcp_approval"]


class ToolQuestionBlock(_OpenBlock):
    kind: Literal["tool_question"]


class ChannelMessageBlock(_OpenBlock):
    kind: Literal["channel_message"]


MessageBlock = Annotated[
    TextBlock
    | CardBlock
    | AskBlock
    | ChoiceBlock
    | AppConnectBlock
    | ComputerBlock
    | VoiceCallBlock
    | CallRequestBlock
    | MetaBlock
    | FeedbackReceiptBlock
    | RoutineEventBlock
    | DeliveryBlock
    | ProgressBlock
    | StepsBlock
    | SubagentBlock
    | SkillDraftBlock
    | ChartBlock
    | McpApprovalBlock
    | ImageBlock
    | FileBlock
    | AppBlock
    | ToolQuestionBlock
    | PageBlock
    | HandoffBlock
    | ChannelMessageBlock
    | AgentMessageSentBlock
    | AgentMessageReceivedBlock
    | TradeReceiptBlock
    | BillingNoticeBlock,
    Field(discriminator="kind"),
]
_BLOCKS = TypeAdapter(list[MessageBlock])


class SystemKindNotAllowed(ValueError):
    """A non-system message carried a block only the server may write."""


def validate_blocks(blocks: list[dict[str, Any]], *, system: bool) -> None:
    """Refuse blocks the server may not write: an invalid block, an unknown kind, or a system
    kind outside a system-authored message."""
    if not system and any(block.get("kind") in SYSTEM_KINDS for block in blocks):
        raise SystemKindNotAllowed("trade_receipt and billing_notice are written by the system")
    _BLOCKS.validate_python(blocks)


def parse_blocks_lenient(stored: Any) -> list[dict[str, Any]]:
    """Stored JSON as a list of block objects; unknown kinds and fields are kept verbatim."""
    items = cast(list[Any], stored) if isinstance(stored, list) else []
    blocks = [cast(dict[str, Any], item) for item in items if isinstance(item, dict)]
    return [block for block in blocks if isinstance(block.get("kind"), str)]


_TEXT_KINDS = frozenset(
    {"text", "ask", "choice", "handoff", "agent_message_sent", "agent_message_received"}
)


def _receipt_line(block: dict[str, Any]) -> str:
    facts = [str(block.get("action", "")), str(block.get("volume") or ""), str(block.get("symbol"))]
    line = " ".join(fact for fact in facts if fact)
    if block.get("price") is not None:
        line += f" @ {block['price']}"
    return f"{line} ({block.get('account_label', '')})"


def blocks_plain_text(blocks: list[dict[str, Any]]) -> str:
    """Derived plain text for search, previews, push bodies and the legacy projection. Never
    includes tool history, an app's arguments or result, or a page's source."""
    lines: list[str] = []
    for block in parse_blocks_lenient(blocks):
        kind = block["kind"]
        if kind in _TEXT_KINDS:
            lines.append(str(block.get("text", "")))
            if kind == "ask" and block.get("detail"):
                lines.append(str(block["detail"]))
        elif kind == "card":
            rows: list[Any] = block.get("lines") or []
            lines.append("\n".join(f"{row.get('k')}: {row.get('v')}" for row in rows))
        elif kind == "trade_receipt":
            lines.append(_receipt_line(block))
        elif kind in ("image", "file", "chart"):
            lines.append(str(block.get("name", "")))
        elif kind == "page":
            lines.append(str(block.get("title", "")))
        elif kind == "app":
            lines.append(str(block.get("server", "")))
        elif kind == "billing_notice":
            notice = BILLING_NOTICE_TEXT.get((str(block.get("reason")), str(block.get("stopped"))))
            lines.append(notice[1] if notice else "")
    return "\n\n".join(line for line in lines if line)
