# 02 — LONORA TARGET ARCHITECTURE

**Status:** **APPROVED** by the owner on **2026-12-04** (00, *Owner approval and final implementation authority*).
**Authority:** second only to `00_MASTER_IMPLEMENTATION_DIRECTIVE.md`. Every name in this file (processes, packages, modules, tables, tools, events, endpoints) is the name Codex must use. Topic documents `03`–`11` specify behavior inside the boxes drawn here.

Pinned sources: Rakazo `a66c7260ea706b1342096a2a7c30850c1cdcad68`, Lonora `daee88175241ae10913f83d3a55612e4241145ee` (see `00 §0`). Rakazo paths are written `rakazo:<path>`, Lonora paths `lonora:<path>`.

Labels: **OWNER DECISION (2026-12-04)** marks a product or business decision of the owner that is binding even where Rakazo differs; **UPSTREAM** marks Rakazo behavior verified in source; **UNRESOLVED(02#n)** marks an upstream detail that was not verified, with an approved default (00 §8).

---

## 1. One-paragraph picture

Lonora v2 is a **hosted**, mobile-only agent service. **OWNER DECISION (2026-12-04), OD-3:** every customer has **one isolated Lonora installation, permanently** (own API, Worker and Postgres, own role and keys); customers are never consolidated into a shared runtime. **Lonora Cloud** (`cloud/site` + `cloud/host`) provisions, updates, monitors and bills installations and is the company's admin panel; it runs no agents and makes no model calls. Inside an installation, Rakazo's account model applies: a user owns a personal **space**; a space holds **agents** (Rakazo "bots"); each agent has **threads** with **messages** whose content is typed Rakazo **message blocks**. Every piece of agent work is a durable **run** row that is started at once in the process that created it, executed by the single Python engine `lonora_agent.engine`, and finished by writing messages and **events** that the Android app re-reads after a content-free signal. Every consequential tool call (sending, deleting, paying, placing or changing a broker order, updating a shared page) passes one **approval gate** and is recorded in the **external-effect ledger**. Trading is a built-in connector named `trading` whose tools call `lonora_trading.ExecutionService.execute`, the single financial door, which keeps its journal, idempotency, reconciliation and owner-defined limits. Agents learn through **memory documents**, **skills** and self-edited **instructions**; act autonomously through **routines**, **watches**, **tickets**, **scratchpad** and **check-ins**; cooperate through **subagents**, **agent messages** and **groups**; build **Pages** (agent-made pages, dashboards and mini apps, Rakazo's architecture, OD-5); and may use an optional, lazily started **computer**. **OWNER DECISION (2026-12-04), OD-1/OD-4:** the company manages models, providers and keys centrally; every model call is metered against the installation's **prepaid balance** at the prices set in the Lonora Cloud admin panel, and a separate **monthly subscription** covers hosting; when either runs out the installation enters a **billing hold** that stops new billable AI activity and deletes nothing (D8, D20).

---

## 2. Process topology

### 2.1 One customer installation (OD-3: one per customer, permanently)

| Process | Entrypoint (keep name) | Role in v2 | Rakazo counterpart |
|---|---|---|---|
| **API** | `lonora-api` → `lonora_api.server:main` | HTTP + WebSocket. Authenticates, validates, writes rows, **starts runs in-process after commit** (Rakazo starts in the API process too), answers asks, serves the event stream, the billing and usage endpoints (07 §4.15), the Pages API and the public shared-page viewer `/p/<slug>-<token>` (09 §9.4.7). | `rakazo:apps/api` (Hono + oRPC) |
| **Worker** (rename of "Gateway/resident") | `lonora-gateway` → `lonora_worker.main:main` (keep entrypoint; rename module docs to "worker") | Runs claimed by lane scan / reconciler / `LISTEN runs_ready`; scheduled and maintenance jobs: routine wakes, watches, compaction, reminders, financial steps (10 §11), `billing_sync` (60 s, at start, on demand), `billing_hold_check` (60 s), `credit_reconcile` (60 s), `resume_after_hold` (one per hold episode), `page.revise`. | `rakazo:apps/worker` (Graphile Worker for scheduled/maintenance only) |
| **Migrate** | `entrypoint.sh migrate` (Alembic) | expand/contract migrations | `pnpm db:migrate` |
| **Computer supervisor** | `python -m lonora_computer.supervisor` (replaces `lonora_workspace.supervisor`) | Loopback HTTP (`127.0.0.1:7091`) Docker provider: create/start/stop/suspend/exec per-agent computers. | `rakazo:infra/sandboxes/supervisor` (port 7091) |
| **Netguard** | `lonora_workspace.netguard` → moved to `lonora_computer.netguard` | nftables egress guard for computers; blocks MetaApi/broker hosts (P-7). | — (Lonora-only, protected) |
| **Browser service** | `lonora_tools.browser_service` | Headless Chromium used by `web_fetch`/browser reads when the agent has no running computer; `browser_*` tools drive the browser on the agent's computer, as in Rakazo (09). | Rakazo `browser_*` tools run on the bot's computer; Rakazo's separate protected browser serves organization logins only (not ported) |
| **SearXNG** | `infra/research/searxng.yml` | Backend of `web_search` (provider detail, kept). | Rakazo `web_search` provider |
| **Caddy**, **Postgres 16** | compose | unchanged; Postgres is the only datastore (no Redis), exactly as Rakazo | Rakazo Postgres |

The API and Worker images also contain the page-kit build outputs `/app/page-kit/page-runtime.js` and `/app/page-kit/page-check.mjs`, produced by the Dockerfile stage `node:22-bookworm-slim AS page-kit` (09 §9.4.1). Each API and Worker process runs `node /app/page-kit/page-check.mjs --serve` as a child process for `save_page` validation; it is not a separate service.

### 2.2 Lonora Cloud (company side, shared by all installations)

| Component | Code | Role in v2 |
|---|---|---|
| **Lonora Cloud site** | `cloud/site` (JS functions over SQLite `site.db`, served by `cloud/host/server.mjs`) | Customer website and accounts; **admin panel** `/admin` (staff, Caddy basic auth, audited) with the pages Billing settings, Payments queue and Account billing (07 §4.10.5); **subscription authority and purchase verification** (staff-verified USDT TRC-20 rail, `functions/_lib/payment.js`, owner decision 2026-11-27); storage of the versioned **billing config** (`settings.billing_config`, `billing_config_versions`); sealed operator settings incl. provider keys; **settings delivery** to installations; the hosted broker provisioning and relay endpoints (`functions/api/broker.js`, unchanged, 10). |
| **Lonora Cloud host** | `cloud/host` (`customer.sh`, `server.mjs`) | Provisions, updates, monitors and deletes customer installations (D48); applies delivered operator settings with `customer.sh settings`. |

**OWNER DECISION (2026-12-04).** The admin panel is the only admin system; no second admin app is created. Lonora Cloud runs no agent engine, no run, no model call and no ledger.

### 2.3 Installation ↔ Lonora Cloud boundaries

| Direction | Channel | Content | Spec |
|---|---|---|---|
| installation → site | `POST /api/installation {op:"billing_sync", purchases_after, config_version, report:{balance_micros, held_micros, hold_reason}}`, Bearer installation key (`cloud/site/functions/_lib/installation.js`), URL and key from `LONORA_BROKER_PROVISIONER_URL` / `LONORA_BROKER_PROVISIONER_KEY` | answer: subscription status and period end, the billing config when newer, verified balance purchases and staff adjustments after the cursor, wallet and the last 20 payments | 07 §4.10.2–§4.10.3 |
| installation → site | `POST /api/installation {op:"payment_submit", kind, option_id?, tx}` (same key) | a `submitted` payment for the calling installation's account (subscription renewal or balance top-up) | 07 §4.10.3–§4.10.4 |
| site → installation | existing settings delivery: `deliveredEnv` → `/srv/lonora/site/operator.env` → `customer.sh settings` | operator settings, including provider keys as `LONORA_PROVIDER_KEY_<NAME>` env vars (an offering names its key by `credential_env`); never the billing config, never a value in any API answer | 07 §4.2.4, 12 §9.17 |
| installation → site | existing installation ops (`password`, `identity`, `workspace_start` per 09) and the broker relay/provisioning endpoints | unchanged except `workspace_start_program`, which is deleted (D8) | 09, 10, 12 §9.17 |

Rules:

1. **Two long-lived app processes per installation** (API, Worker). Both can execute runs: the API executes runs it created (start-after-commit); the Worker executes runs found by the lane scan, the reconciler and `LISTEN runs_ready`, and every scheduled wake. This replaces Lonora's rule "API never executes model turns" (`lonora:apps/api/src/lonora_api/app.py`) — **REPLACED** (03 §7).
2. **One installation per customer, permanently** (OD-3, D9). There is no multi-tenant consolidation step in any phase. Rakazo's users/spaces model (D9) lives **inside** an installation; billing state is per installation (07 §5.1).
3. **Site unreachable:** the installation keeps working on its last known billing state (the subscription end date is known locally) and retries `billing_sync` at the next interval; new purchases wait for the next successful sync (07 §4.10.2).
4. **No payment processor, webhook or Stripe** anywhere (OWNER DECISION (2026-12-04); UPSTREAM contrast: Rakazo uses Stripe, 07 §1.8). The installation never writes a purchase to its ledger on its own: the balance changes only through purchases and adjustments delivered by `billing_sync`, and through metered calls.
5. Delete: ACP "provider programs" in the workspace (subscription CLIs as models), the CLI Unix-socket app for workspace programs (`lonora:apps/api/src/lonora_api/cli/app.py`) unless used by the computer `shell` tool for local tokens — **UNRESOLVED(02#1)**: keep only if the computer's agent CLI needs it.
6. `stall_guard` (exit 70 after 120 s event-loop stall) is **KEPT** in both processes.

---

## 3. Python package map (target)

Existing package directories are reused; module trees inside them change. New modules are marked **NEW**.

```
apps/
  api/            lonora_api          KEPT (routes rewritten per 11; old endpoints kept until APK cut-over)
    routes/pages.py        NEW  /api/pages*, /api/pages/shared*, /p/<slug>-<token>, /api/assets/page-runtime.js (09 §9.4.7)
    routes/billing.py      NEW  /api/billing, /api/billing/payments, /api/billing/refresh, /api/usage, /api/usage/export.csv
                                (07 §4.15; replaces routes/usage.py, providers.py, agent_models.py, model_router.py, chatgpt_sign_in.py)
    routes/trading.py      CHANGED  + owner close, close-all and attest routes (10 §3.8, §5.3)
  worker/         lonora_worker       KEPT (entrypoint), runtime.py rebuilt around lonora_agent.runs
  android/        Flutter app         KEPT, adapted (11): Pages host and screens, Billing screen, hold banner; GenUI removed
packages/
  agent-runtime/  lonora_agent        REBUILT
    engine/            NEW  Pi loop port (03)
      agent.py              Agent: state, steer(), follow_up(), abort(), prompt(), continue_()
      loop.py               run_loop(): outer/inner loop, finish_turn, prepare_next_turn hooks
      messages.py           typed content blocks + transform_messages()
      tools.py              AgentTool, validate_tool_arguments(), parallel/sequential executor
      events.py             AgentEvent union (internal)
    runtime/           NEW  Rakazo pi-runtime port (03)
      port.py               AgentRuntime protocol, AgentRunRequest, RuntimeEvent union, AgentUsage
      pi_runtime.py         PiAgentRuntime.run(): builds Agent, bridges events to async iterator
      history.py            to_history(), turn transcript replay
      checkpoint.py         TurnCheckpoint v1 (de)serialization
      tool_wrapper.py       ConnectorTool -> AgentTool execute() (checkpoint, budget, pause tools, result cap)
      tool_results.py       read_tool_result store (12,000-char cap, 1 MB/result, 4 MB/attempt, 4 KB pages)
      context_policy.py     append-only transcript policy, rebuild_pays_off, select_context
      compaction.py         background history compaction (50-msg batches, <=20,000 chars)
      stream/               wrappers: unique_ids.py, fallback.py, thinking_activity.py, reliable.py, observed.py
      usage.py              normalize_usage(), cost caps
    runs/              NEW  Rakazo run orchestration (03)
      service.py            create_run(), start_after_commit(), supersede_queued()
      claim.py              claim_run() CAS, lease/heartbeat/fence, run_lease trigger listener
      executor.py           execute_run(): claim, admit_run() (07), attempt, runtime events -> messages/events, finalize
      steering.py           pending steering messages
      pause.py              waiting_input / waiting_takeover, answer/resume
      recovery.py           reconciler (leader, 30 s), lane scan (5 s), stuck work 4 h/24 h
      tool_execution.py     execute_tool(): route, approval gate, effect ledger, dispatch
    prompts/           NEW  all model-facing text (04)
      run_instructions_prompt.py   36-block user_turn_instructions() (block 23: the save_page clause)
      system_prompt.py             stable system prompt
      automated_prompt.py          automated label, continuation leads
      tools_prompt.py              all tool descriptions (incl. save_page, PAGE_KIT_GUIDE)
      compaction_prompt.py, approval_checker_prompt.py, memory_prompt.py, skills_prompt.py, page_revision_prompt.py, ...
    approvals/         NEW  (05)
      gate.py               plan_action_gate() -> deny | allow | judge | ask
      rules.py              rule matching (deny wins, then specificity)
      checker.py            LLM approval checker (pass | ask | error); metered as operation_kind 'review'
      effects.py            external-effect ledger
      cards.py              approval ask blocks (allow / always / deny); Allow refused during a billing hold
    memory/            NEW (replaces packages/memory content) (06)
    skills/            REBUILT (06)
    autonomy/          NEW  routines, watches, scratchpad, tickets, check-ins, follow-ups (08)
      hold.py               billing-hold checks on the wake path, watch fires, check-ins and outcome returns;
                            the resume_after_hold job (08 §3.11)
    agents/            NEW  agents, subagents, message_agent, groups (08)
    models/            NEW  hosted model runtime and billing (07 §4.1) (replaces packages/providers)
      config.py             BillingConfig, Offering, CostRates, Topup, VoiceConfig, validate_billing_config(),
                            current_config(), config_at(version)
      catalog.py            ModelDescriptor from models_catalog.json (capabilities only, no prices)
      resolution.py         resolve_run_model(), resolve_fallback_model(), fallback_incompatibility()
      errors.py             error classification; account errors BillingHold, ModelUnpriced, ModelNotConfigured
      pricing.py            charge_rates(), maximum_model_call_cost(), price_usage(), price_call(), price_voice()
      usage.py              normalize_usage(), record_usage()
      thinking.py, caching.py
      providers/            base.py, anthropic_messages.py, openai_completions.py, openai_responses.py, fake.py
      credits/              ledger.py (reserve, settle, apply_purchase, apply_adjustment), meter.py (CreditMeter =
                            the ModelCallObserver of 03 §3.6), reconciler.py (reconcile_tick), admission.py (admit_run)
      billing/              config_sync.py (billing_sync), subscription.py, hold.py (evaluate_hold, set_hold,
                            current_billing_hold), payments.py (submit_payment -> site payment_submit)
    pages/             NEW  Rakazo Pages (09 §9.4)
      store.py, tools.py (save_page, hold_shared_page_save), checker.py (Node page-check client), viewer.py,
      images.py, reader_state.py, ask.py, shares.py, revisions.py (job page.revise), apps.py, mcp_app.py
    tools/             NEW  tool registry: built-ins, find_tool/use_tool, connector wrapping, MCP (09)
    computer/          NEW  computer lifecycle client (09)
    notifications/     NEW  push kinds, message_user, change frames, billing_notice (11)
    voice/             NEW  turn-based voice (11) (replaces packages/voice realtime bridge)
  page-kit/       (JS, vendored)      NEW  vendored rakazo:packages/page-kit (Apache-2.0), names mapped, Lonora tokens;
                                      built by the Dockerfile stage node:22-bookworm-slim AS page-kit into
                                      dist/page-runtime.js and dist/page-check.mjs (09 §9.4.1)
  tools/          lonora_tools        SIMPLIFIED: tool handlers only; registry moves to lonora_agent.tools
  trading/        lonora_trading      KEPT (domain core); delegation code DELETED (10, 12); owner_close.py NEW (10 §3.8)
  market/, charts/                    KEPT (domain), exposed as `trading` connector tools (10)
  adapters/       brokers/market KEPT; models adapters MERGED into lonora_agent.models.providers (07 §3.1)
  db/             lonora_db           KEPT; schema expanded (this file §4)
  contracts/      lonora_contracts    SIMPLIFIED: pydantic contracts for API + RuntimeEvent + blocks + pages constants;
                                      GenUI and visual-response contracts DELETED (11 §3.7)
  security/       lonora_security     KEPT (secrets cipher, URL guard); cipher switched to AES-256-GCM bound to row id (09)
  auth/           lonora_auth         CHANGED: users + sessions + devices; passkey trade challenges DELETED (05)
  bus/            lonora_bus          REWRITTEN: append event + NOTIFY {cursor}; change frames; no polling (11)
  session/        lonora_session      KEPT (idempotency helpers, P-2)
  core/           lonora_core         SIMPLIFIED: run_state, failures; pricing moves to lonora_agent.models
  logging/        lonora_logging      KEPT
  computer/       lonora_computer     NEW (from packages/workspace: supervisor, netguard, docker provider)
  memory/, providers/, voice/, automation/, channels/, llm-usage/, adapter-kit/   DELETED after migration (12)
cloud/
  site/           Lonora Cloud site   KEPT, EXTENDED (07 §4.10, 12 §9.17): payments (many rows, two kinds),
                                      subscriptions, balance adjustments, installation billing reports, billing config
                                      versions, admin pages, installation ops billing_sync and payment_submit
  host/           Lonora Cloud host   KEPT; customer.sh settings delivers provider keys (12 §9.17)
```

Import rules (from Rakazo `AGENTS.md`): domain packages (`lonora_trading`, `lonora_market`, `lonora_charts`) do not import `lonora_agent`. `lonora_agent.engine` imports nothing from Lonora except `lonora_contracts` types. Only `lonora_agent.runs` talks to the database for run state. `lonora_agent.models` does not import the engine; `runtime.stream.*` imports `models.errors`, `models.pricing`, `models.usage` and `models.credits.meter` (07 §4.1). `lonora_agent.pages` and `apps/api/.../routes/pages.py` never import `lonora_trading` (P-7, 09 §9, 10 §1.8). Nothing in `lonora_trading`, `lonora_market`, the door, the broker relay or the Worker's financial steps reads the billing hold (10 §1.7).

---

## 4. Data model (target)

Notation: **KEEP** unchanged · **CHANGE** columns added/altered · **NEW** · **DROP** (deferred drop after data migration, `12`, `14 Phase 9`). Column lists give the columns Codex must add; existing columns are kept unless stated. Id rule: new tables use application-generated string primary keys (`text` or `varchar(36)`, exactly as each topic document's SQL gives them); existing tables keep their id type.

### 4.1 Accounts and tenancy (D9)

| Lonora table | Verdict | Rakazo model | Notes |
|---|---|---|---|
| `ln_users` | **NEW** | `User` | id, email, name, password_hash (moved from `ln_owners`), locale, timezone, created_at. First row created from `ln_owners`. |
| `ln_spaces` | **NEW** | `Space` | id, name, kind (`personal`/`shared`), owner_user_id, approval mode for the space (`approval_never`, `approval_auto` booleans → mode, see 05; user-scope preferences live in `ln_action_auto_review_prefs`), created_at. One personal space per user. |
| `ln_space_members` | **NEW** | `SpaceMember` | space_id, user_id, role (`owner`/`member`). |
| `ln_owners` | **DROP** (deferred) | — | after `owner_id` columns are backfilled to `user_id`/`space_id`. |
| `ln_owner_identities` | **CHANGE** → `ln_user_identities` | `Account` | rename via add→backfill→switch→drop. |
| `ln_sessions`, `ln_push_devices` | **CHANGE** | `Session`, `PushRegistration` | `owner_id` → `user_id`; push gets `provider` (`fcm`), token, platform, `presentation`, `app_version` (11 §13). |
| `ln_device_credentials`, `ln_device_challenges` | **KEEP** for sign-in passkeys only | `Passkey` | trade-challenge use deleted (05). |
| `ln_account_authorities`, `ln_super_bot_requests` | **DROP** | — | delegation/authority machinery (12). |

Every owner-scoped table gets `space_id` (and `user_id` where the row belongs to a person) in Phase 1; `owner_id` is dropped in Phase 9. All of these tables live in the customer's own installation database (OD-3).

### 4.2 Agents, threads, messages

| Lonora table | Verdict | Rakazo model | Columns to add / remove |
|---|---|---|---|
| `ln_agents` | **CHANGE** | `Bot` | add `space_id`, `settings` JSON (reply mode, daily check-ins, voice, `notify_on_finish`; **no** model override, D8), `archived_at`; keep existing `description`, `avatar`, `instructions` (≤20,000 chars). Drop (deferred): `role`, `template`, `parent_id`, `scope_mode`, `scope_revision`, `trading_mode`, `manages_all_positions`, `trading_account_id`, `trading_symbol`, `paused` (→ `archived_at`). |
| `ln_agent_instruction_versions` | **NEW** | `BotSection`/version history | agent_id, version, instructions, author (`user`/`agent`), created_at; keep last 20 (06). |
| `ln_chat_groups`, `ln_chat_group_members` | **NEW** (data from `ln_groups` resource) | `ChatGroup`, `ChatGroupMember` | 08. |
| `ln_threads` | **CHANGE** | `Thread` | add `space_id`, `kind` (`chat`/`helper`/`group`/`routine`), `parent_run_id` (helper threads), `history_compaction_summary`, `history_compaction_through_seq`, `history_compaction_version`, `next_event_seq`. Drop: `purpose` (→ `kind`), `context_summary`/`summary_seq` (→ compaction columns). |
| `ln_thread_reads` | **NEW** | `ThreadRead` | user_id, thread_id, last_read_seq, snoozed_until (11 §8.6). |
| `ln_messages` | **CHANGE** | `Message` | add `blocks` JSONB (typed union, §5.4, 11 §3), `tool_history` BYTEA (encrypted; never sent to clients), `run_id`, `author_kind` (`user`/`agent`/`system`), `author_agent_id`, `author_user_id`, `automated` bool, `call_id`. Keep `content` as derived plain text for search. Drop (deferred, after the 11 §3.6 backfill and the `legacy_rich_content.jsonl` export): `rich_content`, `ui_submit`, `ui_state`, `suggested_reply`, `origin`, `attachment_ids` (GenUI, OWNER DECISION (2026-12-04)). |
| `ln_pruned_message_nonces` | **NEW** | `PrunedMessageNonce` | dedupe `client_nonce` after pruning. |
| `ln_notification_prefs` | **NEW** | `NotificationPreference` | per user × space: finish, help, takeover (11 §8.6). |
| `ln_message_reactions`, `ln_thread_prefs` | **KEEP** | — | |
| `ln_owner_actions` | **DROP** | — | owner-action cards replaced by ask blocks (11 §6). |
| `ln_chat_lists`, `ln_chat_list_members`, `ln_agent_delivery_rules`, `ln_attention`, `ln_app_opens` | **DROP** | — | replaced by groups/notifications (11, 12). |

### 4.3 Runs and events (D2, D14)

| Lonora table | Verdict | Rakazo model | Columns |
|---|---|---|---|
| `ln_runs` | **CHANGE** | `Run` | keep `status` (8 states, identical), `trigger`, `thread_id`, `agent_id`, `parent_run_id`, `lease_owner`, `lease_fence`, `lease_expires_at`. Add `space_id`, `user_id`, `wake_at`, `client_nonce` (unique `(thread_id, client_nonce)`, 03 §9), `source_message_id`, `retry_of_run_id`, `routine_id`, `runtime_checkpoint` JSONB (TurnCheckpoint v1), `pending_tool_call_id`, `error_code`, `error_message`, `started_at`, `finished_at`, and the model pin `offering_id`, `model_provider`, `model_id`, `thinking_level`, `model_config_version` (billing config version used by the run, 03 §2.4.1, 07 §5.1). `error_code` values include `billing_hold`, `model_unpriced`, `model_unavailable`, `model_not_configured` (07 §4.11.6). Routine history rows skipped by a billing hold are ordinary `ln_runs` rows inserted already terminal (`status='cancelled'`, `error_code='billing_hold'`, `started_at` NULL; 08 §3.11.1). Drop (deferred): `execution_state`, `recovery_count` (→ attempts), `input_seq` (→ `source_message_id`). Postgres trigger `run_lease` → `pg_notify('run_lease:'||id, status)`. |
| `ln_attempts` | **NEW** | `Attempt` | run_id, number, lease_owner, fence, started_at, ended_at, outcome (`completed`/`failed`/`lost`/`paused`), error. |
| `ln_steering` | **CHANGE** → semantics of `SteeringMessage` | `SteeringMessage` | run_id, message_id, `claimed_at`, `claimed_attempt`. |
| `ln_events` | **CHANGE** | `Event` | keep global `cursor`; add `seq` (per-thread, from `ln_threads.next_event_seq`), `space_id`, `transient` bool (progress events deleted at finalize). Payload = Rakazo event shape (11). No billing or page event kind is added (11 §1.4). |
| `ln_external_effects` | **NEW** (replaces `ln_effect_receipts` for approval/effect tracking of tool calls) | `ExternalEffect` | key (`run_id:tool:sha256(stable_json(args))`), run_id, tool, connector, args_hash, state (`intended/approved/denied/executing/completed/uncertain`), approval_source (`rule/mode/checker/person`), result JSON, created_at, updated_at. |
| `ln_effect_receipts` | **KEEP** | — | maintenance-step idempotency and domain receipts: agent close sets of `trade_close_positions` (10 §8.4), owner close-all frozen sets `owner-close-set:<set_id>` (10 §3.8), the `resume-after-hold:<hold_since>` job report (08 §3.11.3). |
| `ln_gateways` | **CHANGE** → `ln_workers` | — | heartbeat for reconciler leadership (advisory lock). |
| `ln_item_failures` | **KEEP** | — | maintenance backoff. |

### 4.4 Approvals (D4, D5, D6)

| Lonora table | Verdict | Rakazo model |
|---|---|---|
| `ln_action_approval_rules` | **NEW** | `ActionApprovalRule` (space) + `UserActionApprovalRule` (user) in one table with `scope` (`space`/`user`): match_kind (`tool`/`connector`/`category`/`site`/`connection_tool`), match_value, decision (`always_allow`/`require_approval`/`deny`), created_by, created_at. |
| `ln_action_auto_review_prefs` | **NEW** | `ActionAutoReviewPreference` / `UserActionAutoReviewPreference` |
| `ln_trading_limits` | **NEW** (Lonora-only, P-5) | — : space_id, trading_account_id, max_lots_per_order, max_open_lots, max_daily_loss (account currency), allowed_symbols TEXT[] — all nullable; plus `id`, `updated_by`, `created_at`, `updated_at` for audit (10 §7.1). |
| `ln_trade_approvals` | **DROP** | replaced by ask blocks + effect ledger |
| `ln_supervision_holds`, `ln_trusted_sources` | **DROP** | 12 |

There is no trading-specific approval table, flag or permission level (OWNER DECISION (2026-12-04), OD-2; 05 §6.3).

### 4.5 Memory, skills, knowledge (D7)

| Lonora table | Verdict | Rakazo model |
|---|---|---|
| `ln_memory_documents` | **NEW** | `MemoryDocument` (Rakazo scopes `bot`/`user`; Lonora names the space-wide scope `shared`): space_id, scope (`bot`/`shared`), agent_id (null for shared), path (`MEMORY.md`, `ARCHIVE.md`, `topics/*.md`), content, version, updated_at. |
| `ln_memory_document_revisions` | **NEW** | `MemoryRevision` |
| `ln_memory`, `ln_memory_revisions`, `ln_owner_profile`, `ln_owner_signals`, `ln_semantic_memory` (resource), `ln_knowledge_links` (resource) | **DROP** after content migrated into memory documents (06 §9) | — |
| `ln_agent_skills` | **NEW** (from `ln_skills` resource + `ln_skill_versions` + `ln_skill_package_files`) | `AgentSkill`, `TaughtSkill` |
| `ln_scratchpad` (resource) | **CHANGE** → `ln_scratchpad_items` table | `ScratchpadItem` |

### 4.6 Autonomy (D10)

| Lonora table | Verdict | Rakazo model |
|---|---|---|
| `ln_routines` | **CHANGE** | `Routine`: add `space_id`, `agent_id`, `thread_id`, `kind` (`prompt`/`watch`), `watch` JSON (incl. `kind="market"`), `watch_state` JSON, `in_chat`, `ends_at`, `pinned_model` (kept, always NULL, D8), `next_wake_at`, `wake_nonce`, `created_by` (`user`/`agent`), `created_by_user_id`, `notify`, `webhook_enabled`, failure columns, and **`missed_at`** (timestamptz NULL: a one-shot whose time passed during a billing hold, 08 §3.11.3). Full list 08 §3.9. |
| `ln_boards`, `ln_tickets` (resources) | **CHANGE** → real tables `ln_boards`, `ln_tickets`, `ln_ticket_comments` | `Board`, `Ticket`, `TicketComment`. `ln_tickets.state.task` (continuous Tasks) is **not** migrated as tasks; open tasks become tickets + a summary memory entry (08). |
| `ln_market_watches`, `ln_market_wake_receipts` | **MERGE** into `ln_routines` (`kind='watch'`, `watch.kind='market'`) | 08, 10 |
| `ln_agent_goals`, `ln_morning_briefs` | **DROP** | 08 |
| `ln_settings` | **CHANGE** → `ln_space_settings` / `ln_user_settings` | `SpaceSettingOverride`, `NotificationPreference` |

### 4.7 Models, balance and subscription (D8, D20)

**OWNER DECISION (2026-12-04), section D of the owner's approval.** The installation keeps exactly these five tables (SQL in 07 §5.1). They replace Rakazo's per-space credit accounts, credit lots, billing accounts and Stripe payments (UPSTREAM contrast, 07 §1.7–§1.8).

| Lonora table | Verdict | Rakazo model | Content |
|---|---|---|---|
| `ln_credit_accounts` | **NEW** | `ModelCreditAccount` (UPSTREAM: one per space; here one per installation) | exactly one row, `id = 'customer'` (CHECK): `balance_micros` (available, net of open holds), `held_micros` (sum of pending holds), `hold_reason` (`balance`/`subscription`/NULL), `hold_since`, `purchases_cursor` (site feed cursor), `config_version`, `last_sync_at`, `updated_at`. |
| `ln_credit_entries` | **NEW** | `ModelCreditEntry` | the single ledger; `source` UNIQUE is the idempotency key: `call:<call_id>` (a hold, settled in place from pending to final — the only row ever updated), `purchase:<site payment id>`, `adjust:<site adjustment id>`; `amount_micros`, `pending`, `call_id`, attribution (`space_id`, `user_id`, `agent_id`, `run_id`, no FKs), `operation_kind`, `offering_id`, `provider`, `model`, `charge_micros`, `provider_cost_micros`, `pricing_version` (billing config version pinned at reservation), reconciliation columns, `actor`, `reason`. Guard trigger: non-call entries are append-only; nothing is deleted. |
| `ln_usage_records` | **NEW** (from `ln_usage` resource) | `UsageRecord` | one row per metered call: `call_id` UNIQUE, attribution, `offering_id`, `provider`, `model`, `operation_kind` (`answer`/`setup`/`retrieval`/`subagent`/`compaction`/`review`/`voice`), `billing` (`credits`/`legacy-v1`/`dev-unmetered`), token counts, `cost_usd` (charge to the customer), `provider_cost_usd` (company margin reporting, never returned by an API), `pricing_version`, `pricing_snapshot`. |
| `ln_subscription` | **NEW** (Lonora) | — | exactly one row, `id = 'customer'`: `status` (`active`/`expired`/`cancelled`/`unknown`), `current_period_end`, `synced_at`, display cache `wallet`, `recent_payments`. Written only by `billing_sync`. |
| `ln_billing_config` | **NEW** (Lonora) | — (UPSTREAM: deployment env `MODEL_CREDIT_OFFERINGS`, 07 §1.4) | versions received from the site: `version` PK, `config` JSONB (validated `BillingConfig`, never a credential), `received_at`; current = highest version. The model layer reads offerings, roles, fallbacks, cost rates, margins, minimum balance, top-ups, subscription price and voice rates from here; there is no `LONORA_MODEL_OFFERINGS` env and no redeploy to change a model or a price. |

Not created (OWNER DECISION (2026-12-04)): `ln_credit_lots`, `ln_billing_accounts`, a Stripe `ln_payments`, `pending_checkout`, plans, packs, tiers, monthly allocations, trials, expiries, per-user caps. Rakazo's `Payment` model (a bot paying at a website) is not ported (07 §5.1). The Phase 1 migration inserts only the two singleton rows; no config, offering, price or balance is seeded (OD-4, 07 §5.3).

**Lonora Cloud site tables** (SQLite `site.db`, `cloud/site/schema.sql`; 07 §5.2): `payments` (many rows per account: `kind` `subscription`/`balance`, `option_id`, `price_usd`, `credit_micros`, `months`, `tx` UNIQUE, `status` `submitted`/`verified`/`rejected`, `reason`, `submitted_at`, `decided_at`, `decided_by`), `subscriptions` (`account_id` PK, `status` `active`/`expired`/`cancelled`, `current_period_end`), `balance_adjustments` (± micros with a mandatory reason), `installation_billing` (last report of each installation), `billing_config_versions`; `settings` keys `billing_config`, `wallet` and sealed `provider_key_<name>`. Existing `payments` rows migrate as `kind='subscription'` (07 §5.4).

### 4.8 Tools, MCP, secrets, computer (D12, D13)

| Lonora table | Verdict | Rakazo model |
|---|---|---|
| `ln_mcp_servers`, `ln_agent_mcp_servers`, `ln_mcp_oauth_sessions` | **NEW** (from `ln_mcp_connections` resource) | `McpServer`, `BotMcpServer`, `McpOAuthSession` |
| `ln_connections` | **NEW** (from `ln_integrations`) | `Connection` |
| `ln_secrets` | **CHANGE** | `Secret`/`AgentSecret`: AES-256-GCM, AAD = row id; scope (`space`/`agent`); `kind` gains **`page_share`** (sealed share token of a link-visible page, 09 §9.4.7, §9.7). Customer provider keys stored by v1 are deleted after cut-over (07 §5.6). |
| `ln_computers`, `ln_computer_execution_leases`, `ln_agent_homes` | **NEW** | `Computer`, `ComputerExecutionLease`, `AgentHome` |
| `ln_workspace_running`, `ln_workspace_stops`, `ln_workspace_processes`, `ln_workspace_given`, `ln_analytical_workspaces`, `ln_agent_cli_tokens` | **DROP** | 09, 12 |
| `ln_artifacts` (resource) | **CHANGE** → `ln_artifacts` table | `Artifact` |

### 4.9 Trading (D17) — protected

**KEEP unchanged:** `ln_trading_journal`, `ln_execution_receipts`, `ln_market_snapshots`, `ln_broker_relay`, `ln_broker_deals`, `ln_closed_trade_cursors`, `ln_closed_trades`, `ln_trading_accounts` (resource; not promoted, 10 §13.1), `ln_broker_sessions`, `ln_economic_calendar`, `ln_cloud_charts`. Add `space_id` only. Remove only delegation columns listed in `10 §13.1`. Owner manual closes add no table: journal rows carry `details.execution.origin = "owner_manual"`, `client_nonce` and, for sets, `close_set_id` (10 §3.8). `ln_trading_opportunities` and decision records: exported to memory then **DROP** (`10 §13.4`, 02#2 resolved).

### 4.10 Pages (D21) — OWNER DECISION (2026-12-04), OD-5

Port of Rakazo's `Page`, `PageVersion`, `PageImage`, `PageGrant`, `PageReaderState`, `PageApp`, `PageComment`, `PageRevisionRequest` (`rakazo:packages/db/prisma/schema.prisma:L2446-L2610`), one to one in snake_case; migration `0906_pages`; full columns in 09 §9.7.

| Lonora table | Verdict | Rakazo model | Key columns |
|---|---|---|---|
| `ln_pages` | **NEW** | `Page` | space_id, user_id, agent_id NULL, group_id NULL, title (≤200), icon, icon_color, visibility (`private`/`people`/`link`), share_token_hash UNIQUE, share_secret_id → `ln_secrets` (kind `page_share`), pinned_at, current_version |
| `ln_page_versions` | **NEW** | `PageVersion` | page_id, version (UNIQUE with page), title, source, code, images, abilities (`ask`/`notify`) |
| `ln_page_images` | **NEW** | `PageImage` | page_id, space_id, hash (UNIQUE with page), mime_type, width, height, size, storage_key |
| `ln_page_grants` | **NEW** | `PageGrant` | page_id, recipient_email (UNIQUE with page), user_id, bound, first_version |
| `ln_page_reader_states` | **NEW** | `PageReaderState` | page_id, user_id (UNIQUE with page), space_id, values |
| `ln_page_apps` | **NEW** | `PageApp` | page_id, user_id, space_id, session_id, token_hash UNIQUE, abilities, last_used_at (Android home-screen shortcut, 09 §9.5.4) |
| `ln_page_comments` | **NEW** | `PageComment` | page_id, author_id, version, section, section_occurrence, body (≤4000), resolved_at |
| `ln_page_revision_requests` | **NEW** | `PageRevisionRequest` | comment_id, retry_of UNIQUE, requester_id, consent_space_id (always NULL), grant_id, status (`pending`/`ready`/`published`/`failed`/`cancelled`), draft_source, draft_code, result_version |

Child tables CASCADE from `ln_pages`; `agent_id` and `group_id` SET NULL (UNRESOLVED(09#17)). No backfill: v1 has no pages, and GenUI history is migrated into message blocks (11 §3.6), never into pages. A billing hold never deletes a page row (09 §9.8).

---

## 5. Contracts that cross process or client boundaries

1. **Run status** (same 8 states): `queued → leased → running → (waiting_input | waiting_takeover)`; a waiting run resumes by returning to `queued` (then `leased → running`) or ends `cancelled`, exactly as in Rakazo; terminal states `completed | failed | cancelled`. Full transition table in `03`. Source of truth: `lonora:packages/core/src/lonora_core/run_state.py` `ALLOWED`; align with `rakazo:packages/core/src/runs/` (03). Admission (`admit_run`, 07 §4.9.4) runs after claim and before the first model call: no billing config → fail `model_not_configured`; a billing hold → cancel `billing_hold` with no model call.
2. **RuntimeEvent** (engine → run executor): `text`, `thinking(active)`, `turn`, `steered`, `progress`, `tool`, `ask`, `takeover`, `usage`, `yielded`, `done`; errors raised (`TransientModelError`, `AccountModelError`, `ModelOutputError`, `ModelError`) (03). Billing errors raised by the metering hook (`BillingHold`, `ModelUnpriced`) are account errors: no retry, no fallback switch (03 §3.4, 07 §4.6).
3. **Client event** (server → app): the server re-reads committed events after each content-free `NOTIFY {cursor}` and pushes them over the WebSocket `/api/ws/events` (protocol 2) with Rakazo frame semantics; `GET /api/threads/{id}/events?after=<cursor>` (batches of 200) serves snapshot replay and gap healing. Transient `change` frames carry no content and no ids; kinds `pages`, `routines`, `memory`, `preferences`, `artifacts` (Rakazo names) and `billing` (Lonora, OWNER DECISION (2026-12-04)). `11` is authoritative.
4. **Message blocks**: typed union defined in `lonora_contracts.blocks` and mirrored in Dart (`lib/core/models/blocks.dart`). UPSTREAM: Rakazo's `MessageBlock` union has **32 kinds** at the pinned commit (`rakazo:packages/contracts/src/threads/message-blocks.ts`). Lonora ports the subset listed in `11 §3.3` — every kind except `connect`, `child_bot`, `cloud_agent`, `products` and `import_setup`; `page` and `app` are ported (OD-5) — plus exactly two Lonora extensions: `trade_receipt` (broker-confirmed execution) and `billing_notice` (system notice of a billing hold, `{reason, stopped, run_id}`, 11 §3.5.2). Both extensions are system-authored only. Trading information uses native kinds (`card`, `chart`, `ask` with the Lonora fields `trade_order` and `settle_operation`, `trade_receipt`, `text`; 11 §3.4.1). **GenUI is deleted** (OWNER DECISION (2026-12-04), D14): no block carries a component tree, layout, expression language, bound state or form controls (11 §3.7).
5. **Tool definition** (`ConnectorTool`): `{name ≤64 chars sanitized, label, description, parameters (JSON Schema, object root), execution_mode ('parallel'|'sequential'), connector, category, consequential: bool, mutates_money: bool}` (03, 05, 09).
6. **Push** (FCM, 11 §8): kinds `completion`, `failure`, `help`, `takeover`, `incoming_call` (Rakazo) and `billing` (Lonora: one push per hold transition and one on resume; never a `failure` push for a run cancelled or failed with `billing_hold`).
7. **Installation API additions** (prefix `/api`; app contract in 11 §10.1):
   - **Billing** (07 §4.15, D.7): `GET /billing`, `POST /billing/payments` (installation owner; `{kind, option_id?, tx}` → site `payment_submit`), `POST /billing/refresh`, `GET /usage`, `GET /usage/export.csv`. No checkout, portal or webhook endpoint; `/providers*`, `/agents/{id}/model*`, `/model-router*`, `/chatgpt*` are deleted.
   - **Pages** (09 §9.4.7): `GET /pages`, `GET/PATCH/DELETE /pages/{id}`, `PUT /pages/{id}/visibility`, `PUT /pages/{id}/pin`, `POST /pages/{id}/ask` (NDJSON stream), `PUT /pages/{id}/state`, `GET /pages/{id}/images/{hash}`, `GET /pages/shared`, `GET/POST/DELETE /pages/{id}/grants`, `GET/POST /pages/{id}/comments`, `POST /pages/comments/{cid}/resolve`, `POST /pages/comments/{cid}/revision`, `GET /pages/revisions/{rid}`, `POST /pages/revisions/{rid}/publish`, `POST /pages/{id}/app`, `DELETE /pages/apps/{app_id}`, `GET /assets/page-runtime.js`; public `GET /p/<slug>-<token>` and `GET /pages/shared/<token>` (+ images). No `/api/pages` route calls `lonora_trading` (P-7, test T-E6).
   - **Owner trading controls** (10): `POST /trading/accounts/{account_id}/positions/{position_id}/close` and `POST /trading/accounts/{account_id}/positions/close-all` (`client_nonce`; door call with `lease=None`, `origin="owner_manual"`; no run, no gate, no model call), `POST /trading/operations/{operation_id}/attest` (`executed`/`not_executed`/`unknown` → `attest_operation`). `POST /trading/execute` stays for owner open/modify/cancel orders.
   - **Billing-hold invariant** (D20): every model-free endpoint stays available during a hold — sign-in and security, export and deletion, broker connect/disconnect, owner close/close-all/attest and owner orders, limits, viewing accounts, positions, journal and pages, pausing agents, cancelling routines, denying approvals, billing and top-up. Approval **Allow** and answers that would resume a paused run answer `409 billing_hold`; voice transcribe/speak answer `409 billing_hold` (07 §4.11.3–§4.11.4).

---

## 6. Name mapping: Rakazo → Lonora

### 6.1 Concepts

| Rakazo | Lonora v2 name | Lonora today |
|---|---|---|
| Bot | **agent** (`ln_agents`) | agent (role/template/lead) |
| Space | **space** | singleton owner |
| User | **user** | owner |
| Thread / Message / Run / Attempt / Event | thread / message / run / attempt / event | same names, different columns |
| SteeringMessage | steering | `ln_steering` |
| ExternalEffect | external effect | `ln_effect_receipts` (partial) |
| ActionApprovalRule | approval rule | grants/mandates/trading_mode |
| Routine (prompt/watch) | routine | `ln_routines` + market watches + continuous Tasks |
| ScratchpadItem / Board / Ticket | same | resources |
| MemoryDocument | memory document | `ln_memory` + semantic + profile |
| AgentSkill | skill | skills resource |
| Computer | computer | workspace |
| Page, PageVersion, PageImage, PageGrant, PageReaderState, PageApp, PageComment, PageRevisionRequest | page tables `ln_page*` (§4.10) | — (none) |
| page kit module `rakazo/page`, `window.RakazoPage`, `rakazo-page:` messages, helper `askBot` | `lonora/page`, `window.LonoraPage`, `lonora-page:`, `askAgent` (09 §9.4.1) | — |
| ModelCreditAccount / ModelCreditEntry / UsageRecord | `ln_credit_accounts` (one per installation) / `ln_credit_entries` / `ln_usage_records` | `ln_usage` |
| hosted offerings (`MODEL_CREDIT_OFFERINGS` env) | billing config offerings (`ln_billing_config`, set in the Lonora Cloud admin panel) | `packages/providers`, `models.json` |
| Stripe checkout, credit packs, plans, lots | **not ported**: monthly subscription + prepaid balance on the USDT TRC-20 rail (OWNER DECISION (2026-12-04)) | one-time activation payment |
| "Rakazo" in prompt text | "Lonora" | — |
| `[Automated message from Rakazo, not from the user]` | `[Automated message from Lonora, not from the user]` | runtime notices |

### 6.2 Tools

Rakazo names are adopted unchanged unless the right column says otherwise. "Lonora today" lists the tools that are deleted in favor of the Rakazo tool.

| Rakazo tool | Lonora v2 tool | Replaces Lonora today | Doc |
|---|---|---|---|
| `ask_user`, `request_takeover`, `request_secret`/`secret_request` | same | `wait_for_input`, `owner_action_propose` (asks), secret cards | 03, 05, 09 |
| `message_user` | `message_user` | `owner_notify`, Codex `reply_to_owner` | 11 |
| `call_user`, `end_call` | same | `owner_call_request` | 11 |
| `remember`, `recall_memory`, `reflect_memory`, `save_memory`, `forget_memory`, `delete_shared_memory` | same | memory read/update, owner profile, semantic memory, knowledge | 06 |
| `search_history`, `read_history` | same | `session_search` | 06 |
| `skill_create`, `skill_read`, `skill_update`, `skill_delete` | same | `skill_view` + lifecycle | 06 |
| `update_bot` | `update_agent` | — (agent instructions edit via API only) | 06 |
| `schedule_create`, `schedule_update`, `schedule_cancel`, `schedule_list`, `create_child_routine` | same | `routine_*`, `watch_create/list/cancel/pause/resume/update`, `task_start`, `task_wait`, `task_control`, `task_step_update`, `task_inspect` | 08, 10 |
| `scratchpad_add/update/complete/remove/list` | same | scratchpad tool | 08 |
| `board_tickets`, `ticket_create/get/update/comment` | same | `runtime_control` board/ticket ops | 08 |
| `run_subagent` | same | `subagent_spawn`/`subagent_inspect`, `consult_model` | 08 |
| `message_bot`, `handoff_to_bot`, `list_fleet` | `message_agent`*, `handoff_to_agent`, `list_agents` | `peer_send`, `list_agents`, `agent_inspect`, `collaboration_*` | 08 |
| `spawn_bot`, `archive_bot`, `organize_bot`, `set_child_instructions`, `set_child_bot_model` | `create_agent`, `archive_agent`, — , — , — | `agent_create`, `agent_control` (supervision) | 08 (child-bot tools **UNRESOLVED(02#3)**: adopt only `create_agent`/`archive_agent`) |
| `create_group`, `update_group`, `post_to_group` | same | `group_silence`, groups resource | 08 |
| `find_tool`, `use_tool` (meta) | same | `tool_environment`, `tool_call` | 09 |
| `add_mcp_server`, `remove_mcp_server`, `connect_app` | same | `mcp_connections`, `mcp_tools`, `mcp_trust`, `mcp_execute` | 09 |
| `shell`, `read_file`, `write_file`, `list_files`, `open_path`, `attach_file`, `computer_act`, `computer_observe`, `launch_app` | same | `workspace_*`, `terminal` | 09 |
| `browser_navigate`, `browser_act`, `browser_snapshot`, `web_fetch`, `web_search` | same | `web_browse`, `web_fetch`, `web_search` | 09 |
| `list_secrets`, `forget_secret`, `generate_secret` | same | secrets tools | 09 |
| `render_plot` | `render_plot` **KEEP** (→ `chart` block) | GenUI charts | 09, 11 |
| `save_page` | `save_page` **KEEP** (09 §9.4.3; the only page tool, deferred behind `find_tool`, prompt clause 04 block 23) | GenUI cards (deleted) | 09 |
| `generate_image` | not ported, **UNRESOLVED(02#4)** | — | 07 §4.14 |
| `feedback`, `update_preferences` | same | — | 09 |
| purchases (`request_purchase`, `purchase_status`, `paid_request`, `show_products`), email (`claim_email_address`, `send_email`, `read_email`, `delete_email`), `cloud_agent_*`, `user_computer_*`, `service_call`, `connect_agent`, `respond_agent_connection`, `message_agent`*, `create_space`, `task_catalog` | **not ported in this transformation** (no Lonora counterpart; out of scope of the owner's spec) — listed in `12 §13` | — | 12 |
| — (Lonora-only) | **`trading` connector tools** (10 §2): `list_accounts`, `account_read`, `account_activity`, `account_history`, `broker_connect`, `broker_manage`, `market_symbols`, `market_instrument(s)`, `market_quote`, `market_candles`, `market_structure`, `market_snapshot`, `market_sessions`, `economic_calendar_read`, `news_feed_read`, `market_position_size`, `chart_open`, `chart_indicator`, `chart_snapshot` and the chart inspect/draw tools listed in `10 §2.1`, `trade_execute`, `trade_close_positions`, `trade_record_history`, `trade_record_read` | same names; **delete** `positions_manage_all` (its only effect was the ticket-ownership exception removed by D4; `10#1`), `trade_approval_withdraw`, `trading_mode_ask`, `market_decision_*`, `market_opportunity_*` per `10`, `market_candles_to_workspace` → `write_file` path | 10 |
| — (deleted, no successor) | — | `model_request`, `model_list`, `consult_model` (D8, 07 §3.1); every GenUI/visual-response emitter (11 §3.7) | 07, 11 |

\* Rakazo has both `message_bot` (bot-to-bot in a space) and `message_agent` (external agent connections). Lonora v2 names the bot-to-bot tool **`message_agent`** (user-facing word "agent") and does not port Rakazo's external-agent `message_agent`. Prompt text ported from Rakazo replaces `message_bot` with `message_agent` and "bot" with "agent".

---

## 7. Request flow (chat message → reply), v2

1. App sends `POST /api/threads/{id}/messages {text, client_nonce, …}`.
2. API transaction: insert the message (dedupe on `client_nonce`). Then:
   - **no billing config stored** → the send answers `503 model_not_configured` and stores nothing (07 §4.2.5);
   - **billing hold set** (`current_billing_hold()` not `None`, 07 §4.11) → the message stays stored, **no run is created**, the thread gets at most one system-authored `billing_notice` message per hold episode (`stopped:"message"`, no model call), the answer carries `run: null` and `billing_hold: <reason>`; the message is not replayed after resume (03 §7, 11 §3.5.2);
   - otherwise: supersede any `queued` run on the thread, insert run `queued` (`source_message_id`), append `message.created` event (`seq`), commit.
3. After commit: `NOTIFY events {cursor}`; `start_after_commit(run_id)` in the API process (claim CAS → `leased` → `running`). If the process cannot start it (shutdown, lane full), `NOTIFY runs_ready` and the Worker lane scan picks it up within 5 s.
4. Executor: `admit_run(run)` (07 §4.9.4) — no config → fail `model_not_configured`; hold → cancel `billing_hold` (person-triggered runs also get a `billing_notice`), no model call. Otherwise it builds `AgentRunRequest` (history, system prompt, last-user-message turn data, tools; model pinned from the current billing config version → `ln_runs.model_config_version`) and streams `RuntimeEvent`s: `progress` → transient `thread.progress` events (250 ms throttle); `tool` → `tool_history` + effect ledger; `ask` → pause `waiting_input`; every HTTP attempt to a provider is **reserved** against `ln_credit_accounts` at the charge rates of the pinned offering and **settled** with the actual usage (`ln_credit_entries` `call:<call_id>`, `ln_usage_records`); a refused reservation raises `BillingHold`, sets the hold and fails the run with `billing_hold` while keeping everything already recorded (03 §7, 07 §4.9); `done` → final message with blocks.
5. Finalize transaction: write message(s), delete transient progress events, set run `completed`, append `run.completed`, commit, NOTIFY, push if the user is not viewing the thread (11).
6. App receives `{cursor}`, re-reads events after its cursor, renders.

A trade follows the same path; at step 4 the `trade_execute` tool call passes `plan_action_gate` (05) and, when allowed, `ExecutionService.execute` (10). A page is the same path too: `save_page` validates with the Node page checker, writes `ln_page_versions` and appends a `page` block to the reply (09 §9.4.3).

**Billing state, out of band.** The Worker's `billing_sync` (every 60 s, at start, after a payment submission and on pull-to-refresh) pulls config versions, the subscription state and verified purchases/adjustments from the site, applies them idempotently by `source` in one transaction with the cursor, and evaluates the hold; the hold clears only in that transaction, which also enqueues one `resume_after_hold` job (`resume_after_hold:<hold_since>`) that re-arms routines and watches from now without replaying anything (07 §4.10–§4.11, 08 §3.11).

---

## 8. Unresolved (this document)

1. **02#1** Whether the CLI Unix-socket app is still needed by the computer's agent CLI. Default: delete with ACP programs.
2. **02#2** Resolved by `10 §13.4`: opportunity and decision records are exported to memory documents, then dropped. (Id kept for stable references.)
3. **02#3** Rakazo child-bot management tools (`organize_bot`, `set_child_instructions`, `set_child_bot_model`) — default: not ported; `create_agent`/`archive_agent` only.
4. **02#4** `generate_image` requires an image-generation offering, and the billing config (07 §4.2.1) defines chat offerings and voice rates only. Default: not ported.
