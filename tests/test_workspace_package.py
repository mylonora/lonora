"""The program package reflects the runtime sources and ships no credentials."""

import json

from lonora_agent.skills.document import skill_document
from lonora_agent.skills.loader import resources_root
from lonora_agent.workspace_package import MCP_COMMAND, workspace_package


def test_the_workspace_package_has_the_current_prompt_and_every_builtin_skill() -> None:
    source = resources_root()
    files = workspace_package()
    assert files["lonora.md"] == (source / "system/lonora.md").read_text()
    skills = sorted((source / "skills").glob("*/SKILL.md"))
    assert set(files) == {"lonora.md", "mcp.json"} | {
        str(path.relative_to(source)) for path in skills
    }
    for path in skills:
        exported = files[str(path.relative_to(source))]
        assert exported == path.read_text()
        description, body = skill_document(exported, path.parent.name, required=True)
        assert description and body
    transport = json.loads(files["mcp.json"])["mcpServers"]["lonora"]
    assert transport == {"command": MCP_COMMAND[0], "args": list(MCP_COMMAND[1:])}
