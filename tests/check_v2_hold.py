"""v2 autonomy during a billing hold (08 §3.11): a recurring routine skips with one history
row per episode and moves on from now, a one-shot due then is missed and kept, and a watch's
change is suppressed without being consumed; resume waits for the hold to clear, runs once
per episode and lets the unconsumed change fire. No model is called. Run on a fresh
disposable *_test database.
"""

import asyncio
import os
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import patch

from alembic.config import Config
from alembic.script import ScriptDirectory
from check_billing_sync import PURCHASE_ITEM, Site, config, page
from check_v2_chat import V2Fixture, scalar
from check_v2_routines import body
from check_v2_watches import PAGE, PUBLIC, fake_client, tick
from lonora_agent.autonomy.hold import hold_history_nonce, resume_after_hold
from lonora_agent.autonomy.routines import schedule_create
from lonora_agent.autonomy.wake import wake_routine
from lonora_agent.models.billing.config_sync import billing_sync
from lonora_agent.models.billing.hold import HoldState
from lonora_agent.tools.run import ToolRun
from sqlalchemy import text


async def main() -> None:
    os.environ["LONORA_PROVIDER_KEY_ANTHROPIC"] = "scripted-model-has-no-key"
    fixture = await V2Fixture().open()
    db = fixture.runtime.db
    try:
        site = Site([page(config=config(1), purchases=[PURCHASE_ITEM], cursor="c1")])
        assert (await billing_sync(db, trigger="start", holds=True, post=site)).ok
        agent = await fixture.agent("Held")
        thread = await fixture.conversation(agent)
        tenancy = ScriptDirectory.from_config(Config("packages/db/alembic.ini")).get_revision(
            "0203_users_spaces"
        )
        assert tenancy is not None
        async with db.engine.begin() as connection:
            await connection.run_sync(tenancy.module.backfill)
            await connection.execute(text("UPDATE ln_threads SET kind = 'chat'"))
        tool_run = ToolRun(
            db=db,
            run_id="none",
            agent_id=agent["id"],
            space_id=await scalar(
                fixture, "SELECT space_id FROM ln_agents WHERE id = :id", id=agent["id"]
            ),
            user_id=await scalar(fixture, "SELECT user_id FROM ln_space_members LIMIT 1"),
            helper=False,
            thread_id=thread["id"],
        )

        async def made(args: dict[str, Any]) -> str:
            return body(await schedule_create(tool_run, {"inChat": False, **args}))["routineId"]

        daily = await made({"name": "Daily", "prompt": "Report.", "every": 1, "unit": "days"})
        once = await made({"name": "Once", "prompt": "Remind.", "delayMinutes": 5})
        watch = await made(
            {
                "name": "Price page",
                "prompt": "Tell me.",
                "watch": {"kind": "http", "url": "https://prices.test/eurusd", "track": ["price"]},
            }
        )
        web = (
            patch("lonora_security.public_http.socket.getaddrinfo", return_value=PUBLIC),
            patch("lonora_security.public_http.httpx.AsyncClient", side_effect=fake_client),
        )
        with web[0], web[1]:
            assert await tick(db, watch) == "skipped"  # the baseline, before the hold
        baseline = await scalar(
            fixture,
            "SELECT watch_state ->> 'fingerprint' FROM ln_routines WHERE id = :id",
            id=watch,
        )
        async with db.sessions.begin() as session:
            since = await session.scalar(
                text("""UPDATE ln_credit_accounts SET hold_reason = 'balance',
                    hold_since = now() RETURNING hold_since""")
            )
        hold = HoldState("balance", since)

        async def due(routine_id: str, minutes: int) -> datetime:
            at = datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=minutes)
            async with db.sessions.begin() as session:
                await session.execute(
                    text("UPDATE ln_routines SET next_wake_at = :at WHERE id = :id"),
                    {"at": at, "id": routine_id},
                )
            return at

        # A recurring routine: two occurrences skipped, one history row, the next from now.
        for minutes in (30, 10):
            assert await wake_routine(db, daily, await due(daily, minutes)) == "skipped"
        history = await scalar(
            fixture,
            """SELECT count(*) || ' ' || bool_and(status = 'cancelled' AND started_at IS NULL
                AND error_code = 'billing_hold' AND client_nonce = :nonce)
                FROM ln_runs WHERE routine_id = :id""",
            id=daily,
            nonce=hold_history_nonce(daily, hold),
        )
        assert history == "1 true", history
        assert await scalar(
            fixture,
            "SELECT next_wake_at > now() + interval '23 hours' FROM ln_routines WHERE id = :id",
            id=daily,
        )

        # A one-shot due during the hold is missed and kept, with no run.
        assert await wake_routine(db, once, await due(once, 1)) == "skipped"
        missed = await scalar(
            fixture,
            """SELECT NOT active AND missed_at IS NOT NULL AND next_wake_at IS NULL
                FROM ln_routines WHERE id = :id""",
            id=once,
        )
        assert missed, missed

        # A watch's change is suppressed but not consumed: its stored state keeps the old page.
        PAGE["body"] = {"price": 2, "noise": "a"}
        with web[0], web[1]:
            assert await tick(db, watch) == "skipped"
        assert baseline is not None and baseline == await scalar(
            fixture,
            "SELECT watch_state ->> 'fingerprint' FROM ln_routines WHERE id = :id",
            id=watch,
        )
        live = "SELECT count(*) FROM ln_runs WHERE status <> 'cancelled'"
        assert await scalar(fixture, live) == 0

        # Resume does nothing while the hold stands, then runs once for the episode.
        episode = {"hold_since": since.isoformat()}
        assert (await resume_after_hold(db, episode)).skipped == "hold_active"
        async with db.sessions.begin() as session:
            await session.execute(
                text("UPDATE ln_credit_accounts SET hold_reason = NULL, hold_since = NULL")
            )
        first, second = await resume_after_hold(db, episode), await resume_after_hold(db, episode)
        assert first == second and first.skipped is None, (first, second)
        assert (first.routines_rearmed, first.watches_reevaluated) == (1, 1), first
        notices = (
            "SELECT count(*) FROM ln_effect_receipts WHERE key LIKE 'billing:billing.resumed:%'"
        )
        assert await scalar(fixture, notices) == 1
        assert await scalar(
            fixture, "SELECT missed_at IS NOT NULL FROM ln_routines WHERE id = :id", id=once
        )
        rechecked = await scalar(
            fixture, "SELECT next_wake_at FROM ln_routines WHERE id = :id", id=watch
        )
        with web[0], web[1]:
            assert await wake_routine(db, watch, rechecked) == "fired"
        assert await scalar(fixture, live) == 1
        held = "SELECT count(*) FROM ln_runs WHERE error_code = 'billing_hold'"
        assert await scalar(fixture, held) == 3  # one per routine, all still terminal
        print(
            "PASS v2 hold: recurring skipped once per episode from now, one-shot missed and "
            "kept, watch change suppressed unconsumed, resume once per episode after the hold"
        )
    finally:
        await fixture.client.aclose()


if __name__ == "__main__":
    asyncio.run(main())
