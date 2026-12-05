@AGENTS.md

# CLAUDE.md

Behavioral guidelines to reduce common coding mistakes. `AGENTS.md` (imported above) takes
precedence where they overlap.

**Tradeoff:** These guidelines bias toward caution over speed. For trivial tasks, use judgment.

## 1. Think Before Coding

**Don't assume. Don't hide confusion. Surface tradeoffs.**

Before implementing:
- State your assumptions explicitly. If uncertain, ask.
- If multiple interpretations exist, present them - don't pick silently.
- If a simpler approach exists, say so. Push back when warranted.
- If something is unclear, stop. Name what's confusing. Ask.

## 2. Simplicity First

**Minimum code that solves the problem. Nothing speculative.**

- No features beyond what was asked.
- No abstractions for single-use code.
- No "flexibility" or "configurability" that wasn't requested.
- No error handling for impossible scenarios.
- If you write 200 lines and it could be 50, rewrite it.

Ask yourself: "Would a senior engineer say this is overcomplicated?" If yes, simplify.

## 3. Surgical Changes

**Touch only what you must. Clean up only your own mess.**

When editing existing code:
- Don't "improve" adjacent code, comments, or formatting.
- Don't refactor things that aren't broken.
- Match existing style, even if you'd do it differently.
- If you notice unrelated dead code, mention it - don't delete it.

Exception: during the transformation, deleting what
`docs/transformation/12_REMOVAL_AND_REPLACEMENT_MAP.md` marks DELETED, in the phase it names,
is part of the task.

When your changes create orphans:
- Remove imports/variables/functions that YOUR changes made unused.
- Don't remove pre-existing dead code unless asked or listed in the removal map.

The test: Every changed line should trace directly to the task.

## 4. Goal-Driven Execution

**Define success criteria. Loop until verified.**

Transform tasks into verifiable goals:
- "Add validation" → "Write tests for invalid inputs, then make them pass"
- "Fix the bug" → "Write a test that reproduces it, then make it pass"
- "Refactor X" → "Ensure tests pass before and after"

For multi-step tasks, state a brief plan:
```
1. [Step] → verify: [check]
2. [Step] → verify: [check]
3. [Step] → verify: [check]
```

Strong success criteria let you loop independently. Weak criteria ("make it work") require
constant clarification.

## 5. Working in This Repository

- **The plan:** `docs/transformation/14_DIRECT_IMPLEMENTATION_PLAN.md` holds the phases and
  steps; `docs/transformation/00_MASTER_IMPLEMENTATION_DIRECTIVE.md` holds the decisions.
  After a context reset, read `00`, then continue from the first unfinished step of `14`.
  Before editing a file the package references, compare it with the pinned commit
  (`git diff daee8817 -- <path>`) and continue from its current equivalent.
- **Setup:** `scripts/session_setup.sh` runs at every session start (`.claude/settings.json`).
  Run `bash scripts/session_setup.sh android` before Android work (Flutter 3.47.9).
- **Floorplan:** `floorplan/architecture.json` is a navigation aid, not an authority: read it
  to find an area, then confirm in the code. When you add, move or delete files, update the
  map in the same commit (the node, the file's description and `floorplan/recent-work.json`);
  the folder ignores everything, so add new map files with `git add -f`.
- **Ponytail:** run the `ponytail` skill (`.claude/skills/ponytail`) at level `full` from the
  first step.
- **Design:** `DESIGN.md` binds all UI work. The design does not change without the owner.

---

**These guidelines are working if:** fewer unnecessary changes in diffs, fewer rewrites due to
overcomplication, and clarifying questions come before implementation rather than after
mistakes.
