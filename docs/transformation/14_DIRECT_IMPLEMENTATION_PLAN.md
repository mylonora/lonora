# 14 — DIRECT IMPLEMENTATION PLAN

**Status:** **APPROVED** by the owner on **2026-12-04** (00, *Owner approval and final implementation authority*).
**Scope.** The ordered, step-by-step plan Codex executes to turn Lonora `main` into the target in `02`. It sequences the work specified in `03`–`13`; it does not restate those specifications. Each step names its inputs (documents), its outputs (modules, migrations, tests) and its exit check.

**Depends on:** 00, 02, 03–13, 15. Pinned: Rakazo `a66c7260…`, Lonora `daee8817…` (Codex branch `87394fe1…`, see D19).

---

## 0. How to work through this plan

1. **Branch.** Work on a fresh branch from Lonora `main`, not on `codex/adaptive-agent-lifecycle` (D19). Take from that branch only what `12 §12` marks *taken* (`economics.py` as calculation, private helper results, `reply_to_owner` folded into `message_user`).
2. **Reconcile first.** At the start of every phase, run `git diff daee8817 -- <paths touched by the phase>`; if a referenced symbol moved, follow it (00 §0).
3. **One step = one pull request** unless a step says otherwise. Each PR: code + migration (if any) + tests + the doc update named in the step. PR description per repository template. Steps on `cloud/site` and `cloud/host` are PRs in the same repository and ship as their own Lonora Cloud release.
4. **Gates that never move:**
   - the financial regression suite (`10 §14`) is green at the end of every step from Phase 0 on;
   - golden vectors for P-2 (`10 §4.3`) never change;
   - no step adds a second agent loop, a model-facing string outside `lonora_agent/prompts/` or tool definitions, a client poll, or a financial restriction not in `10 §7` (00 §3);
   - no step adds a GenUI successor or a second UI system (D14, 11 §3.7), a second admin app, a payment processor or webhook, a plan, pack, credit lot or credit expiry, or a model, provider, price or margin written in code or seeded by a migration (D8, OD-4).
5. **Feature flag (removed 2026-12-09, 00 §6 owner decision: one Lonora, no v1/v2).** Formerly: all v2 behavior was behind `LONORA_ENGINE=v2` (default `v1`) until Phase 9 (00 §6). v1 code keeps running against the expanded schema. Exception (07 §5.8): from Phase 5 on, `billing_sync` runs in every engine mode so billing state is ready at cut-over; holds are evaluated only under v2.
6. **Import lint.** Add in Phase 0 (`import-linter` contracts in `pyproject.toml`):
   - `lonora_trading`, `lonora_market`, `lonora_charts` must not import `lonora_agent`;
   - `lonora_agent.engine` may import only `lonora_contracts` and stdlib/third-party;
   - `lonora_agent.models` must not import `lonora_agent.engine`;
   - `lonora_agent.pages` and `lonora_api.routes.pages` must not import `lonora_trading` (P-7);
   - v2 modules (`lonora_agent.{engine,runtime,runs,prompts,approvals,memory,skills,autonomy,agents,models,pages,tools,computer,notifications,voice}`) must not import modules marked REPLACED/DELETED in `12` (list kept in `infra/lint/v1_modules.txt`).
7. **Migration names.** Topic documents name their migrations with document-local ids (`0801_tenancy_expand`, `0906_pages`, `NNNN_messages_blocks_expand`, …). This plan fixes the order; each migration gets the next free Alembic revision number in that order and keeps the topic document's name as its slug. Every expand migration is reversible and comes with an idempotent backfill.
8. **No owner gate.** Every owner decision is answered (00 §5, §11 below); no step waits for the owner. The only question still open to the owner is `15#1` (the `LICENSE` copyright line): leave `LICENSE` unchanged; it blocks nothing.
9. **UNRESOLVED.** An `UNRESOLVED(<doc>#<n>)` is an upstream detail that was not verified in source. Implement the stated default (it is approved) and leave the `# UNRESOLVED(<doc>#<n>)` comment. Index in §12.

---

## Phase 0 — Governance, attribution, safety nets

