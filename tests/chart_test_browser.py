"""Select the same pinned Chromium for both renderer test entry points."""

import importlib.util
import os
import shutil
from pathlib import Path


def chromium_executable() -> str | None:
    configured = os.environ.get("LONORA_UI_TEST_BROWSER_PATH")
    if configured:
        return configured if Path(configured).is_file() else None
    if importlib.util.find_spec("playwright") is None:
        return None
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        pinned = playwright.chromium.executable_path
    # CI installs the Chromium revision for its Playwright package.
    return pinned if Path(pinned).is_file() else shutil.which("chromium")
