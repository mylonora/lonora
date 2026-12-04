# Lonora architecture

Lonora is a hosted, mobile-only agent service specialized in trading, built on Rakazo's
architecture in Python. Each customer has one isolated installation, permanently; Lonora
Cloud (`cloud/`, outside the installation image) provisions, updates, monitors and bills
the installations from one admin panel. This file describes one installation, its link to
Lonora Cloud, and the rules every change follows. Until the transformation is complete, `docs/transformation/` holds the
detailed specification and wins where this file is shorter or older.

## The picture

A user owns a personal **space**. A space holds **agents**; each agent has **threads** with
**messages**. Every piece of agent work is a durable **run** row, started at once in the
process that created it, executed by the single engine `lonora_agent.engine`, and finished by
writing messages and **events** that the Android app re-reads after a content-free signal.
Every consequential tool call (sending, deleting, paying, placing or changing a broker order)
passes one **approval gate** and is recorded in the **external-effect ledger**. Trading is a
built-in connector, `trading`, whose tools call `lonora_trading.ExecutionService.execute`, the
single financial door, which keeps its journal, idempotency, reconciliation and the owner's
optional limits. Agents learn through **memory documents**, **skills** and self-edited
**instructions**; act on their own through **routines**, **watches**, **tickets**, the
**scratchpad** and **check-ins**; cooperate through **subagents**, **agent messages** and
**groups**; and may use an optional, lazily started **computer**. Replies are **message
blocks**; for dashboards, reports and trackers an agent builds a **page** (Rakazo Pages) that
the app opens in a sandboxed view. Every model call is charged to the customer's prepaid
**balance**.

## Processes

| Process | Entrypoint | Role |
|---|---|---|
| API | `lonora-api` → `lonora_api.server:main` | HTTP and WebSocket; authenticates, validates, writes rows, starts runs in-process after commit, answers asks, serves the event stream |
| Worker | `lonora-gateway` → `lonora_worker.main:main` | runs found by the lane scan (5 s), the reconciler (leader, 30 s) and `LISTEN runs_ready`; scheduled wakes and maintenance; the billing jobs `billing_sync`, `billing_hold_check` and `credit_reconcile` (each 60 s, 07) and `resume_after_hold` (08 §3.11.2) |
| Migrate | `entrypoint.sh migrate` | Alembic, expand/contract |
| Computer supervisor | `python -m lonora_computer.supervisor` | loopback Docker provider (`127.0.0.1:7091`) for per-agent computers |
| Netguard | `lonora_computer.netguard` | egress guard; blocks MetaApi and broker hosts from computers |
| Browser service | `lonora_tools.browser_service` | headless Chromium for `browser_*` tools when no computer runs |
| SearXNG, Caddy, PostgreSQL 16 | compose | search backend, edge, the only datastore |
| Lonora Cloud site (outside the image, one per host) | `cloud/host/server.mjs` + `cloud/site` | registration and staff approval, provisioning (`customer.sh`), the admin panel (models, providers and their keys, prices, margin, payments queue, subscriptions, adjustments), subscription authority; installations call `POST /api/installation` (`billing_sync`, `payment_submit`) |

Only the API and the Worker are long-lived application processes, and both execute runs.
`stall_guard` stays in both.

## Packages

| Package | Module | Holds |
|---|---|---|
| `apps/api` | `lonora_api` | routes and WebSocket |
| `apps/worker` | `lonora_worker` | worker entrypoint and scheduled jobs |
| `apps/android` | Flutter | the only client |
| `packages/agent-runtime` | `lonora_agent` | `engine/` (the loop), `runtime/` (run request, history, checkpoints, tool wrapper, result store, compaction, stream wrappers, usage), `runs/` (create, claim, lease, execute, steering, pause, recovery, tool execution), `prompts/` (all model-facing text), `approvals/` (gate, rules, checker, effects, cards), `memory/`, `skills/`, `autonomy/`, `agents/`, `models/`, `tools/`, `computer/`, `notifications/`, `voice/`, `pages/` |
| `packages/trading`, `market`, `charts` | `lonora_trading`, … | domain core behind the `trading` connector |
| `packages/adapters` | `lonora_adapters` | broker and market adapters |
| `packages/db` | `lonora_db` | schema and repositories |
| `packages/contracts` | `lonora_contracts` | API contracts, runtime events, message blocks |
| `packages/security` | `lonora_security` | secret cipher (AES-256-GCM, row-bound), URL guard, redaction |
| `packages/auth` | `lonora_auth` | users, sessions, devices |
| `packages/bus` | `lonora_bus` | event append and `NOTIFY` |
| `packages/session` | `lonora_session` | idempotency helpers |
| `packages/computer` | `lonora_computer` | supervisor, netguard, Docker provider |
| `packages/tools`, `core`, `logging` | | tool handlers, run state and failures, logging |

