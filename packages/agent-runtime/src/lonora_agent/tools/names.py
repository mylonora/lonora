"""Model-visible tool names (09 §1.4): unique, traceable and within the providers' rules."""

import hashlib
import re

TOOL_NAME_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


def sanitize_tool_name(name: str) -> str:
    """Keep a valid name; otherwise a readable stem and a hash of the original, ≤64 characters."""
    if TOOL_NAME_RE.fullmatch(name):
        return name
    base = re.sub(r"[^a-zA-Z0-9_-]+", "_", name).strip("_")[:55] or "tool"
    return f"{base}_{hashlib.sha256(name.encode()).hexdigest()[:8]}"
