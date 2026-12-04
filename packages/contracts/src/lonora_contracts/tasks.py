"""Durable logical work, independent from its leased execution attempts."""

from datetime import datetime
from typing import Literal

from pydantic import Field, model_validator

from .domain import Contract

TaskStatus = Literal["queued", "running", "waiting", "paused", "completed", "failed", "cancelled"]
TaskRecovery = Literal["automatic", "owner", "reconcile", "modify_plan", "terminal"]
TaskCompletionMode = Literal["finite", "continuous"]


class TaskRetryPolicy(Contract):
    mode: Literal["owner", "automatic"] = "owner"
    maximum_attempts: int = Field(default=3, ge=1, le=5)
    initial_delay_seconds: int = Field(default=15, ge=5, le=300)


class TaskFailure(Contract):
    run_id: str
    lease_fence: int
    code: str
    failed_step_id: str | None = None
    attempt: int = Field(ge=1)
    recovery: TaskRecovery
    reconciliation: Literal["financial", "external"] | None = None
    next_retry_at: str | None = None


class TaskStep(Contract):
    id: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=300)
    state: Literal["pending", "running", "completed", "skipped", "failed"] = "pending"
    evidence_call_ids: list[str] = Field(default_factory=list[str], max_length=16)
    side_effect: Literal["read_only", "idempotent", "mutating", "irreversible"] = "mutating"


class TaskCreate(Contract):
    title: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=16000)
    completion_mode: TaskCompletionMode = Field(
        default="finite",
        description="Finite work can complete; continuous monitoring/management must persist a real wait between reviews until stopped. This grants no trading authority.",
    )
    steps: list[TaskStep] = Field(default_factory=list[TaskStep], max_length=50)
    retry_policy: TaskRetryPolicy = Field(default_factory=TaskRetryPolicy)
    due_at: datetime | None = Field(
        default=None, description="When the owner expects the work done. A target, not a trigger."
    )
    completion_criteria: str = Field(
        default="", max_length=2000, description="What counts as done, in the owner's words."
    )

    @model_validator(mode="after")
    def unique_steps(self) -> "TaskCreate":
        if len({step.id for step in self.steps}) != len(self.steps):
            raise ValueError("task_step_duplicate")
        if any(step.state != "pending" for step in self.steps):
            raise ValueError("task_step_initial_state")
        return self


class TaskReview(Contract):
    plan_revision: int = Field(ge=1)
    understanding: str = Field(min_length=1, max_length=4000)
    plan: str = Field(default="", max_length=4000)
    reassess_when: str = Field(default="", max_length=1600)
    evidence_call_ids: list[str] = Field(default_factory=list[str], max_length=16)


class RecordedTaskReview(TaskReview):
    run_id: str
    call_id: str
    reviewed_at: str


class TaskState(Contract):
    schema_version: Literal[1] = 1
    origin_thread_id: str
    origin_message_id: str | None = None
    completion_mode: TaskCompletionMode = "finite"
    status: TaskStatus = "queued"
    completed_by_owner: bool = False
    phase: str = "queued"
    waiting_reason: str | None = None
    steps: list[TaskStep] = Field(default_factory=list[TaskStep], max_length=50)
    plan_revision: int = 1
    control_requested: Literal["pause", "cancel", "complete"] | None = None
    instruction: str = Field(default="", max_length=8000)
    last_checkpoint_at: str | None = None
    attempt: int = Field(default=1, ge=1)
    retry_policy: TaskRetryPolicy = Field(default_factory=TaskRetryPolicy)
    failure: TaskFailure | None = None
    due_at: str | None = None
    completion_criteria: str = Field(default="", max_length=2000)
    review: RecordedTaskReview | None = None


class TaskInspect(Contract):
    task_id: str | None = None


class TaskControl(Contract):
    task_id: str
    action: Literal["pause", "resume", "cancel", "revise"]
    expected_version: int = Field(ge=1)
    instruction: str = Field(default="", max_length=8000)
    steps: list[TaskStep] | None = Field(default=None, max_length=50)


class TaskComplete(Contract):
    """The owner declares a Task done («تحديد كمكتملة»): its work stops, nothing is approved."""

    expected_version: int = Field(ge=1)


class TaskStepUpdate(Contract):
    step_id: str
    plan_revision: int = Field(ge=1)
    state: Literal["running", "completed"]
    evidence_call_ids: list[str] = Field(default_factory=list[str], max_length=16)


class TaskWait(Contract):
    kind: Literal["watch", "broker_recovery", "timer"]
    source_id: str | None = Field(default=None, min_length=1, max_length=80)
    source_ids: list[str] = Field(
        default_factory=list[str],
        max_length=16,
        description="Additional owned market watches that can wake the same work.",
    )
    seconds: int = Field(default=60, ge=5, le=604800)
    reassess_after_seconds: int | None = Field(
        default=None,
        ge=5,
        le=604800,
        description="Optional timed reassessment even if the selected source has not fired.",
    )

    @model_validator(mode="after")
    def source_required(self) -> "TaskWait":
        if self.source_ids and self.kind != "watch":
            raise ValueError("task_wait_sources_require_watch")
        if self.kind != "timer" and not (self.source_id or self.source_ids):
            raise ValueError("task_wait_source_required")
        if any(not identifier or len(identifier) > 80 for identifier in self.source_ids):
            raise ValueError("task_wait_source_invalid")
        if self.kind == "timer" and self.reassess_after_seconds is not None:
            raise ValueError("task_wait_timer_uses_seconds")
        return self
