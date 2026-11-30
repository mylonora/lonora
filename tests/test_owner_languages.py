"""Server owner text in the fifteen languages (plan Phase 4.5).

Each added language's file translates every alert code and every English sentence the server
writes for owners, keeps every placeholder, and leaves nothing empty; a language tag maps to the
nearest of the fifteen, English otherwise; pushes, alerts, notices and form bubbles read the file.
"""

import json
import re

import pytest
from lonora_bus.attention import attention_text
from lonora_contracts.genui_intents import REGISTRY, compose_bubble
from lonora_contracts.languages import LANGUAGES
from lonora_contracts.owner_text import owner_language, say, translations
from owner_text_sources import LANGUAGE_FILES, attention_codes, english_texts

ADDED = [tag for tag in LANGUAGES if tag not in {"ar", "en"}]
PLACEHOLDER = re.compile(r"\{[^{}]*\}")


def placeholders(text: str) -> list[str]:
    found: list[str] = []
    for match in PLACEHOLDER.findall(text):
        name, _, spec = match[1:-1].partition(":")
        found.append(name + (":" + str(spec.count("|")) if spec else ""))
    return sorted(found)


def test_fifteen_languages_arabic_first() -> None:
    assert LANGUAGES[0] == "ar" and len(LANGUAGES) == 15 and len(ADDED) == 13
    assert sorted(path.stem for path in LANGUAGE_FILES.glob("*.json")) == sorted(ADDED)


@pytest.mark.parametrize("tag", ADDED)
def test_each_added_language_translates_every_owner_text(tag: str) -> None:
    file = json.loads((LANGUAGE_FILES / f"{tag}.json").read_text(encoding="utf-8"))
    assert set(file) == {"attention", "text"}
    codes = attention_codes()
    assert set(file["attention"]) == set(codes)
    assert set(file["text"]) == english_texts()
    for code, english in codes.items():
        assert file["attention"][code].strip(), code
        assert placeholders(file["attention"][code]) == placeholders(english), code
    for english, text in file["text"].items():
        assert text.strip() or not english.strip(), english
        assert placeholders(text) == placeholders(english), english


def test_a_tag_maps_to_the_nearest_of_the_fifteen() -> None:
    assert owner_language("ar-EG") == "ar"
    assert owner_language("de-AT") == "de"
    assert owner_language("pt-PT") == "pt-BR"
    assert owner_language("zh_TW") == "zh-Hans"
    assert owner_language("iw") == "he"
    assert owner_language("sv") == "en"
    assert owner_language(None) == "en"


def test_owner_text_reads_each_language_and_falls_back_to_english() -> None:
    german = translations("de")
    assert say("ar", "Morning brief", "موجز الصباح") == "موجز الصباح"
    assert say("en", "Morning brief", "موجز الصباح") == "Morning brief"
    assert say("de", "Morning brief", "موجز الصباح") == german["text"]["Morning brief"]
    assert say("sv", "Morning brief", "موجز الصباح") == "Morning brief"
    assert say("de", "Not a sentence the server writes", "x") == "Not a sentence the server writes"
    for tag in ADDED:
        text = translations(tag)
        assert attention_text("approval_required", tag) == text["attention"]["approval_required"]
    assert attention_text("approval_required", "sv") == attention_codes()["approval_required"]


def test_a_form_bubble_and_its_words_follow_the_language() -> None:
    intent = REGISTRY["alert.create"]
    data = {"symbol": "XAUUSD", "dir": "above", "price": 2650.5}
    japanese = compose_bubble(intent, data, "ja")
    template = translations("ja")["text"][intent.templates["en"]]
    word = template.split("{dir:")[1].split("}")[0].split("|")[0]
    assert word in japanese and "2,650.50" in japanese
    assert compose_bubble(intent, data, "ar").startswith("أنشئ تنبيهًا")
    assert compose_bubble(intent, data, "en").startswith("Create an alert")
