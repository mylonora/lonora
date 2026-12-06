"""The external-effect ledger: one row per gated tool effect, never re-executed when uncertain.

Derived from Rakazo (Apache-2.0): packages/core/src/node/approval-effect-key.ts
Derived from Rakazo (Apache-2.0): packages/db/src/runs/run-effects.ts
"""

import hashlib
import json
import math
from dataclasses import dataclass
from typing import Any, Literal

from lonora_contracts.domain import new_id
from lonora_contracts.runs import Lease
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .checker import Verdict

EffectState = Literal["intended", "approved", "denied", "executing", "completed", "uncertain"]
ApprovalSource = Literal["rule", "mode", "checker", "person"]
DuplicateAction = Literal["execute", "claim_approved", "return", "refuse", "uncertain", "paused"]
PASSED_STATES = frozenset({"approved", "executing", "uncertain", "completed"})


def _plain(value: Any) -> Any:
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise TypeError("stable_json rejects non-finite numbers")
        return int(value) if value.is_integer() else value
    if isinstance(value, list):
        return [_plain(item) for item in value]  # pyright: ignore[reportUnknownVariableType]
    if isinstance(value, dict):
        items: dict[Any, Any] = value  # pyright: ignore[reportUnknownVariableType]
        if not all(isinstance(key, str) for key in items):
            raise TypeError("stable_json needs string keys")
        return {key: _plain(items[key]) for key in sorted(items)}
    raise TypeError(f"stable_json rejects {type(value).__name__}")


def stable_json(value: Any) -> str:
    """Sorted keys, no whitespace, integral floats as integers (JS parity), no other types."""
    return json.dumps(_plain(value), separators=(",", ":"), ensure_ascii=False, sort_keys=True)


def effect_key(run_id: str, tool: str, args: dict[str, Any], occurrence: int = 0) -> str:
    digest = hashlib.sha256(stable_json(args).encode("utf-8")).hexdigest()
    base = f"{run_id}:{tool}:{digest}"
    return f"{base}:{occurrence}" if occurrence > 0 else base


@dataclass(frozen=True)
class EffectRow:
    id: str
    key: str
    run_id: str
    tool: str
    connector: str
    state: EffectState
    claimed_fence: int | None
    approval_source: ApprovalSource | None
    request: dict[str, Any]
    result: dict[str, Any] | None
    review_decision: Literal["pass", "ask", "error"] | None
    approval_message_id: str | None


_FIELDS = """id, key, run_id, tool, connector, state, claimed_fence, approval_source, request,
    result, review_decision, approval_message_id"""


async def record_effect(
    session: AsyncSession,
    *,
    run_id: str,
    space_id: str,
    tool: str,
    connector: str,
    args: dict[str, Any],
    request: dict[str, Any],
    occurrence: int = 0,
    batch_actions: list[dict[str, Any]] | None = None,
) -> EffectRow:
    """Insert the intended effect, or lock the row an earlier attempt already recorded."""
    key = effect_key(run_id, tool, args, occurrence)
    await session.execute(
        text("""INSERT INTO ln_external_effects
                    (id, key, run_id, space_id, tool, connector, args_hash, occurrence, state,
                     request, batch_actions)
                VALUES (:id, :key, :run, :space, :tool, :connector, :hash, :occurrence, 'intended',
                        CAST(:request AS jsonb), CAST(:batch AS jsonb))
                ON CONFLICT (key) DO NOTHING"""),
        dict(
            id=new_id(),
            key=key,
            run=run_id,
            space=space_id,
            tool=tool,
            connector=connector,
            hash=hashlib.sha256(stable_json(args).encode("utf-8")).hexdigest(),
            occurrence=occurrence,
            request=json.dumps(request),
            batch=None if batch_actions is None else json.dumps(batch_actions),
        ),
    )
    row = (
        await session.execute(
            text(f"SELECT {_FIELDS} FROM ln_external_effects WHERE key = :key FOR UPDATE"),
            {"key": key},
        )
    ).one()
    return EffectRow(*row)


async def find_effect(session: AsyncSession, key: str) -> EffectRow | None:
    row = (
        await session.execute(
            text(f"SELECT {_FIELDS} FROM ln_external_effects WHERE key = :key"), {"key": key}
        )
    ).one_or_none()
    return None if row is None else EffectRow(*row)


_LEASE_HELD = """EXISTS (SELECT 1 FROM ln_runs r WHERE r.id = ln_external_effects.run_id
    AND r.status = 'running' AND r.lease_owner = :owner AND r.lease_fence = :fence
    AND r.lease_expires_at > now())"""


async def claim_intended(
    session: AsyncSession, effect_id: str, *, lease: Lease, source: ApprovalSource
) -> bool:
    claimed = await session.scalar(
        text(f"""UPDATE ln_external_effects SET state = 'executing', claimed_fence = :fence,
                    approval_source = :source, updated_at = now()
                 WHERE id = :id AND state = 'intended' AND {_LEASE_HELD} RETURNING id"""),
        dict(id=effect_id, owner=lease.owner, fence=lease.fence, source=source),
    )
    return claimed is not None


