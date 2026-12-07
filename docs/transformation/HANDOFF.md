# Lonora v2 transformation: handoff (2026-12-07)

The plan is `14_DIRECT_IMPLEMENTATION_PLAN.md`; decisions are in `00`. This branch
(`v2-handoff`) is the working `dev` tree pushed as is. It is not for merging: each remaining
step lands as its own PR into `main`, cherry-picked from the commits below onto the latest
`main`, merged only when "build" (Validate Lonora) is green on the PR's head, then `main`'s
CI is confirmed green before the next step.

## Where it stands

Merged up to #64 (7.2): main b086ebcc. Open: #65 = every remaining row below as one PR plus the import-boundary fix (a9576e07 on the branch, d5f38c36 on dev); first CI run was red on lint-imports, fixed; CI re-running, merges when green. Each cherry-pick conflicts in `floorplan/recent-work.json`: keep main's file and add
the step's entry again (`pick.py` does it).

## Merged into main

Everything through step 5.6 (PR #50, main `e8989ea4`), then the workspace start fix (PR #51, main `49a8edb7`): phase 4 from 4.3, phase 5 up to 5.6
(5.5 is out of scope). The first 14 commits on this branch (`b25aedfa` .. `93855d1b`) are
the originals of what main already has; skip them.

Helpers (this branch only): `handoff-tools/land.py --title T --body F <shas>` rebuilds
the PR branch on main, cherry-picks (`pick.py` fixes recent-work.json), opens the PR, waits
for both builds (reruns a failed job once), merges at the head and waits for main green.

Ahmed's choice (Dec 7): merge each PR as soon as its own build is green; do not wait for
main's CI between merges, but stop if main's build is red. Still one PR per step.

Ahmed's second choice (Dec 7, 17:34 UTC): after 7.2 (PR #64), land everything left in the
table as ONE PR, each step still its own commit in table order (`land.py --title ... --body
/tmp/body_integ.md <all shas>`; the shas are the table's, in order). Run "build" once; merge
when green. If red, find the breaking commit (bisect locally), fix it on the branch, re-run.
Never merge red. 9.3 stays skipped; 9.6 and 9.7 wait for cutover.

## Done, not merged (in this order, one PR each)

| Step | Commits |
|---|---|
| 7.2 MCP servers and app connections | `ab52b080` |
| 7.4 computers, browser and web tools | `6f7239e9`, `cb683a2f` |
| 7.5 pages data | `907f0c89` |
| 7.7 save_page | `9a1ca027` |
| 7.8 pages API, apps | `7ef777c3`, `2fe76074` |
| 7.9 page grants, comments, revisions | `68837fe8` |
| 8.1 message blocks, ask_user, message_user | `f1e6f651` |
| 8.2 FCM push | `bf471e91` |
| 8.3 thread API for protocol 2 | `49bcf188`, `4abcd424`, `5b504de2`, `691bdd8f` |
| 8.4 Android protocol 2 | `fa658a36`, `cce75352`, `7ea7f7e9`, `d75632c0` |
| 8.5 GenUI removal | `c9452a30`, `997294cd` |
| 8.6 Android pages and MCP apps | `fd941876`, `9463a2a0`, `6ae64a81`, `325387b6`, `7eaf5629` |
| 7.4 attach_file | `0780a8a5` |
| 8.7 billing screen | `37e6af11` |
| 8.8 voice on protocol 2 | `3f93eca9` + `0cdfeaff` (cherry-pick together) |
| Phase 8 UI: the board on v2 | `2a0bc181` |
| Android Tasks tab and Market desk | `a1848c02` |
| Chat design: helper card, New messages divider, find in the conversation | `87543515` |
| Page kit Arabic words (follow-up) | `c9acbae2` |
| CI job `financial` from the archived draft (follow-up; lands after 7.4, whose `computer` job sits above it in ci.yml) | `a5c4cb9d` |

## Not started

- Chat design (`docs/design/inputs/Lonora_Chat_Today_12.html`): the rest of the chat parts.
  Folded finished steps need the engine to write the `steps` block, which it does not yet.
  Find jumps to a hit and flashes its row; it does not mark the words inside bubbles. The
  prototype also draws plans, a wallet, a card and credit packs: deleted systems
  (AGENTS.md), they stay out.
- The Arabic text sweep to فصحى across Android strings (list every changed string).
- Removing leftover v1 Android screens; flipping `LONORA_EVENTS_PROTOCOL` to 2.
- Phase 9: 9.1–9.5 are the cutover on live installations (owner); 9.6/9.7 come after it,
  as do removing v1 Android screens and making `LONORA_EVENTS_PROTOCOL` default to 2 (an APK
  on protocol 2 needs a v2 engine). The فصحى sweep found no colloquial Android strings.
  Follow-ups done: workspace start (#51), page kit Arabic, financial CI job. "The rest of
  pages.py": every route of 09 §9.4.7 is there; `app_url` stays null (Lonora uses home-screen
  shortcuts, not app subdomains).

## Decisions and deviations

- 9.3 is skipped (owner, 2026-12-07): he is the only user of the old Lonora, so v2 starts
  clean. Built only for it and now candidates to drop: the 8.5 legacy blocks backfill and
  `legacy_rich_content.jsonl` writer (`packages/db/src/lonora_db/migrations_support/legacy_blocks.py`,
  `tests/check_legacy_blocks_backfill.py`, `tests/test_legacy_blocks.py`); v1 compat shims
  kept only for data carry-over can go with 9.7.
- The change-frame kind `tickets` is a Lonora addition to the v2 realtime protocol.
- Tasks UI package (`docs/design/inputs/lonora-tasks-ui/`, PATCHES.md): Tasks is a tab and
  the Attention circle is gone; the profile takes the circle. Skipped: §5 TaskStrip (tickets
  carry no origin thread), §7, §8d, §10 and the companion parts of §14/§16 (files missing
  from the package), §14 (no leading slot in LnListTile), §15 (those sheets do not exist).
  The board has no due time, so a new task's due date is dropped on protocol 2.
- Market desk fixes against the package: the screen is built whole so the links can scroll to
  the desk; the account card's balance line is solid white and its pill darker (ma:C0
  contrast); the chip and an order row give way on narrow screens; a calendar line's time
  keeps its date. Tests that guarded removed sections (C11 header alignment, the title) were
  replaced by desk equivalents.
- PRs #3 and #4 and LICENSE are left alone. Never touch live installations, real money or
  broker accounts without the owner.
