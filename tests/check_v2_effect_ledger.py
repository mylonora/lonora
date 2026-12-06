"""Record, claim, complete and never re-run gated tool effects on PostgreSQL (05 §8)."""

import asyncio

from check_streaming import test_settings
from check_v2_run_creation import enqueue, populate
from lonora_agent.approvals.effects import ApprovalSource, effect_key
from lonora_agent.engine.tools import AgentToolResult, ToolArgs, ToolUpdate
from lonora_agent.prompts.runtime_prompt import (
    DENIED_ACTION_ERROR,
    READ_ONLY_RUN_TOOL,
    uncertain_result,
)
from lonora_agent.runs.claim import cancel_run_locked, claim_run, lock_run_thread
from lonora_agent.runs.tool_execution import Authorize, EffectLedger, execute_tool
from lonora_agent.runtime.port import ToolOutcome, ToolRoute
from lonora_contracts.agent_messages import TextContent
from lonora_contracts.agent_runtime import ConnectorTool
from lonora_db.client import Database
from sqlalchemy import text

SEND = ConnectorTool(
    name="send_note",
    label="Send note",
    connector="fixture",
    category="tests",
    execution_mode="sequential",
    parameters={"type": "object", "properties": {"to": {"type": "string"}}},
    description="Send a note",
    consequential=True,
    mutates_money=False,
)
ROUTE = ToolRoute("fixture")


class Handler:
    def __init__(self, *, fail: bool = False) -> None:
        self.calls = 0
        self.fail = fail

    async def __call__(
        self, name: str, args: ToolArgs, _execution_id: str, _route: ToolRoute, _update: ToolUpdate
    ) -> AgentToolResult:
        self.calls += 1
        if self.fail:
            raise ConnectionResetError("lost while sending")
        return AgentToolResult([TextContent(text=f"sent {args['to']} #{self.calls}")])


async def allow(_tool: ConnectorTool, _args: ToolArgs) -> ApprovalSource:
    return "rule"


async def nothing() -> None:
    pass


async def ignore(_value: object) -> None:
    pass


def text_of(outcome: AgentToolResult | ToolOutcome) -> str:
    result = outcome.result if isinstance(outcome, ToolOutcome) else outcome
    first = result.content[0]
    assert isinstance(first, TextContent)
    return first.text


async def states(db: Database, run_id: str) -> list[tuple[str, int, str | None]]:
    async with db.sessions() as session:
        rows = await session.execute(
            text("""SELECT state, occurrence, approval_source FROM ln_external_effects
                    WHERE run_id = :run ORDER BY occurrence, created_at"""),
            {"run": run_id},
        )
        return [(row.state, row.occurrence, row.approval_source) for row in rows]


async def check_ledger(db: Database) -> None:
    async with db.sessions.begin() as session:
        run = await enqueue(session, "effect-ledger")
    claim = await claim_run(db, run.id, "worker-ledger")
    assert claim is not None
    ledger = EffectLedger(db, claim.lease, run.space_id)
    handler = Handler()

    async def run_call(args: ToolArgs, current: EffectLedger, authorize: Authorize = allow) -> str:
        return text_of(
            await execute_tool(
                SEND,
                args,
                "call",
                ROUTE,
                ignore,
                dispatch=handler,
                before_dispatch=nothing,
                authorize=authorize,
                ledger=current,
            )
        )

    # Without a gate a consequential tool still refuses, exactly as on the read-only path.
    refused = await execute_tool(
        SEND, {"to": "a"}, "call", ROUTE, ignore, dispatch=handler, before_dispatch=nothing
    )
    assert text_of(refused) == READ_ONLY_RUN_TOOL and handler.calls == 0

    assert await run_call({"to": "a"}, ledger) == "sent a #1"
    # The same call twice in one attempt is two effects; a later attempt replays stored results.
    assert await run_call({"to": "a"}, ledger) == "sent a #2"
    assert await states(db, run.id) == [("completed", 0, "rule"), ("completed", 1, "rule")]
    replay = EffectLedger(db, claim.lease, run.space_id)
    assert await run_call({"to": "a"}, replay) == "sent a #1"
    assert await run_call({"to": "a"}, replay) == "sent a #2"
    assert handler.calls == 2

    # A gate's own result (a refusal or a card) runs nothing and records nothing.
    async def refuse(_tool: ConnectorTool, _args: ToolArgs) -> AgentToolResult:
        return AgentToolResult([TextContent(text="denied by rule")], is_error=True)

    assert await run_call({"to": "b"}, ledger, authorize=refuse) == "denied by rule"
    assert len(await states(db, run.id)) == 2

    # A send that dies mid-flight is uncertain and is never executed again.
    failing = Handler(fail=True)
    try:
        await execute_tool(
            SEND,
            {"to": "c"},
            "call",
            ROUTE,
            ignore,
            dispatch=failing,
            before_dispatch=nothing,
            authorize=allow,
            ledger=ledger,
        )
    except ConnectionResetError:
        pass
    else:
        raise AssertionError("the handler error must propagate")
    handler.calls = 0
    retried = EffectLedger(db, claim.lease, run.space_id)
    assert await run_call({"to": "c"}, retried) == uncertain_result(
        "send_note", mutates_money=False
    )
    assert handler.calls == 0 and failing.calls == 1

    # A person's denial is final for the identical call.
    async with db.sessions.begin() as session:
        await session.execute(
            text("""INSERT INTO ln_external_effects
                (id, key, run_id, space_id, tool, connector, args_hash, state, request)
                VALUES ('denied-effect', :key, :run, :space, 'send_note', 'fixture', 'hash',
                        'denied', '{}')"""),
            dict(key=effect_key(run.id, "send_note", {"to": "d"}), run=run.id, space=run.space_id),
        )
    assert await run_call({"to": "d"}, EffectLedger(db, claim.lease, run.space_id)) == (
        DENIED_ACTION_ERROR
    )

    # Ending a run denies what still waits behind an unanswered card.
    async with db.sessions.begin() as session:
        await session.execute(
            text("""INSERT INTO ln_external_effects
                (id, key, run_id, space_id, tool, connector, args_hash, state, request)
                VALUES ('waiting-effect', 'waiting-effect', :run, :space, 'send_note', 'fixture',
                        'hash', 'intended', '{}')"""),
            dict(run=run.id, space=run.space_id),
        )
        await lock_run_thread(session, run.id)
        assert await cancel_run_locked(session, run=claim.run, reason="owner_stop")
        state = await session.scalar(
            text("SELECT state FROM ln_external_effects WHERE id = 'waiting-effect'")
        )
        assert state == "denied"


async def main() -> None:
    db = Database.connect(test_settings().database_url)
    try:
        await populate(db)
        await check_ledger(db)
        print(
            "PASS v2 effect ledger: record, claim, replay, uncertain never re-run, denial, cancel"
        )
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
