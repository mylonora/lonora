# Derived from Rakazo (Apache-2.0): packages/adapters/src/runs/assembly/run-instructions.prompt.ts
"""Who the agent is: its public profile and its private instructions."""


def run_identity_instruction(
    name: str, description: str, instructions: str, *, created: bool
) -> str:
    if created:
        lines = [f"Name: {name or '(none)'}", f"Description: {description or '(none)'}"]
        lines.append(f"Instructions:\n{instructions}" if instructions else "Instructions: (none)")
        return "\n".join(lines)
    lines = [name]
    if description:
        lines.append(description)
    # Older agents saved one text as both fields; do not repeat it.
    if instructions.strip() and instructions.strip() != description.strip():
        lines.append("Teammates see only the profile above. These instructions are private to you:")
        lines.append(instructions)
    return "\n".join(lines)
