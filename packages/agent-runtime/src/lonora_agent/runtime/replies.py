# Derived from Rakazo (Apache-2.0): packages/adapters/src/runs/assembly/silent-reply.ts
"""Join continuation text and keep the silent-reply protocol out of chat."""

import re
from unicodedata import category

NO_RESPONSE = "NO_RESPONSE"
_SENTINEL = re.compile(r"(?:NO_RESPONSE\s*)+")
_IDENTIFIER = re.compile(r"[A-Za-z0-9_]")


def _is_identifier(char: str) -> bool:
    return bool(_IDENTIFIER.fullmatch(char))


def strip_no_response_reply(text: str) -> str:
    if NO_RESPONSE not in text:
        return text
    text = text.strip()
    if _SENTINEL.fullmatch(text):
        return ""
    cursor = start = 0
    while text.startswith(NO_RESPONSE, cursor):
        cursor += len(NO_RESPONSE)
        if not _is_identifier(text[cursor : cursor + 1]):
            while cursor < len(text) and text[cursor].isspace():
                cursor += 1
            start = cursor
        elif not text.startswith(NO_RESPONSE, cursor):
            break
    cursor = end = len(text)
    while cursor - len(NO_RESPONSE) >= start and text.endswith(NO_RESPONSE, start, cursor):
        cursor -= len(NO_RESPONSE)
        if cursor == start or not _is_identifier(text[cursor - 1 : cursor]):
            while cursor > start and text[cursor - 1].isspace():
                cursor -= 1
            end = cursor
        elif not text.endswith(NO_RESPONSE, start, cursor):
            break
    return text[start:end]


def could_be_silent(text: str) -> bool:
    pending = re.sub(r"\s+", "", text)
    while pending.startswith(NO_RESPONSE):
        pending = pending[len(NO_RESPONSE) :]
    return NO_RESPONSE.startswith(pending)


def is_placeholder(text: str) -> bool:
    return bool(text) and all(ch.isspace() or ch in ".…" or category(ch) == "Cf" for ch in text)


def continuation_text(previous: str, current: str, *, finished: bool) -> str:
    tail = previous[-80:]
    if not finished and any(
        tail[start:].startswith(current)
        for start in range(len(tail))
        if len(tail) - start > len(current)
    ):
        return ""
    for length in range(min(len(tail), len(current)), 0, -1):
        if current.startswith(tail[-length:]):
            return current[length:]
    return current
