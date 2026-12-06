# Derived from Rakazo (Apache-2.0): packages/adapters/src/runtime/context/tool-result-recovery.ts
# Derived from Rakazo (Apache-2.0): packages/adapters/src/runtime/pi/tools/pi-runtime-tool-result.ts
"""Bound tool text while keeping an attempt-local reading cursor for larger results."""

import json
from collections.abc import Mapping
from dataclasses import replace
from secrets import token_urlsafe
from typing import Any

from lonora_contracts.agent_errors import sanitize_sensitive_text
from lonora_contracts.agent_messages import TextContent, VisibleContent
from lonora_security.secrets import SecretScan

from ..engine.tools import AgentToolResult
from ..prompts.runtime_prompt import (
    TOOL_RESULT_BAD_OFFSET,
    TOOL_RESULT_UNAVAILABLE,
    tool_result_notice,
)

TOOL_RESULT_TEXT_LIMIT = 12_000
_RESULT_BYTES = 1_000_000
_ATTEMPT_BYTES = 4_000_000
_PAGE_BYTES = 4_096


def result_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


class ToolResultRecovery:
    def __init__(self, secrets: Mapping[str, str] | None = None) -> None:
        self._results: dict[str, str] = {}
        named = {name: value for name, value in (secrets or {}).items() if value}
        # Each value and its encodings become [secret:NAME]; its JSON-string spelling too.
        self._scan = SecretScan(named)
        self._escaped = {
            escaped: name
            for name, value in named.items()
            if (escaped := result_json(value)[1:-1]) != value
        }
        self._bytes = 0

    def redact(self, text: str) -> str:
        text = self._scan.text(sanitize_sensitive_text(text))
        for escaped, name in self._escaped.items():
            text = text.replace(escaped, f"[secret:{name}]")
        return text

    def _retain(self, text: str) -> str | None:
        size = len(text.encode())
        if not text or size > _RESULT_BYTES or self._bytes + size > _ATTEMPT_BYTES:
            return None
        identifier = token_urlsafe(9)
        self._results[identifier] = text
        self._bytes += size
        return identifier

    def read(self, identifier: str, offset: int) -> str:
        text = self._results.get(identifier)
        if text is None:
            return result_json({"error": TOOL_RESULT_UNAVAILABLE})
        if not 0 <= offset < len(text):
            return result_json({"error": TOOL_RESULT_BAD_OFFSET})
        return _encode_page(text[offset:], offset, _PAGE_BYTES)

    def bound(
        self, result: AgentToolResult, *, verbatim: bool = False, recover: bool = True
    ) -> AgentToolResult:
        content: list[VisibleContent] = [
            TextContent(text=self.redact(part.text)) if isinstance(part, TextContent) else part
            for part in result.content
        ]
        text = [part.text for part in content if isinstance(part, TextContent)]
        if verbatim or sum(map(len, text)) <= TOOL_RESULT_TEXT_LIMIT:
            return replace(result, content=content)
        identifier = self._retain("\n".join(text)) if recover else None
        notice = tool_result_notice(identifier) if identifier else TOOL_RESULT_UNAVAILABLE
        shortened: list[VisibleContent] = [TextContent(text=notice)]
        available = TOOL_RESULT_TEXT_LIMIT - sum(
            len(part.text) for part in shortened if isinstance(part, TextContent)
        )
        for part in content:
            if not isinstance(part, TextContent):
                shortened.append(part)
            elif available > 0:
                shortened.append(TextContent(text=part.text[:available]))
                available -= len(part.text)
        return replace(result, content=shortened)


def _encode_page(text: str, offset: int, limit: int, *, more: bool = False) -> str:
    def encode(length: int) -> str:
        page = {"untrusted": True, "text": text[:length], "offset": offset}
        if more or length < len(text):
            page["nextOffset"] = offset + length
        return result_json(page)

    low, high = 0, min(len(text), limit)
    while low < high:
        middle = (low + high + 1) // 2
        if len(encode(middle).encode()) <= limit:
            low = middle
        else:
            high = middle - 1
    return encode(low)
