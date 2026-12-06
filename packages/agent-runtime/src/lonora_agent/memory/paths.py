# Derived from Rakazo (Apache-2.0): packages/contracts/src/bots/bot-memory.ts
"""Memory document names and size limits (06 §6.1)."""

import os
import re

MEMORY_INDEX_PATH = "MEMORY.md"
MEMORY_ARCHIVE_PATH = "ARCHIVE.md"
TOPIC_PREFIX = "topics/"
PATH_RE = re.compile(r"^(MEMORY\.md|ARCHIVE\.md|topics/[a-z0-9][a-z0-9._/-]{0,120}\.md)$")
NEARLY_FULL_FREE_BYTES = 512


class MemoryPathError(ValueError):
    pass


def is_deletable(path: str) -> bool:
    return path != MEMORY_INDEX_PATH


def validate_path(path: str) -> str:
    if ".." in path or path.startswith("/") or not PATH_RE.fullmatch(path):
        raise MemoryPathError(path)
    return path


def agent_memory_max_bytes() -> int:
    return int(os.environ.get("LONORA_AGENT_MEMORY_MAX_KB") or 4) * 1024


def agent_memory_prompt_bytes() -> int:
    return max(32 * 1024, 4 * agent_memory_max_bytes())
