"""The installed image carries every Python package in the source tree."""

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_every_source_package_is_installed() -> None:
    settings = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["setuptools"]
    found: set[str] = set()
    for source in [*ROOT.glob("packages/*/src"), *ROOT.glob("apps/*/src")]:
        for init in source.rglob("__init__.py"):
            if "__pycache__" not in init.parts:
                found.add(".".join(init.parent.relative_to(source).parts))
    assert found - set(settings["packages"]) == set()
