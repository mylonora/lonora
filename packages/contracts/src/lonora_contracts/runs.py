from typing import Any, Literal

from pydantic import Field, SecretStr

from .domain import Contract

DEVICE_CONNECTOR = "device_connector"
DEVICE_TOOL_CALL = "device_tool_call"

WORK_TRIGGERS = frozenset(
    {
        "tickets",
        "routine",
        "watch",
        "webhook",
        "subagent",
        "broker_event",
        "activation",
        "workspace_wake",
    }
)

RunStatus = Literal[
    "queued",
    "leased",
    "running",
    "waiting_input",
    "waiting_takeover",
    "completed",
    "failed",
    "cancelled",
]


class RunFailure(Contract):
    """Why a Run failed, by the provider's error family (Q22), on ``run.failed`` and Run.

    ``retry_after_seconds`` is the provider's own ``Retry-After`` hint when it sent one,
    counted from the failure; the client never invents a countdown.
    """

    family: Literal["quota", "rate", "timeout", "model", "other"]
    retry_after_seconds: int | None = Field(default=None, ge=0)
    # The provider that failed, when a model provider did: the ChatGPT plan's own limit
    # is named as the plan's (Amendment 4).
    provider: str | None = None


class RunRequest(Contract):
    thread_id: str
    agent_id: str
    trigger: str = "user"
    prompt: str = Field(default="", max_length=30000)
    parent_run_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict[str, Any])


class Lease(Contract):
    run_id: str
    owner: str
    fence: int


class AskAnswer(Contract):
    """An answer to a pending ask: a choice id, free text, or an approval action. A run's ask
    names its run; a Settle ask belongs to no run (11 §6.5)."""

    run_id: str | None = Field(default=None, min_length=1, max_length=64)
    message_id: str = Field(min_length=1, max_length=64)
    answer: str = Field(min_length=1, max_length=4_000)


class AskSecretValue(Contract):
    """The value a person types into a `request_secret` ask; stored, never shown to a run."""

    run_id: str = Field(min_length=1, max_length=64)
    message_id: str = Field(min_length=1, max_length=64)
    value: SecretStr = Field(min_length=1, max_length=16_000)
