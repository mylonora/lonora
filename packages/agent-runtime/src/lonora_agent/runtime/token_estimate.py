# Derived from Rakazo (Apache-2.0): packages/adapters/src/runtime/context/runtime-context.ts
"""Token estimates of model input, before a provider counts it."""

import re
from collections.abc import Sequence

from lonora_contracts.agent_messages import ImageContent, Message, SystemMessage, TextContent

_CASE_BOUNDARY = re.compile(r"(?<=[a-z])(?=[A-Z0-9])|(?<=[0-9])(?=[A-Za-z])")


def estimate_text_tokens(text: str) -> int:
    ascii_chars = sum(ch.isascii() for ch in text)
    other_bytes = len(text.encode()) - ascii_chars
    estimate = (ascii_chars * 3 + other_bytes * 5) // 10 + len(_CASE_BOUNDARY.findall(text)) // 3
    return min(ascii_chars + other_bytes, max(int(bool(text)), estimate))


def estimate_context_tokens(messages: Sequence[Message]) -> int:
    tokens = 0
    for message in messages:
        tokens += 4
        if isinstance(message.content, str):
            tokens += estimate_text_tokens(message.content)
        else:
            for block in message.content:
                if isinstance(block, ImageContent):
                    tokens += 1_024
                elif isinstance(block, TextContent):
                    tokens += estimate_text_tokens(block.text)
                else:
                    tokens += estimate_text_tokens(block.model_dump_json())
        if isinstance(message, SystemMessage):
            tokens += sum(
                estimate_text_tokens(tool.model_dump_json()) for tool in message.tools_added
            )
    return tokens
