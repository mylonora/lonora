# 00 — MASTER IMPLEMENTATION DIRECTIVE

**Status:** **APPROVED.** Final, authoritative implementation instruction for Codex. The owner (Ahmed) approved the complete transformation on **2026-12-04** (see *Owner approval and final implementation authority* below).
**Audience:** Codex, working in `mylonora/lonora` (Python backend + Flutter Android app).
**Language of this package:** English. Product UI text stays as the owner has specified (Arabic-first, Modern Standard Arabic for system UI).

---

## Owner approval and final implementation authority

On **2026-12-04** the owner approved this package and the complete transformation it describes: every architectural decision, recommendation, removal, replacement and implementation direction, and the answers to OD-1…OD-5 (resolved in §5). The approval covers the radical change of Lonora's architecture so that it matches Rakazo architecturally and behaviourally as closely as possible, while keeping Python, the trading specialisation and Lonora's product identity.

1. **Rakazo is the authority** for the engine, personality and speaking style, prompt engineering, context, memory, skills, approvals and authorization, autonomy, scheduling, collaboration, the computer environment, general capabilities, message blocks and Pages. Where this package departs from Rakazo, it says so as an **OWNER DECISION (2026-12-04)** (commercial model, hosted models, isolated installations, trading). Nothing else may depart from Rakazo.
2. **Codex is authorised** to replace, rewrite or delete every conflicting historical Lonora decision, vision document, constitution, system prompt, policy file and instruction (§2.2), while preserving customer data (P-8) and the protected financial guarantees (P-1…P-7, P-9, P-10).
3. **Codex proceeds directly.** Do not repeat the investigation, do not reopen any decision in this package, do not propose alternative architectures, and do not add frameworks, engines or systems that the package does not name.
4. **Labels used in every document.** **OWNER DECISION (2026-12-04)** marks a product or business decision by the owner; it is binding even where Rakazo differs. **UPSTREAM** (with a `rakazo:path:Lx-Ly` reference) marks Rakazo behaviour verified in source at the pinned commit. **UNRESOLVED(<doc>#<n>)** marks only an upstream detail that was not verified in source: implement the stated default (it is approved) and leave the comment. No UNRESOLVED item is an open owner question.
5. **The only question still open to the owner** is the copyright line of Lonora's `LICENSE` file (15#1). Do not change `LICENSE`; follow §0 for attribution.

---

## 0. Inspected revisions (pin these before you edit anything)

| Repository | Ref | Commit | Commit date |
|---|---|---|---|
| Rakazo `elie222/rakazo` | `main` | `a66c7260ea706b1342096a2a7c30850c1cdcad68` | 2026-12-04 16:12 +0200 |
| Lonora `mylonora/lonora` | `origin/main` | `daee88175241ae10913f83d3a55612e4241145ee` | 2026-12-02 02:21 UTC |
| Lonora (Codex working branch) | `origin/codex/adaptive-agent-lifecycle` | `87394fe1b070214a7df135c86bd90cb9f57dcc05` | 2026-12-04 14:11 UTC (1 commit ahead of main, 129 files) |
| Rakazo harness dependency | npm `@earendil-works/pi-agent-core` | `1.7.0` | — |
| Rakazo model dependency | npm `@earendil-works/pi-ai` | `1.7.0` | — |

Both repositories are under active development. Every source reference in this package is pinned to the commits above (see `15_SOURCE_REFERENCE_MAP.md`). Before you edit a file, **reconcile**: compare the file at the pinned commit with your working tree (`git diff daee8817 -- <path>`). If a referenced Lonora symbol moved or changed, find its current equivalent and continue; do not repeat the Rakazo investigation. Rakazo references describe the reference behavior; they do not need to be re-read unless a document marks a point **UNRESOLVED**.

Rakazo is licensed **Apache-2.0** (`rakazo:LICENSE`, `rakazo:NOTICE`). Lonora is Apache-2.0 (its `LICENSE` file is byte-identical to Rakazo's, including the line "Copyright 2026 Rakazo contributors" — owner question 15#1). Prompt text and logic ported verbatim from Rakazo must keep attribution: add Rakazo to `THIRD_PARTY_NOTICES.md` (copy of Rakazo's `NOTICE` and a statement that portions are derived from Rakazo, Copyright its authors, Apache-2.0) and keep a one-line header `# Derived from Rakazo (Apache-2.0): <rakazo path>` on each ported prompt module. See `15_SOURCE_REFERENCE_MAP.md §License`.

---

## 1. Objective

Transform Lonora's Python backend (and adapt its Android client) into an architectural and behavioral equivalent of Rakazo:

- Rakazo's **agent harness** (a single turn loop with a runtime event stream, steering, checkpoints, fallback, usage accounting),
- Rakazo's **run orchestration** (durable run rows, push-start after commit, fenced leases, content-free realtime signals, exact pause/resume),
- Rakazo's **prompt and personality architecture** (thin identity + private instructions + tool-tied behavior clauses, cache-stable system prompt, per-turn data in the last user message, `NO_RESPONSE` silence),
- Rakazo's **approval system** (Never / Auto / Ask modes, Allow/Ask/Block rules, approval checker, effect ledger, approval cards) for **every** tool, trading included,
- Rakazo's **memory, skills and learning** (Markdown memory documents, skills catalog, self-edited instructions, history tools),
- Rakazo's **autonomy and multi-agent model** (routines and watches the agent creates itself, scratchpad, check-ins, follow-ups, subagents, agent-to-agent messages),
- Rakazo's **computer** (optional, lazily started, per-agent),
- Rakazo's **communication model** (message blocks, separate tool history, progress events, asks, notifications),
- Rakazo's **Pages** (agent-built pages, dashboards and mini apps with versions, sharing, grants and Rakazo's sandbox boundaries), hosted inside the Android app,
- Rakazo's **hosted model runtime** (operator offerings, roles, fallback, per-HTTP-attempt metering, fail-closed pricing) under Lonora's commercial model: a monthly subscription plus a non-expiring prepaid balance, all prices, margins, models and providers set in the Lonora Cloud admin panel,
- inside Lonora's Python codebase, keeping Lonora's **name, product identity, mobile-only Android app, trading specialization (MetaApi/MetaTrader), customer data, and financial-execution guarantees**.

