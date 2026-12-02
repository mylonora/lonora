"""Build the common provider package from Lonora's installed instructions and skills."""

import json
from typing import Any

from .skills.loader import load_skill, resources_root
from .skills.registry import built_in_skills

MCP_COMMAND = ("python3", "-m", "lonora_agent.workspace_mcp_stdio")


def mcp_config() -> dict[str, Any]:
    return {
        "mcpServers": {
            "lonora": {"command": MCP_COMMAND[0], "args": list(MCP_COMMAND[1:])},
        }
    }


def workspace_package() -> dict[str, str]:
    prompt = (resources_root() / "system" / "lonora.md").read_text()
    return {
        "lonora.md": prompt,
        "mcp.json": json.dumps(mcp_config(), indent=2) + "\n",
        **{f"skills/{name}/SKILL.md": load_skill(name) for name in built_in_skills()},
    }
