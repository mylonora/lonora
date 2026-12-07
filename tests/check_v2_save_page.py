"""Prove save_page on PostgreSQL (09 §9.4.2, §9.9): a new page needs a title and source,
edits apply all or nothing, reads taint the run, the list, the held card for a page others
can see with the version and visibility it pins, and the page block on the reply."""

import asyncio
import json
import tempfile
from pathlib import Path
from typing import Any

from check_streaming import test_settings
from check_v2_run_creation import enqueue, populate
from cryptography.fernet import Fernet
from lonora_agent.approvals.gate import AskApproval
from lonora_agent.computer.homes import LocalAgentHomeStore
from lonora_agent.engine.tools import AgentToolResult
from lonora_agent.pages.checker import PageChecker
from lonora_agent.pages.store import PageStore, run_page_blocks
from lonora_agent.pages.tools import SAVE_PAGE, PageTools, page_handlers
from lonora_agent.prompts import tools_prompt as prompt
from lonora_agent.runs.host import hold_shared_page_save
from lonora_agent.runs.service import RunRecord
from lonora_agent.runtime.port import ClaimedEffect
from lonora_agent.tools.run import ToolRun
from lonora_contracts.agent_messages import TextContent
from lonora_db.client import Database
from lonora_security.secrets import SecretBox

SCRIPT = Path(__file__).parents[1] / "packages/page-kit/dist/page-check.mjs"
PAGE = """import { Page, Text } from "lonora/page";
export default function App() {
  return <Page title="Plan"><Text>Step one</Text></Page>;
}
"""


def body(result: AgentToolResult) -> dict[str, Any]:
    first = result.content[0]
    assert isinstance(first, TextContent)
    return json.loads(first.text)


def tool_run(db: Database, run: RunRecord, effect: ClaimedEffect | None = None) -> ToolRun:
    return ToolRun(
        db,
        run.id,
        run.agent_id,
        run.space_id,
        run.user_id,
        False,
        thread_id=run.thread_id,
        trigger=run.trigger,
        effect=effect,
    )


async def main() -> None:
    db = Database.connect(test_settings().database_url)
    await populate(db)
    async with db.sessions.begin() as session:
        run = await enqueue(session, "pages-run")
        routine = await enqueue(session, "pages-routine", trigger="routine")
    checker = PageChecker(str(SCRIPT))
    try:
        with tempfile.TemporaryDirectory() as folder:
            objects = LocalAgentHomeStore(Path(folder))
            save = page_handlers(PageTools(checker, objects, web_fetch=False))["save_page"]
            mine = tool_run(db, run)

            needs = await save(mine, {"source": PAGE})
            assert body(needs) == {"error": prompt.PAGE_NEEDS_TITLE}, needs
            both = await save(mine, {"title": "Plan", "source": PAGE, "edits": [{"find": "a"}]})
            assert body(both) == {"error": prompt.PAGE_BOTH_SOURCE_AND_EDITS}
            broken = await save(mine, {"title": "Plan", "source": PAGE.replace("lonora", "x")})
            assert body(broken)["error"].startswith(prompt.PAGE_PROBLEMS)

            made = body(await save(mine, {"title": " Plan ", "source": PAGE}))
            page_id = made["pageId"]
            assert made["version"] == 1 and made["mention"] == f"[Plan](page:{page_id})", made

            half = await save(
                mine,
                {
                    "pageId": page_id,
                    "edits": [
                        {"find": "Step one", "replace": "Step two"},
                        {"find": "missing", "replace": "x"},
                    ],
                },
            )
            assert body(half) == {"error": prompt.PAGE_EDIT_NOT_FOUND}
            edits = [{"find": "Step one", "replace": "Step two"}]
            edited = body(await save(mine, {"pageId": page_id, "edits": edits}))
            assert edited["version"] == 2, edited

            read = await save(mine, {"pageId": page_id})
            assert read.details == {"outside": True}, read.details
            assert "Step two" in body(read)["source"]
            listed = await save(mine, {"list": True})
            assert listed.details == {"outside": True}
            assert [page["pageId"] for page in body(listed)["pages"]] == [page_id]
            renamed = await save(mine, {"pageId": page_id, "title": "Plan"})
            assert body(renamed)["version"] == 3 and not renamed.details, renamed
            missing = await save(mine, {"pageId": "no-such-page"})
            assert body(missing) == {"error": prompt.PAGE_NOT_REACHABLE}

            # A page others can see holds the save for the person's card, which pins the
            # version and visibility it showed.
            store = PageStore(db, SecretBox(Fernet.generate_key().decode()), objects)
            await store.set_visibility(page_id, run.user_id, "link")
            change = {"pageId": page_id, "edits": [{"find": "Step two", "replace": "Step 3"}]}
            held = await hold_shared_page_save(db, run, "ask", SAVE_PAGE, change, "mode")
            assert isinstance(held, AskApproval) and held.once_only, held
            unpinned = await save(mine, change)
            assert body(unpinned) == {"error": prompt.PAGE_CHANGED}
            for version, visibility in ((2, "link"), (3, "people")):
                pins = {"approved_version": version, "approved_visibility": visibility}
                stale = await save(tool_run(db, run, ClaimedEffect("page", "person", pins)), change)
                assert body(stale) == {"error": prompt.PAGE_CHANGED}, (version, visibility)
            pins = {"approved_version": 3, "approved_visibility": "link"}
            approved = await save(tool_run(db, run, ClaimedEffect("page", "person", pins)), change)
            assert body(approved)["version"] == 4, approved
            assert await hold_shared_page_save(db, run, "never", SAVE_PAGE, change, "mode") == (
                "mode"
            )

            # The reply carries one block per page the run saved; a routine's refresh of a
            # page it did not create carries none.
            notes = body(await save(mine, {"title": "Notes", "source": PAGE}))["pageId"]
            refresh = tool_run(db, routine)
            assert body(await save(refresh, {"pageId": notes, "title": "Notes"}))["version"] == 2
            new = body(await save(refresh, {"title": "Daily", "source": PAGE}))
            async with db.sessions() as session:
                blocks = await run_page_blocks(session, run.id, routine=False)
                routine_blocks = await run_page_blocks(session, routine.id, routine=True)
            assert sorted(blocks, key=lambda block: str(block["title"])) == [
                {"kind": "page", "page_id": notes, "version": 1, "title": "Notes"},
                {"kind": "page", "page_id": page_id, "version": 4, "title": "Plan"},
            ], blocks
            assert routine_blocks == [
                {"kind": "page", "page_id": new["pageId"], "version": 1, "title": "Daily"}
            ], routine_blocks
    finally:
        await checker.close()
        await db.close()
    print("PASS save_page: titles, edits, reads taint, list, shared card pins, page blocks")


if __name__ == "__main__":
    asyncio.run(main())
