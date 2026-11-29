"""Lonora's fifteen interface languages (plan Phase 4), Arabic first (VISION 17)."""

from typing import Literal, get_args

Language = Literal[
    "ar", "en", "de", "es", "fr", "he", "it", "ja", "ko", "nl", "pl", "pt-BR", "ru", "tr", "zh-Hans"
]
LANGUAGES: tuple[str, ...] = get_args(Language)
