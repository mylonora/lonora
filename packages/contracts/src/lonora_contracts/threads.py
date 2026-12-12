"""Protocol 2 thread reads and writes (11 §§3.4, 8.6, 10.1)."""

from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from .domain import Contract, new_id

MESSAGE_PAGE_MAX = 100
# A protocol 2 client says so on every request; anything else reads the legacy shapes.
PROTOCOL_HEADER = "X-Lonora-Protocol"


class SavedMemory(Contract):
    key: str
    text: str


class ThreadMessage(Contract):
    """A message as a protocol 2 client reads it. It never carries ``tool_history``."""

    id: str
    thread_id: str
    seq: int
    role: Literal["user", "agent", "system"]
    author_kind: str
    author_agent_id: str | None = None
    author_user_id: str | None = None
    blocks: list[dict[str, Any]]
    reply_to: str | None = None
    run_id: str | None = None
    call_id: str | None = None
    automated: bool = False
    memories_saved: list[SavedMemory] = Field(default_factory=list[SavedMemory])
    created_at: datetime
    reactions: list[dict[str, Any]] = Field(default_factory=list[dict[str, Any]])


class MessagePage(Contract):
    messages: list[ThreadMessage]
    # The seq to pass as ``before`` for the page before this one; None: nothing older.
    older_seq: int | None


class FollowUp(Contract):
    text: str = Field(min_length=1, max_length=30000)
    client_nonce: str = Field(default_factory=new_id, min_length=1, max_length=80)


class Snooze(Contract):
    until: datetime | None = None


class NotificationPreferences(Contract):
    finish: bool = True
    help: bool = True
    takeover: bool = True


class RunRef(Contract):
    run_id: str = Field(min_length=1, max_length=36)
