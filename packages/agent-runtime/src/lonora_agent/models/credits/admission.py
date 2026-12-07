"""Run admission: an early exit before the first model call (07 §4.9.4). The first
reservation still checks hold, subscription and balance, so this is not the guarantee."""

from sqlalchemy.ext.asyncio import AsyncSession

from ..billing.hold import HoldState, current_billing_hold, dev_unmetered
from ..config import load_current_config
from ..errors import ModelNotConfigured


async def admit_run(session: AsyncSession) -> HoldState | None:
    """The hold that stops the run, or None to admit it; no stored config raises."""
    if dev_unmetered():
        return None
    if await load_current_config(session) is None:
        raise ModelNotConfigured
    return await current_billing_hold(session)