| Step | Work | Inputs | Exit check |
|---|---|---|---|
| 0.1 | Copy this package to `docs/transformation/` (13#1). Apply `13 §§4–8`: new `docs/ARCHITECTURE.md`, rewritten `VISION.md`, `AGENTS.md`, `CLAUDE.md`; move historical docs (incl. `docs/genui.md`, `docs/owner-actions.md`) to `docs/archive/` with the banner; delete per `13 §3`. | 13, 12 §9.16 | No document outside `docs/archive/` instructs preserving a DELETED system (grep for `mandate`, `grant`, `Full mode`, `lead agent`, `GenUI`, `task_wait`, `Stripe`, `bring your own key` outside archive and trading-history docs). |
| 0.2 | Add the Rakazo entry to the existing `THIRD_PARTY_NOTICES.md` and NOTICE (13 §12, 15 §License); header rule for ported prompt modules in `CLAUDE.md`. `LICENSE` stays unchanged (15#1, the only owner question; blocks nothing). | 13, 15 | file present; header rule documented in `CLAUDE.md`. |
| 0.3 | **Golden vectors (P-2):** freeze `request_hash`, `trade_fingerprint`, `operation_id` outputs for representative and all currently-unresolved journal rows. | 10 §4.3 | test committed and green; fails on any byte change. |
| 0.4 | **Freeze the financial regression suite:** mark the existing tests listed in `10 §14.1` as `financial` and add the CI job that runs them on every PR. Keep `tests/test_backtesting_excluded.py`. | 10 §14 | CI job green. |
| 0.5 | Import-lint contracts (§0.6). Add `LONORA_ENGINE` setting (`v1`/`v2`) to `lonora_api/env.py` and worker settings. | 00 §6 | lint passes on `main`. |

## Phase 1 — Schema expand (no behavior change)

Migrations continue the chain after `0202_owner_identities`; run `alembic heads` first and fix duplicate-prefix ambiguity (L1 §3.2) only by adding a merge revision if more than one head exists. Every migration is expand-only and reversible; each comes with a backfill script that is idempotent. The Pages tables (`0906_pages`) belong to the expand set but are created in step 7.5 together with their store, because nothing reads or writes them earlier.

| Step | Migration (in order) | Spec |
|---|---|---|
| 1.1 | `0203_users_spaces` (08 `0801_tenancy_expand`/`0802_tenancy_backfill`): `ln_users`, `ln_spaces`, `ln_space_members`, `ln_user_identities`; add nullable `space_id`/`user_id` to every owner-scoped table; backfill from singleton `ln_owners` (first user + personal space). | 02 §4.1, 08 §1.5 |
| 1.2 | `0204_run_orchestration`: `ln_runs` columns incl. the model pin (`offering_id`, `model_provider`, `model_id`, `thinking_level`, `model_config_version`) and the new `error_code` values, `ln_attempts`, `ln_steering` changes, `ln_events.seq/transient/space_id`, `ln_threads.next_event_seq` + compaction columns, `ln_workers`; trigger `ln_runs_lease_signal` (`run_lease:<id>`). | 03 §9, 07 §5.1 |
| 1.3 | `0205_approvals_effects`: `ln_action_approval_rules`, `ln_action_auto_review_prefs`, `ln_spaces` approval booleans, `ln_external_effects`. | 05 §13.1 |
| 1.4 | `0206_trading_limits`: `ln_trading_limits`. | 10 §7.1 |
| 1.5 | `0207_agents_messages` (08 `0803_agents_expand`, 11 `messages_blocks_expand`): `ln_agents.space_id/settings/archived_at`, `ln_agent_instruction_versions`, `ln_messages.blocks/tool_history/run_id/author_kind/author_agent_id/author_user_id/automated/call_id` and the relaxed `role` check, `ln_thread_reads`, `ln_pruned_message_nonces`, `ln_chat_groups(+members)`, `ln_threads.kind/parent_run_id`. | 02 §4.2, 04 §7, 11 §3.6 |
| 1.6 | `0208_memory_skills`: `ln_memory_documents`, `ln_memory_document_revisions`, `ln_agent_skills`, `ln_scratchpad_items`, full-text index on `ln_messages.content`. | 06 §9.1, 08 §5.5 |
| 1.7 | `0209_autonomy` (08 `0804_routines_expand`, `0808_tickets_expand`, `0810_groups`): `ln_routines` columns (kind, watch, watch_state, in_chat, ends_at, pinned_model, next_wake_at, wake_nonce, created_by, created_by_user_id, notify, webhook_enabled, failure columns, **`missed_at`**), `ln_boards`, `ln_tickets`, `ln_ticket_comments` tables. | 08 §3.9, §3.11.3, §4.4, 11#4 |
| 1.8 | `0210_billing`: the five installation billing tables exactly as `07 §5.1` — `ln_credit_accounts` (singleton `'customer'`), `ln_credit_entries` (+ guard trigger), `ln_usage_records`, `ln_subscription` (singleton `'customer'`), `ln_billing_config` — and the two singleton rows. Nothing else is seeded (no config, offering, price or balance; OD-4). | 07 §5.1, §5.3 |
| 1.9 | `0211_tools_computer` (09 `0901_mcp` … `0905_computers`): `ln_mcp_servers`, `ln_agent_mcp_servers`, `ln_mcp_oauth_sessions`, `ln_connections`, `ln_secrets` columns (`kind` values incl. `page_share`), `ln_computers`, `ln_computer_execution_leases`, `ln_agent_homes`, `ln_artifacts` table. | 09 §§1.5–5.6, §9.7 |
| 1.10 | `0212_push` (11 `notifications_expand`): push registration columns (`user_id`, `provider`, `platform`, `presentation`, `app_version`), `ln_notification_prefs`. | 11 §§8, 13 |

**Exit:** `alembic upgrade head` then `downgrade -1` repeatedly on a copy of production data from each deployment; v1 test suite green; financial suite green.

## Phase 2 — Engine and runtime (no production path yet)

| Step | Work | Spec |
|---|---|---|
| 2.1 | `lonora_contracts`: content-block message types, `RuntimeEvent` union, `AgentUsage`, `ConnectorTool`, model error classes. | 03 §§1.4, 2.4 |
| 2.2 | `lonora_agent/engine/`: `agent.py`, `loop.py` (exact inner/outer order, terminate-batch rule, length-stop text), `messages.py` (`transform_messages`), `tools.py` (parallel/sequential executor), `events.py`. | 03 §1 |
| 2.3 | `lonora_agent/runtime/port.py`, `pi_runtime.py` (queue bridge, cleanup), `history.py` (+ TurnTranscript), `checkpoint.py` (TurnCheckpoint v1, encrypted envelope). | 03 §§2, 4.7, 6.1–6.2 |
| 2.4 | `runtime/stream/`: `unique_ids`, `fallback` (state machine, 2/8/20 s; account errors never switch), `thinking_activity`, `reliable` (120/30/180 s), `observed` (reserve/settle hooks; no-op observer until step 5.7). | 03 §3 |
| 2.5 | `runtime/tool_wrapper.py`, `tool_results.py` (12,000-char cap, `read_tool_result`), termination rules, silent continuation (max 3), `NO_RESPONSE`, post-run decision order; texts in `prompts/automated_prompt.py`. | 03 §§4–5 |
| 2.6 | `runtime/context_policy.py`, `runtime/compaction.py`, thinking handling (P-10), caching keys. | 03 §6 |
| 2.7 | `lonora_agent/models/providers/`: `fake.py` (engine test model) and the wire clients `anthropic_messages.py`, `openai_completions.py`, `openai_responses.py` (merged from `lonora_adapters.models`; credentials read from `LONORA_PROVIDER_KEY_<NAME>` named by an offering's `credential_env`). | 07 §3.1, §4.5 |

**Exit:** engine/runtime unit tests with a scripted fake model cover: tool batches, steering, pause tools, length stop, fallback switch, cut-reply continuation, checkpoint/restore, thinking never emitted as text.

## Phase 3 — Run orchestration (v2 path, behind the flag)

| Step | Work | Spec |
|---|---|---|
| 3.1 | `lonora_agent/runs/service.py`: create run, supersede queued, `start_after_commit` in the API process, `NOTIFY runs_ready`; `insert_terminal_history_run` (the one terminal insert, used by 6.5). | 03 §7.5–§7.6 |
| 3.2 | `runs/claim.py`: CAS claim, 5-min lease, 60 s heartbeat, fence on every write, `LISTEN run_lease:<id>` stop. `runs/recovery.py`: 5 s lane scan, leader reconciler (30 s, advisory lock), crash-loop cap (03#3), stuck work 4 h / 24 h. | 03 §7 |
| 3.3 | `runs/executor.py`: claim → `admit_run` hook (no-op until 5.9) → attempts, RuntimeEvent → messages/tool_history/events, finalize transaction, transient progress deletion; `runs/steering.py`; `runs/pause.py` (`waiting_input`/`waiting_takeover`, exact resume via checkpoint). | 03 §7.12, 11 §4 |
| 3.4 | `runs/tool_execution.py` boundary with a pass-through gate (allow-all) **only for read-only tools**; consequential tools refuse on v2 until Phase 4. | 03 §4.6 |
| 3.5 | `lonora_bus` rewrite: append event with per-thread `seq` + `NOTIFY {cursor}`; WebSocket protocol 2 (11 §2) beside the v1 protocol, incl. `change` frames (`publish_change`). | 11 §§1–2 |
| 3.6 | Worker: `lonora_worker.runtime` builds lanes on `lonora_agent.runs` and the job runner (job keys, markers) used by the billing, resume and page jobs; v1 Gateway steps untouched. | 02 §2.1 |

**Exit:** run tests — crash mid-tool and resume, lease loss with fenced write rejected, double claim, steering mid-turn, pause/answer exact resume, stop via trigger, superseding, at-least-once delivery with idempotent finalize; an end-to-end chat on `LONORA_ENGINE=v2` in a dev deployment with read-only tools (`LONORA_BILLING=dev-unmetered`, development only).

## Phase 4 — Approvals, effect ledger, trading under the gate

| Step | Work | Spec |
|---|---|---|
| 4.1 | `lonora_agent/approvals/`: modes, rules (deny wins, specificity), classification of consequential tools, taint (sources (a)–(c) now; (d) page asks in 7.7), `plan_action_gate` decision table, mandatory-person class exactly as Rakazo's, with **no trading entry** (OWNER DECISION (2026-12-04), OD-2; no trading-specific flag or permission level). | 05 §§1–6 |
| 4.2 | LLM approval checker (prompt port, JSON pass/ask/error, 10 s, one retry, error → ask); its model call is metered as `operation_kind='review'` once step 5.7 lands. | 05 §7, 07 §6 L11 |
| 4.3 | `ln_external_effects` ledger and state machine; integrate in `runs/tool_execution.py` (intended → approved/denied → executing → completed/uncertain; uncertain never re-executed). | 05 §8, 03 §4.7 |
| 4.4 | Approval cards as ask blocks (allow / always / deny), answer endpoint, unattended expiry 30 min, `APPROVAL_CONTINUATION_LEAD`, "always" writes a rule; Settle variant (`settle_operation`) of the ask block. | 05 §10, 11 §6, 10 §5.3 |
| 4.5 | Built-in connector `trading` (tools per `10 §2`, descriptions without strategies, order mutations `sequential`), executing in the Worker process (10 §1.5, 10#2). | 10 §§1–2 |
| 4.6 | Door de-delegation on the v2 path: `ExecutionService.execute` receives the v2 `authorization` callback (gate already decided) and the `origin` parameter (`agent` with a lease, `owner_manual` without; T-D15) — v1 keeps its callback (12#13). Drift/stale target stays as a correctness check. | 10 §§3.4–3.7 |
| 4.7 | `ln_trading_limits`: API (owner-only), enforcement in `evaluate_execution` inside `before_send` for agent-originated ops in every mode; verbatim error texts. | 10 §7 |
| 4.8 | Duplicate prevention: journal idempotency + effect key; `receipt_or_reconcile`; close sets. | 10 §8 |
| 4.9 | Egress/bypass: computers and MCP cannot reach broker hosts; gate covers MCP and computer tools. | 10 §9, 09 §10 |
| 4.10 | Stop scheduling `activation_reviews` and `approval_drift` for v2 deployments. | 12 §14.1 step 3 |
| 4.11 | **Owner trading controls** (OWNER DECISION (2026-12-04), D.5): `lonora_trading/owner_close.py` (`close_position`, `close_all` with the frozen set in `ln_effect_receipts` `owner-close-set:<set_id>`), routes `POST /api/trading/accounts/{account_id}/positions/{position_id}/close` and `…/positions/close-all` (`client_nonce`, space owner only; door with `lease=None`, `origin="owner_manual"`; relay payload carries `origin`); `POST /api/trading/operations/{operation_id}/attest` → `attest_operation` (settles a matching ask block in the same transaction). No run, no gate, no model call, never reads the billing hold. | 10 §3.8, §5.3, §1.7 |

**Exit:** approval test matrix (05 §14) + financial suite + new trading tests (10 §14.2: limits, uncertain-on-resume, no resend, duplicate key, egress, T-D15, owner close T-O1…T-O9, gate T-G1…T-G4) green; manual: on a demo broker account an agent places an order after approval in `ask` mode, without asking in `never` mode, and is refused by a limit in both; the owner closes one position and closes all from the API with no model call.

## Phase 5 — Prompts, identity, memory, skills, models and billing

Order inside the phase follows `07 §5.8`: the Lonora Cloud site billing release (5.5) is deployed **before** any installation release that carries the installation billing code (5.6–5.9).

| Step | Work | Spec |
|---|---|---|
| 5.1 | `lonora_agent/prompts/`: system prompt, 36-block `user_turn_instructions` with conditions, turn-data JSON, automated label, `escape_prompt_data`, attribution headers; prompt snapshot tests; cache-prefix stability test. No GenUI or card-teaching text is ported. | 04 §§2–5 |
| 5.2 | Identity: agent name/description/instructions, `update_agent` + 20-version history (model shown read-only as the offering's `display_name`); default first agent "Lonora". | 04 §§6–7, 06 §8 |
| 5.3 | Memory documents store, tools (`remember`, `recall_memory`, `reflect_memory`, `save_memory`, `forget_memory`, `delete_shared_memory`), injection, history tools (`search_history`, `read_history`). | 06 §6 |
| 5.4 | Skills catalog + built-in trading knowledge skills (no strategies). | 06 §7 |
| 5.5 | **Lonora Cloud site billing release** (`cloud/site`, `cloud/host`; 07 §5.8 step 1): `site.db` upgrade in `openDb` (`payments` → many rows with `kind`/`status`, migration of existing rows, `subscriptions` with one month for every account active at migration, `balance_adjustments`, `installation_billing`, `billing_config_versions`); `POST /api/installation` ops `billing_sync` and `payment_submit` (installation key); `/api/payment` writes `subscription` payments; admin functions (lowercase file names, `server.mjs` route rule) and the three admin pages Billing settings (versioned config, shared JSON schema), Payments queue (verify extends `current_period_end` from `max(now, end)` by one calendar month; reject with reason), Account billing (cancel, adjustments with reason, last report); provider keys as sealed `provider_key_<name>` settings delivered as `LONORA_PROVIDER_KEY_<NAME>` (`OPERATOR_SETTINGS`, `deliveredEnv`, `customer.sh` allow-list); `workspace_start_program` deleted. After deployment staff paste the provider keys and save billing config version 1. | 07 §4.10, §5.2, §5.4, §5.8; 12 §9.17 |
| 5.6 | Models: `models/config.py` (BillingConfig, validator mirrored with the site's schema, `current_config()` from `ln_billing_config`), `catalog.py`, `resolution.py` (roles `main`/`approval`/`computer`, fallbacks, pin per run incl. `model_config_version`), `errors.py` (account errors `BillingHold`, `ModelUnpriced`, `ModelNotConfigured`), `pricing.py` (charge = cost × (1 + margin_bps/10000); unpriced → refuse), `usage.py`, `thinking.py`, `caching.py`. | 07 §4.2–§4.8, §4.12–§4.13 |
| 5.7 | **Ledger and metering:** `credits/ledger.py` (reserve/settle per HTTP attempt at the pinned charge rates, `apply_purchase`, `apply_adjustment`, idempotent by `source`), `credits/meter.py` (`CreditMeter` plugged into `stream/observed.py`; every call charged: answer, subagent, compaction, setup, review, voice), `credits/reconciler.py` (Worker job `credit_reconcile`, 60 s), `lonora-admin credits` CLI. | 07 §4.9.1–§4.9.3, §4.14, §4.16 |
| 5.8 | **Sync, subscription, payments, API:** `billing/config_sync.py` (Worker job `billing_sync`: 60 s, at start, on demand; advisory lock; ≤10 pages; purchases and adjustments applied in one transaction with the cursor), `billing/subscription.py`, `billing/payments.py` (`payment_submit`); `apps/api/.../routes/billing.py`: `GET /api/billing`, `POST /api/billing/payments`, `POST /api/billing/refresh`, `GET /api/usage`, `GET /api/usage/export.csv`; delete the provider, agent-model, model-router, ChatGPT sign-in and old usage routes on the v2 path. `billing_sync` runs in every engine mode from this release. | 07 §4.10.2–§4.10.6, §4.15, §5.8 step 3 |
| 5.9 | **Billing hold:** `billing/hold.py` (`evaluate_hold`, `set_hold`, `current_billing_hold`; precedence `subscription` > `balance`; clearing only in the sync transaction, which enqueues `resume_after_hold:<hold_since>`), Worker job `billing_hold_check` (60 s); `models/credits/admission.py` `admit_run` wired into the executor; send path during a hold (message stored, no run, one `billing_notice` per thread per episode, `run: null`); queued runs cancelled `billing_hold`; running runs fail at the next reservation keeping recorded work (P-3 for executing effects); Allow and run-resuming answers `409 billing_hold` (Deny always applied); voice `409 billing_hold`; notifications `billing.hold.*` with push kind `billing` and change frame `billing`; `model_not_configured` before the first config. Holds are evaluated only under v2. | 07 §4.9.4, §4.11; 03 §7.6, §7.15; 05 §10.4; 11 §3.5.2 |

**Exit:** prompt snapshots reviewed and committed; memory concurrency tests (optimistic version); `07 §6` groups C (configuration), R (resolution), P (pricing), U (usage), L (ledger: reserve/settle, review/compaction/setup charged, no expiry), S (purchases, adjustments, duplicate sync never credits twice, site unreachable), B (renewal, expiry and cancel never touch the balance, top-up while expired), H1–H6 and H8 (hold set, behaviour, refused Allow, clear) and V (voice); `cloud/site/tests/billing.test.js` and the rewritten `payment.test.js`; 03 A25–A26; end-to-end v2 chat with memory writes, metered against a site stub.

## Phase 6 — Autonomy and multi-agent

| Step | Work | Spec |
|---|---|---|
| 6.1 | Routines: `schedule_create/update/cancel/list`, `create_child_routine`, schedule math, wake path without Graphile (worker timer + `routine-timer:<id>:<ts>` nonce + CAS), routine run assembly, completion/retry. | 08 §3 |
| 6.2 | Watches: generic kinds and `market` kind; fire → run with untrusted framing; broker-event triggers. | 08 §4, 10 §10 |
| 6.3 | Scratchpad, follow-ups, daily check-in, stuck-work reminders, tickets/boards tools. | 08 §§5–7 |
| 6.4 | Agents: `create_agent`, `archive_agent`, `list_agents`; `run_subagent` (one level, ≤4 parallel, hidden helper thread, `<helper_result>`); `message_agent` (intents, 100 hops, outcome return); `handoff_to_agent`; groups. | 08 §§2, 8–10 |
| 6.5 | **Hold skip** (`lonora_agent/autonomy/hold.py`): prompt routine occurrences skipped with one `skipped: billing_hold` history row per routine per episode (`record_hold_skip` via `insert_terminal_history_run`), `next_wake_at` advanced from now with no catch-up; one-shots due during the hold marked `missed` (`missed_at`); generic and market watch fires suppressed without consuming the watch; check-in sweep no-op; outcome returns deferred; ticket wakes, `message_agent`, `handoff_to_agent` and `run_subagent` runs cancelled `billing_hold` at admission. | 08 §3.11.1 |
| 6.6 | **`resume_after_hold`** Worker job (key `resume_after_hold:<hold_since>`, receipt `resume-after-hold:<hold_since>` in `ln_effect_receipts`): checks the current state first; re-arms enabled, not-ended routines of non-archived agents from now; re-evaluates watches now; leaves hold-cancelled runs, answered or expired cards and the trading journal untouched; posts one `billing.resumed` notification (push kind `billing`). | 08 §3.11.2, 07 §4.11.5 |

**Exit:** autonomy tests (routine fires once under concurrent workers, watch evaluation is model-free, helper results private, hop cap, check-in uses only `ask_user`); the hold and resume tests of `08 §3.11.6`; 07 H7 (resume idempotent); trading-under-hold tests **T-H1…T-H6** (`10 §14.2`: owner close and close-all, attest, limits, connection delete and journal reads work during a hold; a run fails `billing_hold` after a `trade_execute` without any resend; a `broker_event` run is cancelled and not replayed; reconciliation steps settle rows; Allow refused and Deny applied on a trade card).

## Phase 7 — Tools, MCP, secrets, computer, Pages backend

| Step | Work | Spec |
|---|---|---|
| 7.1 | `lonora_agent/tools/` registry: core built-ins with full schemas, `find_tool`/`use_tool`, connector wrapping (>20 tools), name sanitization; move handlers out of `lonora_tools` registry. | 09 §1 |
| 7.2 | MCP: `mcp__{slug}__{tool}`, per-agent allowlist re-checked at call time, OAuth broker, `add_mcp_server`/`remove_mcp_server`/`connect_app`. | 09 §§2–3 |
| 7.3 | Secrets: AES-256-GCM bound to row id, `secret_request`/`request_secret`, redaction kept. | 09 §4 |
| 7.4 | `packages/computer` (`lonora_computer`): supervisor (127.0.0.1:7091), Docker provider, netguard per computer; computer lifecycle states, lazy start, 5-min execution lease, idle sleep 10 min, homes to object storage; computer and browser tools. | 09 §§5–7 |
| 7.5 | **Pages data and store:** migration `0906_pages` (the eight `ln_page*` tables; `ln_secrets` kind `page_share` if not already added in 1.9); `lonora_agent/pages/store.py` (`PageStore`: create, version, list, get, rename, visibility with token swap, pin, remove, `lock_page`, `publish_change("pages")`), `shares.py`, `images.py`, `reader_state.py`; constants in `lonora_contracts/pages.py`. | 09 §9.4.2, §9.4.4, §9.4.7, §9.7 |
| 7.6 | **Page kit vendoring and build:** vendor `rakazo:packages/page-kit` into `packages/page-kit` (Apache-2.0 notice, source commit in `THIRD_PARTY_NOTICES.md`, pinned versions, `pnpm-workspace.yaml`); apply only the name mapping (`lonora/page`, `window.LonoraPage`, `lonora-page:`, `askAgent`, `--ln-bottom-inset`) and `tokens.ts` from `LnPalette` (drift test against `tokens.dart`); Dockerfile stage `node:22-bookworm-slim AS page-kit` producing `/app/page-kit/page-runtime.js` and `/app/page-kit/page-check.mjs`; `checker.py` (`PageChecker`, long-lived Node child, 10 s, concurrency 4). | 09 §9.4.1 |
| 7.7 | **`save_page`:** `pages/tools.py` handler (help, list, read, icon update, create/edit with checker, `SecretScan`, images, version CAS; `page` block appended to the reply except routine refreshes of an existing page), deferred behind `find_tool`, `category="media"`, `sequential`, `consequential=True`; description and `PAGE_KIT_GUIDE` in `prompts/tools_prompt.py`; prompt clause 04 block 23 (`offered(save_page)`); gate: own-state result, read mode taints, `hold_shared_page_save` card for `people`/`link` pages (05 §6.4); **taint source (d)**: a run whose triggering message carries a `page-ask:` nonce starts tainted. | 09 §9.4.3, §9.4.5; 04 block 23; 05 §4.3, §6.4 |
| 7.8 | **Pages API and shared viewer:** `apps/api/.../routes/pages.py` (list, get, rename, visibility, pin, delete, ask NDJSON stream via `ask.py`, reader state, images, shared list, grants, comments, page apps), `viewer.py` (`page_viewer_document`, exact CSP, bridge parsers; byte-identical Python/Dart fixture), public `GET /p/<slug>-<token>` and `/api/pages/shared/<token>` (no-store, noindex, no-referrer, CSP `sandbox allow-scripts`, rate limits), `GET /api/assets/page-runtime.js`, `apps.py` (page-app tokens), `mcp_app.py` (`app` block shell and CSP). Model-free routes work during a hold; a page ask during a hold stores the message, starts no run and ends `failed` with the notice text. | 09 §9.4.5–§9.4.9, §9.8 |
| 7.9 | **Revisions job:** `pages/revisions.py` (comments, grants, revision requests with the 10/5/3 limits, job `page.revise` with `PAGE_REVISION_INSTRUCTIONS`, no tools, metered `operation_kind='answer'`; `POST …/revision` refused `billing_hold` during a hold; publish creates a version and resolves the comment). | 09 §9.4.6, §9.8 |

**Exit:** computer lifecycle tests (lazy start, suspend/resume, lease fencing, quarantine), MCP allowlist re-check test, egress test from a computer to MetaApi hosts fails, secrets never appear in model input or tool results; the Pages tests of `09 §9.9` (tool, gate, images, kit, viewer, sharing, revisions, ask, billing) and **P-7 test T-E6** (`10 §9.3`: page code cannot reach any mutating `/api/trading/*` route, relay kind or tool; no `/api/pages` route imports `lonora_trading`).

## Phase 8 — Communication, Android, voice, GenUI removal

| Step | Work | Spec |
|---|---|---|
| 8.1 | `lonora_contracts.blocks`: every kind listed in `11 §3.3` (incl. `page` and `app`) plus `trade_receipt` and `billing_notice` (system-authored only); `post_billing_notice`; tool_history encryption; `message_user` (≤500 chars); reply modes; automated label. | 11 §§3, 5, 7 |
| 8.2 | Push via FCM: registration endpoint, kinds `completion/failure/help/takeover/incoming_call` and `billing` (own channel, opens the Billing screen), preference filter; no `failure` push for `billing_hold`. | 11 §8 |
| 8.3 | API: new v2 endpoints (threads, messages, answer, events, agents, routines, memory, approvals rules, trading limits, owner close/attest, billing, usage, pages); legacy projection for the shipped APK; 410 table; `infra/release/compatibility.json` update plan. | 11 §10 |
| 8.4 | Android (`apps/android`) core: Dart models for events/blocks, WebSocket protocol 2 with `change` frames, ask/approval card rendering (Allow → `409 billing_hold` snackbar), progress, push registration; position sheet close on the new single-close route with the held nonce, account screen "Close all positions", unresolved-operations list with attest, routine history `skipped: billing_hold` / `missed`; goldens. | 11 §11, 10 §3.8, §5.3 |
| 8.5 | **GenUI removal** (OWNER DECISION (2026-12-04)): delete every path of `11 §3.7` and `12 §9.16` on the server and in the app (contracts, compiler, vocabulary, prompts, slots/submit persistence, `run.rich_partial`, the `ui-state` unlock route, `lib/features/rich/genui/*`, `rich/visual/*`, owner-action cards, their tests and goldens) and the model picker (`features/settings/models*`); add the guard test `test_no_genui_left`. Build the `legacy_blocks` backfill and the **`legacy_rich_content.jsonl`** writer (`{message_id, thread_id, created_at, rich_content, ui_submit, ui_state}` into the pre-contract deployment backup and the account data export) used in 9.3 and 9.6. | 11 §3.6–§3.7, 12 §9.16 |
| 8.6 | **Android Pages host:** `features/pages/sandboxed_web_view.dart` (locked-down WebView, CSP, bridge with the 1,000 ms tap window, no token or cookie in the WebView); screens `PagesScreen`, `PageScreen`, `PageShareScreen`, `SharedPagesScreen`, `PageReviewScreen`; routes and deep link `lonora://pages/<pageId>`; page card in chat; **home-screen shortcut** (`POST /pages/{id}/app`, token in secure storage, `ShortcutManager.requestPinShortcut`, `notify` only in app mode); `app` block frame. Lonora's visual identity (`lib/design`, `DESIGN.md`). | 11 §11.5.1, §11.6.1–§11.6.2; 09 §9.5 |
| 8.7 | **Android Billing:** `features/billing/` Billing screen (Overview, Usage, Payments tabs; `Routes.billing = '/settings/billing'`), payment sheet (wallet and network from `GET /api/billing`, transfer id `^[0-9a-f]{64}$`, every 07 error code inline, owner only), **hold banner** (not dismissible; Top up / Renew), billing push channel; model shown read-only, no picker. | 11 §11.6.3, §11.7; 07 §4.15 |
| 8.8 | Voice: turn-based STT → normal send path → TTS, `call_user`/`end_call`; remove the realtime bridge from v2 paths; voice metered and refused during a hold. | 11 §12, 07 §4.14 |

**Exit:** Android integration tests and goldens (11 §11.8, incl. Pages and Billing); end-to-end scenarios **10 (Pages), 11 (billing hold) and 12 (GenUI backfill)** of `11 §14` green together with scenarios 1–9; `test_no_genui_left` green; a new APK build passes against a v2 dev deployment; the shipped APK still works against v1 endpoints on the same server.

## Phase 9 — Data migration, cut-over, deletion

Per installation: each customer has one isolated installation, permanently (OWNER DECISION (2026-12-04), OD-3); every step below runs once per installation, and there is no consolidation step.

| Step | Work | Spec |
|---|---|---|
| 9.1 | Preconditions: the site billing release (5.5) is live, the provider keys are delivered and billing config version 1 is saved; the installation's last `billing_sync` succeeded. Drain v1 (maintenance mode; stop admitting runs). | 07 §5.6, §5.8; 00 §6.2a |
| 9.2 | **Financial quiescence:** reconciliation until no journal row is `reserved/submitted/uncertain`; withdraw pending trade-approval and owner-action cards without execution. | 00 §6.2b, 10 §13.2 |
| 9.3 | Data migrations, in this order: tenancy backfill check → agents/instructions → memory documents (06 §9.2) → skills → routines + market watches → tickets/scratchpad/groups → MCP/connections/secrets re-encryption → artifacts → workspace files into agent homes (09 §12) → messages blocks backfill incl. GenUI history (11 §3.6, P-8 check) → usage (`ln_usage` → `ln_usage_records`, `billing='legacy-v1'`, no ledger entry) and the provider-key names-only credential report → settings → trading limits from old money policy → opportunities/decisions export to memory → in-flight v1 runs handling (03 §9.3) → approval rules (D5: `require_approval` on `trading` for every space; one-time "Let agents trade without asking" card for spaces whose agents were in Full mode) → pending Settle cards (10 §13.3). Each migration script is idempotent and logged. | 12 §14.3, 03 §9.3, 05 §13, 07 §5.5–§5.6, 11 §3.6 |
| 9.4 | **Subscription period at cut-over:** the account must have an active subscription period so no running customer starts on hold — every account active at the site migration received one month (07 §5.4); confirm after a sync that `ln_subscription.status='active'` and `current_period_end > now()`; if that period has ended, switch only after the customer's subscription payment is verified. The opening balance is 0 (07 §5.7); a staff adjustment with a reason is the only way to give a starting amount. | 00 §6.2c, 07 §5.4, §5.7 |
| 9.5 | Done 2026-12-09 by removing the setting (00 §6 owner decision); no deployment ran v1, so 9.1–9.4 did not apply. Formerly: switch `LONORA_ENGINE=v2`; smoke test (chat, approval card, demo-account read, routine, page view, `GET /api/billing`). | 00 §6.2d |
| 9.6 | After the last installation cut over and one release passed: code removal in the order of `12 §14.1` step 7 (routes → tool handlers → old engine → Gateway steps → trading delegation modules → db repo modules → contracts → whole packages incl. `packages/providers`, `packages/llm-usage`, model adapters → TS packages → their tests). | 12 §14, 07 §5.8 step 5 |
| 9.7 | Next release: write `legacy_rich_content.jsonl` into the pre-contract backup and the account export, then the deferred-drop migrations (`# deferred`) for every DROP in `02 §4`, `11 §13` and `12 §6.1`, incl. `ln_messages.rich_content/ui_submit/ui_state`, `ln_usage`, deletion of customer provider secrets and `agent-model:*` settings. | 00 §3 rule 7, 11 §3.6, 07 §5.6, §5.8 |

**Exit:** v1 code removed; grep test T-X5 (`10 §12.5`) passes; `test_no_genui_left` passes on the tree; financial suite green; all installations on v2.

---

## 10. Definition of done (whole transformation)

1. Exactly one agent loop (`lonora_agent.engine`); no `tool_loop.py`, `model_runtime.py`, ACP provider programs or realtime voice model sessions remain.
2. Every tool call, trading included, passes `plan_action_gate`; consequential effects are in `ln_external_effects`; uncertain financial operations are reconciled, never resent; there is no trading-specific approval class or permission level (OD-2).
3. Owner trading limits are enforced in every approval mode; no other financial restriction, strategy, mandatory workflow or backtesting exists. The owner can close one or all positions and attest uncertain operations without a run.
4. Prompts live only in `lonora_agent/prompts/` and tool definitions; system prompt stable across turns of a thread.
5. Memory = Markdown documents; skills catalog; agents edit their own instructions with history.
6. Routines/watches/subagents/agent messages/groups work as in Rakazo.
7. Android app renders blocks, asks and approval cards from events it re-reads after signals; push notifications arrive via FCM; no polling.
8. Governance docs replaced (Phase 0) and nothing in the repo tells a future contributor to preserve a deleted system.
9. **Billing:** models, providers, prices, margin, minimum balance, top-ups, subscription price and voice rates come only from the admin-panel billing config (nothing in code or migrations); every model call (answer, subagent, compaction, setup, review, voice) has one `ln_usage_records` row and one settled `ln_credit_entries` row; a duplicate sync or purchase never credits twice; the balance never expires and renewal, expiry or cancellation of the subscription never changes it; no Stripe, plan, pack, lot, trial or operator-funded path exists (07 §6 D5).
10. **Billing hold:** an insufficient balance or an inactive subscription stops all new billable AI activity, deletes nothing, keeps every model-free operation of D20 available, and `resume_after_hold` re-arms routines and watches from now without replaying any run or financial operation.
11. **Pages:** agents create, edit and refresh pages with `save_page`; pages render in the Android WebView host under Rakazo's sandbox, CSP and bridge rules in Lonora's visual identity; sharing, grants, comments, revisions and page apps work; T-E6 holds (no page can reach a trading mutation).
12. **GenUI removed:** no GenUI component, contract, renderer, compiler, prompt, API or client code remains (`test_no_genui_left`); every historical message has `blocks` with its text preserved, and the original `rich_content` is kept in `legacy_rich_content.jsonl` in the backup and the account export.

---

## 11. Owner decisions (answered 2026-12-04)

All owner decisions are answered and binding (00 §5); none blocks any phase.

| OD | Owner's answer | What it implies for this plan |
|---|---|---|
| OD-1 models and providers | Hosted; the company manages models, providers and keys; customers connect nothing; the admin panel changes model, provider and usage cost; Rakazo's model runtime is kept. | Steps 2.7 and 5.5–5.8: provider clients read operator keys `LONORA_PROVIDER_KEY_<NAME>`; offerings come from `ln_billing_config`; no model picker (8.7); BYOK keys deleted with a names-only report (9.3, 9.7). |
| OD-2 mandatory approval for trades | No mandatory class; Rakazo's approval system exactly; trading is an ordinary capability; only user-set limits and correctness checks. | Step 4.1 has no trading entry in the mandatory class and no switch; tests T-G4 and 05 A-27. |
| OD-3 topology | One isolated installation per customer, permanently; central provisioning, updates, monitoring and billing through Lonora Cloud. | Phase 9 runs per installation; no consolidation step exists; billing tables are singletons per installation (1.8). |
| OD-4 model, tariff, prices | All configured in the admin panel; nothing hard-coded or seeded. | Step 1.8 seeds only the singleton rows; step 5.5 builds the Billing settings page; staff save config version 1 before 9.5. |
| OD-5 Pages | In scope with Rakazo's architecture, integrated into the Android app in Lonora's identity, alongside message blocks; GenUI stays deleted. | Steps 7.5–7.9 (backend), 8.6 (Android host and screens), 8.5 (GenUI removal), E2E 10 and 12. |
| Commercial model (D8, D20) | Monthly subscription + non-expiring prepaid balance on the USDT TRC-20 rail; billing hold and resume. | Steps 5.5–5.9, 6.5–6.6, 8.7, 9.4. |
| 15#1 `LICENSE` copyright line | Still open to the owner. | Leave `LICENSE` unchanged (0.2); blocks nothing. |

---

## 12. Unresolved index

Every id below is an upstream detail that was not verified in source; its default is approved and is implemented with a `# UNRESOLVED(<doc>#<n>)` comment. None blocks any phase, and none waits for the owner.

| Document | Open ids |
|---|---|
| 01 | `01#1`–`01#16` |
| 02 | `02#1`, `02#3`, `02#4` (`02#2` resolved by `10 §13.4`; id kept) |
| 03 | `03#1`–`03#17` |
| 04 | `04#1`–`04#16` |
| 05 | `05#1`, `05#2`, `05#4`, `05#6`–`05#12` |
| 06 | `06#1`–`06#10` |
| 07 | `07#11`, `07#12`, `07#15` |
| 08 | `08#2`–`08#10`, `08#12`–`08#16` |
| 09 | `09#1`–`09#20` (Pages: `09#17` page `onDelete` rules, `09#18` page-app shell, `09#19` shared `/p/` viewer, `09#20` page-kit component internals) |
| 10 | `10#1`–`10#12`, `10#14` |
| 11 | `11#1`–`11#10` |
| 12 | `12#1`–`12#16` |
| 13 | `13#1`, `13#3`, `13#5`–`13#11` |
| 15 | `15#2`–`15#6` (`15#1` is the owner's `LICENSE` question, §11) |

Removed in the 2026-12-04 revision because the owner answered them (ids are not reused): `05#3`, `05#5`, `07#1`–`07#10`, `07#13`, `07#14`, `07#16`–`07#20`, `08#1`, `08#11`, `10#13`, `13#2`, `13#4`.

Ids with owner-visible behavior (defaults approved): `05#1` (connector rules match only consequential tools, so market reads never ask), `10#1` (`positions_manage_all` deleted), `10#2` (order execution in the Worker, relay `agent_execute` for API-executed runs).
