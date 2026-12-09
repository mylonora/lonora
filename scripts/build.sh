#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pyright
PYTHONPATH=".:${PYTHONPATH:-}" .venv/bin/lint-imports --no-cache --no-logo
.venv/bin/python -c 'from lonora_agent.skills.registry import validate_resources; from lonora_tools.loader import load_tools; validate_resources({tool.name for tool in load_tools().definitions()})'
.venv/bin/python -c 'from lonora_agent.skills.builtin import validate_builtin_skills; from lonora_agent.tools.builtin.trading import CATALOG; from lonora_agent.tools.registry import CORE_BUILTIN_TOOLS, META_TOOLS; from lonora_tools.loader import load_tools; validate_builtin_skills(CORE_BUILTIN_TOOLS | META_TOOLS | CATALOG.keys(), {tool.name for tool in load_tools().definitions()})'
.venv/bin/python scripts/export_agent_tool_reference.py --check
.venv/bin/python scripts/export_genui_catalog.py --check
.venv/bin/python scripts/check_policy_distribution.py
pnpm lint
pnpm check
pnpm build
