# Lonora v2 transformation: handoff (2026-12-07)

The plan is `14_DIRECT_IMPLEMENTATION_PLAN.md`; decisions are in `00`. This branch
(`v2-handoff`) is the working `dev` tree pushed as is. It is not for merging: each remaining
step lands as its own PR into `main`, cherry-picked from the commits below onto the latest
`main`, merged only when "build" (Validate Lonora) is green on the PR's head, then `main`'s
CI is confirmed green before the next step.

## Where it stands

Done. Every code step through 8.8 and the follow-ups is merged: PRs #37 to #66; #65 is one combined PR for 7.4 to the end, plus two fixes: import boundaries and packaging `lonora_agent.voice`, main `ecd7cd2a`. #65's new `financial` CI job pointed its task fixtures at a database not named `*_test`, so it was red on main; #66 renames it to `lonora_test`, and both `build` and `financial` were green on its head. Nothing in the table below is still unmerged. Left for the owner: production cutover 9.1 to 9.5 (9.3 skipped, v2 starts clean), then 9.6 and 9.7 after cutover.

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


## Design gaps (Ahmed, Dec 7 20:54 UTC: "the three, without 4")

One PR each on `claude/project-thread-9khrqr`, landed with `/tmp/tools/land.py --pr N`
(waits for build and financial on the head, then merges). Plans, wallet and credit packs are
dropped for good.

1. TaskStrip: merged, PR #67 (main `9be1d986`). Tickets carry `origin_thread_id` and
   `origin_run_id` (migration 0221); the strip sits under the reply of the run that added it.
2. Find marks the matches inside bubbles: PR #68 (commit `d4b2a459`).
3. Step folding: local commit `3b16b15b` on top of gap 2. The engine prepends a `steps` block
   (tool names and ok/failed, no arguments, total attempt time) to the final reply; the app
   folds it above the bubble (`finished_steps.dart`). Includes the 13 languages' texts.
4. The rest of the tasks UI package: local commit `ea4e8fce` on top of gap 3. §8d: a trade
   approval's reason is `AgentWords` (other approval details are server-written arguments and
   stay plain); §14: the Agents row on Profile leads with the personal agent's face
   (`LnListTile.leading`); §16.6: `face_flight.dart`, the tapped row's face flies into the
   header (`FaceFlightSlot`). Not applicable in v2: §7 (no agent discussions), §10 and the
   companion parts of §16 (no GlassCompanion), §15 beyond task details (none of its sheets
   exist; short sheets stay on showLnSheet).

## Not started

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
  the Attention circle is gone; the profile takes the circle. §5, §8d, §14 and §16.6 are now
  done (see Design gaps); §7, §10 and the companion parts of §16 stay out.
  The board has no due time, so a new task's due date is dropped on protocol 2.
- Market desk fixes against the package: the screen is built whole so the links can scroll to
  the desk; the account card's balance line is solid white and its pill darker (ma:C0
  contrast); the chip and an order row give way on narrow screens; a calendar line's time
  keeps its date. Tests that guarded removed sections (C11 header alignment, the title) were
  replaced by desk equivalents.
- PRs #3 and #4 and LICENSE are left alone. Never touch live installations, real money or
  broker accounts without the owner.
