"""Keep the next tool call and its answer together in the encrypted run record."""

from typing import Literal

from lonora_contracts.agent_runtime import ToolEvent, TurnCheckpoint
from lonora_contracts.domain import Contract
from lonora_security.envelope import RecordCipher
from pydantic import Field
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from ..runtime.checkpoint import without_saved_tool_evidence
from .claim import Claim, require_active_lease


class SavedTurn(Contract):
    version: Literal[1] = 1
    checkpoint: TurnCheckpoint
    execution_id: str | None = None
    answer: str | None = None
    tools: list[ToolEvent] = Field(default_factory=list[ToolEvent])


async def load_checkpoint(
    session: AsyncSession, run_id: str, cipher: RecordCipher
) -> SavedTurn | None:
    sealed = await session.scalar(
        text("SELECT runtime_checkpoint FROM ln_runs WHERE id = :id"), {"id": run_id}
    )
    return SavedTurn.model_validate_json(cipher.open(sealed, run_id)) if sealed else None


async def save_checkpoint(
    session: AsyncSession, *, claim: Claim, cipher: RecordCipher, saved: SavedTurn
) -> None:
    await require_active_lease(session, claim.lease)
    checkpoint = saved.checkpoint.model_copy(
        update={"messages": without_saved_tool_evidence(saved.checkpoint.messages)}
    )
    sealed = cipher.seal(
        saved.model_copy(update={"checkpoint": checkpoint}).model_dump_json().encode(), claim.run.id
    )
    query = text("""UPDATE ln_runs SET runtime_checkpoint = :sealed, pending_tool_call_id = :pending
                   WHERE id = :id AND lease_owner = :owner AND lease_fence = :fence""").bindparams(
        bindparam("sealed", type_=JSONB),
    )
    await session.execute(
        query,
        dict(
            sealed=sealed,
            pending=checkpoint.pending_tool_call_id,
            id=claim.run.id,
            owner=claim.lease.owner,
            fence=claim.lease.fence,
        ),
    )