Import rules: `lonora_trading`, `lonora_market` and `lonora_charts` never import
`lonora_agent`. `lonora_agent.engine` imports nothing from Lonora except `lonora_contracts`
types. Only `lonora_agent.runs` writes run state.

## Data

Tenancy: `ln_users`, `ln_spaces`, `ln_space_members`, `ln_user_identities`, sessions, push
devices. Conversation: `ln_agents` (+ `ln_agent_instruction_versions`), `ln_threads`,
`ln_messages` (`blocks`; encrypted `tool_history` that never reaches a client),
`ln_thread_reads`, `ln_chat_groups`. Work: `ln_runs` (eight states), `ln_attempts`,
`ln_steering`, `ln_events` (global cursor, per-thread `seq`, transient progress),
`ln_external_effects`, `ln_workers`. Approvals: `ln_action_approval_rules`,
`ln_action_auto_review_prefs`, `ln_trading_limits`. Learning: `ln_memory_documents`
(+ revisions), `ln_agent_skills`, `ln_scratchpad_items`. Autonomy: `ln_routines` (prompt and
watch kinds, market watches included), `ln_boards`, `ln_tickets`, `ln_ticket_comments`.
Billing: `ln_credit_accounts` (one row), `ln_credit_entries` (one idempotent entry per
source: `call:`, `purchase:`, `adjust:`), `ln_usage_records`, `ln_subscription`,
`ln_billing_config` (versions received from the site). Pages: `ln_pages`, `ln_page_versions`,
`ln_page_images`, `ln_page_grants`, `ln_page_reader_states`, `ln_page_apps`,
`ln_page_comments`, `ln_page_revision_requests`. Tools: `ln_mcp_servers`, `ln_agent_mcp_servers`,
`ln_mcp_oauth_sessions`, `ln_connections`, `ln_secrets`, `ln_computers`,
`ln_computer_execution_leases`, `ln_agent_homes`, `ln_artifacts`. Trading (protected):
`ln_trading_journal`, `ln_execution_receipts`, `ln_broker_deals`, `ln_closed_trades` and the
rest of the trading tables, unchanged.

## A message, end to end

1. The app sends `POST /api/threads/{id}/messages` with a `client_nonce`.
2. One transaction inserts the message (deduplicated by nonce), supersedes a queued run on
   the thread, inserts a queued run and appends `message.created`; then it commits. During a
   billing hold no run is inserted; the message gets one system `billing_notice` block.
3. After commit the API publishes `NOTIFY` with the cursor only and starts the run in-process.
   If it cannot, it publishes `runs_ready` and the Worker picks the run up within five seconds.
4. The executor builds the run request (history, stable system prompt, per-turn data in the
   last user message, tools) and streams runtime events: progress becomes transient
   `thread.progress` events (250 ms); tool calls go to `tool_history` and the effect ledger; an
   ask pauses the run in `waiting_input`; each model HTTP attempt reserves and settles its
   charge against the prepaid balance.
5. Finalize writes the reply with its blocks, deletes transient events, completes the run,
   appends `run.completed`, commits, signals, and pushes when the user is not in the thread.
6. The app re-reads events after its cursor and renders them.

A trade takes the same path: `trade_execute` passes the approval gate, then the door.

## Billing

