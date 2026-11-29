"""Owner text the server writes, in Lonora's fifteen languages (plan Phase 4, VISION 17).

Arabic and English are written where the text is used: ``say(locale, en, ar)``. Each added
language translates them in one file, ``languages/<tag>.json``: ``text`` keyed by the English
sentence, and ``attention`` keyed by attention code (``lonora_bus.attention_messages.json``
holds those in Arabic and English). A sentence a file lacks reads in English.
"""

import json
from functools import cache
from importlib.resources import files
from typing import Any, cast

from .languages import LANGUAGES, Language


def owner_language(tag: str | None) -> Language:
    """The nearest of the fifteen to a language tag (``de-AT`` → ``de``, any Portuguese →
    ``pt-BR``, any Chinese → ``zh-Hans``, ``iw`` → ``he``), English otherwise."""
    code = (tag or "").replace("_", "-").split("-")[0].lower()
    code = {"pt": "pt-BR", "zh": "zh-Hans", "iw": "he"}.get(code, code)
    return cast(Language, code) if code in LANGUAGES else "en"


@cache
def translations(tag: str) -> dict[str, dict[str, str]]:
    """An added language's file; empty for Arabic, English and any other tag."""
    if tag in {"ar", "en"} or tag not in LANGUAGES:
        return {}
    path = files("lonora_contracts").joinpath("languages", f"{tag}.json")
    if not path.is_file():
        return {}
    return cast(dict[str, dict[str, str]], json.loads(path.read_text(encoding="utf-8")))


def say(locale: str | None, en: str, ar: str, **values: Any) -> str:
    """[en] in [locale]'s language with its ``{name}`` placeholders filled from [values]."""
    tag = owner_language(locale)
    text = (
        ar if tag == "ar" else en if tag == "en" else translations(tag).get("text", {}).get(en, en)
    )
    for name, value in values.items():
        text = text.replace("{" + name + "}", str(value))
    return text
