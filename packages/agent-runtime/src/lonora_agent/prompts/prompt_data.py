# Derived from Rakazo (Apache-2.0): packages/core/src/primitives/prompt-data.ts
"""Untrusted text placed inside prompt blocks."""

import json


def escape_prompt_data(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def unescape_prompt_data(value: str) -> str:
    return value.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


def escape_directory_field(value: str) -> str:
    """A name or id on one roster line: escaped and kept on that line."""
    return escape_prompt_data(value).replace("\r", "\\r").replace("\n", "\\n")


def prompt_json(value: object) -> str:
    """Byte-equal to JSON.stringify for values built in insertion order."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def english_list(items: list[str]) -> str:
    """ "a", "a and b", "a, b, and c"."""
    if len(items) < 3:
        return " and ".join(items)
    return ", ".join(items[:-1]) + ", and " + items[-1]
