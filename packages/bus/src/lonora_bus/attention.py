"""Translated mandatory alerts; optional runtime chatter stays in the app."""

import json
from collections.abc import Mapping
from functools import lru_cache
from importlib.resources import files
from typing import Any, cast

from lonora_contracts.owner_text import owner_language, translations


@lru_cache(maxsize=1)
def catalogs() -> dict[str, dict[str, str]]:
    return cast(
        dict[str, dict[str, str]],
        json.loads(
            files("lonora_bus").joinpath("attention_messages.json").read_text(encoding="utf-8")
        ),
    )


def attention_text(code: str, locale: str, parameters: Mapping[str, Any] | None = None) -> str:
    tag = owner_language(locale)
    # An added language's file translates the codes; one it lacks reads in English.
    catalog = catalogs().get(tag) or {**catalogs()["en"], **translations(tag).get("attention", {})}
    if code == "model_access_failed" and parameters:
        # The provider's fixed name and the failure family; never the provider's message.
        family = catalog.get(code + "_" + str(parameters.get("reason")))
        if family:
            name = parameters.get("provider_name") or catalog["model_access_endpoint"]
            return family.replace("{provider}", str(name))
    return catalog.get(code, catalog["internal_update"])
