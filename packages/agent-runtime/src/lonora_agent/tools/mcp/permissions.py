# Derived from Rakazo (Apache-2.0): packages/runtime/src/mcp/mcp-tool-permissions.ts
"""Which of a server's tools an agent may call, and how each is gated (09 §2.4)."""

from collections.abc import Sequence
from typing import Any, cast

# The financial classifier stays in the v1 adapter until 9.6 moves it with the deletion.
from lonora_adapters.mcp.policy import financial_tool as financial_tool

from ...approvals.rules import connector_tool_requires_approval
from ..names import sanitize_tool_name


def mcp_tool_name(slug: str, tool: str) -> str:
    return sanitize_tool_name(f"mcp__{slug}__{tool}")


def mcp_tool_allowed(allow_all_tools: bool, allowed_tools: Sequence[str], tool: str) -> bool:
    return allow_all_tools or tool in allowed_tools


def read_only_hint(item: dict[str, Any]) -> bool | None:
    annotations = item.get("annotations")
    if not isinstance(annotations, dict):
        return None
    hint = cast(dict[str, Any], annotations).get("readOnlyHint")
    return hint if isinstance(hint, bool) else None


def consequential(item: dict[str, Any]) -> bool:
    """A declared read never relaxes a mutating-looking name."""
    return connector_tool_requires_approval(str(item["name"]), read_only_hint(item))
