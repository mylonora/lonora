# Derived from Rakazo (Apache-2.0): packages/adapters/src/runtime/pi/pi-runtime-errors.ts
"""Errors passed by the v2 model transports and runtime."""

import re

_API_KEY = re.compile(r"sk-(?:or-v1-)?[a-zA-Z0-9-]+")
_BEARER = re.compile(r"(?i)(Bearer\s+)[^\s\"',;&]+")
_JWT = re.compile(r"eyJ[a-zA-Z0-9_-]+\.[a-zA-Z0-9_-]+\.[a-zA-Z0-9_-]+")
_CREDENTIAL = re.compile(
    r"""(\b(?:api[_-]?key|access[_-]?token|password|secret|auth|authorization)\b["']?\s*[=:]\s*)"""
    r"""(?!["']?Bearer\b)(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[^\s"'\x60,;&]+)""",
    re.IGNORECASE,
)


def sanitize_sensitive_text(message: str) -> str:
    safe = _API_KEY.sub("[redacted]", message)
    safe = _BEARER.sub(r"\1[redacted]", safe)
    safe = _JWT.sub("[redacted]", safe)
    return _CREDENTIAL.sub(r"\1[redacted]", safe)


class ModelError(RuntimeError):
    def __init__(self, message: str) -> None:
        super().__init__(sanitize_sensitive_text(message))


class TransientModelError(ModelError):
    """The provider or transport may recover on its own."""


class AccountModelError(ModelError):
    """The caller's configured model access or balance needs attention."""


class ModelOutputError(ModelError):
    """The model did not return usable output."""


class ContextBudgetError(ModelOutputError):
    """The input does not fit the active model's context."""


class RunHistoryWriteError(RuntimeError):
    """The run could not write its fenced history."""
