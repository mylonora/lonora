"""Every English sentence of the server's owner text, found in the source: what each added
language's file (lonora_contracts/languages/<tag>.json) translates in its ``text`` part.

A module that writes owner text imports ``say`` (or ``translations``) from
``lonora_contracts.owner_text`` (or holds a table one reads, TABLE_MODULES). In such a module
the English is: the second argument of a ``say(...)`` call when it is a string, the first of an
``_every(...)`` call, or a module constant ``NAME_EN`` beside ``NAME_AR``; any
two-string tuple whose other string is Arabic; the ``"en"`` value of a ``{"ar": …, "en": …}``
table; the English words of the fixed-card lists the card guard translates.
"""

import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARABIC = re.compile("[\u0600-\u06ff]")
# Tables read through ``say`` from another module (event_dispatch.offer_text).
TABLE_MODULES = {"packages/db/src/lonora_db/telegram_pairing.py"}
LANGUAGE_FILES = ROOT / "packages/contracts/src/lonora_contracts/languages"


def _strings(node: ast.AST) -> list[str]:
    return [
        item.value
        for item in ast.walk(node)
        if isinstance(item, ast.Constant) and isinstance(item.value, str)
    ]


def _module_texts(tree: ast.Module) -> set[str]:
    found: set[str] = set()
    constants: dict[str, str] = {}
    tuples: dict[str, ast.Tuple] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign | ast.AnnAssign):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name) and node.value is not None:
                    if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                        constants[target.id] = node.value.value
                    if isinstance(node.value, ast.Tuple):
                        tuples[target.id] = node.value
    for name, value in constants.items():
        if name.endswith("_EN") and name[:-3] + "_AR" in constants:
            found.add(value)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in {"say", "_every"} and len(node.args) >= 2:
                english = node.args[1 if node.func.id == "say" else 0]
                if isinstance(english, ast.Constant) and isinstance(english.value, str):
                    found.add(english.value)
            if node.func.id == "_translated" and node.args and isinstance(node.args[0], ast.Name):
                listed = tuples.get(node.args[0].id)
                if listed is not None:
                    found.update(text for text in _strings(listed) if not ARABIC.search(text))
        if isinstance(node, ast.Tuple) and len(node.elts) == 2:
            pair = [
                e.value
                for e in node.elts
                if isinstance(e, ast.Constant) and isinstance(e.value, str)
            ]
            if len(pair) == 2 and sum(bool(ARABIC.search(text)) for text in pair) == 1:
                found.add(next(text for text in pair if not ARABIC.search(text)))
        if isinstance(node, ast.Dict):
            keys = [k.value if isinstance(k, ast.Constant) else None for k in node.keys]
            if set(keys) >= {"ar", "en"}:
                english = node.values[keys.index("en")]
                if isinstance(english, ast.Constant) and isinstance(english.value, str):
                    found.add(english.value)
                elif isinstance(english, ast.Dict):
                    found.update(
                        v.value
                        for v in english.values
                        if isinstance(v, ast.Constant) and isinstance(v.value, str)
                    )
    return found


def english_texts() -> set[str]:
    """The English of every owner text the server writes in a module that translates."""
    found: set[str] = set()
    for path in sorted(ROOT.glob("packages/*/src/**/*.py")) + sorted(
        ROOT.glob("apps/*/src/**/*.py")
    ):
        source = path.read_text(encoding="utf-8")
        if "owner_text import" not in source and str(path.relative_to(ROOT)) not in TABLE_MODULES:
            continue
        found |= _module_texts(ast.parse(source))
    return found


def attention_codes() -> dict[str, str]:
    """The attention messages' English, by code."""
    path = ROOT / "packages/bus/src/lonora_bus/attention_messages.json"
    return json.loads(path.read_text(encoding="utf-8"))["en"]
