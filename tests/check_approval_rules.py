"""Store approval rules per user or customized shared space on PostgreSQL (05 §2)."""

import asyncio
from collections.abc import Coroutine
from typing import Any

from check_streaming import test_settings
from check_tenancy_migration import OWNER, SPACE
from check_v2_run_creation import populate
from lonora_agent.approvals.rules import (
    DEFAULT_PREFERENCE,
    ApprovalTarget,
    AutoReviewPreference,
    Effect,
    Rule,
    effective_rules,
    effective_target,
    load_preference,
    remove_rule,
    save_rule,
)
from lonora_core.user_error import LonoraError
from lonora_db.client import Database
from sqlalchemy import text

SHARED = "approval-shared-space"


async def check_targets(db: Database) -> None:
    async with db.sessions.begin() as session:
        await session.execute(
            text("""INSERT INTO ln_spaces (id, name, kind, owner_user_id, created_at)
                VALUES (:id, 'Desk', 'shared', :owner, now())"""),
            {"id": SHARED, "owner": OWNER},
        )
        user = await effective_target(session, user_id=OWNER, space_id=SPACE)
        assert user == ApprovalTarget("user", OWNER, None)
        # A shared space follows its members' own settings until it sets a mode.
        assert await effective_target(session, user_id=OWNER, space_id=SHARED) == user
        assert await load_preference(session, user) == DEFAULT_PREFERENCE
        await session.execute(
            text("""INSERT INTO ln_action_auto_review_prefs
                    (id, scope, user_id, enabled, skip_approvals)
                VALUES ('pref', 'user', :owner, false, false)"""),
            {"owner": OWNER},
        )
        assert await load_preference(session, user) == AutoReviewPreference(False, False)
        await session.execute(
            text(
                "UPDATE ln_spaces SET approval_auto = false, approval_never = true WHERE id = :id"
            ),
            {"id": SHARED},
        )
        space = await effective_target(session, user_id=OWNER, space_id=SHARED)
        assert space == ApprovalTarget("space", None, SHARED)
        assert await load_preference(session, space) == AutoReviewPreference(False, True)


async def refused(call: Coroutine[Any, Any, None], code: str) -> None:
    try:
        await call
    except LonoraError as error:
        assert error.code == code, error.code
    else:
        raise AssertionError(f"expected {code}")


async def check_rules(db: Database) -> None:
    user = ApprovalTarget("user", OWNER, None)
    space = ApprovalTarget("space", None, SHARED)
    async with db.sessions.begin() as session:
        await save_rule(
            session, user, Rule("require_approval", "connector", "trading"), created_by=OWNER
        )
        # One rule per target: a new effect replaces the old, whatever the case.
        await save_rule(
            session, user, Rule("always_allow", "connector", "Trading"), created_by=OWNER
        )
        await save_rule(session, space, Rule("deny", "tool", "trade_execute"), created_by=OWNER)
        assert await effective_rules(session, user) == [
            Rule("always_allow", "connector", "Trading")
        ]
        assert await effective_rules(session, space) == [Rule("deny", "tool", "trade_execute")]
    async with db.sessions.begin() as session:
        await refused(
            save_rule(
                session, user, Rule("deny", "tool", "x"), created_by=OWNER, expected_target=space
            ),
            "approval_target_changed",
        )
        await refused(
            save_rule(
                session, user, Rule("always_allow", "tool", "mcp__gh__resume"), created_by=OWNER
            ),
            "approval_rule_not_allowed",
        )
        rule_id = await session.scalar(
            text("SELECT id FROM ln_action_approval_rules WHERE space_id = :id"), {"id": SHARED}
        )
        # A rule is removed only from the target that owns it.
        await refused(remove_rule(session, user, rule_id), "approval_rule_not_found")
        await remove_rule(session, space, rule_id)
        assert await effective_rules(session, space) == []


async def check_concurrent_saves(db: Database) -> None:
    user = ApprovalTarget("user", OWNER, None)

    async def save(effect: Effect) -> None:
        async with db.sessions.begin() as session:
            await save_rule(session, user, Rule(effect, "tool", "web_fetch"), created_by=OWNER)

    effects: tuple[Effect, ...] = ("deny", "require_approval", "always_allow")
    await asyncio.gather(*(save(effect) for effect in effects * 3))
    async with db.sessions() as session:
        count = await session.scalar(
            text("""SELECT count(*) FROM ln_action_approval_rules
                WHERE user_id = :owner AND match_kind = 'tool'"""),
            {"owner": OWNER},
        )
    assert count == 1, count


async def main() -> None:
    db = Database.connect(test_settings().database_url)
    try:
        await populate(db)
        await check_targets(db)
        await check_rules(db)
        await check_concurrent_saves(db)
        print("PASS approval rules: scope targets, one rule per target, refusals, races")
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
