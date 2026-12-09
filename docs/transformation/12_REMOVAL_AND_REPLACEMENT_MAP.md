# 12 — REMOVAL AND REPLACEMENT MAP

**Scope.** For every Lonora subsystem, package, module, table, route, maintenance step, client feature, document group and test group that exists at the pinned commit, this document gives one verdict (KEPT, SIMPLIFIED, REPLACED, MERGED, DELETED), the target that replaces it (names from `02`), the reason (the Rakazo mechanism that supersedes it, or the protected requirement that keeps it), the phase in which the change happens (`00 §7`), and whether data must be migrated. It also fixes the deletion order, the tests to delete or rewrite, the verdicts for the Codex branch (D19) and the list of Rakazo capabilities that are deliberately **not** ported. It also gives file-level verdicts for Lonora Cloud (`cloud/site`, `cloud/host`, §9.17), which is KEPT and extended, and the complete GenUI removal inventory (§9.16). It does not describe how to build the replacements; the topic documents `03`–`11` do that.

**Depends on:** `00` (decisions D1–D21 and the OWNER DECISIONS (2026-12-04) recorded there, protected requirements P-1–P-10, phases), `02` (target packages, tables, tool names), `03`–`11` (replacement detail), `14` (step order), `15` (source paths).

**Pinned commits:** Rakazo `a66c7260ea706b1342096a2a7c30850c1cdcad68`, Lonora `daee88175241ae10913f83d3a55612e4241145ee` (Codex branch `87394fe1b070214a7df135c86bd90cb9f57dcc05`).

Paths are relative to the Lonora repository root unless prefixed `rakazo:`. `pkg/` abbreviates `packages/<name>/src/lonora_<name>/` (for example `agent-runtime/` means `packages/agent-runtime/src/lonora_agent/`). Unresolved points are numbered `12#n` and collected in §16.

---

## 1. Verdict definitions

| Verdict | Meaning | What Codex does | Data |
|---|---|---|---|
| **KEPT** | Behavior and public interface stay. Only mechanical edits: imports, `owner_id` → `space_id`/`user_id`, removal of calls into DELETED code. | Edit in place. Do not rewrite. Financial code (P-1–P-7) keeps byte-stable hashes and identical outcomes. | Expand columns only (`space_id`). |
| **SIMPLIFIED** | The module stays but loses parts that serve DELETED systems (delegation, GenUI, Tasks, supervision, provider routing). What remains is a subset of today's behavior; nothing new is added except what the named topic doc specifies. | Delete the named parts; keep the rest; keep tests for the rest. | Usually none; deferred drop of removed columns. |
| **REPLACED** | A different module, written to the Rakazo reference, takes over the responsibility. The old module stays alive under `LONORA_ENGINE=v1` until cut-over (`00 §6`), then is deleted in Phase 9. | Build the target (from `02`), switch callers under the v2 flag, delete the old module after cut-over. | Migration when the replaced module owns rows (pointer given). |
| **MERGED** | The responsibility continues inside another target that already exists for a Rakazo reason (for example market watches into routines). | Move the behavior into the target named; delete the source module after cut-over. | Yes: rows move into the target table. |
| **DELETED** | The responsibility ends. No replacement is built. | Remove code, routes, tools, tests, prompts and client screens after cut-over (or immediately when nothing in v1 production depends on it). Tables get a deferred drop. | Only where content must survive in another form (memory content, money history); otherwise none. |

Additional markers used in the tables:

- **v1-live**: the old code must keep serving until the deployment's cut-over (`00 §6`). Delete in Phase 9, not earlier.
- **compat**: the endpoint or payload stays for the shipped APK until `infra/release/compatibility.json` allows its removal (`00 §6.4`); tag the code `compat-shim(after v0.3.0)`.
- **deferred drop**: the table or column is dropped in a later migration whose first line is `# deferred` (`00 §3` rule 7).
- **P-n**: the protected requirement (`00 §4`) that forces KEPT.

Precedence when a note, a test or a comment in the repository disagrees with this map: `00` > `02` > `03`–`11` > `12` > `14` > repository content.

---

## 2. The rule that nothing else may be introduced

1. A Phase may add only (a) a target listed in `02 §3`/`§4`, (b) a replacement named in the **Replacement** column of this document, or (c) something a topic document `03`–`11` specifies with a Rakazo reference or a protected requirement (P-1–P-10).
2. Nothing marked DELETED gets a replacement "for safety", "for compatibility" or "for parity". In particular, none of the following may come back under another name: trading mandates, grants, permission ladders, `trading_mode` Full/Ask, activation reviews, approval drift/renew cards, passkey trade challenges, supervision holds, lead agent, roles or templates, continuous Tasks, `task_wait`, task reviews, the management task, goals, morning brief, weekly report, attention projection, GenUI, owner-action cards, semantic memory, ranked memory, context engine, owner signals, knowledge notes, provider routing, BYOK, model picker, workspace CLI provider programs, the realtime voice bridge, a second agent loop. OWNER DECISION (2026-12-04) adds: subscription plans or tiers, monthly allocations, credit packs, credit lots or expiries, wallets, trials, referrals, Stripe or any other card processor or webhook, an unmetered production mode (only `LONORA_BILLING=dev-unmetered`, refused in production), operator-funded model calls, a separate financial authorization or trading-specific permission levels (trading is an ordinary capability under Rakazo approvals, 05), merging customer installations into one (each customer keeps one isolated installation permanently), and GenUI under any other name (no agent-authored UI spec rendered natively; native message blocks and Pages are the only rich surfaces).
3. A capability that Rakazo has and `§13` lists as **not ported** stays out, even if the code would be small.
4. A Codex-branch item that `§12` rejects is not merged in any form.
5. If an implementer believes something is missing, they record it as an UNRESOLVED item in the relevant topic document with a default of "not built" and continue.

---

## 3. Packages (top level)

