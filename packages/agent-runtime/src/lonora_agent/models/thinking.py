"""Thinking levels: set per offering in the billing config, clamped to the model (07 §4.12)."""

from typing import Literal, get_args

ThinkingLevel = Literal["off", "minimal", "low", "medium", "high", "xhigh", "max"]
THINKING_LEVELS: tuple[ThinkingLevel, ...] = get_args(ThinkingLevel)
DEFAULT_THINKING_LEVEL: ThinkingLevel = "medium"


def clamp_thinking_level(
    reasoning: bool, supported: tuple[ThinkingLevel, ...], level: ThinkingLevel
) -> ThinkingLevel:
    """Off for a model that cannot reason; else the nearest supported level at or below the
    request, never off (the lowest supported one when off or nothing lower is supported)."""
    if not reasoning:
        return "off"
    usable: list[ThinkingLevel] = [
        lvl for lvl in THINKING_LEVELS if lvl in supported and lvl != "off"
    ]
    if not usable:
        return "off"
    rank = THINKING_LEVELS.index(level)
    below: list[ThinkingLevel] = [lvl for lvl in usable if THINKING_LEVELS.index(lvl) <= rank]
    return below[-1] if below else usable[0]
