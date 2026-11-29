"""The language of server-written owner text: one of the fifteen, Arabic first (VISION 17).

The owner profile's reply language decides it (the nearest of the fifteen, English otherwise),
else bounded evidence from owner messages, else the UI locale. This is the one place a script
test picks that language; model input never depends on it (the model reads the profile's
reply_language itself)."""

import re

from lonora_contracts.languages import Language
from lonora_contracts.owner_text import owner_language
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .schema import MessageRow, OwnerProfileRow
from .transactions import SettingsRepository, owned_thread


async def conversation_locale(session: AsyncSession, owner_id: str, thread_id: str) -> Language:
    await owned_thread(session, owner_id, thread_id)
    # The owner profile's reply language wins; otherwise the owner's latest message.
    profile = await session.get(OwnerProfileRow, owner_id)
    if profile is not None and profile.reply_language:
        return owner_language(profile.reply_language)
    preferences = await SettingsRepository().get(session, "attention-policy:" + owner_id)
    app: Language = owner_language(preferences["locale"]) if preferences.get("locale") else "ar"
    messages = await session.scalars(
        select(MessageRow.content)
        .where(MessageRow.thread_id == thread_id, MessageRow.role == "user")
        .order_by(MessageRow.seq.desc())
        .limit(16)
    )
    for content in messages:
        text = content[:1600]
        if re.search(r"[\u0620-\u064a]", text):
            return "ar"
        # Ignore bare identifiers and short button labels such as Approve. Latin words read in
        # the app's language when it is an added one.
        if " " in text and len(re.findall(r"[A-Za-z]", text)) >= 8:
            return app if app not in {"ar", "en"} else "en"
    return app