The admin panel keeps a versioned billing configuration (offerings with provider, model and
cost rates, margin, minimum balance, default, fallback and role offerings, voice rates,
subscription price, top-up options). It reaches each installation through `billing_sync` and
is stored in `ln_billing_config`; provider keys arrive as `LONORA_PROVIDER_KEY_<NAME>` and
never appear in the configuration or in an API response. Every model call (answers, helpers,
compaction, setup, the approval checker, speech to text and text to speech) reserves and
settles its charge, cost × (1 + margin), in `ln_credit_entries`; an unknown or disabled
offering is refused. Purchases and adjustments that staff verified on the site are applied
once each. A billing hold (subscription not active, or balance at or below the minimum)
starts no new runs, cancels queued runs, skips routine occurrences, suppresses watch fires,
applies Deny and refuses Allow, and deletes nothing; signing in, security, export and
deletion, broker connections and sync, trading limits, viewing, pausing agents and routines,
denying approvals, the owner's manual position close, reconciliation, billing and top-up stay
available. One idempotent `resume_after_hold` job resumes work.

## Rules every change follows

1. **One engine.** `lonora_agent.engine` is the only agent loop. No feature adds another.
2. **Subtract first.** Do not rebuild anything the transformation deleted. Add something only
   when it reproduces a Rakazo capability or protects a financial guarantee.
3. **The backend owns orchestration.** The app expresses intent and renders state;
   authorization, validation, retries, recovery and provider translation stay on the server.
4. **Work starts at once** in the process that has it. Durable rows are the backup, sweeps are
   a slow safety net, delivery is at-least-once, side effects are idempotent.
5. **Clients never poll.** They read once and re-read after a content-free signal published
   after commit. Reconnect and foreground are the catch-up.
6. **Model-facing text lives only in prompt modules** (`lonora_agent/prompts/*_prompt.py`) and
   tool definitions. A prompt change adds nothing per-run to the cached prefix.
7. **Migrations are expand/contract.** A migration works with the previous release's code.
   Drops go in a later migration whose first line is `# deferred`; renames are add, backfill,
   switch, deferred drop. Code kept only for the previous release carries
   `compat-shim(after vX.Y.Z)`.
8. **No hardcoded trading strategies,** mandatory analysis workflows, backtesting gates or
   arbitrary financial restrictions. The model decides; code enforces correctness and the
   owner's own limits.
9. **Never resend a financial operation whose result is unknown.** Uncertain → reconcile with
   the broker → settle. This overrides every retry rule.
10. **Ported Rakazo text** keeps the header `# Derived from Rakazo (Apache-2.0): <path>`.
11. **Every model call is charged** to the customer's balance; there is no operator-funded
    path. Models, providers, prices and margins come from the admin panel's configuration and
    are never hard-coded or seeded in a migration.

## Protected guarantees

| # | Guarantee |
|---|---|
| P-1 | One financial door, `ExecutionService.execute`: journal reserve → `before_send` → submit → persist; per-account advisory lock; SDK retries 0 |
| P-2 | Byte-stable `request_hash`, `trade_fingerprint`, `operation_id` for unresolved journal rows (golden vectors) |
| P-3 | Uncertain operations are never resent; reconciliation with broker deal history; the user settles what stays unclear |
| P-4 | Broker identity and account verification, symbol specifications, preflight, lot, margin and pip calculations |
| P-5 | Optional owner-defined trading limits, enforced inside `before_send` in every approval mode |
| P-6 | Duplicate-order prevention (journal idempotency and effect-ledger key) |
| P-7 | Computers, scripts, MCP and integrations cannot reach brokers except through the door |
| P-8 | Customer data is preserved across every migration |
| P-9 | Secrets never reach the model; output is redacted |
| P-10 | Private model reasoning is never shown as a conversational message |

## Names

Rakazo "bot" is Lonora "agent": `message_agent`, `update_agent`, `create_agent`,
`archive_agent`, `list_agents`, `handoff_to_agent`. Ported prompt text says "Lonora" where
Rakazo says "Rakazo". The automated label is
`[Automated message from Lonora, not from the user]`.