The target is **not** "inspired by Rakazo". Where Rakazo has a mechanism, Lonora adopts that mechanism. Where Lonora has a mechanism Rakazo does not have, it is **deleted** unless it is listed in §4 (Protected requirements).

---

## 2. Architectural authority

1. **This package is the single architectural authority** (approved 2026-12-04). In case of conflict, precedence is:
   `00 (this file)` > `02_LONORA_TARGET_ARCHITECTURE.md` > the topic documents `03`–`11` > `12_REMOVAL_AND_REPLACEMENT_MAP.md` > `14_DIRECT_IMPLEMENTATION_PLAN.md` > anything else in the Lonora repository.
2. **It supersedes** every conflicting historical Lonora decision: `VISION.md` (all principles and Amendments 1–12), `docs/plans/lonora-plan.md`, `docs/proposals/roadmap-2026-11.md`, `docs/cloud/DECISIONS.md`, `AGENTS.md`, `CLAUDE.md`, the agent constitution and policy files under `packages/agent-runtime/resources/`, and every `docs/*.md` marked or not marked "Superseded by VISION.md". `13_DOCUMENTATION_AND_VISION_REPLACEMENT.md` gives the exact replacement text; apply it in the first implementation phase so no historical instruction tells you to preserve a deleted system.
3. Explicit overrides (each previously forbidden by Lonora's documents, each now required):
   - VISION P4 / roadmap "drop a third-party loop (Pi)": **overridden.** Lonora gets a Python re-implementation of Pi's loop semantics as **its own single engine** (D1). No Pi dependency is shipped (Pi is TypeScript).
   - VISION §4.1, P1, P2, roadmap "approval levels dropped", "Permission prompts: None": **overridden.** Every tool call, trading included, goes through Rakazo's approval gate (D4).
   - VISION §3.2–3.3 lead agent + flat team + supervision: **overridden** by Rakazo's agent model (D11).
   - Amendment 3 item 4, Amendments 4 and 10, `DECISIONS.md` D6/D41 ("operator sells no model access", customers bring their own keys): **overridden** by the OWNER DECISION (2026-12-04): Lonora is hosted, the company manages models, providers and keys centrally, and the customer pays a monthly subscription plus a prepaid balance charged by actual AI usage (D8, D20).
   - Any Lonora text that keeps GenUI, owner-action cards, trading-specific authorization (grants, mandates, Full/Ask trading mode, passkey trade challenges) or a lead/supervision hierarchy: **overridden** (D4, D5, D11, D14).
4. This directive **does not** authorize weakening data protection, financial correctness, user authorization, or production safety (§4).

---

## 3. Implementation rules (apply to every change)

1. **One engine.** There is exactly one agent loop: `lonora_agent.engine` (D1). Delete every other turn executor (current `tool_loop.py`/`model_runtime.py` loop, workspace "provider program" turn execution through ACP, realtime-voice model sessions as a separate agent path). No feature may add a second loop.
2. **Subtract first.** For each subsystem, `12_REMOVAL_AND_REPLACEMENT_MAP.md` gives a verdict: KEPT, SIMPLIFIED, REPLACED, MERGED, DELETED. Do not build a replacement for anything marked DELETED. Introduce something new only when it reproduces a Rakazo capability or preserves a protected trading requirement.
3. **Backend owns orchestration** (Rakazo `AGENTS.md` Architecture): the Android client expresses intent and renders state; authorization, validation, retries, recovery and provider translation stay on the server.
4. **Work starts at once in the process that has it**; durable rows are the backup, sweeps are a slow safety net, delivery is at-least-once, side effects are idempotent (Rakazo run model, `03`).
5. **Clients never poll.** They read once, then re-read when the server publishes a content-free signal after commit (`11`).
6. **Model-facing text lives only in prompt modules** (`lonora_agent/prompts/*_prompt.py` and tool definition modules). No prompt text in business logic. A prompt change adds nothing per-run to the cached prefix (`04`).
7. **Migrations are expand/contract.** A migration must work with the previous release's code. Drops happen in a later migration whose first line is `-- deferred` (Python comment in the Alembic file: `# deferred`). Renames are add → backfill → switch → deferred drop (Rakazo rule, kept).
8. **No hardcoded trading strategies, mandatory analysis workflows, backtesting, or arbitrary financial restrictions.** The model decides its approach; code enforces only correctness and owner-defined limits (`10`).
9. **Verbatim ports.** Where a document says "port verbatim", copy the quoted Rakazo text (with `Rakazo` → `Lonora` and tool names mapped per `02 §6`) and keep the attribution header.
10. **Tests:** add a test only for behavior no existing test catches; financial regression tests listed in `10 §Tests` must pass after every phase; delete tests that only protect deleted systems (`12`).
11. **Never resend a financial operation whose result is unknown.** Uncertain → reconcile against the broker → settle. This rule overrides every retry rule in every document.
12. **Production continuity** (§6): the old stack keeps serving until the new stack is ready for a given deployment; cut-over is per deployment after quiescence.

---

## 4. Protected requirements (must survive unchanged in behavior)

| # | Requirement | Where it lives today | Document |
|---|---|---|---|
| P-1 | Single financial execution door `ExecutionService.execute`, journal reserve → `before_send` → submit → persist, per-account advisory lock, SDK retries = 0 | `lonora:packages/trading/src/lonora_trading/execution.py:L140-L591`, `metaapi.py execute` | 10 |
| P-2 | Byte-stable `request_hash` / `trade_fingerprint` / `operation_id` for every unresolved journal row (golden-vector test before refactor) | `lonora:packages/session/src/lonora_session/idempotency.py:L11-L14` | 10 |
| P-3 | Uncertain operations are never resent; reconciliation with broker deal history; owner attestation for what stays unclear | `reconciliation.py`, `broker_recovery.py`, `owner_controls.attest_operation`, `uncertain_outcome.py` | 03, 10 |
| P-4 | Broker identity / account verification, symbol specifications, preflight, lot/margin/pip calculations | `preflight.py`, `validate_trade`, `verification.py`, sizing modules | 10 |
| P-5 | Owner-defined financial limits enforceable in **every** approval mode (new table, enforced inside `before_send`) | none today (removed by migrations 0086/0087) | 05, 10 |
| P-6 | Duplicate-order prevention (journal idempotency + effect ledger key) | journal + `ln_effect_receipts` | 05, 10 |
| P-7 | Terminal, computer, scripts, MCP and external integrations cannot place or modify broker orders except through the door (workspace egress to MetaApi/brokers blocked) | `lonora:packages/workspace/.../netguard.py`, `egress.py` | 09, 10 |
| P-8 | Customer data: owners/users, agents, threads, messages, memories, secrets/credentials, connected trading accounts, journal, receipts, closed trades, unresolved operations | `lonora_db` | 12, 14 |
| P-9 | Secrets never reach the model; output redaction | `lonora_security.secrets.SecretScan`, `/run/secrets` | 09 |
| P-10 | Private model reasoning is never shown as a conversational message | engine + message publication | 03, 04, 11 |

---

## 5. Decision register (binding; every document follows these)

| ID | Decision | Detail in |
|---|---|---|
| **D1** | **Engine.** `lonora_agent/engine/` is a Python re-implementation of Pi `Agent` + `agent_loop` + Rakazo `pi-runtime` wrappers: typed content-block messages, inner/outer loop, steering and follow-up queues, parallel-by-default tool execution with sequential override, stream-wrapper chain (tool-call ids → fallback/recovery → thinking flag → timeouts → metering), pre-execution checkpoints, `read_tool_result` store (12,000-char result cap), no turn cap (optional per-turn tool-call budget env, unset by default). Replaces Lonora's `tool_loop.py`, `model_runtime.py`, `continuation.py`, `stop_gates.py`, `steering.py`, `tool_batch.py`, `tool_dispatch.py`, `loop_*`. | 03 |
| **D2** | **Run orchestration.** Keep `ln_runs` and its 8-state machine (already equal to Rakazo's); add Rakazo columns and tables: `wake_at`, `client_nonce`, `retry_of_run_id`, `source_message_id`, `ln_attempts`, per-thread event `seq`, pending steering, `ln_external_effects`, `runtime_checkpoint`. Start runs in-process after commit; `LISTEN runs_ready` + 5 s lane scan + leader reconciler (30 s); DB trigger `run_lease:<id>` for stop. | 03 |
| **D3** | **Prompts.** Port Rakazo's 36-block `userTurnInstructions` assembly to `lonora_agent/prompts/`. Stable system prompt; volatile data in the last user message; memory per-turn for chat triggers; `[Automated message from Lonora, not from the user]` label; `escape_prompt_data`. **Delete** constitution, `SOUL.md`, `lonora.md` persona, policy chapters, manifest hashes, trader-voice rules, identity denial lines. Trading knowledge enters only through tool descriptions and built-in skills. | 04 |
| **D4** | **Approvals.** Port Rakazo action approvals: modes `never`/`auto`/`ask`; rules `always_allow`/`require_approval`/`deny` by match kind (tool, connector, site, connection_tool); `plan_action_gate`; LLM approval checker returning `pass`/`ask`/`error`; `ln_external_effects` ledger (`intended→approved/denied→executing→completed/uncertain`); ask-block approval cards with allow/always/deny; 30-minute expiry for unattended cards; one gate for every execution path. **Delete** grants, mandates, `trading_mode` Full/Ask, activation reviews, passkey trade challenges, trade approval cards and their drift/renew workflow, `require_operation_permission`, permission ladder, supervision holds. | 05 |
| **D5** | **Trading under the gate.** Trading tools are ordinary consequential tools of the built-in connector `trading`. OWNER DECISION (2026-12-04, OD-2): they are **not** in Rakazo's "always a person" class; Rakazo's approval system applies exactly as for every other capability, according to the user's settings. There is no separate financial authorization system and no trading-specific permission level. Risk management is the agent's dynamic responsibility: the system imposes no fixed restrictions and the agent invents none for itself; the only limits are those the user sets explicitly (D6). Re-validation of drift/stale target at execute time stays inside the door as a correctness check. Migration never transfers old authorization automatically: every migrated owner gets a `require_approval` rule on connector `trading` (connector-level `require_approval`/`always_allow` match only consequential tools, so market reads never ask — `05#1`); owners who had Full mode get a one-time card offering "Let agents trade without asking", which writes `always_allow` only on the owner's press. | 05, 10 |
| **D6** | **Owner financial limits.** New table `ln_trading_limits` (owner-defined, optional, empty by default; per trading account: max lots per order, max open lots, max daily loss in account currency, allowed symbols). Enforced in `evaluate_execution` inside `before_send` for agent-originated operations in every approval mode; refusal is a domain error returned to the model. No other financial restriction is added. | 05, 10 |
| **D7** | **Memory.** Rakazo `MemoryDocument` model: per-agent (`bot`) and space-shared (`shared`) Markdown documents, `MEMORY.md` index, `ARCHIVE.md` for ended entries, `remember` tool, revisioned optimistic commits, whole-document injection (no retrieval), `search_history`/`read_history`, skills catalog, `update_agent` self-edited instructions with 20-version history. **Delete** Lonora semantic memory (embeddings), context engine, ranked memory, owner signals, knowledge notes, Codex "experience" store, consolidator; migrate their content into memory documents. Semantic memory remains only as Rakazo's optional external-provider interface (no provider configured by default). | 06 |
| **D8** | **Models and commercial model.** OWNER DECISION (2026-12-04, OD-1, OD-4). Lonora is hosted: the company manages providers, credentials, models, availability, usage pricing and margins centrally; customers connect no provider and bring no keys or subscriptions; there is no model picker. Rakazo's hosted model runtime is kept (UPSTREAM: offerings, roles `main`/`approval`/`computer`, fallback offerings, reserve/settle per HTTP attempt, a model without a price never runs). **Commercial model:** (a) one fixed **monthly subscription** for server, hosting and infrastructure; (b) one **prepaid balance** bought from Lonora at any time, charged by actual AI usage (every model call: answers, subagents, compaction, setup, approval checker, voice) at cost rate × (1 + margin). The balance never expires and rolls over; renewal, cancellation or expiry of the subscription never resets or removes it. No tiers, plans, monthly allocations, credit lots, separate wallets, Stripe or trials. **Admin:** the Lonora Cloud admin panel (`cloud/site`, `/admin`) sets subscription price, top-up options, provider cost rates, margin, minimum balance, models, providers, default/fallback/role offerings and voice rates as a versioned billing config, with no code change; provider keys stay sealed operator settings delivered by the existing settings delivery. **Ledger:** inside each installation — one balance account, one append-only ledger (`ln_credit_entries`, unique `source` per call/purchase/adjustment) and `ln_usage_records`; purchases are verified by staff on the site (existing USDT TRC-20 rail) and delivered to the installation by an idempotent pull (`billing_sync`). | 07 |
| **D9** | **Tenancy.** Rakazo's account model: users, spaces (one personal space per user, optional shared spaces), space membership; agents belong to a space. Lonora's singleton `ln_owners` becomes the first `ln_users` row + its personal space on each existing deployment. OWNER DECISION (2026-12-04, OD-3): every customer has **one isolated Lonora installation, permanently** (own server process, database, role and keys, `cloud/host/customer.sh`, D48); customers are never consolidated into a shared runtime. Lonora Cloud (`cloud/site` + `cloud/host`) centrally provisions, updates, monitors and bills installations without any extra engine. | 02, 08 |
| **D10** | **Autonomy.** Rakazo routines (`schedule_create`/`schedule_update`/`schedule_cancel`/`schedule_list`, cron/interval/one-shot, `in_chat`, `ends_at`, model-free watches incl. a `market` watch kind), tickets/board, scratchpad, daily check-in, open-loop follow-ups, `NO_RESPONSE`, stuck-work reminders (4 h) and expiry (24 h). **Delete** continuous Tasks, `task_wait`, task reviews, management task (Full-mode), goals, responsibilities notes, morning brief and weekly report services (they become routines the agent creates when asked), attention projection (replaced by Rakazo notifications). | 08 |
| **D11** | **Multi-agent.** Rakazo bots: name, description, private instructions, avatar, per-bot settings; no lead agent, no roles/templates/classes, no supervision hierarchy. `run_subagent` (one level, ≤4 parallel, hidden thread, `<helper_result>` return), `message_bot` (intents, 100-hop cap, auto outcome return), groups (chat groups with mentions). The default first agent of a new user is named "Lonora" by product convention only. Trading specialization = instructions + built-in trading skills + `trading` connector access. | 08 |
| **D12** | **Computer.** Rakazo computer lifecycle: one `ln_computers` row per agent, machine started lazily on the first tool that needs it, states `stopped/booting/running/suspending/suspended/error/quarantined`, 5-minute fenced execution lease, idle sleep after 10 min, home persisted to object storage. Docker provider via a loopback supervisor. Replaces the shared per-owner workspace container. Broker/MetaApi egress stays blocked (P-7). | 09 |
| **D13** | **Tools & integrations.** Rakazo tool registry: core built-ins with full schemas, the rest behind `find_tool`/`use_tool`; connectors with >20 tools wrapped as `<prefix>_search_tools/_load_tool/_execute_tool`; MCP tools named `mcp__{slug}__{tool}` with per-agent allowlist re-checked at call time; MCP OAuth broker; server-side `secret_request`; secrets AES-256-GCM bound to row id. | 09 |
| **D14** | **Communication.** Rakazo event model (durable `ln_events` with per-thread `seq`, `NOTIFY` with `{cursor}` only, re-read), `Message.blocks` typed union, tool calls/results kept in encrypted `tool_history` never sent to clients, transient `thread.progress` text events (250 ms) deleted at finalize, ask blocks + `threads.answer`, `message_user` (≤500 chars), push kinds `completion/failure/help/takeover` (Rakazo) plus `incoming_call` and `billing`. Transport stays Lonora's WebSocket `/api/ws/events` with Rakazo frame semantics. Message blocks follow Rakazo's schemas, generation, rendering, interaction lifecycle and security boundaries (`11 §3`): the Rakazo kinds listed in `11 §3.3` (incl. `page` and `app`) plus exactly two Lonora extensions, `trade_receipt` and `billing_notice`. Trading information (account info, positions, approvals, execution results, charts) uses these native blocks; a new kind is added only when a trading need cannot reasonably fit an existing kind. Chart capability is kept. **GenUI is deleted completely** (OWNER DECISION 2026-12-04): components, contracts, renderers, compilers, vocabulary, prompts, APIs and client code (`11 §3.7`, `12`); it is never recreated under another name and no parallel UI system is built. Historical GenUI messages are migrated per `11 §3.6` without losing meaningful content. The owner-action card system is deleted and replaced by ask blocks. | 11 |
| **D15** | **Mobile.** The product stays mobile-only. The Flutter Android app (`apps/android`) is the only client and is adapted to D14 contracts; add real push (FCM) registration. No web client is added. | 11 |
| **D16** | **Voice.** Rakazo turn-based voice: speech-to-text → normal send/answer path with voice system note → reply → text-to-speech; `end_call`/`call_user` tools. **Delete** the realtime model voice bridge. | 11 |
| **D17** | **Trading capability.** `lonora_trading` stays the domain core behind built-in tools of connector `trading` (accounts, market data, instrument specs, calculations, charts inspect/draw, orders, positions, execution, management, market events, reconciliation). Market events arrive through routine watches (`watch.kind = "market"`) and broker-event triggers framed as untrusted data. | 10 |
| **D18** | **Governance documents.** One new `docs/ARCHITECTURE.md` (from `02`) + rewritten `VISION.md`, `AGENTS.md`, `CLAUDE.md`; historical docs deleted or moved to `docs/archive/` with a superseded banner. | 13 |
| **D19** | **Codex branch `codex/adaptive-agent-lifecycle`.** Do not merge its continuous-task, task-review, multi-watch `task_wait`, experience store, entry-decision gate, or margin/stop-economics gate. Keep only: `economics.py` pure calculations (as calculation tools, no gate), "helper results stay private to the requester" (matches Rakazo), and `reply_to_owner` semantics folded into `message_user`. | 12, 14 |
| **D20** | **Billing hold and resume.** OWNER DECISION (2026-12-04). When the balance is insufficient (a reservation is refused or the available balance is at or below the admin minimum) or the subscription is not active, the installation enters a hold: no new billable AI activity starts (user messages are stored and answered with a system `billing_notice` block, queued runs are cancelled, running runs stop at their next reservation, routine occurrences are skipped without catch-up, watch fires are suppressed without being consumed, approval Allow is refused while Deny always applies). Nothing is deleted. Model-free essential operations are never blocked: sign-in and account security, export and deletion, broker connect/disconnect, owner manual position close and owner orders, reconciliation of uncertain operations and owner attestation, broker sync, trading limits, viewing accounts, positions and pages, pausing agents, cancelling routines, billing and top-up. When a sync leaves the subscription active and the balance above the minimum, the hold clears and one idempotent `resume_after_hold` worker job re-arms eligible responsibilities from the current time after checking their current state (agent active, routine enabled and not ended, watch re-evaluated now); obsolete executions are never replayed and no financial operation is repeated. There is no separate billing runtime or scheduler. | 07, 08, 10, 11 |
| **D21** | **Pages.** OWNER DECISION (2026-12-04, OD-5). Rakazo Pages are ported with Rakazo's architecture: `save_page`, page versions, images, grants and sharing, reader state, comments, revision requests, page apps, the vendored `packages/page-kit` (styled with Lonora's palette) and the `page`/`app` message blocks. Agents build and update pages and dashboards for accounts, trading, performance and analytics; trading data enters a page only through the agent's trading read tools at build or refresh time (a page holds a snapshot), and a page can never place or modify orders (P-7). Pages are hosted in the Android app in a locked-down WebView with Rakazo's sandbox, CSP and bridge rules, in Lonora's visual identity. Viewing is free; agent work on a page is a billed run. | 09 §9, 11 |

### Owner decisions (all answered 2026-12-04; binding)

| ID | Question | Owner's answer | Implemented by |
|---|---|---|---|
| **OD-1** | Models and providers | Hosted; the company manages models, providers and keys centrally; customers connect nothing; the admin panel changes model, provider and usage cost without code changes; Rakazo's model-runtime architecture is kept. | D8, 07 |
| **OD-2** | Mandatory approval for risk-increasing trades? | No. Rakazo's approval system exactly, all modes and rules; trading is an ordinary capability under the user's settings; no separate financial authorization or trading permission levels; the agent manages risk dynamically; user-set limits, execution correctness, broker verification and duplicate prevention are kept. | D4, D5, D6, 05, 10 |
| **OD-3** | Consolidate customers into one deployment? | No. One isolated installation per customer, permanently; central provisioning, updates, monitoring and billing through Lonora Cloud; no extra engines. | D9, 08, 12 |
| **OD-4** | Model, tariff, prices | All configured in the admin panel: subscription price, top-up options, cost rates, margin, models, providers. Nothing hard-coded or seeded. | D8, 07 |
| **OD-5** | Rakazo Pages | Kept, with Rakazo's original architecture, integrated into the Android app in Lonora's identity, alongside Message Blocks. GenUI stays deleted. | D14, D21, 09 §9, 11 |

The only item still open to the owner is the `LICENSE` copyright line (15#1); it blocks no phase.

---

## 6. Production continuity

**Owner decision (2026-12-09):** there is no v1 or v2, only Lonora, which moves forward through updates. No v1 deployment exists (the only installations are new Lonora Cloud customers), so the `LONORA_ENGINE` setting is removed and its v2 behaviour is the only one; items 1, 2 and 4 below are history. The remaining v1-only code is deleted in the order of `12 §14.1` step 7.

1. Build the new stack **in the same repository, side by side**, behind the deployment setting `LONORA_ENGINE=v2` (default `v1` until cut-over). Expand migrations only; old code keeps working against the expanded schema.
2. Cut-over per deployment: (a) stop admitting new agent runs on v1 (`maintenance` drain), (b) **financial quiescence**: run reconciliation until no journal row is in `reserved/submitted/uncertain` mid-send state, withdraw pending trade-approval cards (no execution), (c) run data migrations (`14 Phase 9`) — the Lonora Cloud site release with the billing changes (`07 §5`) goes first, and every account active at cut-over receives an active subscription period so no running customer starts on hold, (d) switch `LONORA_ENGINE=v2`, (e) keep v1 code for one release (`compat-shim(after v0.3.0)`), (f) deferred drops in the next release.
3. Never auto-transfer financial authorization (D5). Never replay a pending approval from the old system.
4. Android: the server keeps the old endpoints the shipped APK needs until the new APK is published and the compatibility file `infra/release/compatibility.json` requires it.

---

## 7. Execution sequence (summary; full plan in `14`)

| Phase | Content | Exit criterion |
|---|---|---|
| 0 | Governance: apply `13` (new ARCHITECTURE.md, VISION/AGENTS/CLAUDE rewrite, archive old docs), add THIRD_PARTY_NOTICES, golden-vector tests for P-2, freeze financial regression suite | docs merged, tests green |
| 1 | Schema expand (runs, attempts, events seq, steering, effects, checkpoints, users/spaces, approvals, memory documents, routines fields, billing: credit account, ledger, usage records, subscription, billing config; trading limits; the Pages tables come in Phase 7 per `14` 7.5) | migrations up/down on copy of prod data |
| 2 | Engine `lonora_agent/engine` + runtime port + message model + stream wrappers + tool wrapper | engine unit tests with a fake model |
| 3 | Run orchestration (start-after-commit, claim/lease/heartbeat, event append + NOTIFY, pause/resume, steering, stop, recovery, reconciler) | run tests incl. crash/resume |
| 4 | Approval gate + checker + effect ledger + cards; trading tools under gate; door de-delegated; trading limits; owner manual close and attest routes | financial regression suite + approval tests |
| 5 | Prompts, identity, memory, skills; models, ledger, metering; Lonora Cloud site billing (admin config, payments, subscriptions, `billing_sync`); billing hold | prompt snapshot tests; ledger, sync and hold tests |
| 6 | Routines/watches/scratchpad/check-ins/follow-ups/subagents/peers/groups; hold skip and `resume_after_hold` | autonomy and resume tests |
| 7 | Tools registry, MCP, secrets, computer lifecycle, Pages backend (migration `0906_pages`, store, `save_page`, page kit, API, revisions) | computer, MCP and Pages tests |
| 8 | Communication: blocks, tool_history, progress, asks, push; GenUI removal; Android adaptation incl. Pages host and Billing screen; voice | Android integration tests, goldens |
| 9 | Data migration + cut-over per deployment; deletions; deferred drops | v1 code removed |

---

## 8. How to read this package

1. `README.md` (entry point) → this file.
2. `02_LONORA_TARGET_ARCHITECTURE.md` (the shape you are building; names you must use).
3. `01_RAKAZO_ARCHITECTURE.md` (reference behavior you are reproducing).
4. Topic documents in order `03` → `11`; each has *Rakazo source → Lonora today → Keep / Remove / Change / Introduce → Python spec → Data & migrations → Expected behavior → Unresolved*.
5. `12_REMOVAL_AND_REPLACEMENT_MAP.md` (what to delete, in which order).
6. `13_DOCUMENTATION_AND_VISION_REPLACEMENT.md` (apply first, in Phase 0).
7. `14_DIRECT_IMPLEMENTATION_PLAN.md` (execute step by step).
8. `15_SOURCE_REFERENCE_MAP.md` (evidence; consult when a reference does not match your tree).

Items marked **UNRESOLVED** in any document are upstream details that were not verified in source; their defaults are approved. Implement the stated default and leave a `# UNRESOLVED(<doc>#<n>)` comment; do not invent behavior beyond it. No UNRESOLVED item waits for the owner.
