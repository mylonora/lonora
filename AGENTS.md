# AGENTS.md

Rules for anyone changing this repository. `bash scripts/build.sh` and `scripts/gate.sh`
enforce what a check can hold; run them and follow what they say.

## Authority

- `docs/ARCHITECTURE.md` and `VISION.md` describe the system. Until the transformation is
  complete, `docs/transformation/00_MASTER_IMPLEMENTATION_DIRECTIVE.md` and its package decide;
  precedence is `00 > 02 > 03–11 > 12 > 14 >` everything else.
- `docs/archive/`, code comments that cite "VISION", "mandate" or amendment numbers, and v1
  prompt resources are history. They never require keeping or extending a deleted system.

## Repository workflow

- Base new work on the latest `main`.
- Make implementation changes on a focused branch and submit a pull request into `main`.
- Do not push implementation changes directly to `main` unless the owner explicitly
  authorizes that exception.
- Preserve unrelated work. Inspect all unique commits before removing a branch; delete merged
  branches after their pull request is merged.
- Keep credentials, local runtime files, generated build outputs, customer data and real
  production data out of commits. Never print, log or commit a secret; refer to it by name.
- Never weaken or skip a test to get a green run, and never bypass git hooks. Tests that only
  protect a deleted system are deleted in the change that deletes that system.
- Given access to a live installation, only read: never touch a user's agents, routines,
  broker accounts or trades.
- The three product names banned from Android files and images (listed in the message of
  commit `2f1d349c9`) stay banned.

## Architecture

- One engine: `lonora_agent.engine` is the only agent loop. Do not add another turn
  executor, a provider program, a realtime model session or any second path.
- Subtract first. Do not rebuild anything the transformation deleted under any name: trading
  mandates, grants, permission ladders, Full/Ask trading modes, activation reviews, trade
  approval cards, passkey trade challenges, supervision, lead agents, roles or templates,
  continuous Tasks, `task_wait`, goals, morning brief or weekly report services, attention,
  GenUI (under any name), owner-action cards, semantic memory, context engine, provider
  routing, BYOK, a model picker, the realtime voice bridge, subscription plans or tiers,
  credit packs, credit lots or expiries, trials, referrals, Stripe or any card processor, an
  unmetered production mode, operator-funded model calls, a separate financial authorization
  or trading-specific permission levels, merging customer installations.
- Every model call (answers, helpers, compaction, setup, the approval checker, voice) is
  charged to the customer's balance through the metering in `lonora_agent.models`. Models,
  providers, prices and margins come from the Lonora Cloud admin panel's configuration; never
  hard-code or seed them, and never put a provider key in code, configuration or a response.
- Message blocks and Pages are the only rich surfaces; trading results use native blocks.
- The Android app expresses intent and renders state; the backend owns orchestration,
  authorization, validation, retries, recovery and provider translation.
- Work starts at once in the process that has it: never wait on a queue, worker slot, global
  cap or polling loop. Durable rows are the backup; sweeps are a slow safety net. Delivery is
  at-least-once, so make side effects idempotent. Coordinate across processes with Postgres
  transactions, leases and notifications.
- Clients never poll: read once, then re-read when the server publishes a content-free signal
  after the write commits. Reconnect and foreground are the catch-up.
- Every consequential tool call, trading included, goes through `lonora_agent.approvals`
  (`plan_action_gate`) and the external-effect ledger. No tool, script, computer, MCP server
  or integration reaches a broker except through `ExecutionService.execute`.
- Never resend a financial operation whose result is unknown: reconcile with the broker, then
  settle. This overrides every retry rule.
- Protected guarantees P-1–P-10 (`docs/ARCHITECTURE.md`) keep their behavior. The financial
  regression suite (`docs/transformation/10_*`, tests listed there) passes after every change.
- No hardcoded trading strategies, mandatory analysis workflows, backtesting gates or
  arbitrary financial restrictions. Code enforces correctness and the owner's own limits only.
- Migrations keep working with the previous release's code. Drop a column or table in a
  migration whose first line is `# deferred`, and make a dropped column nullable or defaulted
  while it waits; rename by add, backfill, switch, then deferred drop. Code kept only for the
  previous release carries `compat-shim(after vX.Y.Z)`.
- A refusal the caller caused is a domain error the API maps to a client error; let it
  propagate. Treat auth, secrets, computers, host commands and integrations as
  security-sensitive.
- Model-facing text lives only in `lonora_agent/prompts/*_prompt.py` and tool definition
  modules. A prompt change is a general improvement, concise, and adds nothing per-run to the
  cached prefix. Text ported from Rakazo keeps `# Derived from Rakazo (Apache-2.0): <path>`.
- Judge natural-language output with an LLM and a versioned rubric, never keywords.

## Code and tests

- Keep code simple: reuse existing primitives and one source of truth, no speculative
  abstractions or unused flexibility. Comment only when the code cannot explain why.
- Add a test only for a behavior no existing test would catch breaking; call functions
  directly instead of mocking modules. Tests are deterministic and offline.
- UI work follows `DESIGN.md`; run the Android goldens for any UI change.

## Pull requests

- One feature or fix per pull request, in plain words, naming nothing that identifies a user,
  account or machine.
- Description: `## What`, `## Why`, `## Changes` (at most about eight bullets), optional
  `## Risk`, `## Tested`. For schema, prompt or UI changes, say why a smaller change would
  not do.
- When reviewing, judge the change against this file and recommend removing code that does
  not belong.

<!-- BEGIN:turborepo-agent-rules -->

# This is NOT the Turborepo you know

Turborepo configuration, task behavior, and CLI commands can vary between installed versions and may differ from your training data. Resolve the `turbo` package from this file's directory or relevant workspace; in monorepos, it may not be visible from the repository root. For example, run `node -p "require.resolve('turbo/package.json')"` from a workspace that depends on `turbo`.

Read `docs/README.md` inside that installed package first, then read the relevant pages from its `docs/` directory before changing Turborepo configuration or commands. Heed deprecation notices. These bundled docs match the installed package version and are available without network access.

This block is written and re-added by `turbo` before repository-scoped commands when an AI agent is detected. In the Turborepo source repository, its template is defined in `crates/turborepo-cli/src/cli/agent_guidance.rs`. Removing the managed block while updates are enabled means a later qualifying invocation will add it again. Set `"agentGuidance": false` in the root `turbo.json` or `turbo.jsonc` to opt out; this does not remove an existing block. Keep the block committed with your work to avoid an uncommitted change on the next agent invocation.
<!-- END:turborepo-agent-rules -->