async def claim_approved(session: AsyncSession, effect_id: str, *, lease: Lease) -> bool:
    claimed = await session.scalar(
        text(f"""UPDATE ln_external_effects SET state = 'executing', claimed_fence = :fence,
                    updated_at = now()
                 WHERE id = :id AND state = 'approved' AND {_LEASE_HELD} RETURNING id"""),
        dict(id=effect_id, owner=lease.owner, fence=lease.fence),
    )
    return claimed is not None


async def complete(session: AsyncSession, effect_id: str, result: dict[str, Any]) -> None:
    await session.execute(
        text("""UPDATE ln_external_effects SET state = 'completed', result = CAST(:result AS jsonb),
                    updated_at = now() WHERE id = :id AND state IN ('executing', 'uncertain')"""),
        dict(id=effect_id, result=json.dumps(result)),
    )


async def mark_uncertain(session: AsyncSession, effect_id: str) -> None:
    await session.execute(
        text("""UPDATE ln_external_effects SET state = 'uncertain', updated_at = now()
                WHERE id = :id AND state = 'executing'"""),
        {"id": effect_id},
    )


async def approve(session: AsyncSession, effect_id: str) -> bool:
    approved = await session.scalar(
        text("""UPDATE ln_external_effects SET state = 'approved', approval_source = 'person',
                    updated_at = now() WHERE id = :id AND state = 'intended' RETURNING id"""),
        {"id": effect_id},
    )
    return approved is not None


async def save_card_facts(session: AsyncSession, effect_id: str, facts: dict[str, Any]) -> None:
    """What a card showed (a quote, ticket states), for the door once a person approves."""
    await session.execute(
        text("""UPDATE ln_external_effects SET approval_facts = CAST(:facts AS jsonb),
                    updated_at = now() WHERE id = :id AND state = 'intended'"""),
        dict(id=effect_id, facts=json.dumps(facts, default=str)),
    )


async def card_facts(session: AsyncSession, effect_id: str) -> dict[str, Any] | None:
    return await session.scalar(
        text("SELECT approval_facts FROM ln_external_effects WHERE id = :id"), {"id": effect_id}
    )


async def annotate(session: AsyncSession, key: str, values: dict[str, Any]) -> None:
    """What a handler derived before acting (10 §8.2), for reconciling an uncertain effect."""
    await session.execute(
        text("""UPDATE ln_external_effects
                SET annotations = COALESCE(annotations, '{}'::jsonb) || CAST(:values AS jsonb),
                    updated_at = now() WHERE key = :key AND state = 'executing'"""),
        dict(key=key, values=json.dumps(values, default=str)),
    )


async def annotations(session: AsyncSession, effect_id: str) -> dict[str, Any]:
    value = await session.scalar(
        text("SELECT annotations FROM ln_external_effects WHERE id = :id"), {"id": effect_id}
    )
    return value or {}


async def show_card(session: AsyncSession, effect_id: str, message_id: str) -> None:
    await session.execute(
        text("""UPDATE ln_external_effects SET approval_message_id = :message, updated_at = now()
                WHERE id = :id AND state = 'intended'"""),
        dict(id=effect_id, message=message_id),
    )


async def deny(
    session: AsyncSession, effect_id: str, *, result: dict[str, Any] | None = None
) -> bool:
    denied = await session.scalar(
        text("""UPDATE ln_external_effects SET state = 'denied', result = CAST(:result AS jsonb),
                    updated_at = now() WHERE id = :id AND state = 'intended' RETURNING id"""),
        dict(id=effect_id, result=None if result is None else json.dumps(result)),
    )
    return denied is not None


async def deny_intended(session: AsyncSession, run_id: str) -> None:
    """A run that ends behind an unanswered card leaves nothing to approve later."""
    await session.execute(
        text("""UPDATE ln_external_effects SET state = 'denied', updated_at = now()
                WHERE run_id = :run AND state = 'intended'"""),
        {"run": run_id},
    )


async def store_review(session: AsyncSession, effect_id: str, verdict: Verdict) -> None:
    await session.execute(
        text("""UPDATE ln_external_effects SET review_decision = :decision, review_reason = :reason,
                    review_model = :model, updated_at = now() WHERE id = :id"""),
        dict(id=effect_id, decision=verdict.decision, reason=verdict.reason, model=verdict.model),
    )


async def denied_requests(session: AsyncSession, run_id: str, tool: str) -> list[dict[str, Any]]:
    rows = await session.scalars(
        text("""SELECT request FROM ln_external_effects
                WHERE run_id = :run AND tool = :tool AND state = 'denied'
                  AND approval_message_id IS NOT NULL"""),
        dict(run=run_id, tool=tool),
    )
    return list(rows)


def resolve_duplicate(row: EffectRow) -> DuplicateAction:
    """Port of resolveDuplicateEffectGate: never `uncertain -> executing`."""
    if row.state == "intended":
        return "paused" if row.approval_message_id else "execute"
    if row.state == "approved":
        return "claim_approved"
    if row.state == "completed":
        return "return"
    if row.state == "denied":
        return "refuse"
    return "uncertain"


class OccurrenceCounter:
    """The n-th identical consequential call within one live attempt gets its own key."""

    def __init__(self) -> None:
        self._seen: dict[tuple[str, str], int] = {}

    def next(self, tool: str, args: dict[str, Any]) -> int:
        slot = (tool, stable_json(args))
        occurrence = self._seen.get(slot, 0)
        self._seen[slot] = occurrence + 1
        return occurrence
