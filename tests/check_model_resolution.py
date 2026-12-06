"""Run model resolution against stored billing config versions (07 §6 C1, C3, R1, R2, P6).

Run on a fresh disposable *_test database.
"""

import asyncio
import json
from pathlib import Path
from typing import Any

from check_streaming import test_settings
from check_v2_run_creation import enqueue, populate
from lonora_agent.models.errors import ModelNotConfigured
from lonora_agent.models.resolution import resolve_run_model
from lonora_db.client import Database
from sqlalchemy import text

FIXTURE = Path(__file__).parent / "fixtures/billing_config/valid_minimal.json"


def offering(offering_id: str, model_id: str, *, enabled: bool = True) -> dict[str, Any]:
    base = json.loads(FIXTURE.read_text())["offerings"][0]
    return {**base, "id": offering_id, "model_id": model_id, "enabled": enabled}


async def store(db: Database, version: int, default: str, *offerings: dict[str, Any]) -> None:
    raw = {**json.loads(FIXTURE.read_text()), "offerings": list(offerings)}
    raw["default_offering_id"] = default
    async with db.sessions.begin() as session:
        await session.execute(
            text("INSERT INTO ln_billing_config (version, config) VALUES (:v, CAST(:c AS jsonb))"),
            {"v": version, "c": json.dumps(raw)},
        )


async def resolve(db: Database, run_id: str) -> tuple[str | None, str, int | None]:
    async with db.sessions.begin() as session:
        model = await resolve_run_model(session, run_id)
        return model.offering_id, model.id, model.config_version


async def checks(db: Database) -> None:
    async with db.sessions.begin() as session:
        first = (await enqueue(session, "model-first")).id
    try:
        await resolve(db, first)
    except ModelNotConfigured:
        pass
    else:
        raise AssertionError("A run resolved a model before any config was stored")

    await store(db, 1, "main", offering("main", "claude-haiku-4-5"))
    assert await resolve(db, first) == ("main", "claude-haiku-4-5", 1)
    async with db.sessions.begin() as session:
        pin = (
            await session.execute(
                text("""SELECT offering_id, model_id, model_config_version, thinking_level
                FROM ln_runs WHERE id = :id"""),
                {"id": first},
            )
        ).one()
    assert tuple(pin) == ("main", "claude-haiku-4-5", 1, "medium")

    await store(
        db, 2, "second", offering("main", "claude-fable-5"), offering("second", "claude-fable-5-1")
    )
    assert await resolve(db, first) == ("main", "claude-haiku-4-5", 1)
    async with db.sessions.begin() as session:
        later = (await enqueue(session, "model-later")).id
    assert await resolve(db, later) == ("second", "claude-fable-5-1", 2)

    await store(
        db,
        3,
        "second",
        offering("main", "claude-fable-5", enabled=False),
        offering("second", "claude-fable-5-1"),
    )
    assert await resolve(db, first) == ("second", "claude-fable-5-1", 3)


async def main() -> None:
    db = Database.connect(test_settings().database_url)
    try:
        await populate(db)
        await checks(db)
        print("PASS model resolution pins offerings and config versions per run")
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