| Path | Verdict | Replacement (02) | Reason | Phase | Data migration |
|---|---|---|---|---|---|
| `packages/agent-runtime` (`lonora_agent`) | **REPLACED** (rebuilt in place) | `lonora_agent/{engine,runtime,runs,prompts,approvals,memory,skills,autonomy,agents,models,tools,computer,notifications,voice}` | D1 one Pi-loop engine; Rakazo run model (D2) | 2–8; old modules deleted 9 | per module, §4 |
| `packages/tools` (`lonora_tools`) | **SIMPLIFIED** | handlers only; registry → `lonora_agent.tools` | D13 tool registry, `find_tool`/`use_tool` | 7 (registry), 4 (trading), 9 (deletions) | none |
| `packages/trading` (`lonora_trading`) | **KEPT** (delegation parts DELETED) | domain core behind connector `trading` | D17; P-1–P-7 | 4 | `ln_trading_limits` new (D6); delegation columns deferred drop |
| `packages/market` (`lonora_market`) | **KEPT** (watch scheduling MERGED into routines) | `trading` connector tools; `watch.kind="market"` | D17, D10 | 4, 6 | market watches → `ln_routines` (08, 10) |
| `packages/charts` (`lonora_charts`) | **KEPT** | `trading` connector `chart_*` tools | D17 | 4 | none |
| `packages/db` (`lonora_db`) | **KEPT** (schema expanded; many repository modules DELETED) | `02 §4` | D2, D9, D14 | 1 (expand), 9 (contract) | §5, §6 |
| `packages/contracts` (`lonora_contracts`) | **SIMPLIFIED** | pydantic API contracts + `RuntimeEvent` + `lonora_contracts.blocks` | D14 | 8 | none |
| `packages/contracts/src/*.ts`, `packages/core/src/*.ts`, `packages/ui-tokens` | **DELETED** (default) | — | no consumer; Android only (D15). The GenUI TS files are DELETED whatever 12#4 decides (§9.16) | 9 | none — **12#4** |
| `packages/core` (`lonora_core`) | **SIMPLIFIED** | `run_state`, failures; pricing → `lonora_agent.models` | 02 §3 | 3, 5 | none |
| `packages/adapters` (`lonora_adapters`) | **SIMPLIFIED** | brokers/market KEPT; models REPLACED by `lonora_agent.runtime.stream` + provider client (07); MCP → `lonora_agent.tools` | D8, D13 | 4, 5, 7 | none |
| `packages/adapter-kit` | **DELETED** after migration | `lonora_agent.runtime.port` (`AgentRuntime`), broker protocol moves into `lonora_trading` | 02 §3 | 9 | none |
| `packages/memory` | **DELETED** after migration | `lonora_agent.memory` | D7 | 5, 9 | yes → 06 §Migration |
| `packages/providers` | **DELETED** after migration | `lonora_agent.models` | D8 | 5, 9 | none (credentials discarded, 07) |
| `packages/voice` | **DELETED** after migration | `lonora_agent.voice` (turn-based) | D16 | 8, 9 | none |
| `packages/automation` | **DELETED** after migration | `lonora_agent.autonomy` | D10 | 6, 9 | routines → 08 |
| `packages/channels` | **DELETED** after migration | `lonora_bus` (NOTIFY), `lonora_agent.notifications` (FCM) | D14, D15; messaging channels not ported (§13) | 8, 9 | none |
| `packages/llm-usage` | **DELETED** after migration | `lonora_agent.models` usage + `ln_usage_records` | D8 | 5, 9 | usage → `ln_usage_records` (07) |
| `packages/workspace` | **REPLACED** | `packages/computer` (`lonora_computer`) | D12 | 7 | none (workspaces stop; homes start empty, 09) |
| `packages/security` | **KEPT** (cipher changed) | AES-256-GCM, AAD = row id | D13, P-9 | 7 | secrets re-encrypted (09) |
| `packages/auth` | **SIMPLIFIED** | users + sessions + devices | D9; passkey trade challenges DELETED (D4) | 1, 4, 9 | owners → users (02 §4.1) |
| `packages/bus` | **REPLACED** (rewritten) | append event + `NOTIFY {cursor}` | D14 | 3, 8 | none |
| `packages/session` | **KEPT** | idempotency helpers | P-2 | — | none |
| `packages/logging` | **KEPT** | — | — | — | none |
| `packages/gateway` (`lonora_gateway`) | **REPLACED** | Worker runtime around `lonora_agent.runs` (reconciler, lane scan) + kept maintenance steps (§7) | D2 | 3, 9 | `ln_gateways` → `ln_workers` |
| `packages/cli/lonora` | **DELETED** | — | 02#1 (default delete with ACP programs) | 7 | none |
| `apps/api` | **KEPT** (routes rewritten, §8) | `lonora_api` | D14 | 8; compat until APK | none |
| `apps/worker` | **KEPT** (entrypoint), `runtime.py` rebuilt | `lonora_agent.runs` | D2 | 3 | none |
| `apps/android` | **KEPT**, adapted (§9) | D14 contracts, FCM | D15 | 8 | none |
| `apps/chart-renderer` | **KEPT** | chart snapshot rendering for `chart_snapshot` | D17 | — | none |
| `packages/page-kit` | **NEW** (vendored from `rakazo:packages/page-kit`, Apache-2.0, attribution per 15 §2; tokens set to Lonora's palette) | page runtime and checker for Pages (09 §9.4.1): built by the new `Dockerfile` stage `node:22-bookworm-slim AS page-kit` into `/app/page-kit/page-runtime.js` and `/app/page-kit/page-check.mjs`, copied into the API and Worker images (02 §2.1) | OWNER DECISION (2026-12-04) OD-5 / D21 | 7 | none |
| `Dockerfile` | **CHANGED** | adds the `page-kit` build stage above; the server image keeps its existing `nodejs` (`lonora:Dockerfile:L6-L8`) to run `page-check.mjs --serve` as a child process | D21 | 7 | none |
| `cloud/site` (Lonora Cloud: customer site, `/admin`, `/api/installation`; JS + SQLite `site.db`) | **KEPT and extended** | billing settings, payments queue (subscription/balance kinds), subscriptions, balance adjustments, installation billing report, versioned `billing_config`, installation ops `billing_sync` and `payment_submit` (§9.17, 07) | OWNER DECISION (2026-12-04): OD-1, OD-3, OD-4; staff-verified USDT TRC-20 rail (owner decision 2026-11-27) | 0 (text), 5 (billing) | `payments` rows migrate to `kind='subscription'` (§9.17) |
| `cloud/host` (`customer.sh`, `customer.yml`, `compose.yml`, `server.mjs`, `Caddyfile`, units) | **KEPT** (provider-program paths DELETED; provider keys delivered) | §9.17 | OWNER DECISION (2026-12-04) OD-1, OD-3; D12 | 5, 7 | none |

---

## 4. `lonora_agent` (agent-runtime) modules

### 4.1 Top-level modules

| Module (`agent-runtime/`) | Verdict | Replacement | Reason | Phase | Data |
|---|---|---|---|---|---|
| `executor.py` | **REPLACED** v1-live | `runs/executor.py` (`execute_run`) | D2 Rakazo `executor.ts`/`run-execution.ts` | 3 | no |
| `tool_loop.py` | **REPLACED** v1-live | `engine/loop.py` + `runtime/pi_runtime.py` | D1 one engine; no `maximum_tool_rounds` | 2 | no |
| `model_runtime.py` | **REPLACED** v1-live | `runtime/pi_runtime.py` + `runtime/stream/*` | D1 | 2 | no |
| `runtime.py` | **REPLACED** v1-live | `runs/service.py` + `runs/claim.py` | D2 | 3 | no |
| `continuation.py` | **REPLACED** | `runs/steering.py` + automated continuation prompt (04) | Rakazo `STEERING_CONTINUATION_PROMPT` | 3, 5 | no |
| `conversation_gate.py` | **DELETED** | — (Rakazo admits every user message as a run; supersede queued) | D2 | 3 | no |
| `cancellation.py` | **REPLACED** | `runs/service.py` stop path (Rakazo `thread-stop.ts`) | D2 | 3 | no |
| `steering.py` | **REPLACED** | `runs/steering.py` (claimed_at/claimed_attempt) | D2 Rakazo `thread-steering.ts` | 3 | `ln_steering` columns (02 §4.3) |
| `recovery.py`, `model_recovery.py`, `loop_restore.py` | **REPLACED** | `runs/recovery.py`, `runtime/stream/fallback.py`, `runtime/checkpoint.py` | D2 TurnCheckpoint v1 | 2, 3 | no |
| `loop_outcomes.py` | **REPLACED** | `RuntimeEvent` `done`/`yielded` + run finalize | D2 | 3 | no |
| `stop_gates.py` | **DELETED** | — | continuous-task stop gates (D10 deletes Tasks) | 9 | no |
| `uncertain_outcome.py` | **SIMPLIFIED** → moved | `lonora_trading` + effect ledger state `uncertain` (`approvals/effects.py`) | P-3 (never resend uncertain) | 4 | no |
| `progress.py` | **REPLACED** | transient `thread.progress` events (250 ms) | D14 | 8 | no |
| `public_stream.py`, `stream_publication.py` | **REPLACED** | `lonora_bus` NOTIFY `{cursor}` + events | D14 | 8 | no |
| `reply_markdown.py` | **SIMPLIFIED** | text block normalisation in `lonora_contracts.blocks` | D14 | 8 | no |
| `suggested_reply.py` (+ prompt) | **DELETED** | — (Rakazo has no suggested replies) | D14 | 9 | no |
| `runtime_notices.py` | **REPLACED** | `prompts/automated_prompt.py` (`[Automated message from Lonora, not from the user]`) | D3, 02 §6.1 | 5 | no |
| `failure_view.py` | **REPLACED** | run `error_code`/`error_message` + failure push kind | D14 | 8 | no |
| `display_bindings.py` | **DELETED** | — | GenUI complete removal (OWNER DECISION 2026-12-04, §9.16) | 9 | no |
| `genui_capabilities.py`, `genui_compile.py`, `genui_vocabulary.py` | **DELETED** | message blocks (`lonora_contracts.blocks`) | GenUI complete removal (§9.16) | 9 | `rich_content`, `ui_*`, `origin` deferred drop; history per 11 §3.6 |
| `visual_response.py` | **DELETED** | `image`/`file` blocks; `render_plot` | GenUI complete removal (§9.16) | 9 | no |
| `offers.py` | **REPLACED** | ask blocks (choices) via `ask_user` | D14; `wait_for_input` → `ask_user` (02 §6.2) | 8 | no |
| `tool_batch.py`, `tool_dispatch.py`, `tool_block.py`, `tool_intent.py` | **REPLACED** | `engine/tools.py` (parallel/sequential), `runs/tool_execution.py` | D1, D13 | 2, 7 | no |
| `tool_exposure.py` | **REPLACED** | `tools/` registry + `find_tool`/`use_tool` (wrap connectors > 20 tools) | D13 | 7 | no |
| `tool_guardrails.py` | **REPLACED** | `approvals/gate.py` + tool wrapper limits (12,000-char result cap) | D4, D1 | 4 | no |
| `run_scope.py` | **DELETED** | — (agent scope modes removed with `scope_mode`) | D11 | 9 | `scope_*` columns deferred drop |
| `environment.py` | **REPLACED** | system prompt environment block (04) | D3 | 5 | no |
| `context_engine.py` | **DELETED** | `runtime/context_policy.py` (append-only transcript) | D7 | 9 | no |
| `tasks.py` | **DELETED** | routines, tickets, `run_subagent` | D10 | 9 | open tasks → tickets + memory entry (08) |
| `workspace_acp.py`, `workspace_program.py`, `workspace_login.py`, `workspace_usage.py` | **DELETED** | — | D8 (no workspace CLI programs), 00 §3 rule 1 | 7, 9 | no |
| `workspace_driver.py`, `workspace_catalog.py`, `workspace_package.py`, `workspace_move.py` | **REPLACED** | `lonora_agent/computer` + `lonora_computer` | D12 | 7 | no |
| `workspace_mcp.py`, `workspace_mcp_stdio.py` | **REPLACED** | MCP connector in `lonora_agent/tools` (remote MCP + stdio on the computer, 09) | D13 | 7 | no |

### 4.2 `context/` (prompt assembly)

All of `context/` is **REPLACED** by `prompts/*` (`04`) and `runtime/history.py`/`compaction.py` (`03`, `06`). Individual parts:

| Module (`agent-runtime/context/`) | Verdict | Replacement | Reason | Phase |
|---|---|---|---|---|
| `builder.py` (`build_context`) | **REPLACED** | `runs/executor.py` builds `AgentRunRequest`; `prompts/run_instructions_prompt.py` | Rakazo `run-assembly.ts` | 5 |
| `history.py`, `compaction.py` | **REPLACED** | `runtime/history.py`, `runtime/compaction.py` (50-message batches, ≤20,000 chars) | Rakazo `history-compaction.ts` | 2, 5 |
| `memory.py` | **REPLACED** | `prompts/memory_prompt.py` | D7 | 5 |
| `skills.py` | **REPLACED** | `prompts/skills_prompt.py` | D7 | 5 |
| `scratchpad.py` | **REPLACED** | scratchpad context prompt (08) | D10 | 6 |
| `routine.py` | **REPLACED** | routine run prompt (08) | D10 | 6 |
| `group.py` | **REPLACED** | group behaviour prompt (08) | D11 | 6 |
| `reply.py` | **REPLACED** | run replies prompt (04) | D3 | 5 |
| `environment.py`, `command.py` | **REPLACED** / **DELETED** | environment block (04); slash commands deleted — **12#11** | D3 | 5 |
| `attachments.py`, `image_observations.py` | **REPLACED** | `engine/messages.py` image/file content blocks | D1 | 2 |
| `account_symbols.py`, `financial_result.py` | **SIMPLIFIED** → moved | `trading` connector turn data and tool results (10) | D17 | 4 |
| `decisions.py` | **DELETED** | — | 02#2 resolved as DROP (`10 §13.4`); no decision gate (D19) | 9 |
| `governance.py`, `permissions.py` | **DELETED** | — | D3 (constitution), D4 (permission ladder) | 9 |
| `picture.py` | **DELETED** | `account_read` tool (10) | D3 | 9 |
| `run_evidence.py` | **DELETED** | — | D7 (no evidence ranking) | 9 |
| `team.py` | **DELETED** | `list_agents` tool | D11 | 9 |

### 4.3 `collaboration/` and `automation/`

| Module | Verdict | Replacement | Reason | Phase | Data |
|---|---|---|---|---|---|
| `collaboration/subagents.py` | **REPLACED** | `agents/` `run_subagent` (≤4 parallel, one level; helper threads `kind='helper'`) | D11 | 6 | no |
| `collaboration/peer_messages.py` | **REPLACED** | `agents/` `message_agent` (100-hop cap) | D11 | 6 | **12#7** |
| `collaboration/outcome_return.py` | **REPLACED** | `run_subagent` result return; helper results private to requester (D19) | D11, D19 | 6 | no |
| `collaboration/agent_create.py` | **REPLACED** | `create_agent` tool | D11, 02#3 | 6 | no |
| `collaboration/groups.py`, `mentions.py`, `participation.py` | **REPLACED** | `agents/` groups (`create_group`, `update_group`, `post_to_group`) | D11 | 6 | groups → `ln_chat_groups` |
| `automation/routines.py` | **REPLACED** | `autonomy/` routines (`schedule_*`) | D10 | 6 | yes (08) |
| `automation/wakes.py` | **REPLACED** | `ln_runs.wake_at` + lane scan | D2 | 3 | no |
| `automation/background.py` | **REPLACED** | `run_subagent` helper threads | D11 | 6 | no |
| `automation/webhooks.py` | **SIMPLIFIED** | routine trigger `webhook` (Rakazo `apps/api/src/webhooks/webhook.ts`) | D10 | 6 | no |

### 4.4 `skills/`

| Module (`agent-runtime/skills/`) | Verdict | Replacement | Reason | Phase |
|---|---|---|---|---|
| `store.py`, `repository.py`, `registry.py`, `catalog.py`, `loader.py`, `paths.py`, `document.py` | **REPLACED** | `lonora_agent/skills` over `ln_agent_skills` | D7 Rakazo `AgentSkill` | 5 |
| `instructions.py`, `snapshot.py` | **REPLACED** | `prompts/skills_prompt.py` | D7 | 5 |
| `lifecycle.py`, `provenance.py`, `access.py`, `resolver.py` | **SIMPLIFIED** | `skill_create/read/update/delete` tools; provenance reduced to author + version | D7 | 5 |
| `packages.py`, `run_copies.py`, `runtime.py` | **DELETED** | skill files live in the agent's computer home when executable (09) | D12 | 7, 9 |
| `system_policy.py`, `visual_policy.py` | **DELETED** | — | D3; GenUI complete removal (§9.16) | 9 |

### 4.5 `resources/`

| Path (`packages/agent-runtime/resources/`) | Verdict | Replacement | Reason | Phase | Data |
|---|---|---|---|---|---|
| `bootstrap/AGENTS.md` | **DELETED** | `prompts/system_prompt.py` | D3 | 5 | no |
| `bootstrap/SOUL.md` | **DELETED** | — | D3 | 5 | no |
| `bootstrap/LICENSE.nanobot` | **KEPT** while any nanobot-derived file remains; else DELETED with `THIRD_PARTY_NOTICES` entry updated | — | licence hygiene (`15 §License`) | 9 | no |
| `constitution/*.md` (6 files) | **DELETED** | — | D3 | 5 | no |
| `system/lonora.md`, `system/manifest.json` | **DELETED** | prompt modules + `prompt-version` | D3 (no manifest hashes) | 5 | no |
| `prompts/*.md` (12 files) | **REPLACED** | `lonora_agent/prompts/*_prompt.py` (04); `genui_v2.md`, `genui_v2_teaching.md` (GenUI, §9.16), `suggested_reply`, `command_*` deleted | D3, D14 | 5 | no |
| `device-connector/*` | **DELETED** | — | user computer not ported (§13) | 9 | no |
| `skills/*` (26 skill folders) | **SIMPLIFIED** | built-in skills seeded as `ln_agent_skills` rows (06); text edited to drop mandatory workflows (00 §3 rule 8) | D7 | 5 | yes (06) |

Built-in skill folders, each **SIMPLIFIED** (kept as optional knowledge, never a gate): `candles-and-breakouts`, `chart-analysis`, `chart-patterns`, `exits-and-management`, `family-energy`, `family-forex`, `family-indices`, `family-metals`, `following-signal-channels` (**DELETED** with Telegram channels, **12#3**), `indicators-as-context`, `market-analysis`, `market-structure`, `market-watch`, `memory` (**REPLACED** by the Rakazo memory prompt), `method-intake`, `multi-timeframe`, `news-and-macro`, `position-management`, `pre-trade-check`, `research`, `risk-and-sizing`, `sessions-and-time`, `trade-management`, `trade-planning`, `trade-review`, `trader-psychology`.

---

## 5. `lonora_tools` — every file

`packages/tools/src/lonora_tools/` (line counts at the pinned commit). After Phase 7 this package holds **handlers only**; definitions, exposure and dispatch live in `lonora_agent.tools` (09). Tool names follow `02 §6.2`.

| File (lines) | Verdict | Replacement (target tool / module) | Reason | Phase |
|---|---|---|---|---|
| `__init__.py` (1) | KEPT | — | — | — |
| `account.py` (144) | **KEPT** | `trading`: `list_accounts`, `account_read`, `account_activity`, `account_history` | D17 | 4 |
| `agents.py` (362) | **REPLACED** | `create_agent`, `archive_agent`, `list_agents` (`lonora_agent.agents`) | D11, 02#3 | 6 |
| `artifacts.py` (260) | **REPLACED** | `attach_file`, `write_file` + `ln_artifacts` table | D12 | 7 |
| `base.py` (151) | **REPLACED** | `ConnectorTool` definition (02 §5 item 5) in `lonora_agent.tools` | D13 | 7 |
| `broker_connect.py` (289) | **KEPT** | `trading`: `broker_connect` | D17 | 4 |
| `browser.py` (121), `browser_service.py` (335) | **REPLACED** | `browser_navigate`, `browser_act`, `browser_snapshot` on the agent computer | D12 | 7 |
| `capabilities.py` (335) | **DELETED** | `find_tool` | D13 | 9 |
| `chart.py` (50), `chart_indicator.py` (41), `chart_snapshot.py` (217), `chart_state.py` (441) | **KEPT** | `trading`: `chart_open`, `chart_indicator`, `chart_snapshot` | D17 | 4 |
| `cli_token.py` (74) | **DELETED** | — | 02#1; `ln_agent_cli_tokens` dropped | 9 |
| `collaboration.py` (141) | **DELETED** | `run_subagent`, `message_agent` | D11 | 9 |
| `consult.py` (156) | **DELETED** | `run_subagent` (`consult_model` → 02 §6.2) | D8 single model, D11 | 9 |
| `context.py` (103) | **REPLACED** | tool context object in `lonora_agent.tools` | D13 | 7 |
| `environment.py` (57) | **REPLACED** | `find_tool` (was `tool_environment`) | D13 | 7 |
| `feeds.py` (248) | **KEPT** | `trading`: `news_feed_read` | 02 §6.2 | 4 |
| `incoming_call.py` (151) | **REPLACED** | `call_user`, `end_call` | D16 | 8 |
| `knowledge.py` (148) | **DELETED** | memory documents (`remember`, `recall_memory`) | D7 | 9 |
| `loader.py` (65) | **REPLACED** | `lonora_agent.tools` registry loader | D13 | 7 |
| `market.py` (181) | **KEPT** | `trading`: `market_symbols`, `market_instrument(s)`, `market_quote`, `market_candles` | D17 | 4 |
| `market_analysis.py` (415) | **SIMPLIFIED** | `trading`: `market_snapshot`, `market_sessions`, `economic_calendar_read`; `market_candles_to_workspace` (L361–L420) → `write_file` path | 02 §6.2 | 4, 7 |
| `market_binding.py` (266) | **DELETED** | — (agent ↔ symbol binding is delegation scope; agents choose symbols per call) | D5, D11 (`trading_symbol` column dropped) | 9 |
| `market_watch.py` (344) | **MERGED** | `schedule_create`/`schedule_update`/`schedule_cancel`/`schedule_list` with `watch.kind="market"` | D10, D17 | 6 |
| `mcp.py` (519) | **REPLACED** | `add_mcp_server`, `remove_mcp_server`, `connect_app`, `mcp__{slug}__{tool}` | D13 | 7 |
| `memory.py` (479) | **REPLACED** | `remember`, `recall_memory`, `reflect_memory`, `save_memory`, `forget_memory`, `delete_shared_memory` | D7 | 5 |
| `message.py` (85) | **REPLACED** | `message_agent` (was `peer_send`) | D11 | 6 |
| `models.py` (329) | **DELETED** | — (`model_request`, `model_list`); the model is shown read-only in the app (11) | D8; OWNER DECISION (2026-12-04) OD-1: the company manages models centrally, no picker | 9 |
| `opportunity.py` (184) | **DELETED** | theses become memory documents (`10 §13.4`) | 02#2 resolved as DROP; 02 §6.2 deletes `market_opportunity_*` | 4 (stop writing), 9 |
| `owner_actions.py` (134) | **REPLACED** | `ask_user` ask blocks, `message_user`, `request_secret` | D14; GenUI complete removal (§9.16) | 8 |
| `performance.py` (48) | **KEPT** | `trading`: performance read inside `account_history` (10) | D17 | 4 |
| `position_sizing.py` (34) | **KEPT** | `trading`: `market_position_size` | P-4 | 4 |
| `profile_taint.py` (72), `provenance.py` (96) | **DELETED** | automated-message label + approval checker (05) | D4 | 9 |
| `registry.py` (593) | **REPLACED** | `lonora_agent/tools` registry; `tool_environment`/`tool_call` → `find_tool`/`use_tool` | D13 | 7 |
| `relationships.py` (121) | **KEPT** | `trading`: `market_relationship_record`, `market_relationship_read` (`10`, open point 10#9) — **12#12** | D17 | 4 |
| `resolve.py` (190) | **SIMPLIFIED** | keep account and symbol resolution used by trading tools; delete agent/watch/routine/task name resolution | D17; Rakazo tools take ids | 4, 9 |
| `routine.py` (163) | **REPLACED** | `schedule_*`, `create_child_routine` | D10 | 6 |
| `runtime_control.py` (215) | **REPLACED** | `board_tickets`, `ticket_*`; `wait_for_input` → `ask_user`; `group_silence` → `update_group`; `runtime_status` deleted | D10, D11, D14 | 6, 8 |
| `schema.py` (76) | **REPLACED** | `engine/tools.py` `validate_tool_arguments()` | D1 | 2 |
| `scratchpad.py` (49) | **REPLACED** | `scratchpad_add/update/complete/remove/list` | D10 | 6 |
| `search.py` (349) | **REPLACED** | `web_search`, `web_fetch` (Rakazo `web-ssrf.ts` limits) | D12 | 7 |
| `secrets.py` (140) | **REPLACED** | `request_secret`/`secret_request`, `list_secrets`, `forget_secret`, `generate_secret` | D13, P-9 | 7 |
| `session_search.py` (61) | **REPLACED** | `search_history`, `read_history` | D7 | 5 |
| `skill_access.py` (44), `skills.py` (250) | **REPLACED** | `skill_create`, `skill_read`, `skill_update`, `skill_delete` | D7 | 5 |
| `source_trust.py` (103) | **DELETED** | — (`ln_trusted_sources` dropped) | 02 §4.4 | 9 |
| `subagent.py` (55) | **REPLACED** | `run_subagent` | D11 | 6 |
| `supervision.py` (579) | **DELETED** | `archive_agent` only | D11 | 9 |
| `symbols.py` (321) | **KEPT** | `trading`: `market_symbols` | D17 | 4 |
| `tasks.py` (166) | **DELETED** | routines + tickets | D10 | 9 |
| `telegram.py` (95), `telegram_channels.py` (119) | **DELETED** | — | messaging channels not ported (§13) — **12#3** | 9 |
| `terminal.py` (301) | **REPLACED** | `shell` on the agent computer | D12 | 7 |
| `tool_discovery.py` (105) | **REPLACED** | `find_tool` | D13 | 7 |
| `tool_results.py` (110) | **REPLACED** | `runtime/tool_results.py` (`read_tool_result`) | D1 | 2 |
| `trade.py` (1157) | **SIMPLIFIED** | `trading`: `trade_execute`, `trade_close_positions`, `trade_record_history`, `trade_record_read`; delete `positions_manage_all`, `trade_approval_withdraw`, `trading_mode_ask` and grant/mandate checks | D4, D5, 02 §6.2 | 4 |
| `trading_decision.py` (298) | **DELETED** | — | 02#2 resolved as DROP (`10 §13.4`); 02 §6.2 deletes `market_decision_*` | 9 |
| `usage.py` (69) | **DELETED** | balance and usage shown by `GET /api/billing`, `GET /api/usage` (07), not a tool | D8 | 9 |
| `workspace_export.py` (150) | **REPLACED** | `attach_file` from the computer | D12 | 7 |

Rakazo built-in tools that Lonora gains and that have no Lonora predecessor file: `request_takeover`, `feedback`, `update_preferences`, `update_agent`, `handoff_to_agent`, `render_plot`, `post_to_group`, `open_path`, `computer_act`, `computer_observe`, `launch_app` (02 §6.2). They are the only tool additions allowed besides the `trading` connector (§2).

---

## 6. `lonora_db` repository modules

`packages/db/src/lonora_db/`. "Target" names are `02 §4` tables or `lonora_agent` modules.

| Module | Verdict | Replacement | Reason | Phase | Data |
|---|---|---|---|---|---|
| `client.py`, `schema.py` | **KEPT** (schema expanded) | `02 §4` | — | 1 | expand |
| `runs.py` | **REPLACED** v1-live | `lonora_agent/runs/{service,claim,recovery}.py` | D2 | 3 | `ln_runs` expand |
| `messages.py` | **SIMPLIFIED** | message insert with `client_nonce`, `blocks`, `tool_history`; admission (`admit_runs`, `admit_agent`) → `runs/service.py` | D2, D14 | 3, 8 | expand |
| `events.py`, `streaming.py` | **REPLACED** | event append with per-thread `seq` + NOTIFY | D14 | 3, 8 | `ln_events.seq` backfill |
| `steering.py` | **REPLACED** | `runs/steering.py` | D2 | 3 | columns |
| `cancellation.py` | **REPLACED** | stop path in `runs/service.py` | D2 | 3 | no |
| `run_retry.py` | **REPLACED** | `retry_of_run_id` (Rakazo `thread-retry.ts`) | D2 | 3 | no |
| `threads.py` | **SIMPLIFIED** | threads with `kind`, compaction columns | D2, D14 | 1, 3 | `purpose` → `kind` |
| `thread_prefs.py`, `reactions.py` | **KEPT** | — | 02 §4.2 | — | no |
| `inbox.py` | **REPLACED** | thread list + `ln_thread_reads` | D14 | 8 | no |
| `chat_lists.py`, `agent_delivery.py` | **DELETED** | groups + notification preferences | 02 §4.2 | 9 | deferred drop |
| `agents.py`, `agent_directory.py` | **SIMPLIFIED** | agents with `space_id`, `archived_at`; no role/template/parent | D11 | 1, 9 | column drops deferred |
| `agent_creation.py` | **SIMPLIFIED** | `create_agent` | D11 | 6 | no |
| `agent_state.py` | **SIMPLIFIED** | agent settings JSON | D11 | 6 | no |
| `agent_binding.py` | **DELETED** | — | D5 (no agent↔account authority binding) | 9 | deferred drop of binding columns |
| `agent_permissions.py`, `account_authority.py`, `authority_lock.py`, `trading_mode.py`, `trade_approvals.py`, `activation_review.py`, `activation_acknowledgment.py` | **DELETED** | `approvals/` (rules, checker, effects, cards) + `ln_trading_limits` | D4, D5, D6 | 4 (stop use), 9 (delete) | **no transfer** (D5); one-time card for Full-mode owners; `require_approval` rule for migrated owners |
| `supervision.py`, `lead.py`, `pauses.py` | **DELETED** | `archive_agent`; routine `enabled` | D11 | 9 | paused → `archived_at` |
| `management_task.py`, `tasks.py`, `task_wait.py`, `task_wait_settlement.py`, `task_recovery.py` | **DELETED** | routines + tickets | D10 | 9 | open tasks → tickets + memory entry (08) |
| `agent_goals.py` | **DELETED** | — | D10 | 9 | goal text → memory document (06) |
| `agent_models.py`, `model_credentials.py`, `provider_accounts.py`, `provider_usage.py`, `provider_holds.py` | **DELETED** | `lonora_agent.models` + `ln_billing_config` (offerings delivered by `billing_sync`) | D8 | 9 | credentials discarded (07) |
| `usage.py` | **REPLACED** | `ln_usage_records`, `ln_credit_accounts`, `ln_credit_entries`, `ln_subscription`, `ln_billing_config` (07) | D8; OWNER DECISION (2026-12-04) commercial model | 5 | yes (07) |
| `memory.py`, `memory_revisions.py`, `owner_profile.py`, `owner_signals.py`, `owner_knowledge.py`, `knowledge.py` | **REPLACED** | `ln_memory_documents`, `ln_memory_document_revisions` | D7 | 5 | yes → 06 §Migration |
| `search.py` | **REPLACED** | `search_history` over messages | D7 | 5 | no |
| `skills.py`, `skill_controls.py` | **REPLACED** | `ln_agent_skills` | D7 | 5 | yes (06) |
| `scratchpad.py` | **REPLACED** | `ln_scratchpad_items` | D10 | 6 | yes (08) |
| `boards.py`, `tickets.py` | **REPLACED** | `ln_boards`, `ln_tickets`, `ln_ticket_comments` tables | D10 | 6 | yes (08) |
| `routines.py` | **SIMPLIFIED** | `ln_routines` new columns | D10 | 6 | yes (08) |
| `market_watches.py` | **MERGED** | `ln_routines` (`kind='watch'`) | D10 | 6 | yes (08, 10) |
| `groups.py` | **REPLACED** | `ln_chat_groups`, `ln_chat_group_members` | D11 | 6 | yes (08) |
| `peer_messages.py`, `collaboration.py` | **DELETED** | `message_agent`, `run_subagent` | D11 | 9 | **12#7** |
| `personal_agent.py` | **MERGED** | an ordinary agent row of the user's personal space | D11 (no lead agent) | 9 | no |
| `agent_on_its_own.py` | **DELETED** | — | D5 (presentation of delegation) | 9 | no |
| `owner.py`, `owner_words.py` | **REPLACED** / **DELETED** | `ln_users`, `ln_spaces` (D9); owner-words checks deleted | D9, D14 | 1, 9 | owners → users |
| `conversation_locale.py` | **SIMPLIFIED** | `ln_users.locale` | D9 | 1 | locale copied |
| `owner_actions.py`, `secret_cards.py`, `genui_slots.py`, `genui_submit.py`, `rich_response.py` | **DELETED** | ask blocks, `secret_request` | D14; GenUI complete removal (§9.16) | 9 | pending cards withdrawn at quiescence (00 §6); history per 11 §3.6 |
| `attention.py`, `system_alerts.py` | **DELETED** / **REPLACED** | push kinds; broker-event trigger (D17) | D14, D17 | 8 | no |
| `app_opens.py` | **DELETED** | `ln_thread_reads` | 02 §4.6 | 9 | no |
| `push_devices.py` | **SIMPLIFIED** | FCM registration (`provider='fcm'`) | D15 | 8 | `owner_id` → `user_id` |
| `secrets.py` | **SIMPLIFIED** | AES-256-GCM, AAD = row id, scope space/agent | D13 | 7 | re-encrypt (09) |
| `integrations.py` | **REPLACED** | `ln_connections`, `ln_mcp_servers` | D13 | 7 | yes (09) |
| `trusted_sources.py` | **DELETED** | — | 02 §4.4 | 9 | deferred drop |
| `cli_tokens.py`, `workspace_given.py`, `workspace_processes.py`, `workspace_running.py`, `workspace_wakes.py` | **DELETED** | `ln_computers`, `ln_computer_execution_leases` | D12 | 9 | none |
| `artifacts.py`, `generated_artifacts.py`, `artifact_repair.py` | **REPLACED** | `ln_artifacts` table | D12 | 7 | yes (09) |
| `voice.py`, `voice_notes.py`, `voice_provenance.py`, `call_log.py` | **REPLACED** | `lonora_agent.voice` (STT on send, TTS reply) | D16 | 8 | none — **12#8** |
| `telegram_pairing.py` | **DELETED** | — | messaging channels not ported | 9 | deferred drop |
| `gateways.py` | **CHANGE** | `ln_workers` | 02 §4.3 | 3 | rename |
| `item_failures.py` | **KEPT** | — | maintenance backoff | — | no |
| `operational_state.py` | **SIMPLIFIED** | unresolved financial operations as `trading` turn data (10) — **12#10** | P-3 | 4 | no |
| `obligations.py` | **SIMPLIFIED** | money history survives deletes; authority parts removed | P-8 | 4 | no |
| `trading_journal.py`, `execution_receipts.py`, `transactions.py`, `broker_sessions.py`, `broker_relay.py`, `trading_accounts.py`, `trading_readiness.py`, `economic_calendar.py`, `market_snapshots.py`, `cloud_charts.py` | **KEPT** | — | P-1–P-8 | — | `space_id` only |
| `trading_opportunities.py`, `trading_decisions.py` | **DELETED** | memory documents | 02#2 resolved as DROP (`10 §13.4`) | 9 | yes: rows exported into memory documents (`10 §13.4`) |
| `tool_usage.py` | **DELETED** | `ln_external_effects` + `ln_usage_records` | D4, D8 | 9 | **12#6** |

### 6.1 Tables (`packages/db/src/lonora_db/schema.py`)

Line = `class …Row` line in `schema.py`. Verdicts follow `02 §4`; rows not named in `02` carry an unresolved id.

| L | Table | Verdict | Target | Phase | Data migration |
|---|---|---|---|---|---|
| 31 | `ln_owners` | **DROP** (deferred) | `ln_users` + `ln_spaces` + `ln_space_members` | 1, 9 | yes: first user + personal space (02 §4.1) |
| 41 | `ln_owner_identities` | **CHANGE** | `ln_user_identities` | 1, 9 | rename add→backfill→switch→drop |
| 57 | `ln_sessions` | **CHANGE** | `user_id` | 1 | backfill |
| 66 | `ln_push_devices` | **CHANGE** | `user_id`, `provider='fcm'` | 1, 8 | backfill |
| 90 | `ln_device_credentials` | **KEEP** (sign-in passkeys only) | — | — | no |
| 104 | `ln_device_challenges` | **KEEP** (sign-in only; trade challenges deleted) | — | 4 | no |
| 121 | `ln_super_bot_requests` | **DROP** | — | 9 | no |
| 164 | `ln_account_authorities` | **DROP** | — | 9 | no (D5) |
| 201 | `ln_agents` | **CHANGE** | columns per 02 §4.2 | 1, 9 | `paused` → `archived_at` |
| 267 | `ln_threads` | **CHANGE** | per 02 §4.2 | 1 | `purpose` → `kind`; summaries → compaction columns |
| 290 | `ln_messages` | **CHANGE** | `blocks`, `tool_history`, … | 1, 8 | backfill per 11 §3.6 (`rich_content` not converted, its `content` fallback kept as a text block); `rich_content`, `ui_submit`, `ui_state`, `origin` deferred drop |
| 325 | `ln_message_reactions` | **KEEP** | — | — | no |
| 340 | `ln_thread_prefs` | **KEEP** | — | — | no |
| 371 | `ln_chat_lists` | **DROP** | groups | 9 | no |
| 386 | `ln_agent_delivery_rules` | **DROP** | notification preferences | 9 | no |
| 411 | `ln_chat_list_members` | **DROP** | — | 9 | no |
| 421 | `ln_runs` | **CHANGE** | per 02 §4.3 | 1 | `input_seq` → `source_message_id` |
| 452 | `ln_steering` | **CHANGE** | claimed columns | 1 | no |
| 461 | `ln_events` | **CHANGE** | `seq`, `space_id`, `transient` | 1 | `seq` backfill per thread |
| 489 | `ln_agent_tool_usage` | **DROP** (default) | — | 9 | **12#6** |
| 504 | `ln_memory` | **DROP** | `ln_memory_documents` | 5, 9 | yes (06) |
| 514 | `ln_owner_profile` | **DROP** | shared memory document | 5, 9 | yes (06) |
| 537 | `ln_owner_signals` | **DROP** | — | 9 | yes if text worth keeping (06) |
| 558 | `ln_memory_revisions` | **DROP** | `ln_memory_document_revisions` | 9 | no (history not carried) |
| 595 | `ln_routines` | **CHANGE** | per 02 §4.6 | 1, 6 | yes |
| 616 | `ln_settings` | **CHANGE** | `ln_space_settings`, `ln_user_settings` | 1 | yes |
| 623 | `ln_app_opens` | **DROP** | `ln_thread_reads` | 9 | no |
| 635 | `ln_morning_briefs` | **DROP** | — | 9 | no |
| 659 | `ln_attention` | **DROP** | — | 9 | no |
| 688 | `ln_secrets` | **CHANGE** | AES-256-GCM | 7 | re-encrypt |
| 704 | `ln_agent_cli_tokens` | **DROP** | — | 9 | no |
| 721 | `ln_gateways` | **CHANGE** | `ln_workers` | 3 | rename |
| 730 | `ln_item_failures` | **KEEP** | — | — | no |
| 746 | `ln_effect_receipts` | **KEEP** (maintenance idempotency only) | tools use `ln_external_effects` | 4 | no |
| 753 | `ln_analytical_workspaces` | **DROP** | — | 9 | no |
| 769 | `ln_skill_package_files` | **DROP** | `ln_agent_skills` | 5, 9 | yes (06) |
| 782 | `ln_workspace_running` | **DROP** | `ln_computers` | 9 | no |
| 794 | `ln_workspace_stops` | **DROP** | — | 9 | no |
| 817 | `ln_workspace_processes` | **DROP** | — | 9 | no |
| 849 | `ln_workspace_given` | **DROP** | — | 9 | no |
| 864 | `ResourceRow` (abstract base) | **SIMPLIFIED** | resources promoted to tables per 02 | 1–7 | — |
| 879 | `ln_trading_journal` | **KEEP** | — | — | `space_id` (P-1) |
| 903 | `ln_execution_receipts` | **KEEP** | — | — | `space_id` |
| 927 | `ln_scratchpad` | **CHANGE** | `ln_scratchpad_items` | 6 | yes |
| 931 | `ln_skills` | **CHANGE** | `ln_agent_skills` | 5 | yes |
| 935 | `ln_skill_versions` | **DROP** | `ln_agent_skills` | 5, 9 | latest version only (06) |
| 953 | `ln_agent_goals` | **DROP** | — | 9 | text → memory (06) |
| 959 | `ln_knowledge_links` | **DROP** | memory documents | 9 | yes (06) |
| 965 | `ln_groups` | **CHANGE** | `ln_chat_groups` | 6 | yes |
| 969 | `ln_peer_messages` | **DROP** (default) | — | 9 | **12#7** |
| 973 | `ln_collaboration_sessions` | **DROP** (default) | — | 9 | **12#7** |
| 977 | `ln_artifacts` | **CHANGE** | `ln_artifacts` table | 7 | yes |
| 981 | `ln_boards` | **CHANGE** | table | 6 | yes |
| 985 | `ln_tickets` | **CHANGE** | `ln_tickets` + `ln_ticket_comments` | 6 | yes; tasks not migrated as tasks |
| 989 | `ln_usage` | **CHANGE** | `ln_usage_records` | 5 | yes |
| 994 | `ln_voice` | **DROP** (default) | — | 9 | **12#8** |
| 998 | `ln_broker_sessions` | **KEEP** | — | — | `space_id` |
| 1002 | `ln_market_watches` | **MERGE** | `ln_routines` | 6 | yes |
| 1006 | `ln_market_wake_receipts` | **MERGE** | routine `wake_nonce` / effect receipts | 6 | no |
| 1010 | `ln_cloud_charts` | **KEEP** | — | — | `space_id` |
| 1014 | `ln_trading_accounts` | **KEEP** (resource) | promotion per 10 | — | `space_id` |
| 1018 | `ln_economic_calendar` | **KEEP** | — | — | no |
| 1022 | `ln_mcp_connections` | **CHANGE** | `ln_mcp_servers`, `ln_agent_mcp_servers`, `ln_mcp_oauth_sessions` | 7 | yes |
| 1026 | `ln_integrations` | **CHANGE** | `ln_connections` | 7 | yes |
| 1030 | `ln_semantic_memory` | **DROP** | memory documents | 9 | yes (06) |
| 1034 | `ln_market_snapshots` | **KEEP** | — | — | no |
| 1055 | `ln_broker_relay` | **KEEP** | — | — | `space_id` |
| 1083 | `ln_broker_deals` | **KEEP** | — | — | `space_id` |
| 1102 | `ln_closed_trade_cursors` | **KEEP** | — | — | `space_id` |
| 1116 | `ln_closed_trades` | **KEEP** | — | — | `space_id` |
| 1163 | `ln_trade_approvals` | **DROP** | ask blocks + `ln_external_effects` | 9 | none; pending ones withdrawn at quiescence |
| 1200 | `ln_trading_opportunities` | **DROP** (02#2 resolved, `10 §13.4`) | memory documents | 4 (stop writing), 9 | yes: export to memory documents (`10 §13.4`) |
| 1226 | `ln_owner_actions` | **DROP** | ask blocks | 9 | none; pending withdrawn |
| 1284 | `ln_supervision_holds` | **DROP** | — | 9 | none |
| 1338 | `ln_trusted_sources` | **DROP** | — | 9 | none |

New tables (all from `02 §4`, Phase 1): `ln_users`, `ln_spaces`, `ln_space_members`, `ln_user_identities`, `ln_agent_instruction_versions`, `ln_chat_groups`, `ln_chat_group_members`, `ln_thread_reads`, `ln_pruned_message_nonces`, `ln_attempts`, `ln_external_effects`, `ln_workers`, `ln_action_approval_rules`, `ln_action_auto_review_prefs`, `ln_trading_limits`, `ln_memory_documents`, `ln_memory_document_revisions`, `ln_agent_skills`, `ln_scratchpad_items`, `ln_ticket_comments`, `ln_space_settings`, `ln_user_settings`, `ln_credit_accounts` (one row, `id='customer'`), `ln_credit_entries`, `ln_usage_records`, `ln_subscription`, `ln_billing_config`, `ln_mcp_servers`, `ln_agent_mcp_servers`, `ln_mcp_oauth_sessions`, `ln_connections`, `ln_computers`, `ln_computer_execution_leases`, `ln_agent_homes`, and the Pages tables `ln_pages`, `ln_page_versions`, `ln_page_images`, `ln_page_grants`, `ln_page_reader_states`, `ln_page_apps`, `ln_page_comments`, `ln_page_revision_requests` (09 §9). OWNER DECISION (2026-12-04): `ln_credit_lots`, `ln_billing_accounts` and a Stripe `ln_payments` table are not built; payments live on the Lonora Cloud site (§9.17). No other table may be added (§2).

### 6.2 Migrations

`packages/db/migrations/versions/` holds 107 files (`0001_foundation` … `0202_owner_identities`; prefixes `0040`, `0130`, `0201` each appear twice). Existing migrations are **KEPT** unchanged (they are history). New migrations start after the highest existing number and follow `00 §3` rule 7. The migrations that built delegation (`0016`, `0017`, `0020`, `0029`, `0030`, both `0040`, `0041`, `0060`, `0061`, `0127`, `0128`, `0129`, `0172`) are not edited; their tables and columns are removed by new deferred-drop migrations in Phase 9. The duplicate prefixes are left as they are; new files must not reuse any existing prefix.

---

## 7. Gateway maintenance steps

`packages/gateway/src/lonora_gateway/service.py` L47–L102 declares **36** `StepSpec` entries (interval s / timeout s); `iterations()` (L461 ff.) maps each to its handler. A 37th liveness record is registered at runtime for the poll loop (`service.py` L161, `StepSpec(name, self.poll_seconds, 0)`); that is the run lane, not a maintenance step, and it is **REPLACED** by the lane scan (`runs/recovery.py`, 5 s) plus `LISTEN runs_ready` (D2).

The Gateway process itself is **REPLACED** by the Worker built around `lonora_agent.runs` (02 §2). Steps marked KEPT move into the Worker's maintenance loop unchanged (same handler, same interval unless stated) and keep `ln_item_failures` backoff and `ln_effect_receipts` idempotency.

| # | Step (interval/timeout) | Handler | Verdict | Replacement | Reason | Phase |
|---|---|---|---|---|---|---|
| 1 | `heartbeat` 10/30 | `self.heartbeat` | **KEPT** (moved) | Worker heartbeat on `ln_workers` + liveness file | D2 reconciler leadership | 3 |
| 2 | `owners` 10/60 | `self.owners` (builds per-owner `OwnerServices`) | **SIMPLIFIED** | per-space broker service cache in the Worker | D9 | 3 |
| 3 | `routines` 5/120 | `dispatch_routines` | **REPLACED** | routine wake via `next_wake_at` + lane scan (08) | D10 | 6 |
| 4 | `task_retries` 10/120 | `retry_due_tasks` | **DELETED** | — | D10 | 9 |
| 5 | `management_tasks` 60/120 | `reconcile_management_tasks` | **DELETED** | — | D10 | 9 |
| 6 | `kept_messages` 5/120 | `answer_resumed_kept_messages` | **DELETED** | steering + run supersede (D2) | D2 | 9 |
| 7 | `activation_reviews` 10/120 | `dispatch_activation_reviews` | **DELETED** | — | D4 | 4 |
| 8 | `task_waits` 5/120 | `resume_ready_waits` | **DELETED** | — | D10 | 9 |
| 9 | `outcomes` 10/120 | `return_pending_outcomes` | **REPLACED** | `run_subagent` result return in `runs/executor.py` | D11 | 6 |
| 10 | `reconcile` 10/300 | `reconcile_ambiguous` | **KEPT** | — | P-3 | — |
| 11 | `verifications` 10/300 | `recheck_verifications` | **KEPT** | — | P-4 | — |
| 12 | `account_recovery` 10/300 | `maintenance_account_recovery` | **KEPT** | — | P-3 | — |
| 13 | `broker_relay` 0.2/60 | `BrokerRelay.iteration` | **KEPT** | — | P-7 (order path through the door) | — |
| 14 | `instrument_currencies` 30/120 | `self.instrument_currencies` | **KEPT** | — | P-4 (sizing needs currencies) | — |
| 15 | `calendar` 600/120 | `self.calendar` | **KEPT** | — | D17 (`economic_calendar_read`) | — |
| 16 | `telegram_channels` 30/60 | `self.telegram_channels` | **DELETED** | — | messaging channels not ported — **12#3** | 9 |
| 17 | `broker_provisioning` 10/900 | `self.broker_provisioning` | **KEPT** | — | D17 | — |
| 18 | `closed_trades` 30/300 | `self.closed_trades` | **KEPT** | — | P-8 | — |
| 19 | `close_wakes` 10/120 | `self.close_wakes` | **REPLACED** | `broker_event` run trigger, framed as untrusted data, no mandated self-review | D17 | 6 |
| 20 | `opportunities` 10/120 | `self.opportunities` | **DELETED** | — | 02#2 resolved as DROP (`10 §13.4`) | 9 |
| 21 | `market` 2/120 | `self.market` | **KEPT** | quote/candle streaming for the `trading` connector | D17 | — |
| 22 | `history` 10/600 | `maintain_history` | **REPLACED** | background history compaction job (`runtime/compaction.py`) + history retention | D7 | 5 |
| 23 | `charts` 2/120 | `chart_runtime_tick` | **KEPT** | — | D17 | — |
| 24 | `watches` 2/120 | `self.watches` | **MERGED** | routine watch tick for `watch.kind="market"` (08, 10) | D10 | 6 |
| 25 | `approval_drift` 2/120 | `self.approval_drift` | **DELETED** | — | D4 (no drift/renew) | 4 |
| 26 | `voice` 0.5/60 | `self.voice` | **DELETED** | turn-based voice in the send path | D16 | 8 |
| 27 | `voice_notes` 1/300 | `self.voice_notes` | **REPLACED** | STT on send (11) | D16 | 8 |
| 28 | `channels` 2/120 | `dispatch_channels` (integration outbound) | **DELETED** | `NOTIFY {cursor}` after commit + FCM | D14; messaging channels not ported | 8 |
| 29 | `attention` 2/120 | `attention_tick` | **DELETED** | push kinds | D14 | 8 |
| 30 | `push` 2/120 | `self.push` | **REPLACED** | `lonora_agent.notifications` (FCM; completion/failure/help/takeover, plus incoming_call and billing) | D15 | 8 |
| 31 | `incoming` 2/60 | `self.incoming` | **DELETED** | `call_user` | D16 | 8 |
| 32 | `thread_prefs` 2/60 | `thread_prefs_tick` (`publish_committed` + `apply_message_events`) | **DELETED** (default) | post-commit NOTIFY; `ln_thread_reads` | D14 — **12#5** | 8 |
| 33 | `workspace` 10/60 | `self.workspace` | **REPLACED** | computer lifecycle (idle stop, 09) | D12 | 7 |
| 34 | `workspace_stops` 2/60 | `self.workspace_stops` | **REPLACED** | computer idle job | D12 | 7 |
| 35 | `morning_brief` 30/120 | `self.morning_brief` | **DELETED** | — | D10 | 9 |
| 36 | `watchdog` 30/120 | `Watchdog.tick` | **REPLACED** | reconciler (30 s, leader) + stuck work 4 h/24 h | D2, D10 | 3 |

The Gateway constructor default `maximum_rounds=24` (`service.py` L113, passed to `AgentRuntime` at L153) and the API setting `maximum_tool_rounds` (`apps/api/src/lonora_api/env.py` L89) are **DELETED** with the old loop (D1: no round cap).

---

## 8. API (`apps/api/src/lonora_api`)

### 8.1 Route modules (`routes/`)

Every route that the shipped APK calls is **compat** until the compatibility file allows removal (`00 §6.4`). "v2 surface" is the thread/run/event API from `02 §7` and `11`.

| Route module | Verdict | Replacement | Reason | Phase |
|---|---|---|---|---|
| `__init__.py` | KEPT | router registration | — | — |
| `auth.py` | **SIMPLIFIED** | users + sessions | D9 | 1 |
| `device_authority.py` | **SIMPLIFIED** | sign-in passkeys only; trade challenges deleted | D4 | 4 |
| `device_connector.py` | **DELETED** | — | user computer not ported (§13) | 9 |
| `onboarding.py` | **SIMPLIFIED** | first user + personal space | D9 | 1 |
| `threads.py`, `messages.py`, `events.py`, `runs.py`, `cancellation.py` | **REPLACED** (compat) | v2 surface: send with `client_nonce`, answer, stop, retry, `GET events?after=` | D2, D14 | 3, 8 |
| `search.py` | **SIMPLIFIED** | message search | D7 | 8 |
| `agents.py`, `agent_state.py` | **SIMPLIFIED** | agents CRUD, `archived_at`, instruction versions | D11, D7 | 6 |
| `agent_permissions.py`, `account_authority.py` | **DELETED** | approval rules + space approval mode (05) | D4, D5 | 4 |
| `agent_models.py`, `model_router.py`, `providers.py`, `chatgpt_sign_in.py`, `connection_tests.py` | **DELETED** | — (models, providers and keys are managed in the Lonora Cloud admin panel and arrive by `billing_sync`, 07) | D8; OWNER DECISION (2026-12-04) OD-1, OD-4 | 5 |
| `usage.py` | **REPLACED** | `GET /api/billing`, `POST /api/billing/payments` (owner only, forwards `payment_submit` to the site), `POST /api/billing/refresh`, `GET /api/usage`, `GET /api/usage/export.csv` (07) | D8; OWNER DECISION (2026-12-04) commercial model | 5 |
| `agent_secrets.py`, `secret_cards.py` | **REPLACED** | `secret_request` answer endpoint + secrets list | D13 | 7 |
| `agent_skills.py` | **REPLACED** | skills over `ln_agent_skills` | D7 | 5 |
| `memory.py`, `knowledge.py` | **REPLACED** / **DELETED** | memory documents endpoints / — | D7 | 5 |
| `agent_goals.py`, `tasks.py`, `attention.py`, `app_opens.py`, `opportunities.py`, `trading_decisions.py`, `trusted_sources.py` | **DELETED** | — | D10, D14, 02#2, 02 §4.4 | 9 |
| `agent_delivery.py`, `chat_lists.py` | **DELETED** | groups + notification preferences | 02 §4.2 | 9 |
| `owner_actions.py` | **REPLACED** | ask answer (`threads.answer`) | D14; GenUI complete removal (§9.16) | 8 |
| `capabilities.py` | **DELETED** | — | D13 | 9 |
| `groups.py`, `peer_messages.py`, `collaboration.py` | **REPLACED** / **DELETED** / **DELETED** | chat groups / — / — | D11 | 6 |
| `routines.py`, `watches.py` | **REPLACED** / **MERGED** | routines (incl. market watches) | D10 | 6 |
| `scratchpad.py`, `boards.py`, `tickets.py` | **REPLACED** | tables per 02 §4.6 | D10 | 6 |
| `artifacts.py` | **REPLACED** | artifacts table, file download | D12 | 7 |
| `workspace_running.py` | **REPLACED** | computer status / takeover | D12 | 7 |
| `integrations.py`, `mcp.py` | **REPLACED** | connections, MCP servers, MCP OAuth callback | D13 | 7 |
| `telegram_account.py` | **DELETED** | — | messaging channels not ported | 9 |
| `webhook.py` | **SIMPLIFIED** | routine webhook trigger | D10 | 6 |
| `push_devices.py` | **SIMPLIFIED** | FCM registration | D15 | 8 |
| `voice.py`, `incoming_calls.py` | **REPLACED** / **DELETED** | turn-based voice upload + TTS / — | D16 | 8 |
| `trading.py` (incl. `/trading/execute` owner orders), `market.py`, `charts.py`, `performance.py` | **KEPT** | — (owner-placed orders still pass `ExecutionService.execute`; the owner manual position close that stays allowed during a billing hold is specified in 10) | P-1, D17 | 4 |
| (new) `pages.py` | **NEW** (port) | Pages API ported from `rakazo:apps/api/src/content/pages.ts` and its siblings (09 §9) | OWNER DECISION (2026-12-04) OD-5 | 8 |

### 8.2 Other API modules

| Module | Verdict | Replacement | Reason | Phase |
|---|---|---|---|---|
| `app.py`, `server.py`, `runtime.py`, `env.py` | **KEPT** (`maximum_tool_rounds` removed; `LONORA_ENGINE` added, then removed 2026-12-09 by the 00 §6 owner decision) | — | D1, 00 §6 | 2, 3 |
| `errors.py`, `health.py`, `http_body.py`, `middleware/{auth,rate_limit,request_id}.py`, `device_metadata.py`, `pdf_layers.py`, `sign_in_ways.py` | **KEPT** | — | — | — |
| `chart_renderer.py` | **KEPT** | — | D17 | — |
| `websocket/events.py` | **SIMPLIFIED** | `{cursor}` frames only (Rakazo semantics) | D14 | 8 |
| `websocket/market.py` | **KEPT** | live quotes | D17 | — |
| `websocket/voice.py` | **DELETED** | turn-based voice over HTTP | D16 | 8 |
| `cli/app.py` (Unix socket) | **DELETED** (default) | — | 02#1 | 7 |

### 8.3 `apps/worker`

`main.py`, `health.py`, `signals.py`, `process_identity.py` **KEPT**; `runtime.py` **REPLACED** (rebuilt around `lonora_agent.runs`, lane scan, reconciler, kept maintenance steps from §7). Phase 3.

---

## 9. Other packages, module by module

### 9.1 `lonora_contracts` (Python, 70 modules)

| Modules | Verdict | Replacement | Reason |
|---|---|---|---|
| `account`, `broker`, `broker_activity`, `chart`, `domain`, `execution_quality`, `instrument_names`, `market`, `market_health`, `market_intelligence`, `position_sizing`, `trading`, `history`, `ids`, `languages`, `attachments`, `reactions`, `thread_prefs`, `auth`, `push`, `rpc`, `search`, `devices` | **KEPT** | — | P-1–P-8, D17, D15 |
| `runs`, `events` | **REPLACED** | `RuntimeEvent`, client `{cursor}` event (02 §5) | D2, D14 |
| `genui`, `genui_expr`, `genui_functions`, `genui_icons`, `genui_intents`, `visual_response`, `visual_values` | **DELETED** | `lonora_contracts.blocks` | GenUI complete removal (§9.16) |
| `owner_actions`, `input_request`, `owner_text`, `app_opens`, `attention` | **REPLACED** / **DELETED** | ask blocks / — | D14 |
| `account_authority`, `agent_permissions`, `agent_scope`, `supervision` | **DELETED** | approval rule contracts (05) | D4, D11 |
| `agent_goals`, `tasks`, `opportunity`, `trading_decision` | **DELETED** | — | D10, 02#2 |
| `model_backups`, `model_catalog`, `model_context`, `model_routing`, `usage` | **DELETED** / **REPLACED** | billing, usage and billing-config contracts (07) | D8 |
| `agent_avatar`, `agent_creation`, `agent_delivery`, `agent_state`, `agent_secrets`, `collaboration`, `groups`, `chat_lists` | **SIMPLIFIED** / **DELETED** | agents, groups, secrets contracts (08, 09); `agent_delivery`, `chat_lists`, `collaboration` deleted | D11 |
| `integrations`, `mcp`, `tool_environment` | **REPLACED** | connection / MCP / tool definition contracts (09) | D13 |
| `knowledge`, `skills` | **DELETED** / **REPLACED** | skill contracts (06) | D7 |
| `incoming_calls`, `voice` | **REPLACED** | turn-based voice contracts (11) | D16 |
| `market_watch`, `routines` | **MERGED** | routine contract with `watch.kind="market"` | D10 |
| `relationships`, `trusted_sources` | **KEPT** / **DELETED** | — | 12#12, 02 §4.4 |

### 9.2 `lonora_core` (Python)

| Module | Verdict | Replacement | Reason |
|---|---|---|---|
| `run_state` | **KEPT** (8 states, same `ALLOWED`) | aligned with `rakazo:packages/core/src/runs/run-state.ts` | D2 |
| `runtime_failure`, `user_error`, `error_logging` | **KEPT** | — | — |
| `broker_endpoints`, `broker_health`, `trading_run_market`, `chart_annotations`, `chart_controller`, `chart_indicator`, `market_watch`, `cron` | **KEPT** | — (`market_watch` helpers used by the routine watch kind; `cron` used by routines) | D17, D10 |
| `model_pricing`, `model_list`, `model_routing` | **REPLACED** / **DELETED** | `lonora_agent.models` pricing; list/routing deleted | D8 |
| `agent_skill` | **REPLACED** | `lonora_agent.skills` | D7 |
| `attention` | **DELETED** | — | D14 |
| `public_reply`, `message_preview`, `message_quote`, `message_replies`, `search_fold`, `attachments`, `group_mentions` | **SIMPLIFIED** | used by blocks/notifications; GenUI parts removed | D14 |

### 9.3 `lonora_adapters`

| Path | Verdict | Replacement | Reason |
|---|---|---|---|
| `brokers/{base,metaapi,metaapi_discovery,metaapi_lifecycle,metaapi_provisioning,hosted_provisioning,normalize,relay,simulation}` | **KEPT** | — | P-1, P-3, P-7 |
| `market/{broker_market,economic_calendar,fake,news_feed}` | **KEPT** | — | D17 |
| `models/{anthropic,openai_compatible,openai_responses,openrouter,deepseek,zai,compatible_endpoint,base,fake}` | **REPLACED** | `runtime/stream/*` + one hosted provider client (07); `fake` becomes the engine test model | D1, D8 |
| `mcp/{connector,oauth,policy,transport}` | **REPLACED** | `lonora_agent/tools` MCP (Rakazo `mcp-connector.ts`, `mcp-oauth.ts`); the broker-host block in `policy.py` L392–L415 moves to the computer egress guard | D13, P-7 |
| `channels/{expo_push,telegram,telegram_account,webhook,websocket}` | **DELETED** / **REPLACED** | FCM sender (`expo_push` replaced); telegram deleted; websocket → `lonora_bus` | D14, D15 |
| `storage/{broker_secrets,secret_store}` | **KEPT** (cipher per D13) | — | P-9 |
| `voice/{realtime,stt,tts,fake}` | `realtime` **DELETED**; `stt`, `tts`, `fake` **KEPT** | turn-based voice (`lonora_agent.voice`) | D16 |

### 9.4 `lonora_adapter_kit` (DELETED after migration)

| Module | Destination |
|---|---|
| `broker`, `market` | broker/market protocols move into `lonora_trading`/`lonora_market` (KEPT behaviour) |
| `model`, `model_errors`, `context`, `context_sections`, `tokenization` | `lonora_agent/runtime/port.py` (errors `TransientModelError`, `AccountModelError`, `ModelOutputError`, `ModelError`) |
| `channel`, `voice`, `interfaces`, `registry`, `types`, `secrets` | deleted or folded into the module that still uses them |

### 9.5 `lonora_providers`, `lonora_llm_usage` (DELETED after migration)

`capabilities`, `catalog`, `chatgpt_sign_in`, `context`, `credentials`, `default_model`, `discovery`, `key_check`, `model_windows`, `registry`, `resilience`, `router`, `routing_policy` and `llm_usage/{context,models,store}`: **DELETED**. Models, providers, cost rates and margin are configured in the Lonora Cloud admin panel (OWNER DECISION (2026-12-04) OD-1, OD-4) and reach the installation as `ln_billing_config` through `billing_sync` (§9.17); Rakazo's model-runtime architecture is kept (offerings, roles, fallback, per-HTTP-attempt metering, fail-closed pricing); context window and pricing move to `lonora_agent.models`; retry/fallback moves to `runtime/stream/fallback.py` (Rakazo delays 2/8/20 s). Phase 5, removal 9. No data migration (user credentials are discarded, 07).

### 9.6 `lonora_memory` (DELETED after migration)

| Module | Destination |
|---|---|
| `markdown_memory`, `commit`, `edits` | `lonora_agent/memory` (Rakazo `MarkdownMemoryStore`) |
| `semantic`, `retrieval`, `evidence`, `profile`, `method`, `guard`, `sessions`, `conversation` | **DELETED**; content migrated into memory documents (06 §Migration) |

### 9.7 `lonora_voice` (DELETED after migration)

`realtime`, `barge_in`, `handoff`, `incoming`, `sessions`, `routing` **DELETED**; `synthesis`, `transcript`, `voice_notes`, `context` **REPLACED** by `lonora_agent/voice` (STT → normal send path with a voice system note → reply → TTS). D16, Phase 8.

### 9.8 `lonora_workspace` → `lonora_computer`

| Module | Verdict | Replacement |
|---|---|---|
| `supervisor`, `client` | **REPLACED** | `lonora_computer` Docker supervisor (Rakazo `infra/sandboxes/supervisor`) |
| `netguard`, `egress`, `dns` | **KEPT** (moved) | computer egress; broker hosts stay blocked (P-7; `egress.py` L65–L70) |
| `relay` | **KEPT** (moved) or **DELETED** | kept only if the computer needs the broker relay for read-only market data; `10` decides — **12#16** |
| `provider_programs` | **DELETED** | D8, 00 §3 rule 1 |
| `users` | **REPLACED** | one `ln_computers` row per agent (D12) |

### 9.9 `lonora_automation` (DELETED after migration)

`binding`, `delivery`, `runner`, `scheduling`, `service`, `types` → `lonora_agent/autonomy` (routines, watches, check-ins, follow-ups). D10, Phase 6.

### 9.10 `lonora_channels` (DELETED after migration)

`base`, `contracts`, `manager`, `registry`, `telegram/*`, `webhook/*`, `websocket/*`. Outbound to the app becomes `NOTIFY {cursor}` + FCM (D14, D15); Telegram is not ported (§13); inbound webhooks become routine triggers (§4.3).

### 9.11 `lonora_auth`

| Module | Verdict | Replacement |
|---|---|---|
| `identity`, `sessions`, `devices` | **SIMPLIFIED** | users, sessions, sign-in passkeys (D9) |
| `account_security` | **KEPT** | password, rate limits |
| `account_authority`, `owner_policy` | **DELETED** | approval rules (D4) |

### 9.12 `lonora_security`

| Module | Verdict | Note |
|---|---|---|
| `secrets` | **KEPT**, cipher switched to AES-256-GCM, AAD = row id | D13, P-9 |
| `public_http`, `network` | **KEPT** | SSRF guard; align limits with Rakazo `web-ssrf.ts` |
| `financial` | **KEPT** | P-1, P-7 |
| `runtime_storage` | **SIMPLIFIED** | computer homes (D12) |
| `collaboration` | **DELETED** | D11 |

### 9.13 `lonora_bus`

| Module | Verdict | Replacement |
|---|---|---|
| `events`, `durable_events`, `runtime_events` | **REPLACED** | event append + `NOTIFY events {cursor}` after commit (D14) |
| `queue` | **REPLACED** | `LISTEN runs_ready` + `run_lease` trigger (D2) |
| `outbound`, `notifications` | **REPLACED** | `lonora_agent.notifications` (FCM) |
| `attention` | **DELETED** | D14 |

### 9.14 `lonora_session`

`continuation` **DELETED** (steering + continuation prompt replace it, D2); `idempotency` **KEPT** byte-stable (P-2; `request_hash`/`broker_operation_tag` at L11–L17, `stable_id` at L7).

### 9.15 `lonora_logging`

All modules (`context`, `correlation`, `logger`, `redaction`, `serialize_error`, `sinks`) **KEPT**.

### 9.16 GenUI — complete removal (every file)

OWNER DECISION (2026-12-04): GenUI is removed completely — components, contracts, renderers, compilers, prompts, APIs and client code — and is never recreated under another name (§2). Owner-action cards go with it (asks replace them, 11 §6). Trading uses native message blocks (11 §3); a new block kind is added only when a concrete need appears; charts stay (`chart_*` tools, `apps/chart-renderer`, `test_chart_*`/`check_chart_*` are not GenUI). Pages (09 §9) are a separate, ported Rakazo capability and are not GenUI. Historical messages follow `11 §3.6`: `rich_content` is not converted, its `content` fallback is kept as a text block, GenUI-origin user messages (`ui_submit`, `ui_follow_up`) become automated user messages, and `rich_content`, `ui_submit`, `ui_state` and `origin` are dropped later (deferred drop).

| Area | Files (Lonora at `daee8817`) | Verdict | Phase |
|---|---|---|---|
| Agent runtime | `packages/agent-runtime/src/lonora_agent/{display_bindings,genui_capabilities,genui_compile,genui_vocabulary,visual_response}.py`, `skills/visual_policy.py`; the `rich_content` write paths in `tool_loop.py`, `executor.py`, `collaboration/outcome_return.py`, `messages.py`, `streaming.py`, `call_log.py` (those modules are themselves replaced, §4) | **DELETED** (v1-live) | v2 never imports them; removed 9 |
| Streaming | the `run.rich_partial` event and the incremental visual stream | **DELETED** | 8 (v2 never emits them), 9 |
| Prompts | `packages/agent-runtime/resources/prompts/genui_v2.md`, `genui_v2_teaching.md` | **DELETED** | not loaded by v2 (5); removed 9 |
| Python contracts | `packages/contracts/src/lonora_contracts/{genui,genui_expr,genui_functions,genui_icons,genui_intents,owner_actions,visual_response,visual_values}.py` | **DELETED** | 9 |
| TS contracts and core | `packages/contracts/src/{genui.ts,genui-catalog.ts,visual-response.ts}` and their exports in `packages/contracts/src/index.ts` (L12–L13, L24); `packages/core/src/genui/{expr,functions,input,limits,markdown,spec,submit}.ts`, `packages/core/src/visual-response.ts` and their exports in `packages/core/src/index.ts` (L143–L158, L295–L297) | **DELETED** whatever 12#4 decides for the rest of the TS workspaces | 9 |
| Database code | `packages/db/src/lonora_db/{genui_slots,genui_submit,owner_actions,rich_response}.py`; `schema.py` `MessageRow.rich_content` (L308) and `origin`/`ui_submit`/`ui_state` (L317–L322); table `ln_owner_actions` | **DELETED**; columns and table deferred drop after the 11 §3.6 backfill | 8 (backfill), 9, next release (drop) |
| Migrations | `0032_message_rich_content`, `0038_owner_actions`, `0050_genui_state_and_origin`, `0102_genui_summary_kind` | **KEPT** as history (§6.2); removal happens in new migrations | — |
| API | `apps/api/src/lonora_api/routes/messages.py`: import of `genui_submit` (L9) and its uses `decorate`, `expire_submits`, `unlock_card` (L36, L62) removed; `routes/owner_actions.py` | **SIMPLIFIED** / **DELETED** (§8.1) | 8, 9 |
| Tools | `packages/tools/src/lonora_tools/owner_actions.py` | **DELETED** (§5) | 9 |
| Build and lint | `scripts/export_genui_catalog.py`; its call in `scripts/build.sh` (L9); the `packages/core/src/genui/*.ts` globs in the root `package.json` lint/format scripts (L12–L13) | **DELETED** / edited | 9 |
| Android code | `apps/android/lib/features/rich/genui/{card_icon,card_icons.g,expr,functions,spec,ui_card}.dart`; `features/rich/{rich_actions,rich_slider,rich_content_view,rich_parts,rich_strings}.dart` (strings still used by kept widgets move to `lib/l10n`); `features/rich/visual/{visual_document,visual_view}.dart`; `features/cards/owner_action_card.dart`, `fixed_cards.dart`; `l10n/core/owner_actions.dart` | **DELETED** (11 §3.7, §11.2) | 8 |
| | the GenUI parts of `features/conversation/conversation_timeline.dart` | **SIMPLIFIED** (renders blocks only) | 8 |
| Android tests | `apps/android/test/features/rich/{genui_expr_test,genui_go_market_test,genui_spec_test}.dart`; goldens `goldens/genui_form_*.png`; the GenUI cases (and the `rich_message_*.png` goldens that show GenUI cards) in `rich_golden_test`, `rich_harness`, `rich_links_test`, `rich_parts_test`, `rich_widgets_test` | **DELETED** / rewritten for blocks | 8 |
| Repository tests | §11.3 group "GenUI / owner actions / cards" (incl. `test_chart_visual_runtime`, `check_chart_visual_observation`); `tests/core/genui-engine.test.ts`, `tests/core/genui-parity.test.ts`, `tests/fixtures/genui/**` | **DELETED** | with their subject |
| Documents and notices | `docs/genui.md`, `docs/owner-actions.md` | **MOVED** to `docs/archive/` with the superseded banner (historical only; 13 §3.2 lists `genui.md` as ARCHIVE, 11 §3.7, §11.2) | 0 |
| Android model picker (not GenUI; removed in the same Android phase) | `apps/android/lib/features/settings/models_screen.dart`, `features/settings/models/{model_picker,models_data,models_strings}.dart` and their tests | **DELETED** — no model picker (D8, D.6); the model's display name is shown read-only on the Billing screen (11 §11.2, §11.6.3) | 8 |
| | `THIRD_PARTY_NOTICES.md` sections "OpenUI conversational experience" (L213) and "Open Intelligent UI runtime repair patterns" (L246) | **KEPT** until the change that deletes the last file adapted from them, then removed in that change | 9 |

Acceptance: after Phase 9, `rg -i "genui|visual_response|owner_action"` over `apps/`, `packages/`, `scripts/` and `tests/` matches only migration history files and the 11 §3.6 backfill.

### 9.17 Lonora Cloud (`cloud/site`, `cloud/host`) — KEPT and extended

OWNER DECISION (2026-12-04): Lonora is a hosted service. Each customer has one isolated installation, permanently (OD-3); Lonora Cloud provisions, updates, monitors and bills them. The company manages models, providers and keys centrally (OD-1); everything is configured in the Lonora Cloud admin panel (`/admin`, Caddy basic auth, JS functions over SQLite `site.db`) and nothing is hard-coded or seeded in a migration (OD-4). Customers pay a fixed monthly subscription (server and hosting) plus a prepaid model balance that never expires; both are paid over the existing staff-verified USDT TRC-20 rail (owner decision 2026-11-27). The old one-time activation payment becomes the subscription payment: the first verified subscription payment is also the activation payment. No processor, no webhook, no Stripe. The subscription authority and purchase verification live on the site; the ledger, usage and billing hold live in each installation (07). `07` is the spec owner for every contract named here; this table fixes which files change.

**`cloud/site`** (line numbers at `daee8817`):

| File | Today (verified) | Verdict | Change |
|---|---|---|---|
| `schema.sql` | `payments` L70–L74: one row per account (`account_id` PK, `tx` UNIQUE, `submitted_at`); `settings` L64–L69 (`wallet`, `price`) | **EXTENDED** | `payments` becomes many rows per account: `id TEXT PK, account_id, kind ('subscription'\|'balance'), option_id NULL, price_usd TEXT, credit_micros INTEGER NULL, months INTEGER NULL, tx TEXT UNIQUE, status ('submitted'\|'verified'\|'rejected'), reason NULL, submitted_at, decided_at NULL, decided_by NULL`; existing rows migrate as `kind='subscription'`, `status='verified'` when the account is `active`, else `submitted`. New tables `subscriptions` (`account_id` PK, `status` active\|expired\|cancelled, `current_period_end`, `updated_at`, `updated_by`), `balance_adjustments` (`id` PK, `account_id`, `micros` ±, `reason` NOT NULL, `created_by`, `created_at`), `installation_billing` (`account_id` PK, `balance_micros`, `held_micros`, `hold_reason`, `config_version`, `reported_at`), `billing_config_versions` (`version` PK, `config`, `created_by`, `created_at`). `settings` gains the key `billing_config` (versioned JSON, 07). Other tables unchanged. |
| `functions/_lib/payment.js` (20 lines) | `WALLET` L3, TRC-20 `TX` format L4, `WAITING` L5, `paymentSettings` L7–L11, `customerPayment` L14–L20 (shown only while the account waits for activation) | **EXTENDED** | one validation for both kinds (TRC-20 format, unique `tx`, rate limit); the price comes from `billing_config.subscription.price_usd` or the chosen `topups[].price_usd`, the credit from `topups[].credit_usd`; `customerPayment` shows subscription status, period end, top-up options and pending payments at any time |
| `functions/api/payment.js` (`onRequestPost` L6–L22) | one upsert `ON CONFLICT(account_id)`, refused (`bad_state`) unless the account is waiting | **CHANGED** | inserts a `submitted` row with `kind` and `option_id`; allowed for a waiting, active, expired or cancelled subscription and for balance top-ups at any time; stays the website's path |
| `functions/api/me.js` (L5–L9) | returns `payment: customerPayment(...)` | **CHANGED** | adds subscription status and `current_period_end`, the last reported balance (`installation_billing`) and the account's payments |
| `functions/_lib/installation.js` (`installation()` L12–L26) | Bearer `<handle>.<secret>` checked against the SHA-256 in `/srv/lonora/broker-keys/<handle>`; account must be `active` | **KEPT** | the same key authenticates the new ops; subscription expiry never changes `accounts.status`, and billing never suspends or deletes an installation |
| `functions/api/installation.js` | `onRequestPost` L15–L47; ops `workspace_start`/`workspace_start_program` L21–L25, `password` L26–L31, `identity` L32–L45 | **EXTENDED** | adds `billing_sync {purchases_after, config_version, report:{balance_micros, held_micros, hold_reason}}` → `{subscription:{status, current_period_end}, config\|null, purchases:[{id, kind:"balance", credit_micros, verified_at}], adjustments:[{id, micros, reason, created_at}], cursor}` (stores the report in `installation_billing`) and `payment_submit {kind, option_id?, tx}` (same validation as `/api/payment`). `workspace_start_program` is DELETED (provider programs, D8); `workspace_start` follows 09 (computer). |
| `functions/api/admin/settings.js` | GET L6–L8, POST L10–L26: `wallet`, free-text `price` ≤200 | **REPLACED** | the free-text `price` goes; `wallet` stays; billing settings move to the new `billing.js` |
| (new) `functions/api/admin/billing.js` | — | **NEW** | GET/POST `billing_config`: validates the 07 schema (offerings, cost per 1M tokens, `margin_bps`, `minimum_balance_micros`, subscription price, top-ups, default/fallback/roles, voice rates); each save writes a new `version` and moves the previous one to `billing_config_versions`; provider keys are never part of it |
| (new) `functions/api/admin/payments.js` | — | **NEW** | payments queue: list by status; verify (subscription: `current_period_end = max(now, end) + 1 calendar month`, status `active`; balance: the payment becomes a deliverable purchase); reject with a reason |
| (new) `functions/api/admin/subscriptions.js` | — | **NEW** | account billing: subscription view and cancel (ends now; the balance is untouched), balance adjustments with a mandatory reason, the last `installation_billing` report |
| `functions/api/admin/accounts.js` | `STATUSES` L5; GET L7–L32 reads the single `payments` row | **CHANGED** | shows the latest payments, the subscription and the last installation report per account |
| `functions/api/admin/decide.js` | `MOVES` L6–L13; one-click activate L32–L39; delete L40–L55 | **CHANGED** | activation is tied to verifying the first subscription payment; delete stays a staff action and is never triggered by billing |
| `functions/_lib/operator.js` | `OPERATOR_SETTINGS` L9–L20; `deliveredEnv` L24–L32; seal/unseal L45–L69; `setOperatorSetting` L86–L102 | **EXTENDED** | provider keys become sealed operator settings (`SETTINGS_KEY`), delivered as `LONORA_PROVIDER_KEY_<NAME>`; an offering names its key by `credential_env`; values never appear in the config or any API response. `telegram_api_id` and `telegram_api_hash` go with Telegram channel reading (12#3); the sign-in settings stay |
| `functions/_lib/provision.js` | `startWorkspace` L71–L74; `deliverSettings` L156–L178 writes `/srv/lonora/site/operator.env` and runs `customer.sh settings` | **CHANGED** | the provider-program start goes; `deliverSettings` also runs after a provider-key change; the billing config is not delivered this way (it travels by `billing_sync`) |
| `functions/api/admin/operator.js` | GET L8–L10, POST L12–L22 | **KEPT** | lists provider-key slots as set/unset only |
| `functions/api/admin/export.js` | `COLUMNS` L5 | **CHANGED** | adds subscription status and period end |
| `public/admin/index.html` | `#pay` L75–L82; `#ops` L83–L88; payment rows L204–L206 and pill L212; `loadPay` L228–L235; `OPS` L236–L243; `loadOps` L245–L262 | **EXTENDED** | three screens: Billing settings (all D.1 fields and the version history), Payments queue (verify/reject with reason), Account billing (subscription, cancel, adjustments, last report); `#pay` keeps only the wallet; `OPS` gains provider-key slots |
| `public/index.html` | plans preview L1276–L1307; FAQ "Who pays for the AI model?" L1322; PLANS page L1595–L1755 with tiers L1607–L1672 and FAQ "How much do plans cost?" L1741; security card on the customer's own model key L1796; terms list L1912; account box `#acctPay` L2043–L2053; `showPay` and pay form L2623–L2648 | **CHANGED** | tiers, plans and BYOK text replaced by one monthly subscription plus a prepaid, non-expiring model balance whose prices the company sets; the account box shows the subscription and submits subscription or top-up payments |
| `public/i18n/*.json` | 13 locales | **CHANGED** | strings follow `index.html` (for example `fr.json` L193 and L377 carry the BYOK and plan sentences) |
| `README.md` | — | **EDITED** | text in `13 §10.5` |
| `tests/payment.test.js` | 66 lines | **REWRITTEN** | both kinds, verify/reject, period extension from `max(now, end)`, duplicate `tx`, rate limit, migration of old rows |
| `tests/site.test.js`, `tests/provision.test.js` | — | **CHANGED** | activation by first verified subscription payment; provider-key delivery; no `start-program` |
| (new) site tests for `billing_sync`, `payment_submit`, config versions, adjustments, cancel | — | **NEW** | — |
| `tests/signin.test.js`, `broker.test.js`, `server.test.js`, `languages.test.js`, `harness.js` | — | **KEPT** | — |
| `functions/api/{broker,register,login,logout,config}.js`, `functions/api/app/*`, `functions/_lib/{core,identity,metaapi}.js`, `functions/_middleware.js`, `functions/api/admin/{_middleware,audit}.js`, `public/telegram/*` | — | **KEPT** | — |

Route names: `cloud/host/server.mjs` L66 routes only paths matching `^/api(/[a-z]+)+$`, so new function files use lowercase letters only (no hyphens or digits).

**`cloud/host`:**

| File | Verdict | Change |
|---|---|---|
| `customer.sh` | **CHANGED** | `OPERATOR_SETTINGS` (L74) also admits `LONORA_PROVIDER_KEY_[A-Z0-9_]+`, and the value pattern in `merge_operator` (L75–L84, `[A-Za-z0-9._:-]*`) is widened to the provider keys' alphabet (at least `_`), still without spaces, quotes or newlines; `LONORA_TELEGRAM_API_ID`/`LONORA_TELEGRAM_API_HASH` leave the list with 12#3; `workspace … start-program` (L181–L202) and its sudoers entry (L256) are DELETED, `start`/`stop` follow 09; `settings()` L158–L166 unchanged |
| `customer.yml` | **CHANGED** by 09 (computer services) | no billing change |
| `compose.yml`, `server.mjs`, `Caddyfile`, `lonora-site.service`, `lonora-backup.service`, `lonora-backup.timer` | **KEPT** | `site.db` stays inside the existing backup |

**Installation side:** the `billing_sync` and `payment_submit` client follows the existing pattern of `apps/api/src/lonora_api/sign_in_ways.py` `tell_site` (L153–L175), which posts to `urljoin(LONORA_BROKER_PROVISIONER_URL, "installation")` with the installation key (`customer.sh` L63–L64 writes both). It runs as the worker job `billing_sync` (every 60 s, at start, and on demand from `POST /api/billing/refresh`); when the site is unreachable the installation keeps running on its last known state (07).

---

## 10. Trading, market and charts

The rule: **correctness parts are KEPT, delegation parts are DELETED.** Correctness is everything that protects P-1–P-8 (door, idempotency, never-resend, preflight/verification/sizing, owner limits, duplicate prevention, egress, customer data). Delegation is everything that decides *whether an agent may act* (grants, mandates, authority, Full/Ask mode, drift, activation reviews). After Phase 4 "may the agent act" is answered only by `approvals/gate.py` (D4, D5) and "within which limits" only by `ln_trading_limits` (D6).

### 10.1 `lonora_trading` (every module)

| Module | Verdict | Replacement / edit | Reason | Phase | Data |
|---|---|---|---|---|---|
| `execution.py` (`ExecutionService.execute` L140–L591) | **KEPT** (door edited) | remove `require_account_execution` (import L29), `acting_agent`/`require_operation_permission` (import L36) and every `account_authority_id` branch (L147, L167, L191, L205–L216, L264, L349, L389–L399); keep `before_send` (L300 ff.), `preflight`, `evaluate_execution`, `final_admission`, `verify_effect`, `material_state`; add the `ln_trading_limits` check inside `before_send` (D6). `request.thesis_id` → `opportunities.link_pending_operation` (L240–L244, L578) is removed (`10 §13.4`: Phase 4 stops writing links) | P-1, D5, D6 | 4 | no |
| `idempotency.py` | **KEPT** byte-stable | golden vectors in Phase 0 | P-2 | 0 | no |
| `admission.py`, `preflight.py`, `verification.py`, `retcodes.py`, `target_state.py`, `reconciliation.py`, `broker_recovery.py` | **KEPT** | `broker_recovery` drops its `picture.ticket_openers` import (L27) for an equivalent read in `ownership`/`journal` | P-3, P-4, P-6 | 4 | no |
| `journal.py`, `operation_events.py`, `manual_activity.py`, `closed_trades.py`, `realized.py`, `statistics.py`, `performance.py`, `trade_r.py` | **KEPT** | — | P-6, P-8 | — | no |
| `position_sizing.py`, `exposure.py`, `instruments.py` | **KEPT** | `market_position_size` | P-4 | — | no |
| `execution_quality.py` | **SIMPLIFIED** | keep `evaluate_execution`, `execution_policy`, `actual_execution`; owner limits read from `ln_trading_limits` (D6) | P-5 | 4 | `ln_trading_limits` new; existing owner money limits copied (10) |
| `accounts.py`, `connections.py`, `broker_provisioning.py`, `hosted_token.py`, `runtime_health.py`, `simulation.py` | **KEPT** | — | D17 | — | `space_id` |
| `owner_controls.py` | **SIMPLIFIED** | owner attestation becomes an ask block (05, 11) | P-3 (owner attestation) | 4, 8 | no |
| `ownership.py` | **SIMPLIFIED** | keeps `management_target` (used by the door, `execution.py` L42) and absorbs read helpers still needed from `account_authority.py` | P-1 | 4 | no |
| `broker_manage.py` | **SIMPLIFIED** | `broker_manage` tool under the approval gate — **12#1** | D17 | 4 | no |
| `close_wake.py` | **REPLACED** | `broker_event` run trigger with the close as untrusted data; no mandated self-review | D17 | 6 | no |
| `agent_permission.py`, `account_authority.py`, `authority_verdict.py`, `approval_drift.py`, `delegation.py` | **DELETED** | `approvals/gate.py` + rules + `ln_trading_limits` | D4, D5 | 4 (unused), 9 (removed) | **no transfer**; `require_approval` rule for migrated owners; one-time "Let agents trade without asking" card for Full-mode owners (D5) |
| `ticket_transfer.py` | **DELETED** (default) | — | delegation of position ownership between agents — **12#2** | 9 | no |
| `picture.py` | **DELETED** | `account_read` tool | D3 | 9 | no |
| `morning_brief.py`, `weekly_report.py` | **DELETED** | — | D10 | 9 | `ln_morning_briefs` dropped |
| `opportunities.py`, `decision_readiness.py` | **DELETED** | memory documents | 02#2 resolved as DROP (`10 §13.4`), D19 (no entry-decision gate) | 4 (stop writing links), 9 | rows exported (`10 §13.4`) |

### 10.2 `lonora_market`

| Module | Verdict | Replacement | Reason |
|---|---|---|---|
| `broker`, `cache`, `candle_store`, `candles`, `quotes`, `streaming`, `provider`, `runtime`, `snapshot`, `sessions`, `structure`, `instruments`, `models`, `economic_calendar`, `health` | **KEPT** | `trading` connector market tools | D17 |
| `relationships` | **KEPT** | `market_relationship_record`/`_read` (`10`) — **12#12** | D17 |
| `detectors` | **KEPT** (main-branch version) as an optional condition library for market watches; never a gate | routine `watch.kind="market"` | D10, 00 §3 rule 8 |
| `watchers`, `watch_control`, `watch_lifecycle`, `watch_health` | **MERGED** | routine watch tick (08, 10) | D10 |
| `telegram_watch` | **DELETED** | — | messaging channels not ported — **12#3** |
| market watches of kind `telegram_channel` (`ln_market_watches` rows) | **DELETED** | — | not migrated into `ln_routines`: the market-watch migration skips them and names them in one notice in the agent's chat (08 §4.4); `schedule_create` rejects the kind with `market_watch_kind_unsupported` (08 §4.3, test `test_telegram_channel_market_watch_rejected`) — **12#3** |

### 10.3 `lonora_charts` and chart renderer

All of `annotations`, `capabilities`, `controller`, `indicators`, `runtime`, `scene`, `scene_snapshot`, `snapshot`, `snapshot_render`, `state`, `visual` **KEPT**, exposed as `chart_open`, `chart_indicator`, `chart_snapshot` (D17). `apps/chart-renderer` **KEPT**. The GenUI chart cards on Android are replaced by `image` blocks carrying the snapshot (11).

---

## 11. Android, documents and tests

### 11.1 Android (`apps/android/lib`)

| Area | Verdict | Replacement | Reason | Phase |
|---|---|---|---|---|
| `features/conversation` | **SIMPLIFIED** | renders `Message.blocks`, transient progress, ask blocks; `safety_pill.dart` **DELETED** | D14, D4 | 8 |
| `features/chats`, `features/groups`, `features/agents` (excl. mandate) | **SIMPLIFIED** | thread list + `ln_thread_reads`; chat groups; agent profile/instructions/memory screens over the new APIs | D11, D14 | 8 |
| `features/agents/settings/mandate_section.dart` | **DELETED** | space approval mode + rules screen (05) | D4 | 8 |
| `features/cards/trade_approval_card.dart` | **DELETED** | ask block | D4 | 8 |
| `features/cards/owner_action_card.dart`, `cards_actions.dart` (owner-action and mandate handlers, L152–L340), `fixed_cards.dart` | **DELETED** / **REPLACED** | ask block renderer | D14; GenUI complete removal (§9.16) | 8 |
| `features/cards/execution_receipt_card.dart` | **KEPT** | `trade_receipt` block | P-8 | 8 |
| `features/cards/peer_card.dart`, `thread_cards.dart` | **SIMPLIFIED** | `message_agent` automated messages rendered as text blocks | D11 | 8 |
| `features/rich/genui/*`, `features/rich/visual/*`, `rich_actions.dart`, `rich_slider.dart`, `l10n/core/owner_actions.dart`; GenUI parts of `rich_content_view.dart`, `rich_parts.dart`, `rich_strings.dart`, `features/conversation/conversation_timeline.dart` | **DELETED** | native message blocks (11 §3) | GenUI complete removal (§9.16) | 8 |
| (new) Pages screens | **NEW** (port) | page card for the `page` block, page viewer in a WebView with Rakazo's sandbox, CSP and bridge, in Lonora's visual identity (11, 09 §9) | OWNER DECISION (2026-12-04) OD-5 | 8 |
| `features/rich/{markdown_view,markdown_parse,code_block,artifact_image,voice_note}.dart` | **KEPT** | text/file/image blocks | D14 | 8 |
| `features/attention` | **DELETED** | push kinds | D14 | 8 |
| `features/tasks` | **DELETED** | routines + tickets screens | D10 | 8 |
| `features/routines` | **SIMPLIFIED** | routines incl. market watches | D10 | 8 |
| `features/trading` (`trade_flows.dart`, `trade_sheets.dart`, `trades_screen.dart`, `recovery_*.dart`, …) | **KEPT** (extended) | owner open/modify/cancel orders through `/trading/execute` (door); owner position close and close-all through the new owner routes, unresolved-operations list with attest (10 §3.8, §5.3; 11 §11.6.4) | P-1, P-3; OWNER DECISION (2026-12-04) D.5 | 4 (routes), 8 (app) |
| `core/storage/held_operations.dart` | **KEPT** | — | P-3 (owner-side never-resend) | — |
| `features/market`, `features/charts`, `features/me`, `features/lock`, `features/auth`, `features/share`, `features/files`, `features/skills` | **KEPT** / **SIMPLIFIED** (skills over `ln_agent_skills`) | — | D17, D7 | 8 |
| `features/settings/models_screen.dart`, `features/settings/models/*` | **DELETED** | no model picker; the model's display name is shown read-only on the Billing screen (07, 11 §11.6.3) | D8; OWNER DECISION (2026-12-04) | 8 |
| `features/settings/usage*` | **REPLACED** | Usage tab of the Billing screen (subscription status and period end, balance, top-up and subscription payment submission, usage) and the billing-hold banner (07, 11 §11.6.3) | D8; OWNER DECISION (2026-12-04) | 8 |
| `features/settings/integrations*`, `running*` | **REPLACED** | connections/MCP; computer status | D13, D12 | 8 |
| `features/settings/voice_settings_screen.dart`, `features/voice/{voice_transport,call_overlay,incoming_call,call_transcript}.dart` | **REPLACED** | turn-based voice (record → send → play reply); WebRTC transport deleted | D16 | 8 |
| `features/voice/{voice_note_button,voice_note_machine,voice_api}.dart` | **SIMPLIFIED** | voice note upload → STT on send | D16 | 8 |
| `core/realtime/event_stream.dart`, `state/reply_stream.dart` | **SIMPLIFIED** | `{cursor}` signal → re-read events (D14); `reply_stream.dart` header that cites `packages/core/src/reply-stream.ts` is updated when that TS file is deleted (12#4) | D14 | 8 |
| `platform/background/{background_sync,poll_logic,poll_store}.dart` | **REPLACED** | FCM push (no polling, 00 §3 rule 5) | D15 | 8 |
| `platform/notifications/*` | **SIMPLIFIED** | FCM payload with push kind | D15 | 8 |
| `test/**` | follow the source verdict: tests of DELETED screens are deleted, KEPT screens keep their tests | — | 00 §3 rule 10 | 8 |

### 11.2 Documents

`13` writes the replacement text; this table gives verdicts only (D18).

| Path | Verdict | Replacement |
|---|---|---|
| `VISION.md`, `AGENTS.md`, `CLAUDE.md` | **REPLACED** (rewritten) | `13` |
| `docs/ARCHITECTURE.md` | **NEW** (from `02`) | `13` — the only new governance document |
| `README.md`, `DESIGN.md`, `docs/i18n/*`, `docs/brand-kit.md` | **KEPT** (edited where they name deleted features) | — |
| `THIRD_PARTY_NOTICES.md`, `LICENSE` | **KEPT**, updated in Phase 0 | `15 §License` |
| `docs/account-authority.md`, `agent-operating-policy.md`, `flexible-agent-scope.md`, `supervision.md`, `owner-actions.md`, `genui.md`, `attention.md`, `incoming-attention.md`, `morning-brief.md`, `decision-readiness.md`, `trusted-sources.md`, `context-engine.md`, `context-budgeting.md`, `agent-memory-and-recall.md`, `proactive-wakes.md`, `proactivity.md`, `workspace-created-skills.md`, `skill-executable-lifecycle.md`, `skill-repository-inspection.md`, `provider-resilience.md`, `usage-dashboard.md`, `owner-vocabulary.md`, `agents-from-chat.md`, `tool-execution-runtime.md`, `chat-delivery-and-stream.md`, `gateway-reliability.md`, `mcp-boundary.md`, `GPT_LIVE.md`, `wauth-plan.md`, `avatar-*.md`, `agent-eval.md`, `acceptance-scenario.md`, `operations.md` | **MOVED** to `docs/archive/` with a superseded banner (D18) | `13` decides which are rewritten instead |
| `docs/trading-safety.md`, `financial-execution-recovery.md`, `broker-position-sizing.md`, `demo-broker-verification.md`, `market-analysis.md`, `market-structure.md`, `chart-use-verification.md`, `trading-skills.md`, `open-web-research.md`, `thread-preferences.md` | **KEPT** where they describe P-1–P-8 or kept domain code; delegation passages removed | `13` |
| `docs/cloud/DECISIONS.md` | **REPLACED** (rewritten: D6 and D41 overridden, D46 and D48 kept, billing decisions added) | `13` |
| `docs/cloud/README.md` | **EDITED** (BYOK sentence removed, billing named) | `13` |
| `cloud/site/README.md` | **EDITED** (billing, provider keys, no BYOK) | `13 §10.5` |
| `docs/android`, other files in `docs/cloud`, `docs/handoff`, `docs/plans`, `docs/proposals`, `docs/reference`, `docs/mobile`, `docs/ui-reference`, `docs/visual` | **MOVED** to `docs/archive/` (historical) | `13` |
| `floorplan/*` | `13` decides — **12#14** | — |

### 11.3 Tests (`tests/`, 377 entries at the pinned commit)

Rules (00 §3 rule 10): (1) a test that only protects a DELETED system is deleted in the same change that deletes the system; (2) a test of KEPT financial behavior is never deleted and must pass after every phase (`10 §Tests`); (3) a test of a REPLACED module is rewritten against the replacement only if it checks behavior the Rakazo-based replacement must also have; otherwise it is deleted.

**Delete (protect DELETED systems):**

| Group | Files |
|---|---|
| Delegation / authority (D4, D5) | `check_account_authority`, `check_activation_review`, `check_authority_migration`, `check_grant_coverage`, `check_approval_validity_migration`, `check_money_limits_migration`, `check_restriction_removal_migration`, `check_delegated_scope`, `check_full_account_management`, `check_trade_approvals`, `check_trading_mode`, `check_unified_permissions`, `check_agent_binding`, `check_device_authority` (trade-challenge parts), `test_agent_permission_contracts`, `test_agent_permissions_enforcement`, `test_approval_brakes`, `test_full_account_management`, `test_full_management_tool_guidance`, `test_mandate_card`, `test_permission_drafts`, `test_trade_approval_validity`, `test_trading_mode`, `test_trading_mode_tools` (Codex), `tests/core/agent-permission.test.ts` |
| Supervision / lead / team (D11) | `check_supervision`, `check_team`, `check_team_picture`, `check_personal_agent`, `check_flexible_agents`, `check_runtime_collaboration`, `check_collaboration_sessions`, `test_supervision`, `test_lead_powers`, `test_paused_agent`, `test_pauses`, `test_teammate_runtime`, `legacy_agents`, `pause_cards` |
| Tasks / goals / brief / attention (D10, D14) | `check_continuous_task_runtime`, `check_management_task`, `check_task_continuation`, `check_task_environment_wait`, `check_task_recovery`, `check_task_wait_settlement`, `check_task_wake_context`, `check_goal_removal_migration`, `check_attention`, `check_attention_items`, `test_task_continuation`, `test_task_runtime`, `test_task_wait_settlement`, `test_continuous_stop_gate`, `test_morning_brief`, `test_weekly_report`, `test_attention`, `test_app_opens`, `test_offer_obligation` |
| GenUI / owner actions / cards (D14) | `check_genui_summary_migration`, `check_owner_actions`, `check_settle_card_migration`, `check_secret_card_migration`, `check_notice_card_migration`, `check_model_card_migration`, `check_input_requests`, `test_genui_contracts`, `test_genui_parity`, `test_genui_projector`, `test_genui_slots`, `test_genui_submit`, `test_genui_taint`, `test_owner_actions`, `test_card_journeys`, `test_card_lifetimes`, `test_secret_card`, `test_visual_acceptance`, `test_visual_host_lifecycle`, `test_visual_persistence`, `test_visual_response`, `test_visual_scalars`, `test_incremental_visual_stream`, `test_native_visual_policy`, `test_chart_visual_runtime`, `check_chart_visual_observation`, `settle_card`; `tests/core/genui-engine.test.ts`, `tests/core/genui-parity.test.ts`, `tests/fixtures/genui/**`; Android `test/features/rich/{genui_expr_test,genui_go_market_test,genui_spec_test}.dart` and goldens `genui_form_*.png` (full list §9.16) |
| Memory / context engine (D7) | `check_knowledge_retrieval`, `check_memory_provenance`, `check_owner_profile`, `check_conversation_recall`, `test_context_engine`, `test_memory_retrieval`, `test_knowledge_tool`, `test_owner_profile`, `test_conversation_recall`, `test_private_memory` (rewrite if it checks bot/shared scope isolation) |
| Providers / models (D8) | `check_agent_model_choice`, `check_agent_model_migration`, `check_agent_model_preference`, `check_model_list_migration`, `check_lossless_downgrades`, `test_chatgpt_sign_in`, `test_model_provider_card`, `test_model_providers`, `test_provider_accounts`, `test_provider_allowance`, `test_provider_resilience`, `test_model_access`, `test_model_access_guard`, `test_model_list`, `test_owner_model`, `test_openai_responses` |
| Workspace / CLI / device connector (D12, 02#1) | `check_old_workspace_data`, `check_workspace_artifacts`, `check_workspace_migrations`, `check_workspace_service`, `check_workspace_skill_creation`, `test_workspace_*` (11 files), `test_cli_endpoint`, `test_cli_injection`, `test_cli_notify_wake`, `test_device_connector`, `workspace_fake` |
| Telegram / channels / trusted sources | `test_telegram_account`, `test_telegram_channel`, `check_trusted_sources`, `check_trust_migration`, `test_trusted_sources`, `test_agent_delivery_rules` |
| Realtime voice (D16) | `check_voice_handoff_recovery`, `check_voice_task_continuity`, `test_incoming_call_policy`, `check_incoming_calls`, `tests/voice/test_handoff.py`, `tests/voice/test_live.py` |
| Opportunities / decisions (02#2 resolved as DROP by `10 §13.4`, D19) | `check_decision_readiness`, `check_decision_replay`, `check_opportunity_pending_migration`, `check_opportunity_runtime`, `test_decision_readiness`, `test_thesis_contracts` |
| VISION guards and old-engine tests | `test_no_stop_control`, `test_one_vocabulary`, `test_system_policy`, `test_tool_loop_execution`, `test_conversation_gate`, `test_tool_schema_compaction`, `test_capability_exposure`, `check_llm_harness`, `check_simple_lonora` — deleted with the code they guard; behavior worth keeping is re-tested in `03` engine tests |
| TS core tests | `tests/core/*.test.ts` (24) — with 12#4 |

**Keep unchanged (financial regression suite, `10 §Tests`):** `check_execution_recovery`, `check_execution_receipts`, `check_execution_receipts_migration`, `check_trading`, `check_broker_recovery`, `check_broker_orders`, `check_broker_history`, `check_pending_orders`, `check_position_sizing`, `check_execution_quality`, `check_owner_trades`, `check_metaapi_*`, `check_broker_connection_*`, `check_close_wake` (rewrite to broker-event trigger), `test_financial_admission`, `test_execution_quality`, `test_execution_receipts`, `test_execution_records`, `test_uncertain_outcome`, `test_broker_effect_verification`, `test_broker_relay`, `test_broker_secret_boundary`, `test_broker_manage`, `test_broker_connect`, `test_preflight_identity`, `test_trade_identity`, `test_trade_symbol_strictness`, `test_trade_r`, `test_realized`, `test_closed_trades`, `test_manual_activity`, `test_position_sizing`, `test_metaapi_*`, `test_hosted_provisioning`, `test_backtesting_excluded`, `test_wait_update_financial_truth`, `test_market_*`, `test_chart_*`, `check_chart_*`, `test_instrument_resolution`, `test_public_http`, `test_secret_redaction`, `test_auth_rate_limit`.

**Rewrite against the replacement:** `test_trading_readiness` (no authority inputs), `check_durable_runtime`, `check_durable_records`, `test_run_integrity`, `test_durable_event_delivery`, `test_websocket_events`, `test_sse_events`, `check_streaming`, `test_gateway_reliability`, `test_worker_stall_guard`, `test_worker_startup` (→ `03` run tests), `test_tool_result_storage`, `check_tool_result_storage` (→ `read_tool_result`), `test_tool_call_ids`, `test_routine_output`, `test_routine_overlap`, `check_dynamic_watches`, `test_dynamic_watches`, `test_watch_lifecycle`, `check_watch_source_time`, `test_watch_source_time` (→ routine watches), `test_webhook_wake`, `test_push_devices`, `test_push_sender` (→ FCM), `test_secret_scopes`, `test_secret_chat`, `test_third_party_secrets` (→ `secret_request`), `test_mcp_boundary`, `test_mcp_configuration`, `check_mcp_directory` (→ MCP connector), `check_skill_*`, `test_skill_*` (→ `ln_agent_skills`), `test_voice_notes`, `tests/voice/test_context.py` (→ turn-based voice), `test_usage_tool`, `test_usage_dashboard` (→ billing and usage API, 07). Lonora Cloud site tests: §9.17.

Every test file not named above is classified in the same change that touches its subject, by rules (1)–(3).

---

## 12. Codex branch `codex/adaptive-agent-lifecycle` (D19)

Commit `87394fe1`, 129 files, one commit ahead of `daee8817`. **The branch is not merged.** Only the three items D19 keeps are re-implemented on top of the v2 targets.

| Item (main files on the branch) | Verdict | Where it goes | Reason |
|---|---|---|---|
| `packages/trading/src/lonora_trading/economics.py` (new, 163 lines: `TickValues`, `tick_values`, `bounded_positive`, `broker_tick_values`, `modeled_pnl`, `broker_required_margin`) | **KEPT** as calculation code only | `lonora_trading/economics.py`, exposed as calculation modes of `market_position_size` (`10 §6.4`); no call from the door, no gate | D19 |
| Helper results private to the requester (`collaboration/outcome_return.py`, `peer_messages.py`, `db/collaboration.py`) | **KEPT** (semantics only) | `run_subagent` result returns only to the calling run (08) | D19; matches Rakazo |
| `reply_to_owner` tool (`tools/runtime_control.py`, `REPLY_TOOL = "reply_to_owner"`) | **MERGED** | `message_user` (≤500 chars) | D19, D14 |
| Continuous Task runtime (`agent-runtime/tasks.py`, `db/tasks.py`, `contracts/tasks.py`, `tools/tasks.py`, `stop_gates.py`) | **REJECTED** | — | D19, D10 |
| Task review (`trade-review`/`memory` skill edits that mandate reviews, `context/run_evidence.py`) | **REJECTED** | — | D19 |
| Multi-watch `task_wait` (`db/task_wait.py`, `task_wait_settlement.py`, `market/watchers.py`, `watch_lifecycle.py`, `detectors.py`, `tools/market_watch.py`, `contracts/market_watch.py`) | **REJECTED** | routine watches (08) | D19 |
| Experience store (`memory/evidence.py`, `memory/semantic.py` `experience` source) | **REJECTED** | memory documents (06) | D19, D7 |
| Entry-decision gate (`execution.py`, `admission.py`, `db/trading_decisions.py`, `tools/trading_decision.py`, `contracts/trading_decision.py`) | **REJECTED** | — | D19, 00 §3 rule 8 |
| Margin/stop-economics gate (`execution_quality.py`, `exposure.py`, `position_sizing.py`, `contracts/execution_quality.py`, `contracts/position_sizing.py`) | **REJECTED** | owner limits only (D6) | D19 |
| Constitution, `lonora.md`, `manifest.json` edits | **REJECTED** | files deleted (D3) | D3 |
| `test_trading_mode_tools.py` and other branch tests | **REJECTED** | — | tests protect rejected code |
| Android conversation timeline edits, `device_connector.py`, `watches.py` route edits, `floorplan/*` | **REJECTED** | v2 Android work (11) | built on deleted contracts |

If a branch fix corrects a bug in a KEPT financial module (for example a MetaApi normalisation in `brokers/metaapi.py` or `normalize.py`), it is re-applied on `main` as its own change with its own regression test, after review against P-1–P-7. **UNRESOLVED(12#9)**: which branch edits to `brokers/metaapi.py`, `normalize.py`, `relay.py`, `adapter-kit/broker.py`, `accounts.py` and `preflight.py` are bug fixes rather than gate plumbing. Default: none are taken.

---

## 13. Not ported from Rakazo

Rakazo capabilities that this transformation deliberately leaves out. Each was checked against the 165 models in `rakazo:packages/db/prisma/schema.prisma` (index in `15 §5`). Nothing in this list may be built during Phases 0–9 (§2). Re-opening any item is an owner decision outside this package. One row is kept for traceability and marked **PORTED**: Pages, which the owner brought into scope (OWNER DECISION (2026-12-04), OD-5).

| Capability | Rakazo models / code (examples) | Reason not ported |
|---|---|---|
| Purchases and paid requests | `Purchase`, `Payment` (purchase use), `PaymentWallet`, `SpendingLimit`; tools `request_purchase`, `purchase_status`, `paid_request`, `show_products` | Lonora's only money-moving path is the trading door (P-1, P-7); a second spending path is out of the owner's scope (02 §6.2). Rakazo `Payment` (a bot paying a website) is not ported in any form; customer payments for Lonora are the Lonora Cloud site's `payments` rows (§9.17). |
| Agent email | `BotEmailAddress`, `BotEmailMessage`, `BotEmailSend`, `EmailSend`; tools `claim_email_address`, `send_email`, `read_email`, `delete_email` | not in the owner's spec; no mail infrastructure in Lonora |
| Cloud agents | `CloudAgent`; `cloud_agent_*` tools | single engine (D1); no third-party agent runtimes |
| User's own computer | `UserDevice`, `UserDeviceConnection`, `DeviceGrant`, `DeviceInvocation`, `NativeCalendarRequest`; `user_computer_*` tools | the agent computer (D12) is the only computer; Lonora's device connector is DELETED |
| External agent connections | `AgentConnection`, `ExternalConversation`, `ExternalMessage`; Rakazo `message_agent`, `connect_agent`, `respond_agent_connection` | only agent-to-agent inside a space (`message_agent` = Rakazo `message_bot`, 02 §6.2 footnote) |
| Pages — **PORTED** | `Page`, `PageVersion`, `PageImage`, `PageGrant`, `PageReaderState`, `PageApp`, `PageComment`, `PageRevisionRequest` (`rakazo:packages/db/prisma/schema.prisma:L2446-L2610`); `save_page`; `packages/page-kit`; `packages/core/src/pages` | OWNER DECISION (2026-12-04) OD-5: in scope, Rakazo architecture. Spec owner `09 §9`; Android rendering in `11` (WebView with Rakazo's sandbox, CSP and bridge, in Lonora's visual identity). Package `packages/agent-runtime/src/lonora_agent/pages/` plus `apps/api/src/lonora_api/routes/pages.py`; tables `ln_pages`, `ln_page_versions`, `ln_page_images`, `ln_page_grants`, `ln_page_reader_states`, `ln_page_apps`, `ln_page_comments`, `ln_page_revision_requests`; tool `save_page` keeps its Rakazo name; prompt clauses of `04` block 23 ported; message blocks `page` and `app` ported (`app` = MCP App iframe, 09 §9.4.9, 11 §3.3). Viewing a page uses no model; agent edits are billed runs; a billing hold never deletes pages. |
| Image / video generation | `MediaCharge`; `generate_image` | 02#4 (not in the owner's scope; the admin offerings are chat models and voice) |
| Desktop, web, CLI and marketing apps | `rakazo:apps/desktop`, `apps/web`, `apps/cli`, `apps/www`, `apps/exact`; `packages/ui-web`, `packages/chat-ui` | D15: Android is the only client |
| SCIM provisioning | `ScimConnectionBinding`, `ScimIdentityTombstone`, `ScimSubject`, `ScimUser`, `ScimProjectionGrant`, `ScimGroup`, `ScimGroupMember` | no enterprise directory sync; users and spaces only (D9) |
| OAuth / API provider | `OauthClient`, `OauthResource`, `OauthClientResource`, `OauthRefreshToken`, `OauthAccessToken`, `OauthConsent`, `OauthClientAssertion`, `Jwks`, `ApiKey` | Lonora exposes no third-party API; MCP OAuth is a *client* (ported as `ln_mcp_oauth_sessions`) |
| Organizations beyond spaces | `Organization`, `OrganizationModelConnection`, `OrganizationLogin`, `OrganizationLoginGrant`, `Member`, `Invitation` | D9: users, spaces, members only, inside one installation; OWNER DECISION (2026-12-04) OD-3: one isolated installation per customer, permanently, managed centrally by Lonora Cloud |
| Meetings | `MeetingSession`, `MeetingAllowanceUse`, `MeetingCalendarConnection`, `MeetingCalendarAuthorization`, `MeetingCalendarRule`, `MeetingCalendarBooking` | not in scope |
| Messaging channels (Slack, Telegram, …) | `MessagingIdentity`, `MessagingChannel`, `MessagingChannelMember`, `MessagingLinkCode`, `MessagingOutbound`, `MessagingInstallation`, `MessagingInstallSession` | the Android app is the only surface (D15); Lonora's Telegram code is DELETED (12#3) |
| Bring-your-own model and provider connections | `UserModelCredential`, `ModelOAuthSession`, `FreeByokTier`, `UserModelPreference`, `UserModelRoleChoice`, `SpaceModelRoleChoice`, `SpaceModelPreference` | D8; OWNER DECISION (2026-12-04) OD-1: the company manages models, providers and keys centrally; customers never bring keys or pick models |
| Stripe billing, plans, packs and credit lots | `BillingAccount` (`schema.prisma:L762-L790`), `ModelCreditLot` (`L3274-L3289`); `rakazo:packages/adapters/src/providers/billing/stripe/*`, `apps/api/src/billing/{billing,billing-webhook,checkout-lease,byok-terms,trial-outcome,referrals,partner-sales,credit-codes,plan-start-emails}.ts`; checkout, webhook and portal routes | OWNER DECISION (2026-12-04): a fixed monthly subscription plus a non-expiring prepaid balance, paid over the staff-verified USDT TRC-20 rail of the Lonora Cloud site; no Stripe, plans, tiers, monthly allocations, packs, lots, expiries, trials, referrals or unmetered production mode (07, §9.17) |
| Voice provider choice | `UserVoiceCredential`, `UserVoicePreference`, `SpaceVoicePreference`, `SpeechCost` | one STT/TTS configured in the admin panel (D16); voice is charged to the balance at the admin's voice rates (07) |
| Credential vault | `VaultCredential`, `VaultCredentialBot`, `VaultCredentialLimit` | secrets are `ln_secrets` only (D13) |
| Agent import from other products | `AgentImport`; `rakazo:packages/core/src/agent-import/*` | not in scope; skills are `ln_agent_skills` (D7; `TaughtSkill` is merged there per `02 §4.5`) |
| Browser profiles across sessions | `BrowserProfile` | the browser lives in the agent computer home (D12) |
| Plugin marketplace | `PluginSubmission`, `CapabilityInstall`, `CapabilityInstallSpace`, `McpServerSpace`, `AgentSkillSpace` | no marketplace; MCP servers and skills are added per space/agent directly |
| Growth, consent and survey | `AiDataConsent`, `AiDataDecline`, `SignupSurvey`, `ReferralCode`, `Referral`, `PartnerSale`, `AccessGrant`, `ComputerAllowanceGrant` | product-growth features outside the owner's spec |
| Audit and security event export | `AuditEvent`, `AuditEventForwarding`, `SecurityEvent`, `BillingAuditEvent` | not in scope; Lonora logging (`lonora_logging`) stays — see `15#3` |
| Misc. Rakazo services | `TrustedLinkSite`, `FeedbackReport` (storage; the `feedback` tool is ported, 02 §6.2), `CallPushDevice`, `WorkActivityToken`, `WorkActivityStartToken`, `HomeDeletionNotice`, `ComputerUpdate`, `ComputerHomeVersion`, `ComputerRun`, `SpaceKey`, `SpaceInvite` (see `15#6`), `IntegrationProviderConfig`, `TaskCallback`, `BotDeletion`, `RateLimit`, `Verification`, `DeploymentSettings` (Lonora configures everything in the Lonora Cloud admin panel, OWNER DECISION (2026-12-04) OD-4), `SpaceMemoryConfig` (external memory provider, D7) | iOS-specific push (`CallPushDevice`, `WorkActivity*`), Rakazo-specific operations, or covered by existing Lonora code (rate limits, verification) |
| Tools without a Lonora counterpart | `service_call`, `create_space`, `task_catalog`, `organize_bot`, `set_child_instructions`, `set_child_bot_model` | 02 §6.2, 02#3 |
| Rakazo `Task` and `Lease` models | `Task`, `Lease` | **12#15**: default not ported (helpers use `ln_threads.kind='helper'`; leases live on `ln_runs` and `ln_computer_execution_leases`) |

Where a source note recommended porting one of these (or recommended keeping a Lonora system that `00` deletes), `00`/`02` win and the note is ignored.

---

## 14. Deletion order and dependency notes

Deletions are the last step of each subsystem's replacement and the bulk happens in Phase 9. The old (v1) code must keep running for every deployment that has not cut over (`00 §6`), so **v1-live** code is removed only after the last deployment cut over and one release has passed (`compat-shim(after v0.3.0)`).

### 14.1 Order

| Step | When | What is removed | Precondition |
|---|---|---|---|
| 1 | Phase 0 | historical docs moved to `docs/archive/` (11.2) | `13` merged |
| 2 | Phase 4 | v2 path stops using delegation: `trade_execute` under v2 goes through `approvals/gate.py`, `trading_mode`/grants/activation reviews/drift are not consulted on v2 | approval tests + financial suite green; **12#13** decides how v1 keeps its checks meanwhile |
| 3 | Phase 4 | Gateway steps `activation_reviews`, `approval_drift` stop scheduling under v2 | step 2 |
| 4 | Phases 5–8 | each REPLACED module stays importable for v1; new code must not import it (enforced by an import-lint rule in `14`) | — |
| 5 | Phase 9, per deployment | quiescence (00 §6.2): reconciliation until no journal row is `reserved/submitted/uncertain`; pending trade-approval and owner-action cards withdrawn without execution | broker reachable; `check_execution_recovery` green |
| 6 | Phase 9, per deployment | data migrations (§15) | step 5 |
| 7 | Phase 9, after the last deployment cut over | **code removal, in this order**: (a) API routes and WebSocket handlers marked DELETED (after `compatibility.json` allows); (b) `lonora_tools` handlers marked DELETED; (c) old engine modules (`tool_loop`, `model_runtime`, `executor`, `runtime`, `context/*`, every GenUI file in §9.16, `tasks`, `workspace_*`, …); (d) Gateway package and deleted steps; (e) `lonora_trading` delegation modules (`agent_permission`, `account_authority`, `authority_verdict`, `approval_drift`, `delegation`, `ticket_transfer`, `picture`, `morning_brief`, `weekly_report`, `opportunities`, `decision_readiness`); (f) `lonora_db` repository modules marked DELETED; (g) contracts marked DELETED; (h) whole packages: `memory`, `providers`, `voice`, `automation`, `channels`, `llm-usage`, `adapter-kit`, `workspace`, `cli`; (i) TS packages (12#4); (j) tests per §11.3 in the same change as their subject | steps 5–6 on every deployment |
| 8 | next release | deferred-drop migrations (`# deferred`) for every DROP table and column in §6.1 and `02 §4` | step 7 released |

### 14.2 Known import dependencies (cut before deleting)

| Dependent (KEPT) | Imports (to delete) | Cut |
|---|---|---|
| `lonora_trading/execution.py` L29, L36 | `account_authority.require_account_execution`, `agent_permission.acting_agent`/`require_operation_permission` | remove in step 7(e) after 12#13 is implemented |
| `lonora_trading/execution.py` L240–L244, L578 | `opportunities.link_pending_operation` (`request.thesis_id`) | stop writing links in Phase 4, delete with `opportunities.py` (`10 §13.4`) |
| `lonora_trading/execution.py` L42 | `ownership.management_target` | KEPT (ownership is SIMPLIFIED, not deleted) |
| `lonora_trading/broker_recovery.py` L27 | `picture.ticket_openers` | move the helper into `ownership`/`journal` before deleting `picture` |
| `lonora_gateway/service.py` | many DELETED steps | removed with the Gateway (step 7(d)) |
| `apps/api/.../routes/opportunities.py`, `app_opens.py`; `tools/opportunity.py`, `tools/trading_decision.py`, `tools/trade.py` | `lonora_trading.opportunities` / `picture` | removed with the routes/tools in 7(a)–(b) |
| `lonora_agent/context/{builder,picture}.py`, `steering.py`, `collaboration/agent_create.py` | trading `picture`/`ownership` helpers | removed with the old engine in 7(c) |
| `apps/android/lib/state/reply_stream.dart` | comment cites `packages/core/src/reply-stream.ts` | update the comment with 12#4 |

### 14.3 Data that must move before a drop

| Source | Target | Owner doc |
|---|---|---|
| `ln_owners`, `ln_owner_identities`, `owner_id` columns | `ln_users`, `ln_spaces`, `ln_space_members`, `ln_user_identities`, `space_id`/`user_id` | 02 §4.1 |
| `ln_memory`, `ln_owner_profile`, `ln_owner_signals`, `ln_semantic_memory`, `ln_knowledge_links`, `ln_agent_goals` | `ln_memory_documents` | 06 §Migration |
| `ln_skills`, `ln_skill_versions`, `ln_skill_package_files` | `ln_agent_skills` | 06 |
| `ln_routines`, `ln_market_watches`, `ln_market_wake_receipts` | `ln_routines` (new columns, `kind='watch'`) | 08, 10 |
| `ln_tickets` (incl. continuous tasks), `ln_boards`, `ln_scratchpad` | `ln_tickets` + `ln_ticket_comments`, `ln_boards`, `ln_scratchpad_items`; open tasks → ticket + memory summary | 08 |
| `ln_groups` | `ln_chat_groups`, `ln_chat_group_members` | 08 |
| `ln_mcp_connections`, `ln_integrations` | `ln_mcp_servers`, `ln_agent_mcp_servers`, `ln_connections` | 09 |
| `ln_secrets` | re-encrypted rows | 09 |
| `ln_artifacts` (resource) | `ln_artifacts` table | 09 |
| `ln_usage` | `ln_usage_records` (`billing='legacy-v1'`) | 07 |
| Lonora Cloud `payments` (one row per account) | `payments` many rows per account (`kind='subscription'`; `verified` if the account is `active`, else `submitted`) and `subscriptions` | 07, §9.17 |
| `ln_messages.rich_content`, `ui_submit`, `ui_follow_up` origins | text blocks from the `content` fallback; GenUI-origin user messages become automated user messages | 11 §3.6 |
| `ln_settings` | `ln_space_settings`, `ln_user_settings` | 02 §4.6 |
| Owner money limits (`execution_quality` policy) | `ln_trading_limits` | 10 |
| `ln_trading_opportunities`, decision records (`ln_effect_receipts` keys `decision:<id>` + events) | memory documents | 10 §13.4 |
| Agents in Full mode / with grants | **nothing transferred**; `require_approval` rule + one-time card (D5) | 05, 10 |
| Trading journal, receipts, deals, closed trades | stay in place (`space_id` added) | 10 |

---

## 15. Notes overridden by `00`/`02`

| Source note recommendation | Decision applied here |
|---|---|
| Keep approval drift / renew cards, `trading_mode` Full/Ask, mandates, ticket ownership transfer between agents (trading notes) | DELETED (D4, D5); 12#2 for `ticket_transfer` |
| Delete `positions_manage_all` | DELETED (02 §6.2 updated; `10#1`) |
| "~37 Gateway steps" | 36 declared steps plus one runtime liveness record for the run lane (§7) |
| Rakazo memory scope `bot`/`user` | named `bot`/`shared` per `02 §4.5` |
| Keep `SOUL.md`, constitution or policy chapters as "personality" | DELETED (D3); personality text is ported from Rakazo prompts (04) |
| Keep a mandatory "always ask" class or separate financial authorization for trades | Not kept. OWNER DECISION (2026-12-04) OD-2: Rakazo approvals exactly; user-set limits in `ln_trading_limits`; execution correctness, broker-result verification and duplicate prevention stay (P-1–P-7) |
| Lonora Cloud is temporary; consolidate customers into one multi-tenant deployment later | Not kept. OWNER DECISION (2026-12-04) OD-3: one isolated installation per customer, permanently; Lonora Cloud provisions, updates, monitors and bills |
| Keep Pages out of scope | Not kept. OWNER DECISION (2026-12-04) OD-5: Pages ported (09 §9) |
| Sell credits through Stripe Checkout with plans and packs (earlier draft of 07) | Not kept. OWNER DECISION (2026-12-04): subscription plus prepaid balance on the existing USDT rail (§9.17) |

---

## 16. Unresolved (this document)

Each item below is a detail that was not verified or not decided by a topic document; Codex implements the default. None is an open owner question (the only open owner question in the package is `15#1`).

1. **12#1** `broker_manage` action set. Largely settled by `10 §2.6`: the owner-message refusal is REPLACED by the approval gate (consequential); whether `deploy` counts as money-mutating is `10#6`. Default: keep the tool as listed in `02 §6.2`; remove only actions `10` names as delegation-only.
2. **12#2** `lonora_trading/ticket_transfer.py` (moving position ownership between agents). Default: DELETED; positions belong to the trading account, and any agent with the tool may manage them under the approval gate. Same default as `10#14` (which keeps it as attribution only if `08` needs reassignment on agent archive).
3. **12#3** Telegram signal-channel listening (`market/telegram_watch.py`, `tools/telegram*.py`, `adapters/channels/telegram*`, `db/telegram_pairing.py`, skill `following-signal-channels`, Gateway step `telegram_channels`). Default: DELETED (messaging channels not ported). An owner who needs it later can connect a Telegram MCP server through D13.
4. **12#4** TypeScript workspaces (`packages/contracts/src/*.ts`, `packages/core/src/*.ts`, `packages/ui-tokens`, `tests/core/*.test.ts`, `biome.json`, `pnpm-workspace.yaml`, `turbo.json`). Default: DELETED in Phase 9, except `packages/ui-tokens` if Android design tokens are generated from it (check the Android build before deleting).
5. **12#5** Gateway step `thread_prefs` (`thread_prefs_tick`: `publish_committed` + `apply_message_events`). Default: DELETED; publication becomes the post-commit NOTIFY and unread state comes from `ln_thread_reads`. If `apply_message_events` updates a preference that `ln_thread_prefs` still needs, that update moves into the message insert transaction.
6. **12#6** `ln_agent_tool_usage` (not named in `02`). Default: deferred drop; tool use is visible through `ln_external_effects` and `ln_usage_records`.
7. **12#7** `ln_peer_messages` and `ln_collaboration_sessions` resources (not named in `02`). Default: open collaboration sessions are closed at quiescence; rows are not migrated and are dropped (deferred). `08` may override.
8. **12#8** `ln_voice` resource and voice-note/call-log rows. Default: not migrated; dropped (deferred). Transcribed voice notes already exist as message text.
9. **12#9** Codex-branch edits to broker adapters and kept trading modules that may be bug fixes. Default: none taken; each candidate needs its own change, test and P-1–P-7 review.
10. **12#10** `lonora_db/operational_state.py`. Resolved by `10 §5.2`: SIMPLIFIED into a `trading` turn-data note (`unresolved_operations_note`) listing unresolved journal rows.
11. **12#11** Slash commands (`context/command.py`, prompts `command_search`, `command_skill`, `command_summary`, `command_task`, `test_slash_commands`). Default: DELETED; the Android composer sends plain text.
12. **12#12** Market relationships (`market/relationships.py`, `tools/relationships.py`, `contracts/relationships.py`). `10` keeps them as `market_relationship_record`/`market_relationship_read`; its open wording point is `10#9`. Default: KEPT as `10` lists them.
13. **12#13** How the door stays correct for v1 while v2 stops consulting delegation. Default: the v1 caller performs its authority checks through the optional `authorization` callback that `execute` already accepts (`execution.py` L146) and awaits at L171–L172 and inside `before_send` at L304–L305, so the door itself imports no delegation module; `10` confirms.
14. **12#14** `floorplan/*` (architecture JSON). Decided in `13 §9`; this map follows it. Default if `13` leaves it open: regenerate after Phase 9.
15. **12#15** Rakazo `Task` and `Lease` models. Default: not ported (02 §4 has no `ln_tasks`/`ln_leases`).
16. **12#16** `lonora_workspace/relay.py` in the computer. Default: DELETED unless `10` needs read-only broker data from inside the computer.
