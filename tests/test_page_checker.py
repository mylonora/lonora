"""PageChecker against the built page kit (`pnpm build` writes packages/page-kit/dist)."""

import asyncio
from pathlib import Path

import pytest
from lonora_agent.pages.checker import PageChecker, PageCheckerUnavailable
from lonora_contracts.pages import PAGE_SOURCE_MAX_BYTES

SCRIPT = Path(__file__).parents[1] / "packages/page-kit/dist/page-check.mjs"
PAGE = """import { Page, Button } from "lonora/page";
export default function App() {
  return <Page title="Plan"><Button label="Ask" onClick={() => askAgent("Next?")} /></Page>;
}
"""


def run_checks(checker: PageChecker, *sources: str):
    async def go():
        try:
            return await asyncio.gather(*(checker.check(source) for source in sources))
        finally:
            await checker.close()

    return asyncio.run(go())


def test_checks_pages_through_one_child():
    assert SCRIPT.exists(), "run `pnpm build` first"
    good, bad = run_checks(
        PageChecker(str(SCRIPT)), PAGE, PAGE.replace("lonora/page", "rakazo/page")
    )
    assert good.problems == [] and good.abilities == ["ask"]
    assert good.code is not None and good.code.startswith('"use strict";')
    assert bad.code is None and bad.abilities == []
    assert [(p.line, p.severity) for p in bad.problems] == [(1, "error")]


def test_refuses_an_oversized_page_before_the_child():
    (check,) = run_checks(PageChecker("/missing.mjs"), "x" * (PAGE_SOURCE_MAX_BYTES + 1))
    assert check.code is None and "limit is" in check.problems[0].message


def test_restarts_a_crashed_child_once(tmp_path: Path):
    # The first child dies on its first request; the restarted one answers.
    marker = tmp_path / "crashed"
    script = tmp_path / "flaky.mjs"
    script.write_text(
        'import { existsSync, writeFileSync } from "node:fs";\n'
        'import { createInterface } from "node:readline";\n'
        f"const marker = {str(marker)!r};\n"
        "createInterface({ input: process.stdin }).on('line', (line) => {\n"
        "  if (!existsSync(marker)) { writeFileSync(marker, ''); process.exit(1); }\n"
        "  const { id } = JSON.parse(line);\n"
        "  console.log(JSON.stringify({ id, problems: [], code: 'ok', abilities: [] }));\n"
        "});\n"
    )
    (check,) = run_checks(PageChecker(str(script)), PAGE)
    assert check.code == "ok"


def test_gives_up_after_a_second_timeout(tmp_path: Path):
    script = tmp_path / "silent.mjs"
    script.write_text("process.stdin.resume();\n")
    checker = PageChecker(str(script))
    checker.TIMEOUT_S = 0.2
    with pytest.raises(PageCheckerUnavailable):
        run_checks(checker, PAGE)
