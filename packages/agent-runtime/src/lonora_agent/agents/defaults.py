"""The default first agent "Lonora": a convention with no special role or flag (04 §6.1)."""

from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

DEFAULT_AGENT_NAME = "Lonora"
DEFAULT_DESCRIPTIONS = {"en": "Your personal agent.", "ar": "وكيلك الشخصي."}
DEFAULT_INSTRUCTIONS = (
    "Help the user with whatever they ask, including work on their connected trading accounts. "
    "Keep replies short and lead with the answer."
)
DEFAULT_REASON = "default"


def default_description(locale: str | None) -> str:
    language = (locale or "en").split("-")[0].lower()
    return DEFAULT_DESCRIPTIONS.get(language, DEFAULT_DESCRIPTIONS["en"])


async def apply_default_identity(session: AsyncSession, agent_id: str, locale: str | None) -> None:
    """Give the default agent its description and instructions where they are still empty.

    Instruction version 1 records the default text (author user, reason `default`), so the
    history shows where the instructions came from; carried text is never rewritten.
    """
    await session.execute(
        text("""UPDATE ln_agents SET
                description = CASE WHEN description = '' THEN :description ELSE description END,
                settings = :defaults || settings
            WHERE id = :agent""").bindparams(bindparam("defaults", type_=JSONB)),
        {
            "agent": agent_id,
            "description": default_description(locale),
            "defaults": {"reply_mode": "chat"},
        },
    )
    filled = await session.scalar(
        text("""UPDATE ln_agents SET instructions = :instructions
            WHERE id = :agent AND instructions = '' RETURNING id"""),
        {"agent": agent_id, "instructions": DEFAULT_INSTRUCTIONS},
    )
    if filled is None:
        return
    await session.execute(
        text("""INSERT INTO ln_agent_instruction_versions
            (id, agent_id, version, instructions, author, reason, created_at)
            SELECT gen_random_uuid(), CAST(:agent AS varchar), coalesce(max(version), 0) + 1, :instructions,
                'user', :reason, now()
            FROM ln_agent_instruction_versions WHERE agent_id = :agent"""),
        {"agent": agent_id, "instructions": DEFAULT_INSTRUCTIONS, "reason": DEFAULT_REASON},
    )
