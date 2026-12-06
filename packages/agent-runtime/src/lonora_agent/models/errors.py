"""Provider error classification and the account errors no retry or fallback changes (07 §4.6)."""

import os
import re
from dataclasses import dataclass

from lonora_contracts.agent_errors import AccountModelError

OVERLOAD_PATTERN = re.compile(r"overload|rate[ _-]?limit|too many requests|capacity", re.I)
EXHAUSTION_PATTERN = re.compile(
    r"quota|insufficient[ _-]?(balance|credit|funds)|credit balance|billing|exhaust", re.I
)
PER_MINUTE_PATTERN = re.compile(r"per[ _-]?(minute|second)|tokens per|requests per|rpm|tpm", re.I)


@dataclass(frozen=True)
class ProviderError:
    status: int | None
    code: str
    message: str
    is_network: bool = False
    is_idle_timeout: bool = False


def is_model_credential_rejected(error: ProviderError) -> bool:
    return error.status == 401 or "invalid_api_key" in f"{error.code} {error.message}"


def is_retryable_provider_unavailable(error: ProviderError) -> bool:
    status = error.status or 0
    return (
        status in (408, 429)
        or status >= 500
        or OVERLOAD_PATTERN.search(error.message) is not None
        or (status in (400, 402, 403) and EXHAUSTION_PATTERN.search(error.message) is not None)
    )


def is_transient_model_error(error: ProviderError) -> bool:
    if error.status == 402 or (
        EXHAUSTION_PATTERN.search(error.message) and not PER_MINUTE_PATTERN.search(error.message)
    ):
        return False
    status = error.status or 0
    return status in (408, 429) or status >= 500 or error.is_network or error.is_idle_timeout


def credential_missing(credential_env: str | None) -> bool:
    """A missing key counts as a rejected credential, before any request (07 §4.6)."""
    return not credential_env or not os.environ.get(credential_env)


class BillingHold(AccountModelError):
    def __init__(self, reason: str) -> None:
        super().__init__("billing_hold")
        self.reason = reason


class ModelUnpriced(AccountModelError):
    def __init__(self) -> None:
        super().__init__("model_unpriced")


class ModelNotConfigured(AccountModelError):
    def __init__(self) -> None:
        super().__init__("model_not_configured")
