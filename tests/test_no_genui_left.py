"""GenUI is removed and nothing recreates it (11 §3.7).

No tracked module, route, prompt, Dart file or block kind is named `genui`,
`visual_response`, `rich_content` or `ui_submit`. The stored-message backfill
(`legacy_blocks`) and migrations read the old columns and keep their names.
The v1 server paths below still serve the previous release and leave in 9.6.
"""

import re
import subprocess
from pathlib import Path
from typing import get_args

from lonora_contracts.blocks import MessageBlock

ROOT = Path(__file__).resolve().parents[1]
NAMES = re.compile(r"genui|visual_response|visual-response|rich_content|ui_submit", re.IGNORECASE)
SCOPE = ("apps/", "packages/", "scripts/", "tests/")
EXCLUDED = ("packages/db/migrations/versions/", "legacy_blocks", "tests/test_no_genui_left.py")

# compat-shim(after v0.3.0): the v1 server's GenUI, deleted with it in 9.6.
V1_LIVE_PREFIXES = ("packages/core/src/genui/", "tests/fixtures/genui/")
V1_LIVE = frozenset(
    {
        "packages/agent-runtime/resources/prompts/genui_v2.md",
        "packages/agent-runtime/resources/prompts/genui_v2_teaching.md",
        "packages/agent-runtime/src/lonora_agent/genui_capabilities.py",
        "packages/agent-runtime/src/lonora_agent/genui_compile.py",
        "packages/agent-runtime/src/lonora_agent/genui_vocabulary.py",
        "packages/agent-runtime/src/lonora_agent/visual_response.py",
        "packages/contracts/src/genui-catalog.ts",
        "packages/contracts/src/genui.ts",
        "packages/contracts/src/lonora_contracts/genui.py",
        "packages/contracts/src/lonora_contracts/genui_expr.py",
        "packages/contracts/src/lonora_contracts/genui_functions.py",
        "packages/contracts/src/lonora_contracts/genui_icons.py",
        "packages/contracts/src/lonora_contracts/genui_intents.py",
        "packages/contracts/src/lonora_contracts/visual_response.py",
        "packages/contracts/src/visual-response.ts",
        "packages/core/src/visual-response.ts",
        "packages/db/src/lonora_db/genui_slots.py",
        "packages/db/src/lonora_db/genui_submit.py",
        "scripts/export_genui_catalog.py",
        "tests/check_genui_summary_migration.py",
        "tests/core/genui-engine.test.ts",
        "tests/core/genui-parity.test.ts",
        "tests/core/visual-response.test.ts",
        "tests/fixtures/visual-response.mjs",
        "tests/test_genui_contracts.py",
        "tests/test_genui_parity.py",
        "tests/test_genui_projector.py",
        "tests/test_genui_slots.py",
        "tests/test_genui_submit.py",
        "tests/test_genui_taint.py",
        "tests/test_visual_response.py",
    }
)


def _tracked() -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", *SCOPE], cwd=ROOT, check=True, capture_output=True, text=True
    )
    return out.stdout.splitlines()


def test_no_file_is_named_for_genui() -> None:
    named = [
        path
        for path in _tracked()
        if NAMES.search(path)
        and not any(part in path for part in EXCLUDED)
        and path not in V1_LIVE
        and not path.startswith(V1_LIVE_PREFIXES)
    ]
    assert named == []


def test_the_app_has_no_genui_file() -> None:
    assert [p for p in _tracked() if p.startswith("apps/android/") and NAMES.search(p)] == []


def test_no_block_kind_is_genui() -> None:
    union = get_args(get_args(MessageBlock)[0])
    kinds = [get_args(model.model_fields["kind"].annotation)[0] for model in union]
    assert kinds and not [kind for kind in kinds if NAMES.search(kind)]
