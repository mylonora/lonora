from typing import Literal

from pydantic import AwareDatetime, Field, field_validator

from .domain import Contract
from .model_routing import ProviderId


class ModelDescriptor(Contract):
    id: str
    provider: ProviderId
    name: str
    capabilities: list[str] = Field(default_factory=list[str])
    verified: bool = False
    context_window: int | None = Field(default=None, gt=0)
    maximum_output_tokens: int | None = Field(default=None, gt=0)
    source: str
    reasoning_levels: list[str] = Field(default_factory=list[str])
    options: dict[str, list[bool | str | int]] = Field(default_factory=dict)


class ProviderCredential(Contract):
    api_key: str = Field(min_length=8, max_length=4096)


class ProviderAccount(Contract):
    id: str
    provider: ProviderId
    name: str = Field(min_length=1, max_length=80)
    access: Literal["api_key", "subscription", "free"]
    status: Literal["not_connected", "connected", "needs_sign_in"] = "not_connected"
    program_version: str | None = None
    connection_revision: int = Field(default=0, ge=0)
    last_login_id: str | None = None


class ProviderAccountCreate(Contract):
    name: str = Field(min_length=1, max_length=80)
    access: Literal["api_key", "subscription", "free"]

    @field_validator("name")
    @classmethod
    def account_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("provider_account_name_required")
        return value


class PlanUsageWindow(Contract):
    kind: Literal["short", "weekly", "monthly", "included"]
    remaining: float = Field(ge=0, le=1, allow_inf_nan=False)
    resets_at: AwareDatetime
    model: str | None = Field(default=None, max_length=200)
    duration_minutes: int | None = Field(default=None, gt=0)
