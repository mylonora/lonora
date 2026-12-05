# Derived from Rakazo (Apache-2.0): packages/core/src/primitives/prompt-data.ts
"""Untrusted text placed inside prompt blocks."""

import json


def escape_prompt_data(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def prompt_json(value: object) -> str:
    """Byte-equal to JSON.stringify for values built in insertion order."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
