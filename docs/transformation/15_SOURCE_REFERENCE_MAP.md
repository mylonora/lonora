# 15 — SOURCE REFERENCE MAP

**Scope.** This document pins the source revisions every other document refers to, records the licence position and attribution duties for code and text ported from Rakazo and its dependencies, explains how to use a pinned reference when the working tree has moved on, and gives per-topic tables that point from each concept to its Rakazo reference (path, lines, symbol), its current Lonora location and the document section that specifies the change. It ends with two indexes: every Rakazo Prisma model (165) with its Lonora fate, and every Lonora table with its target. It contains no implementation instructions of its own.

**Depends on:** `00` (§0 pinned revisions and reconcile rule, decisions), `02` (target names), `03`–`11` (the sections referenced), `12` (verdicts).

**Pinned commits:** Rakazo `a66c7260ea706b1342096a2a7c30850c1cdcad68`, Lonora `daee88175241ae10913f83d3a55612e4241145ee` (Codex branch `87394fe1b070214a7df135c86bd90cb9f57dcc05`).

Unresolved points are numbered `15#n` and collected in §8.

---

## 1. Revisions

| Source | Ref | Commit / version | Date | Notes |
|---|---|---|---|---|
| Rakazo `elie222/rakazo` | `main` | `a66c7260ea706b1342096a2a7c30850c1cdcad68` | 2026-12-04 16:12:39 +0200 | apps: `api`, `cli`, `desktop`, `exact`, `mobile`, `web`, `worker`, `www`; packages: `adapter-kit`, `adapters`, `auth`, `chat-ui`, `contracts`, `core`, `db`, `i18n`, `logging`, `memory`, `page-kit`, `testkit`, `ui-tokens`, `ui-web` |
| Lonora `mylonora/lonora` | `origin/main` | `daee88175241ae10913f83d3a55612e4241145ee` | 2026-12-02 02:21:06 +0000 | Python packages under `packages/*/src/lonora_*`; Android under `apps/android` |
| Lonora Codex branch | `origin/codex/adaptive-agent-lifecycle` | `87394fe1b070214a7df135c86bd90cb9f57dcc05` | 2026-12-04 14:11 UTC | one commit ahead of `daee8817`; 129 files, +3,868 / −1,184; not merged (D19, `12 §12`) |
| `@earendil-works/pi-agent-core` (npm) | — | `1.7.0` | — | MIT; `author: "Mario Zechner"`; repository `github.com/earendil-works/pi`; the tarball ships `README.md`, `dist/`, `package.json` and **no licence file** |
| `@earendil-works/pi-ai` (npm) | — | `1.7.0` | — | MIT; same author and repository; no licence file in the tarball |
| `@earendil-works/pi-ai` (npm), earlier | — | `1.6.0` | — | source of Lonora's current `packages/providers/src/lonora_providers/models.json` (credited in Lonora `THIRD_PARTY_NOTICES.md` §"Model list") |
| Rakazo, earlier revision already credited by Lonora | — | `2d666c4e98db201c1f7988e09e76a52db20cea69` | — | UI primitives and design tokens (Lonora `THIRD_PARTY_NOTICES.md` L118–L122) |

Checks used to confirm the pins (read-only):

```
git -C <rakazo> rev-parse HEAD                      # a66c7260…
git -C <lonora> rev-parse origin/main               # daee8817…
git -C <lonora> diff --stat daee8817 87394fe1 | tail -1   # 129 files changed
npm view @earendil-works/pi-agent-core@1.7.0 license      # MIT
```

---

## 2. License

### 2.1 Rakazo

| Item | Finding | Status |
|---|---|---|
| `rakazo:LICENSE` | Apache License 2.0, 178 lines; appendix line `Copyright 2026 Rakazo contributors` | VERIFIED |
| `rakazo:package.json` | `"license": "Apache-2.0"` | VERIFIED |
| `rakazo:NOTICE` | 29 lines. Credits OpenMausBot (`github.com/milind-soni/OpenMausBot`, Copyright 2026 Milind Soni and OpenMausBot contributors, Apache-2.0) for `packages/core/src/agent-import/grok-bot.ts`, which in turn adapts `hermes-official-plugins` (Copyright (c) 2026 Nous Research, MIT; full MIT text reproduced in the NOTICE) | VERIFIED |

The code credited in Rakazo's `NOTICE` (agent import) is **not ported** (`12 §13`). Apache-2.0 §4(d) still requires that a derivative work's NOTICE carries the attribution notices of the Work's NOTICE file, so Lonora reproduces Rakazo's `NOTICE` text verbatim inside its own notices file (00 §0).

### 2.2 Lonora

| Item | Finding | Status |
|---|---|---|
| `lonora:LICENSE` | Apache License 2.0, 178 lines, **byte-identical to `rakazo:LICENSE`**, including the appendix line `Copyright 2026 Rakazo contributors` | VERIFIED (`cmp` reports no difference) — **15#1** |
| `lonora:pyproject.toml` | `license = "Apache-2.0"` (L10) | VERIFIED |
| `lonora:THIRD_PARTY_NOTICES.md` | 322 lines. L1: "Lonora incorporates modified UI primitives and design tokens from Rakazo." Credits nanobot (MIT, revision `fbb61a37…`, full notice in `packages/agent-runtime/resources/bootstrap/LICENSE.nanobot`), Hermes Agent (MIT, several adapted parts), Rakazo at `2d666c4e…` (L118–L122, Apache-2.0), Tampletgrok (Apache-2.0), KLineChart/TradingView (Apache-2.0), MetaApi SDK, tiktoken (MIT), Telethon (MIT, "Telegram channel reading"), Thesys OpenUI (MIT), and pi-ai 1.6.0 model data (MIT, L278 ff., "Copyright (c) Mario Zechner, the package's `author`"). | VERIFIED |

### 2.3 Attribution obligations for this transformation

| Obligation | Source of the duty | What Lonora does (Phase 0 unless stated) |
|---|---|---|
| Keep a copy of the Apache-2.0 licence | Apache-2.0 §4(a) | `LICENSE` stays. |
| Carry Rakazo's NOTICE | Apache-2.0 §4(d) | Add a "Rakazo" section to `THIRD_PARTY_NOTICES.md`: source URL, revision `a66c7260…`, "Copyright 2026 Rakazo contributors, Apache License 2.0", a statement that portions of Lonora (agent engine port, run orchestration, prompts, approvals, memory, autonomy, tool registry, communication model, Pages) are derived from Rakazo, and the full text of `rakazo:NOTICE`. |
| Mark modified files | Apache-2.0 §4(b) | Every Python module that ports Rakazo logic or text starts with `# Derived from Rakazo (Apache-2.0): <rakazo path>` (00 §0); prompt modules always carry it (00 §3 rule 9). Where one module ports several Rakazo files, list each path on its own header line. |
| Keep upstream copyright notices | Apache-2.0 §4(c) | Do not remove notices that ported text carries. |
| MIT notice for the Pi engine port | MIT licence of `pi-agent-core`/`pi-ai` 1.7.0 | `lonora_agent/engine/*` is a Python port of `pi-agent-core` (`dist/agent-loop.js`, `dist/agent.js`) and `pi-ai` (`dist/api/transform-messages.js`). Add a "Pi" section to `THIRD_PARTY_NOTICES.md` with the copyright line and the MIT permission notice, following the existing pi-ai 1.6.0 section (the package ships no licence file) — **15#2**. Each engine module starts with `# Derived from @earendil-works/pi-agent-core 1.7.0 (MIT): <dist path>`. |
| Remove credits for code that is deleted | accuracy | When Phase 9 deletes code credited in `THIRD_PARTY_NOTICES.md` (Hermes-derived stop gates, tool search, context compaction, provider recovery, memory edits; OpenUI/GenUI; Telethon channel reading; nanobot bootstrap), remove or narrow those sections in the same change. Keep the pi-ai model-data section only while `models.json` exists (it is replaced by the billing configuration of the Lonora Cloud admin panel, OWNER DECISION (2026-12-04), D8). |
| Lonora's own licence | 00 §0 | Lonora remains Apache-2.0; the copyright holder line is **15#1**. |

---

## 3. How to use a reference (reconcile rule, 00 §0)

1. Every Lonora path:line below is at `daee8817`. Before editing, run `git diff daee8817 -- <path>`. If the symbol moved or changed, find its current equivalent and continue; do not redo the investigation.
2. Rakazo references describe the reference behavior at `a66c7260`. They need not be re-read unless the citing document marks the point **UNRESOLVED**.
3. Line ranges are inclusive. A symbol name always wins over a line number if the two disagree.
4. A Rakazo path without a package prefix in a topic document means `packages/adapters/src/<path>`; the tables below always give the full path.
5. Status legend:
   - **V** — VERIFIED while writing this document: the path exists at the pinned commit and the symbol was found at the stated line.
   - **P** — path VERIFIED to exist; the line range comes from the investigation notes and was not re-checked symbol by symbol.
   - **I** — INFERRED: the reference was not confirmed (path, symbol or lines). Check before relying on it.

Prefixes: `rk:` = Rakazo repository root; `ln:` = Lonora repository root. `RA` = `rk:packages/adapters/src`; `LA` = `ln:packages/agent-runtime/src/lonora_agent`; `LT` = `ln:packages/trading/src/lonora_trading`; `LD` = `ln:packages/db/src/lonora_db`; `LTo` = `ln:packages/tools/src/lonora_tools`.

---

## 4. Per-topic reference tables

Column "Doc" names the topic document and the subject inside it (section numbers are owned by those documents).

### 4.1 Agent harness — engine and runtime (03)

| Concept | Rakazo reference | St | Lonora today | St | Doc |
|---|---|---|---|---|---|
| Agent loop (outer/inner, finish turn, prepare next turn) | `@earendil-works/pi-agent-core@1.7.0` `dist/agent-loop.js` L84–L213, L348–L639 (npm tarball; Rakazo's dependency, `00 §0`) | P | `LA/tool_loop.py` (`finish_turn` L305, `persist` L134, `hand_back_if_draining` L146, `unique_call_ids` L240) | V | 03 · engine loop |
| `Agent` class: `steer`, `followUp`, `abort`, `prompt`, `continue` | `pi-agent-core dist/agent.js` L124–L276 | P | — (no equivalent) | — | 03 · engine agent |
| Message transform between providers | `pi-ai dist/api/transform-messages.js` L38–L212 | P | `LA/model_runtime.py` (`model_turn` L33) | V | 03 · messages |
| `AgentRuntime` port | `rk:packages/adapter-kit/src/interfaces.ts` L450–L457 (`interface AgentRuntime` at L450) | V | `ln:packages/adapter-kit/src/lonora_adapter_kit/interfaces.py` | P | 03 · runtime port |
| `AgentRunRequest` | `rk:packages/adapter-kit/src/types.ts` L742–L868 (`interface AgentRunRequest` at L742) | V | `LA/context/builder.py` `build_context` L65 | V | 03 · runtime port |
| `ConnectorTool` | `rk:packages/adapter-kit/src/types.ts` L354–L371 (`interface ConnectorTool` at L354) | V | `LTo/base.py` (timeouts L16–L17, effect sets L50–L51) | V | 03, 09 · tool definition |
| `AgentRuntimeEvent` union | `rk:packages/adapter-kit/src/types.ts` L965–L1029 | P | `LA/loop_outcomes.py`, `LA/progress.py` | P | 03 · runtime events |
| `AgentUsage` | `rk:packages/adapter-kit/src/types.ts` L914–L938 | P | `ln:packages/llm-usage/src/lonora_llm_usage/models.py` | P | 03, 07 · usage |
| Model error classes | `rk:packages/adapter-kit/src/model-errors.ts` L4–L31 | P | `ln:packages/adapter-kit/src/lonora_adapter_kit/model_errors.py` | P | 03 · errors |
| `PiAgentRuntime.run` | `RA/runtime/pi/pi-runtime.ts` (1,417 lines) L177–L189, L482–L579, L671–L811, L880–L1066, L1237–L1381 | P | `LA/model_runtime.py`, `LA/tool_loop.py` | P | 03 · pi runtime |
| Silent tool continuations cap | `RA/runtime/pi/pi-runtime.ts` L137 `MAX_SILENT_TOOL_CONTINUATIONS = 3` | V | — | — | 03 · pi runtime |
| Tool wrapper (checkpoint, budget, pause tools) | `RA/runtime/pi/tools/pi-runtime-tools.ts` (1,006 lines) L359–L760 | P | `LA/tool_dispatch.py`, `LA/tool_batch.py` | P | 03 · tool wrapper |
| Tool calls per turn (env `MAX_TOOL_CALLS_PER_TURN`) | `RA/runtime/pi/tools/pi-runtime-tools.ts` L71 | V | `ln:apps/api/src/lonora_api/env.py` L89 `maximum_tool_rounds` (default 24) — deleted (D1) | V | 03 · limits |
| Tool result text limit | `RA/runtime/pi/pi-runtime-limits.ts` L70 `TOOL_RESULT_TEXT_LIMIT = 12_000`; other limits L7, L9, L15, L16 | V (L70) / P | `LTo/tool_results.py` | P | 03 · tool results |
| Provider retry delays / empty reply / self-recovery | `RA/runtime/pi/pi-runtime-fallback.ts` L64 `MODEL_PROVIDER_RETRY_DELAYS_MS = [2_000, 8_000, 20_000]`, L66 `EMPTY_REPLY_RETRIES = 2`, L158 `MAX_SELF_RECOVERIES_PER_RUN = 3` | V | `LA/model_recovery.py`, `ln:packages/providers/src/lonora_providers/resilience.py` | P | 03 · stream fallback |
| History → model messages | `RA/runtime/pi/pi-runtime-history.ts` L34, L40, L281–L434 | P | `LA/context/history.py` | P | 03 · history |
| Turn transcript replay | `RA/runtime/pi/pi-runtime-transcript.ts` L63–L96 | P | `LA/loop_restore.py` | P | 03 · checkpoint |
| Thinking activity | `RA/runtime/pi/stream/pi-thinking-activity.ts` L8–L29 | P | — | — | 03 · stream wrappers |
| Runtime context policy | `RA/runtime/context/runtime-context.ts` L187–L875 | P | `LA/context_engine.py` (`STATE_KEY` L73) | V | 03, 06 · context policy |
| History compaction | `RA/runtime/context/history-compaction.ts` L53 `COMPACTION_BATCH_SIZE = 50`, L55, L125, L216 ff. | V (L53) / P | `LA/context/compaction.py`; Gateway step `history` | P | 03, 06 · compaction |
| Usage normalisation and cost caps | `RA/runtime/pi/usage/pi-usage.ts` L343–L666, L681–L710 | P | `ln:packages/llm-usage/src/lonora_llm_usage/store.py` | P | 03, 07 · usage |
| Model selection in runtime | `RA/runtime/pi/pi-runtime-models.ts` L55–L62, L84–L145 | P | `ln:packages/providers/src/lonora_providers/router.py` L198 ff., L417 ff. | P | 07 · model resolution |
| Subagent tool in runtime | `RA/runtime/pi/tools/pi-runtime-subagent.ts` L3 `MAX_PARALLEL_SUBAGENTS = 4` | V | `LA/collaboration/subagents.py` `spawn_subagent` L19 | V | 08 · subagents |

### 4.2 Agent harness — runs (03)

| Concept | Rakazo reference | St | Lonora today | St | Doc |
|---|---|---|---|---|---|
| Run states and allowed transitions | `rk:packages/core/src/runs/run-state.ts` (237 lines) L72–L99 | P | `ln:packages/core/src/lonora_core/run_state.py` `ALLOWED` L11 | V | 03 · run states |
| Steering continuation prompt | `rk:packages/core/src/runs/run-state.ts` L188 `STEERING_CONTINUATION_PROMPT` | V | `LA/continuation.py` | P | 03, 04 · steering |
| Fence | `rk:packages/core/src/runs/run-state.ts` L235 `nextFence` | V | `ln:packages/core/src/lonora_core/run_state.py` `next_fence` (L89–L90) | P | 03 · lease |
| Run triggers / error kinds | `rk:packages/contracts/src/runs/runs.ts` L33–L54, L59–L70 | P | `ln:packages/contracts/src/lonora_contracts/runs.py` | P | 03 · triggers |
| Send message (admit run, supersede queued) | `rk:apps/api/src/threads/thread-target.ts` L517 `sendThreadMessage` (to L1235); `rk:apps/api/src/threads/thread-send.ts` L29–L85 | V (L517) / P | `LD/messages.py` `send_message` L332, `admit_runs` L596, `admit_agent` L708 | V | 03 · admission |
| Stop | `rk:apps/api/src/threads/thread-stop.ts` L28–L30, L72–L212 | P | `LD/cancellation.py`, `LA/cancellation.py` | P | 03 · stop |
| Retry | `rk:apps/api/src/threads/thread-retry.ts` L94–L190 | P | `LD/run_retry.py` | P | 03 · retry |
| Start after commit / wakeups | `RA/runs/wakeups/run-wakeup.ts` L177–L230, L236–L502; `wake-run.ts` L10–L24; `wakeup.ts` L37–L52, L58–L227 | P | `LD/runs.py` `create_run` L163; `ln:packages/gateway/src/lonora_gateway/wake_dispatch.py` | V / P | 03 · start |
| Reconciler | `RA/runs/wakeups/job-reconciler.ts` L48–L110 (advisory lock through `RA/locks/advisory-lock.ts` L1–L21, forms `pair`/`joined`) | P | `ln:packages/gateway/src/lonora_gateway/watchdog.py`, `recovery.py` | P | 03 · reconciler — the lock id `1380019075` cited by a note was not found at the pinned commit (**15#4**) |
| Claim / lease | `LD/runs.py` `claim_next` L329, `require_lease` L440, `release_leases` L636 (Lonora today) ↔ `rk:packages/db/src/runs/lease-signals.ts` | P | `LD/runs.py` (lines as stated) | V | 03 · claim |
| Run execution / executor | `RA/runs/lifecycle/run-execution.ts` L78–L135; `RA/runs/executor/executor.ts` L29–L123 | P | `LA/executor.py` L60–L89, L92 ff., L207 ff. | P | 03 · executor |
| Attempts and heartbeat | `RA/runs/lifecycle/run-attempt.ts` L45 `RUN_HEARTBEAT_MS = 60_000`, L59–L100, L313–L388 | V (L45) / P | `LD/runs.py` `checkpoint` L473; `MAX_RUN_RECOVERIES = 5` L38 | V | 03 · attempts |
| Lifecycle and completion | `RA/runs/lifecycle/run-lifecycle.ts` L447–L471, L496–L627; `run-complete.ts` L122–L250 | P | `LD/runs.py` `complete_run` L503, `fail_run` L595, `quarantine_run` L675 | V | 03 · finalize |
| Chat wait | `RA/runs/lifecycle/chat-wait.ts` L17 `CHAT_WAIT_MS = 5 * 60_000` | V | — | — | 03 · chat wait |
| Turn | `RA/runs/turn/run-turn.ts` L48–L163, L173–L217, L247–L270, L368–L383; `run-model-turn.ts` L39–L406; `run-turn-tools.ts` L72–L247 | P | `LA/tool_loop.py` L485–L841 | P | 03 · turn |
| Pause (waiting_input / takeover) | `RA/runs/turn/run-turn-pause.ts` L24–L75, L93–L153 | P | `LTo/runtime_control.py` (`wait_for_input`), `LA/offers.py` | P | 03, 11 · asks |
| Run assembly | `RA/runs/assembly/run-assembly.ts` L24–L122 | P | `LA/context/builder.py` `build_context` L65 | V | 03, 04 · assembly |
| Events append / seq | `rk:packages/db/src/threads/events.ts` L435–L665, L666–L769, L819–L962, L964–L1022 | P | `LD/events.py` `publish_committed` L28; `ln:packages/bus/src/lonora_bus/durable_events.py` `stream_events` L10 | V | 03, 11 · events |
| Asks | `rk:packages/db/src/threads/thread-ask.ts` L236–L658, L873–L975 | P | `LD/owner_actions.py` | P | 11 · asks |
| Steering rows | `rk:packages/db/src/threads/thread-steering.ts` L45–L230, L320–L437 | P | `LA/steering.py` `owner_steering_pending` L23, `merge_steering` L29 | V | 03 · steering |
| Turn checkpoint | `rk:packages/db/src/runs/run-turn-checkpoint.ts` L11, L40–L112 | P | `LD/runs.py` `checkpoint` L473 | V | 03 · checkpoint |
| Cancel runs | `rk:packages/db/src/runs/cancel-runs.ts` | P | `LD/cancellation.py` | P | 03 · stop |
| Stuck work | `rk:packages/core/src/runs/stuck-work.ts` L6 `STUCK_WORK_NOTIFY_AFTER_MS = 4 h`, L10 `STUCK_WORK_EXPIRE_AFTER_MS = 24 h` | V | `ln:packages/gateway/src/lonora_gateway/watchdog.py` | P | 03, 08 · stuck work |
| Effect key | `rk:packages/core/src/node/approval-effect-key.ts` L7–L70 | P | `LD/schema.py` `ln_effect_receipts` (L746) | V | 05 · effect ledger |
| Worker | `rk:apps/worker/src/index.ts` L86–L401, L124–L127 | P | `ln:apps/worker/src/lonora_worker/main.py`, `runtime.py`; Gateway `service.py` L47–L102 (36 steps), `iterations()` L461 | V | 03 · worker; 12 §7 |
| Design note | `rk:docs/run-execution.md` | P | — | — | 03 |

### 4.3 Personality and prompts (04)

| Concept | Rakazo reference | St | Lonora today | St | Doc |
|---|---|---|---|---|---|
| Per-turn instructions (36 blocks) | `RA/runs/assembly/run-instructions.prompt.ts` (626 lines) | V | `LA/context/builder.py`; `ln:packages/agent-runtime/resources/prompts/*.md` | P | 04 · run instructions |
| Reply rules | `RA/runs/assembly/run-replies.prompt.ts` | P | `LA/context/reply.py` | P | 04 · replies |
| Silent reply token | `RA/runs/assembly/silent-reply.ts` L4 `NO_RESPONSE = "NO_RESPONSE"` | V | `LTo/runtime_control.py` `group_silence` | P | 04, 08 · NO_RESPONSE |
| Automated message label | `RA/messaging/automated-messages.prompt.ts` L8 `AUTOMATED_MESSAGE_LABEL = "[Automated message from Rakazo, not from the user]"` | V | `LA/runtime_notices.py` | P | 04 · automated label (02 §6.1) |
| Continuation / approval continuation | `RA/runs/assembly/continuation.prompt.ts`, `approval-continuation.prompt.ts` | P | `LA/continuation.py` | P | 04 |
| Current time | `RA/runs/assembly/current-time.prompt.ts` | P | `LA/context/environment.py` | P | 04 |
| Memory context | `RA/memory/memory-context.prompt.ts` | P | `LA/context/memory.py` | P | 04, 06 |
| Scratchpad context | `RA/runtime/context/scratchpad-context.prompt.ts` | P | `LA/context/scratchpad.py` | P | 04, 08 |
| Compaction / replay prompts | `RA/runtime/context/history-compaction.prompt.ts`, `history-replay.prompt.ts` | P | `ln:packages/agent-runtime/resources/prompts/run_context_summary.md`, `consolidator_archive.md` | P | 04, 06 |
| Approval checker prompt | `RA/approvals/auto-review.prompt.ts` (338 lines) | P | — | — | 05 · checker |
| Background helpers prompt | `RA/tasks/background-helpers.prompt.ts` | P | `ln:packages/agent-runtime/resources/prompts/subagent_system.md` | P | 04, 08 |
| Routine prompts | `RA/routines/routine-run.prompt.ts` L1–L12, `strategic-initiative.prompt.ts` L17–L30 | P | `LA/context/routine.py` | P | 08 |
| Agent-to-agent prompt | `rk:packages/core/src/bots/bot-messages.prompt.ts` | P | `ln:packages/agent-runtime/resources/prompts/group_behavior.md` | P | 04, 08 |
| Skill prompt | `rk:packages/core/src/skills/agent-skill.prompt.ts` L7–L25; `RA/tools/builtin-skills.prompt.ts` L48–L83 | P | `LA/skills/instructions.py` | P | 06 |
| Tool definitions | `RA/tools/builtin-*.tool-definition.ts` | P | `LTo/*.py` | P | 04, 09 |
| Prompt version | `RA/runs/assembly/prompt-version.ts` L1–L155 | P | `ln:packages/agent-runtime/resources/system/manifest.json` (deleted, D3) | P | 04 · prompt version |
| Texts deleted (D3) | — | — | `resources/bootstrap/SOUL.md`, `resources/constitution/*.md`, `resources/system/lonora.md` | P | 04, 12 §4.5 |

### 4.4 Approvals and permissions (05)

| Concept | Rakazo reference | St | Lonora today (deleted unless stated) | St | Doc |
|---|---|---|---|---|---|
| Gate decision `deny/allow/judge/ask` | `rk:packages/core/src/runs/action-approval.ts` (898 lines) L816 `planActionGate`; L522–L686, L787–L803 (`rk:packages/core/src/runs/approval/action-approval.ts` is a 3-line re-export) | V (L816) / P | `LT/agent_permission.py` L35–L135, `LD/agent_permissions.py` L30–L272 | P | 05 · gate |
| Tool gate in the run | `RA/runs/tools/run-tool-gate.ts` (962 lines) L145 `gateToolCall`, L343–L366, L893–L962 | V (L145) / P | `LA/tool_guardrails.py` | P | 05 · gate integration |
| Tool request path | `RA/runs/tools/run-tools.ts` L206–L358; `run-tool-request.ts` L443–L775 | P | `LA/tool_dispatch.py` | P | 05 |
| Approval ask / expiry / effect | `RA/approvals/approval-ask.ts` L78–L295; `approval-expiry.ts` L12–L63; `approval-effect.ts` L529–L571 | P | `LD/trade_approvals.py`, `LT/approval_drift.py` | P | 05 · cards, ledger |
| Rule contracts | `rk:packages/contracts/src/integrations/approvals.ts` L9–L73 | P | `ln:packages/contracts/src/lonora_contracts/agent_permissions.py` | P | 05 · rules |
| Ask blocks | `rk:packages/contracts/src/threads/message-blocks.ts` (547 lines) L101–L112, L141–L484, L152–L212 | P | `ln:packages/contracts/src/lonora_contracts/owner_actions.py`, `genui*.py` | P | 05, 11 · blocks |
| Space approval settings | `rk:packages/db/src/bots/approval-settings.ts` | P | `LD/trading_mode.py` L31–L123 | P | 05 · modes |
| Rakazo models | `ActionApprovalRule` (schema L911), `ActionAutoReviewPreference` (L927), `UserActionApprovalRule` (L3372), `UserActionAutoReviewPreference` (L3385) | V | `ln_trade_approvals` (schema L1163), `ln_account_authorities` (L164), `ln_supervision_holds` (L1284) | V | 05 · data |
| Authority / verdict / delegation (deleted) | — | — | `LT/account_authority.py` L22–L223, `LT/authority_verdict.py` L23–L75, `LD/agent_binding.py` L12–L191, `LD/authority_lock.py` L7–L17, `LD/management_task.py` L42–L410 | P | 05, 12 §10 |
| Trade tool checks (to remove) | — | — | `LTo/trade.py` L66–L76, L173–L267, L398–L719, L754–L807, L810–L844, L861–L955, L1026–L1041, L1083–L1157 | P | 05, 10 |

### 4.5 Memory, context and skills (06)

| Concept | Rakazo reference | St | Lonora today | St | Doc |
|---|---|---|---|---|---|
| Markdown memory store | `rk:packages/memory/src/index.ts` (176 lines) L19 `class MarkdownMemoryStore` (to L170) | V | `LD/memory.py` `read_memory` L16, `memory_view` L50; `ln:packages/memory/src/lonora_memory/markdown_memory.py` | V / P | 06 · store |
| Memory tools / expiry | `RA/memory/memory-tools.ts`, `memory-expiry.ts`; `RA/runs/tools/run-tools-memory.ts` L104–L159, L177–L256 | P | `LTo/memory.py` L1–L120 | P | 06 · tools |
| Semantic provider interface (not ported) | `rk:packages/adapter-kit/src/interfaces.ts` L407–L448 | P | `ln:packages/memory/src/lonora_memory/semantic.py` | P | 06 · migration |
| Memory scope | `rk:packages/contracts/src/bots/bot-memory.ts` L58–L63 (`bot`/`user`) | P | — | — | 06 (named `bot`/`shared`, 02 §4.5) |
| Instructions limit | `rk:packages/contracts/src/bots/bot.ts` L130 `BOT_INSTRUCTIONS_MAX_LENGTH = 20000`; L27–L32 | V (L130) / P | `ln_agents.instructions` (schema L201) | P | 06 · update_agent |
| Skills | `rk:packages/core/src/skills/agent-skill.ts`; `RA/tools/skill-tools.ts` | P | `LA/skills/*` | P | 06 · skills |
| History retention | `rk:packages/db/src/history/history-retention.ts` L23–L29 | P | `LA/context/history.py` L27 | P | 06 · history tools |
| Session search | — | — | `LTo/session_search.py` | P | 06 · `search_history` |
| Context engine (deleted) | — | — | `LA/context_engine.py` L73–L122 | P | 06, 12 |
| Models | `MemoryDocument` (L2188), `MemoryRevision` (L2208), `AgentSkill` (L2109), `TaughtSkill` (L2065), `SpaceMemoryConfig` (L2668, not ported) | V | `ln_memory` (L504), `ln_owner_profile` (L514), `ln_owner_signals` (L537), `ln_memory_revisions` (L558), `ln_semantic_memory` (L1030), `ln_skills` (L931) | V | 06 · data |

### 4.6 Models and providers (07)

| Concept | Rakazo reference | St | Lonora today | St | Doc |
|---|---|---|---|---|---|
| Provider registry | `RA/models/model-provider-registry.ts` | P | `ln:packages/providers/src/lonora_providers/registry.py` | P | 07 |
| Deployment model | `RA/models/deployment-model.ts` L37–L69; `rk:packages/contracts/src/models/deployment-model.ts` | P | `ln:packages/providers/src/lonora_providers/default_model.py` | P | 07 · single model |
| Credit offerings | `RA/model-credits/offerings.ts` L1–L117 (upstream reads env `MODEL_CREDIT_OFFERINGS`) | P | — | — | 07 · offerings; Lonora takes them from the admin panel's `billing_config` via `billing_sync` (OWNER DECISION (2026-12-04)), never from env (§4.12) |
| Credit observer (reserve/settle) | `RA/models/credits/model-credit-observer.ts` L32–L116 | P | `ln:packages/core/src/lonora_core/model_pricing.py` L58, L73 | P | 07 · ledger |
| Credit ledger | `rk:packages/db/src/billing/model-credits.ts` L191–L310 | P | `ln:packages/contracts/src/lonora_contracts/usage.py` L9–L12 | P | 07 · ledger |
| Run model resolution | `RA/runs/turn/run-model.ts` | P | `ln:packages/contracts/src/lonora_contracts/model_routing.py` L13–L152 | P | 07 |
| Billing (upstream Stripe) | `RA/providers/billing/stripe/stripe-billing.ts` (1,261 lines), `stripe-invoice-refund.ts`, `stripe-emulator.ts`; `rk:apps/api/src/billing/{billing,billing-webhook,checkout-lease,byok-terms,trial-outcome,referrals,partner-sales,credit-codes,plan-start-emails}.ts` | V (paths) | — | — | **not ported (owner decision)**: OWNER DECISION (2026-12-04) — subscription plus prepaid balance over the Lonora Cloud USDT rail; no Stripe, plans, packs, trials or referrals (12 §13, §4.12) |
| Second opinion (deleted) | — | — | `LTo/consult.py` L30 | P | 07, 08 |
| Models | ported: `ModelCreditAccount` (L3183) → `ln_credit_accounts`, `ModelCreditEntry` (L3218) → `ln_credit_entries`, `UsageRecord` (L2611) → `ln_usage_records`; not ported (owner decision): `ModelCreditLot` (L3274), `BillingAccount` (L762), `Payment` (L1784, a bot paying a website) | V | `ln_usage` (L989) | V | 07 · data; Lonora adds `ln_subscription`, `ln_billing_config` |

### 4.7 Autonomy and multi-agent (08)

| Concept | Rakazo reference | St | Lonora today | St | Doc |
|---|---|---|---|---|---|
| Schedule tools | `RA/tools/schedule-tools.ts` (1,536 lines) L71, L617–L789 | P | `LTo/routine.py` L147–L169; `LTo/market_watch.py` | P | 08 · routines |
| Schedule computation | `rk:packages/core/src/routines/schedule.ts` | P | `LD/routines.py` `next_run` L22, `missed_occurrences` L36, `create_routine` L66 | V | 08 |
| Routine assembly | `RA/runs/assembly/run-routines.ts` L145–L383; `run-assembly-context.ts` L396–L460 | P | `ln:packages/automation/src/lonora_automation/runner.py` L6–L20 | P | 08 |
| Watches | `RA/routines/routine-watch.ts` L659–L797; `rk:packages/contracts/src/routines/routine-watch.ts` | P | `ln:packages/market/src/lonora_market/watchers.py`, `LD/market_watches.py` | P | 08, 10 · market watch |
| Strategic initiative (check-ins) | `RA/routines/strategic-initiative.ts` (332 lines) | P | — | — | 08 · check-ins |
| Routine failure pause | `RA/routines/routine-failure-pause.ts` L13 `ROUTINE_FAILURE_PAUSE_AFTER = 5` | V | — | — | 08 |
| Background helpers | `RA/tasks/background-helpers.ts` L34 import / L157 `MAX_PARALLEL_SUBAGENTS` check | V | `LTo/subagent.py` L36–L55; `LA/collaboration/subagents.py` L19 | P / V | 08 · run_subagent |
| Agent-to-agent messages | `RA/messaging/bot-messages.ts` L178–L455, L548–L588; `rk:packages/core/src/bots/bot-messages.ts` L17 `BOT_MESSAGE_MAX_HOPS = 100` | V (L17) / P | `LA/collaboration/peer_messages.py` `delegate_peer` L18; `LTo/message.py` L63–L71; `LA/collaboration/subagents.py` `MAX_DELEGATION_HOPS = 16` L78 | V / P | 08 · message_agent |
| Fleet tools | `RA/tools/builtin-fleet.tool-definition.ts` L113; `rk:packages/contracts/src/bots/builtin-tools.ts` L4–L16; `RA/bots/child-bots.ts` L65 | P | `LTo/agents.py` L337–L362, `LTo/supervision.py` L401–L551, `LTo/collaboration.py` L117–L142 | P | 08 · agents |
| Run notifications | `RA/runs/lifecycle/run-notifications.ts` L64–L118 | P | `ln:packages/gateway/src/lonora_gateway/push.py` | P | 08, 11 |
| Tickets | `RA/tasks/ticket-tools.ts` | P | `LTo/runtime_control.py` | P | 08 · tickets |
| Webhook trigger | `rk:apps/api/src/webhooks/webhook.ts` L60–L130 | P | `ln:apps/api/src/lonora_api/routes/webhook.py` | P | 08 |
| Tasks (deleted) | — | — | `LTo/tasks.py` L126–L165, `LA/tasks.py`, `LD/task_wait.py` | P | 08, 12 |
| Models | `Routine` (L1939), `ScratchpadItem` (L2046), `Board` (L3121), `Ticket` (L3135), `TicketComment` (L3164), `ChatGroup` (L1417), `ChatGroupMember` (L1439), `Task` (L1580, not ported) | V | `ln_routines` (L595), `ln_market_watches` (L1002), `ln_boards` (L981), `ln_tickets` (L985), `ln_groups` (L965) | V | 08 · data |

### 4.8 Computer and capabilities (09)

| Concept | Rakazo reference | St | Lonora today | St | Doc |
|---|---|---|---|---|---|
| Connector registry | `RA/integrations/connector-registry.ts` | P | `LTo/registry.py` L95–L100, L158–L200 | P | 09 · registry |
| Runtime tool assembly | `RA/runs/assembly/run-runtime.ts` L169–L246; `RA/runs/tools/run-tool-selection.ts` L147–L309; `RA/runs/assembly/run-assembly-capabilities.ts` L680–L900 | P | `LA/tool_exposure.py` `run_profiles` L33 | V | 09 · exposure |
| `find_tool`/`use_tool` | `RA/tools/builtin-tool-bridge.ts`; `RA/tools/lazy-tool-catalog.ts` | P | `LTo/tool_discovery.py`, `LTo/environment.py` | P | 09 |
| MCP | `RA/mcp/mcp-connector.ts` L411–L425; `mcp-tool-permissions.ts`; `mcp-transport.ts`; `mcp-oauth.ts` (also `rk:packages/auth/src/mcp-oauth.ts`) | P | `LTo/mcp.py` (L441), `ln:packages/adapters/src/lonora_adapters/mcp/policy.py` L392–L415 | P | 09 · MCP |
| Secrets | `RA/secrets/secrets.ts` L80–L192; `RA/secrets/bot-secret-request.ts` L205–L285 | P | `ln:packages/security/src/lonora_security/secrets.py` `SecretCipher` L29, `redact` L16 | V | 09 · secrets |
| Web guard and limits | `RA/web/web-ssrf.ts` L63–L113; `RA/web/web-limits.ts` L3–L9 (`MAX_WEB_FETCH_MAX_CHARS = 50_000` L6) | V (L3–L9) / P | `ln:packages/security/src/lonora_security/public_http.py`; `LTo/search.py` | P | 09 · web |
| Sandbox command | `rk:packages/core/src/node/sandbox-command.ts` L1–L2 | P | `LTo/terminal.py` | P | 09 |
| Computer for a run | `RA/runs/assembly/run-computer.ts` L51–L80 | P | `LA/workspace_driver.py` | P | 09 · lifecycle |
| Computer provider interface | `rk:packages/adapter-kit/src/interfaces.ts` L109–L290 | P | `ln:packages/workspace/src/lonora_workspace/client.py` | P | 09 |
| Providers / lifecycle / idle | `RA/computers/computer-providers.ts` L25–L44; `computer-lifecycle.ts` L228 ff.; `computer-idle.ts` | P | Gateway steps `workspace`, `workspace_stops` | V | 09 |
| Home storage | `RA/storage/home-object-store.ts` L105–L121 | P | `LD/workspace_given.py` | P | 09 · homes |
| Docker provider | `RA/providers/computer/docker/docker-sandbox.ts` | P | `ln:packages/workspace/src/lonora_workspace/supervisor.py` | P | 09 · supervisor |
| Supervisor service | `rk:infra/sandboxes/supervisor/src/index.ts` (60 lines) L29 port `SUPERVISOR_PORT ?? 7091` | V | — | — | 09 (02 corrected to `infra/sandboxes/supervisor`; 15#3 resolved) |
| Computer tools | `RA/runs/tools/run-tools-computer.ts` L556–L731; `RA/browser/browser-tools.ts` L20–L29 | P | `LTo/terminal.py`, `LTo/browser.py`, `LTo/browser_service.py` | P | 09 · tools |
| Egress (broker hosts blocked) | — | — | `ln:packages/workspace/src/lonora_workspace/egress.py` L65–L70; `netguard.py`; `ln:packages/core/src/lonora_core/broker_endpoints.py` | P | 09, 10 · P-7 |
| Models | `Computer` (L2266), `ComputerExecutionLease` (L2391), `AgentHome` (L2222), `Secret` (L2684), `AgentSecret` (L3095), `BotSecret` (L2928), `McpServer` (L2709), `BotMcpServer` (L2801), `McpOAuthSession` (L2757), `Connection` (L2138), `Artifact` (L2409) | V | `ln_secrets` (L688), `ln_mcp_connections` (L1022), `ln_integrations` (L1026), `ln_workspace_*` (L782–L849), `ln_artifacts` (L977) | V | 09 · data |

### 4.9 Native trading integration (10)

Rakazo has no trading code; the references are Lonora's (protected) and the Rakazo mechanisms that frame them.

| Concept | Rakazo frame | St | Lonora reference | St | Doc |
|---|---|---|---|---|---|
| The door (P-1) | tool goes through `planActionGate` then the effect ledger | V | `LT/execution.py` `class ExecutionService` L136, `execute` L140–L591; `authorization` parameter L146, awaited L171–L172 and L304–L305; `before_send` L300; `evaluate_execution` call in `before_send` | V | 10 · door |
| Delegation imports in the door (to cut) | — | — | `LT/execution.py` L29 `require_account_execution`, L36 `acting_agent`/`require_operation_permission`, `account_authority_id` at L147, L167, L191, L205–L216, L264, L349, L389–L399 | V | 10, 12 §10 |
| Thesis link (02#2) | — | — | `LT/execution.py` L240–L244, L578 `request.thesis_id` → `opportunities.link_pending_operation` | V | 10 |
| Idempotency (P-2) | effect key `run_id:tool:sha256(stable_json(args))` (`rk:packages/core/src/node/approval-effect-key.ts`) | P | `ln:packages/session/src/lonora_session/idempotency.py` `stable_id` L7, `request_hash` L11, `broker_operation_tag` L17; `LT/idempotency.py` `trade_fingerprint` L7, `operation_id` L17 | V | 10 · golden vectors |
| Journal | ExternalEffect states | P | `LD/trading_journal.py` `reserve_operation` L24, `anchor_operation` L53, `persist_result` L89 (notes: L24–L50, L89–L142, L145–L237) | V | 10 · journal |
| Never resend; reconcile (P-3) | 00 §3 rule 11 overrides Rakazo retries | — | `LT/reconciliation.py` `send_lock_key` L57, `sender_gone` L62, `reservation_abandoned` L111, `before_send_target` L119 (notes: L46–L78, L145–L188, L223–L287, L298–L364); `LT/broker_recovery.py` `reconcile_broker_account` L47 (to L175); `LT/target_state.py` | V | 10 · uncertain |
| Verification (P-4) | — | — | `LT/verification.py` `verify_effect` L14 (to L114) | V | 10 |
| Preflight / admission / sizing (P-4) | — | — | `LT/preflight.py` `preflight` L12; `LT/admission.py` `AdmissionBlocked` L59, `REDUCING_ACTIONS` L68 (notes L59–L236); `LT/position_sizing.py` `calculate_position_size` L23, `position_size` L151 | V | 10 |
| Owner limits (P-5, D6) | — | — | `LT/execution_quality.py` `evaluate_execution` L27; `ln:packages/contracts/src/lonora_contracts/execution_quality.py` L15–L17 | V / P | 10 · `ln_trading_limits` |
| Owner attestation | ask block | P | `LT/owner_controls.py` `attest_operation` L20 (to L58) | V | 10, 11 |
| Broker connection | — | — | `LT/connections.py` `verified_identity` L21, `connect_account` L32 (to L103) | V | 10 |
| MetaApi adapter | — | — | `ln:packages/adapters/src/lonora_adapters/brokers/metaapi.py` L118–L119, L240–L285, L347–L362, L1037–L1181, L1183–L1304 | P | 10 |
| Market health | — | — | `ln:packages/market/src/lonora_market/health.py` L89–L225; `instruments.py` L22–L26 | P | 10 |
| Broker relay | — | — | `ln:packages/gateway/src/lonora_gateway/broker_relay.py` L50–L68; Gateway step `broker_relay` 0.2/60 s | P / V | 10 |
| Owner order routes | — | — | `ln:apps/api/src/lonora_api/routes/trading.py` L115–L124, L155, L214, L238 | P | 10, 11 |
| Order-path egress (P-7) | MCP/computer egress guard | P | `ln:packages/adapters/src/lonora_adapters/mcp/policy.py` L392–L415; `LTo/mcp.py` L441; `ln:packages/workspace/src/lonora_workspace/egress.py` L65–L70 | P | 10 · P-7 |
| Codex economics | — | — | branch `87394fe1` only (absent on `daee8817`): `packages/trading/src/lonora_trading/economics.py` (`TickValues`, `tick_values`, `bounded_positive`, `broker_tick_values`, `modeled_pnl`, `broker_required_margin`) | V | 10, 12 §12 |
| Owner-held operations on Android | — | — | `ln:apps/android/lib/core/storage/held_operations.dart` L1–L30 | P | 10, 11 |

### 4.10 Communication and mobile (11)

| Concept | Rakazo reference | St | Lonora today | St | Doc |
|---|---|---|---|---|---|
| Event kinds | `rk:packages/contracts/src/threads/events.ts` L4–L52 | P | `ln:packages/contracts/src/lonora_contracts/events.py` | P | 11 · events |
| Thread message contract | `rk:packages/contracts/src/threads/thread-message.ts` L44–L61 | P | `ln_messages` (schema L290) | V | 11 · blocks |
| Message persistence | `rk:packages/db/src/threads/messages.ts` L376–L427 | P | `LD/messages.py` `send_message` L332 | V | 11 |
| Event stream | `rk:packages/db/src/threads/event-stream.ts` L17–L40 | P | `LD/events.py` `publish_committed` L28; `LD/streaming.py` `MAX_STREAM_CHARS = 60000` L11 | V | 11 · `{cursor}` |
| Progress | `RA/runs/lifecycle/run-progress.ts` L268–L295; `user-progress.ts` | P | `LA/progress.py`, `LA/public_stream.py` | P | 11 · progress |
| `message_user` | `RA/runs/tools/run-tools-messaging.ts` L287–L330; `RA/runs/assembly/run-messages.ts` L107–L110; `RA/tools/builtin-conversation.tool-definition.ts` L145–L185 | P | `LTo/owner_actions.py`; Codex `reply_to_owner` | P / V | 11 |
| Client subscription / snapshot | `rk:packages/core/src/threads/thread-subscription.ts` L21–L244; `thread-snapshot-events.ts` L94–L414 | P | `ln:apps/android/lib/core/realtime/event_stream.dart`, `lib/state/reply_stream.dart` | P | 11 · Android |
| Push | `RA/notifications/expo-push.ts` L40–L66; `rk:packages/adapter-kit/src/types.ts` L1367–L1385 | P | `ln:packages/gateway/src/lonora_gateway/push.py`; `ln:packages/adapters/src/lonora_adapters/channels/expo_push.py` | P | 11 · FCM |
| Voice | `rk:apps/api/src/calls/voice.ts` L918–L995; `rk:packages/core/src/calls/call-session.ts` L81–L93 | P | `ln:packages/voice/src/lonora_voice/sessions.py` L26; `LTo/incoming_call.py` | P | 11 · voice |
| Mobile client reference | `rk:apps/mobile/lib/**` (e.g. `thread/send/thread-send.ts`, `calls/call-session.ts`, `settings/approval-settings.ts`) | P | `ln:apps/android/lib/**` | P | 11 |
| Background polling (deleted) | — | — | `ln:apps/android/lib/platform/background/background_sync.dart` L1–L8, L71–L75 | P | 11, 12 §11.1 |
| Models | `Thread` (L1452), `ThreadRead` (L1490), `Message` (L1507), `PrunedMessageNonce` (L1549), `Event` (L1561), `PushRegistration` (L189), `NotificationPreference` (L2655) | V | `ln_threads` (L267), `ln_messages` (L290), `ln_events` (L461), `ln_push_devices` (L66) | V | 11 · data |

### 4.11 Rakazo built-in tool → definition file → Lonora predecessor

Names were read from the `name:` fields of the seven definition files at `a66c7260` (`find_tool`/`use_tool` are the constants `FIND_TOOL`/`USE_TOOL`, `RA/tools/builtin.tool-definition.ts` L34–L35; the meta-tool runtime is `RA/runtime/pi/tools/pi-runtime-use-tool.ts`). Verdicts follow `02 §6.2` and `12 §5`, `§13`. 97 tools: 69 ported (including renamed), 28 not ported. All rows VERIFIED for the Rakazo side. The Lonora `trading` connector tools have no Rakazo definition file and are listed in `02 §6.2` and `10`.

| Rakazo tool | Definition file | Lonora v2 name | Lonora predecessor (deleted when ported) | Verdict |
|---|---|---|---|---|
| `find_tool` | `RA/tools/builtin.tool-definition.ts` | same | `LTo/tool_discovery.py`, `LTo/environment.py` | ported |
| `use_tool` | `RA/tools/builtin.tool-definition.ts` | same | `LTo/registry.py` (`tool_call`) | ported |
| `message_agent` | `RA/tools/builtin.tool-definition.ts` | — | — | not ported (external agents; name reused for `message_bot`) |
| `connect_agent` | `RA/tools/builtin.tool-definition.ts` | — | — | not ported |
| `respond_agent_connection` | `RA/tools/builtin.tool-definition.ts` | — | — | not ported |
| `attach_file` | `RA/tools/builtin-computer.tool-definition.ts` | same | `LTo/workspace_export.py`, `LTo/artifacts.py` | ported |
| `browser_act` | `RA/tools/builtin-computer.tool-definition.ts` | same | `LTo/browser.py`, `LTo/browser_service.py` | ported |
| `browser_navigate` | `RA/tools/builtin-computer.tool-definition.ts` | same | `LTo/browser.py` | ported |
| `browser_snapshot` | `RA/tools/builtin-computer.tool-definition.ts` | same | `LTo/browser.py` | ported |
| `computer_act` | `RA/tools/builtin-computer.tool-definition.ts` | same | — | ported (new) |
| `computer_observe` | `RA/tools/builtin-computer.tool-definition.ts` | same | — | ported (new) |
| `connect_app` | `RA/tools/builtin-computer.tool-definition.ts` | same | `LTo/mcp.py` | ported |
| `generate_image` | `RA/tools/builtin-computer.tool-definition.ts` | — | — | not ported (02#4) |
| `generate_video` | `RA/tools/builtin-computer.tool-definition.ts` | — | — | not ported |
| `launch_app` | `RA/tools/builtin-computer.tool-definition.ts` | same | — | ported (new) |
| `list_files` | `RA/tools/builtin-computer.tool-definition.ts` | same | `LTo/terminal.py` | ported |
| `open_path` | `RA/tools/builtin-computer.tool-definition.ts` | same | — | ported (new) |
| `read_file` | `RA/tools/builtin-computer.tool-definition.ts` | same | `LTo/terminal.py` | ported |
| `request_takeover` | `RA/tools/builtin-computer.tool-definition.ts` | same | — | ported (new) |
| `shell` | `RA/tools/builtin-computer.tool-definition.ts` | same | `LTo/terminal.py` | ported |
| `user_computer_act` | `RA/tools/builtin-computer.tool-definition.ts` | — | — | not ported |
| `user_computer_list` | `RA/tools/builtin-computer.tool-definition.ts` | — | — | not ported |
| `user_computer_observe` | `RA/tools/builtin-computer.tool-definition.ts` | — | — | not ported |
| `user_computer_shell` | `RA/tools/builtin-computer.tool-definition.ts` | — | — | not ported |
| `write_file` | `RA/tools/builtin-computer.tool-definition.ts` | same | `LTo/market_analysis.py` (`market_candles_to_workspace`) | ported |
| `add_mcp_server` | `RA/tools/builtin-conversation.tool-definition.ts` | same | `LTo/mcp.py` (`mcp_connections`) | ported |
| `ask_user` | `RA/tools/builtin-conversation.tool-definition.ts` | same | `LTo/runtime_control.py` (`wait_for_input`), `LTo/owner_actions.py` | ported |
| `delete_shared_memory` | `RA/tools/builtin-conversation.tool-definition.ts` | same | `LTo/memory.py` | ported |
| `forget_secret` | `RA/tools/builtin-conversation.tool-definition.ts` | same | `LTo/secrets.py` | ported |
| `generate_secret` | `RA/tools/builtin-conversation.tool-definition.ts` | same | `LTo/secrets.py` | ported |
| `list_secrets` | `RA/tools/builtin-conversation.tool-definition.ts` | same | `LTo/secrets.py` | ported |
| `message_user` | `RA/tools/builtin-conversation.tool-definition.ts` | same | `LTo/owner_actions.py` (`owner_notify`); Codex `reply_to_owner` | ported |
| `remember` | `RA/tools/builtin-conversation.tool-definition.ts` | same | `LTo/memory.py` | ported |
| `remove_mcp_server` | `RA/tools/builtin-conversation.tool-definition.ts` | same | `LTo/mcp.py` | ported |
| `render_plot` | `RA/tools/builtin-conversation.tool-definition.ts` | same | — | ported (new) |
| `request_secret` | `RA/tools/builtin-conversation.tool-definition.ts` | same | `LTo/secrets.py`, secret cards | ported |
| `save_page` | `RA/tools/builtin-conversation.tool-definition.ts` (L267–L314) | same | — | ported (new; OWNER DECISION (2026-12-04) OD-5, 09 §9, §4.13) |
| `secret_request` | `RA/tools/builtin-conversation.tool-definition.ts` | same | `LTo/secrets.py` | ported |
| `show_products` | `RA/tools/builtin-conversation.tool-definition.ts` | — | — | not ported (purchases) |
| `archive_bot` | `RA/tools/builtin-fleet.tool-definition.ts` | `archive_agent` | `LTo/supervision.py` (`agent_control`) | ported |
| `create_child_routine` | `RA/tools/builtin-fleet.tool-definition.ts` | same | `LTo/routine.py` | ported |
| `create_group` | `RA/tools/builtin-fleet.tool-definition.ts` | same | groups resource | ported |
| `create_space` | `RA/tools/builtin-fleet.tool-definition.ts` | — | — | not ported |
| `feedback` | `RA/tools/builtin-fleet.tool-definition.ts` | same | — | ported (new) |
| `handoff_to_bot` | `RA/tools/builtin-fleet.tool-definition.ts` | `handoff_to_agent` | — | ported (new) |
| `list_fleet` | `RA/tools/builtin-fleet.tool-definition.ts` | `list_agents` | `LTo/agents.py` (`list_agents`) | ported |
| `message_bot` | `RA/tools/builtin-fleet.tool-definition.ts` | `message_agent` | `LTo/message.py` (`peer_send`) | ported |
| `organize_bot` | `RA/tools/builtin-fleet.tool-definition.ts` | — | — | not ported (02#3) |
| `post_to_group` | `RA/tools/builtin-fleet.tool-definition.ts` | same | — | ported |
| `run_subagent` | `RA/tools/builtin-fleet.tool-definition.ts` | same | `LTo/subagent.py`, `LTo/consult.py` | ported |
| `set_child_bot_model` | `RA/tools/builtin-fleet.tool-definition.ts` | — | — | not ported (02#3) |
| `set_child_instructions` | `RA/tools/builtin-fleet.tool-definition.ts` | — | — | not ported (02#3) |
| `skill_create` | `RA/tools/builtin-fleet.tool-definition.ts` | same | `LTo/skills.py` | ported |
| `skill_delete` | `RA/tools/builtin-fleet.tool-definition.ts` | same | `LTo/skills.py` | ported |
| `skill_read` | `RA/tools/builtin-fleet.tool-definition.ts` | same | `LTo/skills.py`, `LTo/skill_access.py` | ported |
| `skill_update` | `RA/tools/builtin-fleet.tool-definition.ts` | same | `LTo/skills.py` | ported |
| `spawn_bot` | `RA/tools/builtin-fleet.tool-definition.ts` | `create_agent` | `LTo/agents.py` (`agent_create`) | ported |
| `update_bot` | `RA/tools/builtin-fleet.tool-definition.ts` | `update_agent` | — (API only today) | ported |
| `update_group` | `RA/tools/builtin-fleet.tool-definition.ts` | same | `LTo/runtime_control.py` (`group_silence`) | ported |
| `update_preferences` | `RA/tools/builtin-fleet.tool-definition.ts` | same | — | ported (new) |
| `claim_email_address` | `RA/tools/builtin-memory.tool-definition.ts` | — | — | not ported (email) |
| `delete_email` | `RA/tools/builtin-memory.tool-definition.ts` | — | — | not ported (email) |
| `forget_memory` | `RA/tools/builtin-memory.tool-definition.ts` | same | `LTo/memory.py` | ported |
| `read_email` | `RA/tools/builtin-memory.tool-definition.ts` | — | — | not ported (email) |
| `read_history` | `RA/tools/builtin-memory.tool-definition.ts` | same | `LTo/session_search.py` | ported |
| `recall_memory` | `RA/tools/builtin-memory.tool-definition.ts` | same | `LTo/memory.py`, `LTo/knowledge.py` | ported |
| `reflect_memory` | `RA/tools/builtin-memory.tool-definition.ts` | same | `LTo/memory.py` | ported |
| `save_memory` | `RA/tools/builtin-memory.tool-definition.ts` | same | `LTo/memory.py` | ported |
| `search_history` | `RA/tools/builtin-memory.tool-definition.ts` | same | `LTo/session_search.py` | ported |
| `send_email` | `RA/tools/builtin-memory.tool-definition.ts` | — | — | not ported (email) |
| `cloud_agent_cancel` | `RA/tools/builtin-services.tool-definition.ts` | — | — | not ported |
| `cloud_agent_launch` | `RA/tools/builtin-services.tool-definition.ts` | — | — | not ported |
| `cloud_agent_reply` | `RA/tools/builtin-services.tool-definition.ts` | — | — | not ported |
| `cloud_agent_status` | `RA/tools/builtin-services.tool-definition.ts` | — | — | not ported |
| `paid_request` | `RA/tools/builtin-services.tool-definition.ts` | — | — | not ported (purchases) |
| `purchase_status` | `RA/tools/builtin-services.tool-definition.ts` | — | — | not ported (purchases) |
| `request_purchase` | `RA/tools/builtin-services.tool-definition.ts` | — | — | not ported (purchases) |
| `service_call` | `RA/tools/builtin-services.tool-definition.ts` | — | — | not ported |
| `web_fetch` | `RA/tools/builtin-services.tool-definition.ts` | same | `LTo/search.py` | ported |
| `web_search` | `RA/tools/builtin-services.tool-definition.ts` | same | `LTo/search.py` | ported |
| `board_tickets` | `RA/tools/builtin-work.tool-definition.ts` | same | `LTo/runtime_control.py` | ported |
| `call_user` | `RA/tools/builtin-work.tool-definition.ts` | same | `LTo/incoming_call.py` (`owner_call_request`) | ported |
| `end_call` | `RA/tools/builtin-work.tool-definition.ts` | same | `LTo/incoming_call.py` | ported |
| `schedule_cancel` | `RA/tools/builtin-work.tool-definition.ts` | same | `LTo/routine.py`, `LTo/market_watch.py` | ported |
| `schedule_create` | `RA/tools/builtin-work.tool-definition.ts` | same | `LTo/routine.py`, `LTo/market_watch.py`, `LTo/tasks.py` | ported |
| `schedule_list` | `RA/tools/builtin-work.tool-definition.ts` | same | `LTo/routine.py`, `LTo/market_watch.py` | ported |
| `schedule_update` | `RA/tools/builtin-work.tool-definition.ts` | same | `LTo/routine.py`, `LTo/market_watch.py` | ported |
| `scratchpad_add` | `RA/tools/builtin-work.tool-definition.ts` | same | `LTo/scratchpad.py` | ported |
| `scratchpad_complete` | `RA/tools/builtin-work.tool-definition.ts` | same | `LTo/scratchpad.py` | ported |
| `scratchpad_list` | `RA/tools/builtin-work.tool-definition.ts` | same | `LTo/scratchpad.py` | ported |
| `scratchpad_remove` | `RA/tools/builtin-work.tool-definition.ts` | same | `LTo/scratchpad.py` | ported |
| `scratchpad_update` | `RA/tools/builtin-work.tool-definition.ts` | same | `LTo/scratchpad.py` | ported |
| `task_catalog` | `RA/tools/builtin-work.tool-definition.ts` | — | — | not ported |
| `ticket_comment` | `RA/tools/builtin-work.tool-definition.ts` | same | `LTo/runtime_control.py` | ported |
| `ticket_create` | `RA/tools/builtin-work.tool-definition.ts` | same | `LTo/runtime_control.py` | ported |
| `ticket_get` | `RA/tools/builtin-work.tool-definition.ts` | same | `LTo/runtime_control.py` | ported |
| `ticket_update` | `RA/tools/builtin-work.tool-definition.ts` | same | `LTo/runtime_control.py` | ported |

### 4.12 Lonora Cloud site and host — billing, payments, installation API, admin (07, 12 §9.17)

OWNER DECISION (2026-12-04): Lonora Cloud is KEPT and extended; it holds the subscription authority, payment verification and the versioned billing configuration, and the installation reaches it through `POST /api/installation`. All rows are Lonora (`ln:`) at `daee8817`; `cs` = `ln:cloud/site`. Rakazo has no counterpart (its Stripe billing, §4.6, is not ported).

| Concept | Lonora reference | St | Change (12 §9.17) | Doc |
|---|---|---|---|---|
| Site tables | `cs/schema.sql` (112 lines): `accounts` L3–L25 (status `pending/approved/provisioning/active/rejected/suspended`), `sessions` L27–L32, `audit` L34–L41, `rate` L43–L47, `provision_jobs` L50–L59, `settings` L64–L69 (USDT owner decision 2026-11-27, comment L61–L63), `payments` L70–L74 (`account_id` PK, `tx` UNIQUE, `submitted_at`), `broker_accounts` L78–L82, `broker_audit` L84–L91, `settings_jobs` L95–L102, `identities` L105–L112 | V | `payments` many rows per account (`kind`, `option_id`, `price_usd`, `credit_micros`, `months`, `status`, `reason`, `decided_*`); new `subscriptions`, `balance_adjustments`, `installation_billing`, `billing_config_versions`; `settings` key `billing_config` | 07 · site |
| Payment rules | `cs/functions/_lib/payment.js` (20 lines): `WALLET` L3, `TX` L4 (64 hex), `WAITING` L5, `paymentSettings` L7–L11, `customerPayment` L14–L20 | V | both kinds; prices from `billing_config` | 07 · payments |
| Customer payment submit | `cs/functions/api/payment.js` `onRequestPost` L6–L22 (same origin, rate limit, `bad_state` unless waiting, `tx_used`, upsert on `account_id`) | V | insert a `submitted` row; allowed at any subscription state | 07 · payments |
| Account page data | `cs/functions/api/me.js` (9 lines) L5–L9 `payment: customerPayment` | V | subscription, period end, last reported balance, payments | 07 |
| Installation key check | `cs/functions/_lib/installation.js` `installation()` L12–L26 (Bearer `<handle>.<secret>`, SHA-256 in `/srv/lonora/broker-keys`, account `active`) | V | unchanged; authenticates `billing_sync`, `payment_submit` | 07 · installation API |
| Installation API | `cs/functions/api/installation.js` `onRequestPost` L15–L47: `workspace_start`/`workspace_start_program` L21–L25, `password` L26–L31, `identity` L32–L45 | V | add `billing_sync`, `payment_submit`; delete `workspace_start_program` | 07 · installation API |
| Installation-side client pattern | `ln:apps/api/src/lonora_api/sign_in_ways.py` `tell_site` L153–L175 (`urljoin(LONORA_BROKER_PROVISIONER_URL, "installation")`, Bearer key); `ln:cloud/host/customer.sh` `broker_key` L62–L70 writes both variables (L63–L64) | V | the worker's `billing_sync` client follows it | 07 · sync |
| Admin settings | `cs/functions/api/admin/settings.js` GET L6–L8, POST L10–L26 (`wallet`, free-text `price`) | V | `price` removed; new `admin/billing.js`, `admin/payments.js`, `admin/subscriptions.js` | 07 · admin |
| Admin accounts | `cs/functions/api/admin/accounts.js` `STATUSES` L5, GET L7–L32 (single `payments` row read at L28) | V | latest payments, subscription, last report | 07 · admin |
| Activation | `cs/functions/api/admin/decide.js` `MOVES` L6–L13, `onRequestPost` L25–L78 (one-click activate L32–L39, delete L40–L55) | V | activation follows the first verified subscription payment | 07 · activation |
| Operator keys | `cs/functions/_lib/operator.js` `OPERATOR_SETTINGS` L9–L20, `deliveredEnv` L24–L32, `publishedSettings` L35–L39, seal/unseal L45–L69 (AES-256-GCM, `SETTINGS_KEY`), `operatorSettings` L72–L83, `setOperatorSetting` L86–L102, `operatorValue` L105–L109; `cs/functions/api/admin/operator.js` GET L8–L10, POST L12–L22 | V | provider keys delivered as `LONORA_PROVIDER_KEY_<NAME>`; Telegram API id/hash removed (12#3) | 07 · provider keys |
| Settings delivery and provisioning | `cs/functions/_lib/provision.js` (182 lines): `host()` L59–L69, `startWorkspace` L71–L74, `startProvisioning` L85–L132, `deliverSettings` L156–L178 (`/srv/lonora/site/operator.env`, then `customer.sh settings`) | V | provider-program start removed; delivery after key changes | 07, 09 |
| Admin panel page | `cs/public/admin/index.html` (272 lines): `#pay` L75–L82, `#ops` L83–L88, payment rows L204–L206, pill L212, `loadPay` L228–L235, `OPS` L236–L243, `loadOps` L245–L262 | V | Billing settings, Payments queue, Account billing | 07 · admin |
| Public site | `cs/public/index.html` (4,594 lines): plans preview L1276–L1307, FAQ "Who pays for the AI model?" L1322, PLANS page L1595–L1755 (tiers L1607–L1672, FAQ L1741), own-model-key card L1796, terms L1912, `#acctPay` L2043–L2053, pay form L2623–L2648 (POST `/api/payment`); `cs/public/i18n/*.json` (13 locales; e.g. `fr.json` L193, L377) | V | subscription plus prepaid balance; BYOK and plan text removed | 07, 13 |
| Site tests | `cs/tests/payment.test.js` (66), `site.test.js` (255), `provision.test.js` (299), `signin.test.js` (248), `broker.test.js` (255), `server.test.js` (37), `languages.test.js` (42), `harness.js` (67) | V | payment tests rewritten; new billing tests | 07 · tests |
| Host script | `ln:cloud/host/customer.sh` (345 lines): `OPERATOR_SETTINGS` L74, `merge_operator` L75–L84 (value `[A-Za-z0-9._:-]*`), `settings()` L158–L166, `workspace` start/start-program L181–L202, sudoers L256, dispatch L335–L340 | V | admit `LONORA_PROVIDER_KEY_*`, widen the value pattern; delete `start-program` | 07, 09 |
| Routing constraint | `ln:cloud/host/server.mjs` `handle` L61–L75 (only `^/api(/[a-z]+)+$` is routed, L66) | V | new function files use lowercase names | 07 |
| Cloud decisions | `ln:docs/cloud/DECISIONS.md` (66 lines): D6 L11, D7 L12, D52–D54 L13–L15, D27/D28/D30/D31 L21–L24, D33 L30, D39 L36, D49 L37, D41 L43, D42 L44, D43 L45, D45 L46, D46 L52, D48 L53, D50 L54, D51 L55, company and legal L61–L66 | V | rewritten (13 §10.9): D6/D41 overridden, D46/D48 kept, D55–D61 added | 13 |
| Cloud runbook | `ln:cloud/site/README.md` (103 lines): BYOK sentence L12, operator keys L36–L45 / L69–L73, payment L85, workspace provider program L51 / L88, tests L103 | V | edited (13 §10.5) | 13 |

### 4.13 Pages (09, 11)

OWNER DECISION (2026-12-04), OD-5: ported with Rakazo's architecture. Upstream description: `01 §4.10`. Lonora names: package `packages/agent-runtime/src/lonora_agent/pages/`, route `apps/api/src/lonora_api/routes/pages.py`, tables in §5.

| Concept | Rakazo reference | St | Lonora today | St | Doc |
|---|---|---|---|---|---|
| Product behaviour | `rk:docs/pages.md` (63 lines) | V | — | — | 09 · Pages |
| Data | `rk:packages/db/prisma/schema.prisma` L2446–L2610 (`Page` L2446 … `PageRevisionRequest` L2590) | V | — | — | 09 · Pages data |
| Contracts and limits | `rk:packages/contracts/src/artifacts/pages.ts` (133 lines): L6, L7, L9, L25–L27, L38, visibility L53, shared path L115 | V | — | — | 09 |
| Tool definition | `RA/tools/builtin-conversation.tool-definition.ts` L267–L314 (`save_page`) | V | — | — | 09 · `save_page` |
| Tool handler | `RA/runs/tools/run-tools-pages.ts` (537 lines): `listPages` L73, `holdSharedPageSave` L195, `savePage` L270, `pageTools` L533; dispatch `RA/runs/tools/run-tool-request.ts` L616 | V | — | — | 09, 05 (held saves) |
| Prompt clause | `RA/runs/assembly/run-instructions.prompt.ts` L517 | V | — | — | 04 block 23 |
| Message block | `rk:packages/contracts/src/threads/message-blocks.ts` L437–L443 (`page`) | V | — | — | 11 · blocks |
| Page kit | `rk:packages/page-kit/src`: `compile.ts` L4, L38; `validate.ts` L83, L262; `guide.ts`; `runtime.tsx`; `runtime-build.ts` L9 | V | — | — | 09 |
| Review | `rk:packages/core/src/pages/review.ts` (78 lines) | P | — | — | 09 |
| Sandbox and viewer | `rk:packages/core/src/computers/artifact-sandbox.ts` L13, L24, L35, L42, bridge L97–L138 | V | — | — | 09, 11 |
| API | `rk:apps/api/src/content/pages.ts` (597 lines; L115, L166, L214, L262, L283, L386, L466, L530, L546, L574), `page-collaboration.ts`, `page-revisions.ts`, `page-apps.ts`, `page-app-routes.ts`, `page-ask.ts`, `page-web-app.ts` | V | — | — | 09 · API |
| Mobile viewer | `rk:apps/mobile/components/media/sandboxed-html-preview.tsx` (100 lines), `apps/mobile/app/page.tsx` (285), `apps/mobile/lib/pages/pages.ts` (223) | V | `ln:apps/android/lib/features/rich/**` (no page viewer today) | P | 11 · WebView |
| Adapters | `RA/pages/{page-revision.ts,page-revision.prompt.ts,page-image.ts,page-app-icon.ts}`; `rk:packages/db/src/pages/{page-collaboration,page-images,page-reader-state}.ts` | P | — | — | 09 |

---

## 5. Rakazo Prisma model index (165 models)

Source: `rk:packages/db/prisma/schema.prisma` at `a66c7260` (165 `model` blocks; line = the `model` line). **Ported** = a Lonora table in `02 §4` takes its role; **not ported** = left out with the reason in `12 §13`. Totals: 57 ported, 108 not ported (after the OWNER DECISIONS (2026-12-04): the eight `Page*` models ported; `BillingAccount`, `ModelCreditLot` and `Payment` not ported). St: V = the model exists at the stated line and the target is named in `02 §4`; I = the target is this document's mapping because `02` does not name the model (**15#5**).

| L | Model | Fate | Lonora target / reason | St |
|---|---|---|---|---|
| 10 | `AiDataConsent` | not ported | growth/consent (12 §13) | V |
| 24 | `AiDataDecline` | not ported | growth/consent (12 §13) | V |
| 38 | `User` | ported | `ln_users` (from `ln_owners`) | V |
| 156 | `SignupSurvey` | not ported | growth (12 §13) | V |
| 168 | `Session` | ported | `ln_sessions` | V |
| 189 | `PushRegistration` | ported | `ln_push_devices` (`provider=fcm`) | V |
| 204 | `CallPushDevice` | not ported | iOS call push (12 §13) | V |
| 218 | `WorkActivityToken` | not ported | iOS live activity (12 §13) | V |
| 235 | `WorkActivityStartToken` | not ported | iOS live activity (12 §13) | V |
| 251 | `EmailSend` | not ported | email (12 §13) | V |
| 261 | `UserDevice` | not ported | user computer (12 §13) | V |
| 282 | `UserDeviceConnection` | not ported | user computer (12 §13) | V |
| 294 | `Account` | ported | `ln_user_identities` | V |
| 314 | `Verification` | not ported | Lonora auth keeps its own (12 §13) | V |
| 327 | `Passkey` | ported | `ln_device_credentials` (sign-in only) | V |
| 347 | `OauthClient` | not ported | OAuth provider (12 §13) | V |
| 395 | `OauthResource` | not ported | OAuth provider (12 §13) | V |
| 416 | `OauthClientResource` | not ported | OAuth provider (12 §13) | V |
| 431 | `OauthRefreshToken` | not ported | OAuth provider (12 §13) | V |
| 462 | `OauthAccessToken` | not ported | OAuth provider (12 §13) | V |
| 491 | `OauthConsent` | not ported | OAuth provider (12 §13) | V |
| 510 | `OauthClientAssertion` | not ported | OAuth provider (12 §13) | V |
| 517 | `Jwks` | not ported | OAuth provider (12 §13) | V |
| 531 | `ApiKey` | not ported | OAuth/API provider (12 §13) | V |
| 565 | `ScimConnectionBinding` | not ported | SCIM (12 §13) | V |
| 585 | `ScimIdentityTombstone` | not ported | SCIM (12 §13) | V |
| 602 | `ScimSubject` | not ported | SCIM (12 §13) | V |
| 615 | `ScimUser` | not ported | SCIM (12 §13) | V |
| 648 | `ScimProjectionGrant` | not ported | SCIM (12 §13) | V |
| 671 | `ScimGroup` | not ported | SCIM (12 §13) | V |
| 690 | `ScimGroupMember` | not ported | SCIM (12 §13) | V |
| 707 | `RateLimit` | not ported | Lonora API rate limiter kept (12 §13) | V |
| 716 | `Organization` | not ported | organizations (12 §13) | V |
| 746 | `OrganizationModelConnection` | not ported | organizations / BYOK (12 §13) | V |
| 762 | `BillingAccount` | not ported | Stripe customer record; not ported (owner decision): no card processor (12 §13) | V |
| 792 | `ReferralCode` | not ported | growth (12 §13) | V |
| 801 | `Referral` | not ported | growth (12 §13) | V |
| 817 | `PartnerSale` | not ported | growth (12 §13) | V |
| 831 | `AccessGrant` | not ported | growth (12 §13) | V |
| 852 | `ComputerAllowanceGrant` | not ported | growth (12 §13) | V |
| 865 | `MediaCharge` | not ported | image/video generation (02#4) (12 §13) | V |
| 879 | `PluginSubmission` | not ported | marketplace (12 §13) | V |
| 911 | `ActionApprovalRule` | ported | `ln_action_approval_rules` (`scope=space`) | V |
| 927 | `ActionAutoReviewPreference` | ported | `ln_action_auto_review_prefs` | V |
| 942 | `Member` | not ported | organizations (12 §13) | V |
| 958 | `Space` | ported | `ln_spaces` | V |
| 1042 | `SpaceKey` | not ported | Rakazo-specific (12 §13) | V |
| 1055 | `SpaceMember` | ported | `ln_space_members` | V |
| 1081 | `Invitation` | not ported | organizations (12 §13) | V |
| 1100 | `SpaceInvite` | not ported | default; how members join a shared space is **15#6** (12 §13) | I |
| 1116 | `DeploymentSettings` | not ported | Lonora Cloud admin panel configuration (OWNER DECISION (2026-12-04) OD-4) (12 §13) | V |
| 1140 | `SecurityEvent` | not ported | audit export (12 §13) | V |
| 1160 | `AuditEvent` | not ported | audit export (12 §13) | V |
| 1186 | `AuditEventForwarding` | not ported | audit export (12 §13) | V |
| 1197 | `UserModelCredential` | not ported | BYOK (D8) (12 §13) | V |
| 1218 | `FeedbackReport` | not ported | storage not ported; `feedback` tool is (12 §13) | V |
| 1238 | `TrustedLinkSite` | not ported | Rakazo-specific (12 §13) | V |
| 1249 | `UserVoiceCredential` | not ported | voice provider choice (12 §13) | V |
| 1265 | `SpaceModelPreference` | not ported | model choice (D8) (12 §13) | V |
| 1282 | `SpaceVoicePreference` | not ported | voice provider choice (12 §13) | V |
| 1302 | `Bot` | ported | `ln_agents` | V |
| 1386 | `BotSection` | ported | `ln_agent_instruction_versions` | V |
| 1404 | `BotDeletion` | not ported | Rakazo-specific (12 §13) | V |
| 1417 | `ChatGroup` | ported | `ln_chat_groups` | V |
| 1439 | `ChatGroupMember` | ported | `ln_chat_group_members` | V |
| 1452 | `Thread` | ported | `ln_threads` | V |
| 1490 | `ThreadRead` | ported | `ln_thread_reads` | V |
| 1507 | `Message` | ported | `ln_messages` | V |
| 1549 | `PrunedMessageNonce` | ported | `ln_pruned_message_nonces` | V |
| 1561 | `Event` | ported | `ln_events` | V |
| 1580 | `Task` | not ported | 12#15 (12 §13) | V |
| 1603 | `TaskCallback` | not ported | with `Task` (12 §13) | V |
| 1623 | `Run` | ported | `ln_runs` | V |
| 1696 | `SteeringMessage` | ported | `ln_steering` | V |
| 1719 | `Attempt` | ported | `ln_attempts` | V |
| 1735 | `CloudAgent` | not ported | cloud agents (12 §13) | V |
| 1769 | `SpendingLimit` | not ported | purchases (12 §13) | V |
| 1784 | `Payment` | not ported | a bot paying a website (purchases, 12 §13); customer payments for Lonora are the Lonora Cloud site's `payments` rows (§4.12) | V |
| 1803 | `PaymentWallet` | not ported | purchases (12 §13) | V |
| 1823 | `Purchase` | not ported | purchases (12 §13) | V |
| 1857 | `DeviceGrant` | not ported | user computer (12 §13) | V |
| 1869 | `DeviceInvocation` | not ported | user computer (12 §13) | V |
| 1891 | `NativeCalendarRequest` | not ported | user computer (12 §13) | V |
| 1911 | `ExternalEffect` | ported | `ln_external_effects` | V |
| 1939 | `Routine` | ported | `ln_routines` | V |
| 1992 | `BotEmailAddress` | not ported | email (12 §13) | V |
| 2002 | `BotEmailMessage` | not ported | email (12 §13) | V |
| 2032 | `BotEmailSend` | not ported | email (12 §13) | V |
| 2046 | `ScratchpadItem` | ported | `ln_scratchpad_items` | V |
| 2065 | `TaughtSkill` | ported | `ln_agent_skills` (merged) | V |
| 2090 | `AgentImport` | not ported | agent import (12 §13) | V |
| 2109 | `AgentSkill` | ported | `ln_agent_skills` | V |
| 2138 | `Connection` | ported | `ln_connections` | V |
| 2161 | `CapabilityInstall` | not ported | marketplace (12 §13) | V |
| 2188 | `MemoryDocument` | ported | `ln_memory_documents` | V |
| 2208 | `MemoryRevision` | ported | `ln_memory_document_revisions` | V |
| 2222 | `AgentHome` | ported | `ln_agent_homes` | V |
| 2236 | `BrowserProfile` | not ported | browser lives in computer home (12 §13) | V |
| 2250 | `ComputerUpdate` | not ported | Rakazo-specific (12 §13) | V |
| 2266 | `Computer` | ported | `ln_computers` | V |
| 2326 | `ComputerHomeVersion` | not ported | Rakazo-specific (12 §13) | V |
| 2339 | `HomeDeletionNotice` | not ported | Rakazo-specific (12 §13) | V |
| 2353 | `Lease` | not ported | 12#15 (12 §13) | V |
| 2366 | `ComputerRun` | not ported | Rakazo computer billing (12 §13) | V |
| 2391 | `ComputerExecutionLease` | ported | `ln_computer_execution_leases` | V |
| 2409 | `Artifact` | ported | `ln_artifacts` | V |
| 2446 | `Page` | ported | `ln_pages` (09 §9; OWNER DECISION (2026-12-04) OD-5) | V |
| 2483 | `PageVersion` | ported | `ln_page_versions` (09 §9; OWNER DECISION (2026-12-04) OD-5) | V |
| 2501 | `PageImage` | ported | `ln_page_images` (09 §9; OWNER DECISION (2026-12-04) OD-5) | V |
| 2518 | `PageGrant` | ported | `ln_page_grants` (09 §9; OWNER DECISION (2026-12-04) OD-5) | V |
| 2534 | `PageReaderState` | ported | `ln_page_reader_states` (09 §9; OWNER DECISION (2026-12-04) OD-5) | V |
| 2550 | `PageApp` | ported | `ln_page_apps` (09 §9; OWNER DECISION (2026-12-04) OD-5) | V |
| 2572 | `PageComment` | ported | `ln_page_comments` (09 §9; OWNER DECISION (2026-12-04) OD-5) | V |
| 2590 | `PageRevisionRequest` | ported | `ln_page_revision_requests` (09 §9; OWNER DECISION (2026-12-04) OD-5) | V |
| 2611 | `UsageRecord` | ported | `ln_usage_records` | V |
| 2655 | `NotificationPreference` | ported | `ln_user_settings` | V |
| 2668 | `SpaceMemoryConfig` | not ported | external memory provider (D7) (12 §13) | V |
| 2684 | `Secret` | ported | `ln_secrets` (scope space) | V |
| 2709 | `McpServer` | ported | `ln_mcp_servers` | V |
| 2757 | `McpOAuthSession` | ported | `ln_mcp_oauth_sessions` | V |
| 2776 | `ModelOAuthSession` | not ported | BYOK (D8) (12 §13) | V |
| 2801 | `BotMcpServer` | ported | `ln_agent_mcp_servers` | V |
| 2820 | `MessagingIdentity` | not ported | messaging channels (12 §13) | V |
| 2846 | `MessagingChannel` | not ported | messaging channels (12 §13) | V |
| 2862 | `MessagingChannelMember` | not ported | messaging channels (12 §13) | V |
| 2877 | `MessagingLinkCode` | not ported | messaging channels (12 §13) | V |
| 2890 | `MessagingOutbound` | not ported | messaging channels (12 §13) | V |
| 2914 | `AgentConnection` | not ported | external agent connections (12 §13) | V |
| 2928 | `BotSecret` | ported | `ln_secrets` (scope agent) | I |
| 2949 | `OrganizationLogin` | not ported | organizations (12 §13) | V |
| 2963 | `OrganizationLoginGrant` | not ported | organizations (12 §13) | V |
| 2978 | `VaultCredential` | not ported | credential vault (12 §13) | V |
| 3007 | `VaultCredentialBot` | not ported | credential vault (12 §13) | V |
| 3025 | `VaultCredentialLimit` | not ported | credential vault (12 §13) | V |
| 3039 | `ExternalConversation` | not ported | external agent connections (12 §13) | V |
| 3065 | `ExternalMessage` | not ported | external agent connections (12 §13) | V |
| 3095 | `AgentSecret` | ported | `ln_secrets` (scope space, named) | I |
| 3113 | `IntegrationProviderConfig` | not ported | Rakazo-specific (12 §13) | V |
| 3121 | `Board` | ported | `ln_boards` | V |
| 3135 | `Ticket` | ported | `ln_tickets` | V |
| 3164 | `TicketComment` | ported | `ln_ticket_comments` | V |
| 3183 | `ModelCreditAccount` | ported | `ln_credit_accounts` | V |
| 3207 | `FreeByokTier` | not ported | BYOK (D8) (12 §13) | V |
| 3218 | `ModelCreditEntry` | ported | `ln_credit_entries` | V |
| 3251 | `BillingAuditEvent` | not ported | audit export (12 §13) | V |
| 3274 | `ModelCreditLot` | not ported | credit lots and expiries; not ported (owner decision): the balance never expires (12 §13) | V |
| 3291 | `SpaceModelRoleChoice` | not ported | model choice (D8) (12 §13) | V |
| 3312 | `SpaceSettingOverride` | ported | `ln_space_settings` | V |
| 3324 | `UserModelRoleChoice` | not ported | model choice (D8) (12 §13) | V |
| 3342 | `UserModelPreference` | not ported | model choice (D8) (12 §13) | V |
| 3356 | `UserVoicePreference` | not ported | voice provider choice (12 §13) | V |
| 3372 | `UserActionApprovalRule` | ported | `ln_action_approval_rules` (`scope=user`) | V |
| 3385 | `UserActionAutoReviewPreference` | ported | `ln_action_auto_review_prefs` (user) | V |
| 3396 | `MessagingInstallation` | not ported | messaging channels (12 §13) | V |
| 3417 | `MessagingInstallSession` | not ported | messaging channels (12 §13) | V |
| 3431 | `AgentSkillSpace` | not ported | marketplace sharing (12 §13) | V |
| 3443 | `McpServerSpace` | not ported | marketplace sharing (12 §13) | V |
| 3455 | `CapabilityInstallSpace` | not ported | marketplace (12 §13) | V |
| 3468 | `SpeechCost` | not ported | voice is charged to the balance at the admin-configured voice rates (07) (12 §13) | V |
| 3502 | `MeetingSession` | not ported | meetings (12 §13) | V |
| 3538 | `MeetingAllowanceUse` | not ported | meetings (12 §13) | V |
| 3548 | `MeetingCalendarConnection` | not ported | meetings (12 §13) | V |
| 3565 | `MeetingCalendarAuthorization` | not ported | meetings (12 §13) | V |
| 3577 | `MeetingCalendarRule` | not ported | meetings (12 §13) | V |
| 3591 | `MeetingCalendarBooking` | not ported | meetings (12 §13) | V |

---

## 6. Lonora table index (74 tables)

Source: `ln:packages/db/src/lonora_db/schema.py` at `daee8817` (L = `class …Row` line; "resource" = subclass of the abstract `ResourceRow`, L864). Verdict words follow `02 §4` (KEEP · CHANGE · MERGE · DROP); `12 §6.1` gives the phase and the data migration for each row. All rows VERIFIED (class line and `__tablename__` read from the file).

| L | Table | Row class | Kind | Verdict | Target | Source |
|---|---|---|---|---|---|---|
| 31 | `ln_owners` | `OwnerRow` | table | DROP (deferred) | `ln_users` + `ln_spaces` + `ln_space_members` | 02 §4.1 |
| 41 | `ln_owner_identities` | `OwnerIdentityRow` | table | CHANGE | `ln_user_identities` | 02 §4.1 |
| 57 | `ln_sessions` | `SessionRow` | table | CHANGE | `ln_sessions` (`user_id`) | 02 §4.1 |
| 66 | `ln_push_devices` | `PushDeviceRow` | table | CHANGE | `ln_push_devices` (`user_id`, FCM) | 02 §4.1, 11 |
| 90 | `ln_device_credentials` | `DeviceCredentialRow` | table | KEEP | sign-in passkeys | 02 §4.1 |
| 104 | `ln_device_challenges` | `DeviceChallengeRow` | table | KEEP | sign-in only | 02 §4.1, 05 |
| 121 | `ln_super_bot_requests` | `SuperBotRequestRow` | table | DROP | — | 02 §4.1 |
| 164 | `ln_account_authorities` | `AccountAuthorityRow` | table | DROP | — | 02 §4.1, 05 |
| 201 | `ln_agents` | `AgentRow` | table | CHANGE | `ln_agents` | 02 §4.2 |
| 267 | `ln_threads` | `ThreadRow` | table | CHANGE | `ln_threads` | 02 §4.2 |
| 290 | `ln_messages` | `MessageRow` | table | CHANGE | `ln_messages` | 02 §4.2, 11 |
| 325 | `ln_message_reactions` | `MessageReactionRow` | table | KEEP | — | 02 §4.2 |
| 340 | `ln_thread_prefs` | `ThreadPrefsRow` | table | KEEP | — | 02 §4.2 |
| 371 | `ln_chat_lists` | `ChatListRow` | table | DROP | groups | 02 §4.2 |
| 386 | `ln_agent_delivery_rules` | `AgentDeliveryRulesRow` | table | DROP | notification preferences | 02 §4.2 |
| 411 | `ln_chat_list_members` | `ChatListMemberRow` | table | DROP | — | 02 §4.2 |
| 421 | `ln_runs` | `RunRow` | table | CHANGE | `ln_runs` | 02 §4.3, 03 |
| 452 | `ln_steering` | `SteeringRow` | table | CHANGE | `ln_steering` | 02 §4.3 |
| 461 | `ln_events` | `EventRow` | table | CHANGE | `ln_events` (`seq`) | 02 §4.3, 11 |
| 489 | `ln_agent_tool_usage` | `AgentToolUsageRow` | table | DROP (default) | — | 12#6 |
| 504 | `ln_memory` | `MemoryRow` | table | DROP | `ln_memory_documents` | 02 §4.5, 06 |
| 514 | `ln_owner_profile` | `OwnerProfileRow` | table | DROP | `ln_memory_documents` (shared) | 02 §4.5, 06 |
| 537 | `ln_owner_signals` | `OwnerSignalRow` | table | DROP | — | 02 §4.5, 06 |
| 558 | `ln_memory_revisions` | `MemoryRevisionRow` | table | DROP | `ln_memory_document_revisions` (new history only) | 02 §4.5 |
| 595 | `ln_routines` | `RoutineRow` | table | CHANGE | `ln_routines` | 02 §4.6, 08 |
| 616 | `ln_settings` | `SettingRow` | table | CHANGE | `ln_space_settings`, `ln_user_settings` | 02 §4.6 |
| 623 | `ln_app_opens` | `AppOpenRow` | table | DROP | `ln_thread_reads` | 02 §4.6 |
| 635 | `ln_morning_briefs` | `MorningBriefRow` | table | DROP | — | 02 §4.6 |
| 659 | `ln_attention` | `AttentionRow` | table | DROP | — | 02 §4.6 |
| 688 | `ln_secrets` | `SecretRow` | table | CHANGE | `ln_secrets` (AES-256-GCM) | 02 §4.8, 09 |
| 704 | `ln_agent_cli_tokens` | `AgentCliTokenRow` | table | DROP | — | 02 §4.8 |
| 721 | `ln_gateways` | `GatewayRow` | table | CHANGE | `ln_workers` | 02 §4.3 |
| 730 | `ln_item_failures` | `ItemFailureRow` | table | KEEP | — | 02 §4.3 |
| 746 | `ln_effect_receipts` | `EffectReceiptRow` | table | KEEP | maintenance idempotency only | 02 §4.3 |
| 753 | `ln_analytical_workspaces` | `AnalyticalWorkspaceRow` | table | DROP | — | 02 §4.8 |
| 769 | `ln_skill_package_files` | `SkillPackageFileRow` | table | DROP | `ln_agent_skills` | 02 §4.5 |
| 782 | `ln_workspace_running` | `WorkspaceRunningRow` | table | DROP | `ln_computers` | 02 §4.8 |
| 794 | `ln_workspace_stops` | `WorkspaceStopRow` | table | DROP | — | 02 §4.8 |
| 817 | `ln_workspace_processes` | `WorkspaceProcessRow` | table | DROP | — | 02 §4.8 |
| 849 | `ln_workspace_given` | `WorkspaceGivenRow` | table | DROP | — | 02 §4.8 |
| 879 | `ln_trading_journal` | `TradingJournalRow` | table | KEEP | — | 02 §4.9, 10 |
| 903 | `ln_execution_receipts` | `ExecutionReceiptRow` | table | KEEP | — | 02 §4.9, 10 |
| 927 | `ln_scratchpad` | `ScratchpadRow` | resource | CHANGE | `ln_scratchpad_items` | 02 §4.5, 08 |
| 931 | `ln_skills` | `SkillRow` | resource | CHANGE | `ln_agent_skills` | 02 §4.5, 06 |
| 935 | `ln_skill_versions` | `SkillVersionRow` | table | DROP | `ln_agent_skills` | 02 §4.5 |
| 953 | `ln_agent_goals` | `AgentGoalRow` | resource | DROP | memory text | 02 §4.6 |
| 959 | `ln_knowledge_links` | `KnowledgeLinkRow` | resource | DROP | `ln_memory_documents` | 02 §4.5 |
| 965 | `ln_groups` | `GroupRow` | resource | CHANGE | `ln_chat_groups`, `ln_chat_group_members` | 02 §4.2, 08 |
| 969 | `ln_peer_messages` | `PeerMessageRow` | resource | DROP (default) | — | 12#7 |
| 973 | `ln_collaboration_sessions` | `CollaborationSessionRow` | resource | DROP (default) | — | 12#7 |
| 977 | `ln_artifacts` | `ArtifactRow` | resource | CHANGE | `ln_artifacts` (table) | 02 §4.8 |
| 981 | `ln_boards` | `BoardRow` | resource | CHANGE | `ln_boards` (table) | 02 §4.6 |
| 985 | `ln_tickets` | `TicketRow` | resource | CHANGE | `ln_tickets`, `ln_ticket_comments` | 02 §4.6 |
| 989 | `ln_usage` | `UsageRow` | resource | CHANGE | `ln_usage_records` | 02 §4.7 |
| 994 | `ln_voice` | `VoiceSessionRow` | resource | DROP (default) | — | 12#8 |
| 998 | `ln_broker_sessions` | `BrokerSessionRow` | resource | KEEP | — | 02 §4.9 |
| 1002 | `ln_market_watches` | `MarketWatchRow` | resource | MERGE | `ln_routines` (`kind=watch`) | 02 §4.6, 10 |
| 1006 | `ln_market_wake_receipts` | `MarketWakeReceiptRow` | resource | MERGE | `ln_routines` | 02 §4.6 |
| 1010 | `ln_cloud_charts` | `CloudChartRow` | resource | KEEP | — | 02 §4.9 |
| 1014 | `ln_trading_accounts` | `TradingAccountRow` | resource | KEEP | resource; promotion per 10 | 02 §4.9 |
| 1018 | `ln_economic_calendar` | `EconomicCalendarRow` | resource | KEEP | — | 02 §4.9 |
| 1022 | `ln_mcp_connections` | `McpConnectionRow` | resource | CHANGE | `ln_mcp_servers`, `ln_agent_mcp_servers`, `ln_mcp_oauth_sessions` | 02 §4.8 |
| 1026 | `ln_integrations` | `IntegrationRow` | resource | CHANGE | `ln_connections` | 02 §4.8 |
| 1030 | `ln_semantic_memory` | `SemanticMemoryRow` | resource | DROP | `ln_memory_documents` | 02 §4.5 |
| 1034 | `ln_market_snapshots` | `MarketSnapshotRow` | table | KEEP | — | 02 §4.9 |
| 1055 | `ln_broker_relay` | `BrokerRelayRow` | table | KEEP | — | 02 §4.9 |
| 1083 | `ln_broker_deals` | `BrokerDealRow` | table | KEEP | — | 02 §4.9 |
| 1102 | `ln_closed_trade_cursors` | `ClosedTradeCursorRow` | table | KEEP | — | 02 §4.9 |
| 1116 | `ln_closed_trades` | `ClosedTradeRow` | table | KEEP | — | 02 §4.9 |
| 1163 | `ln_trade_approvals` | `TradeApprovalRow` | table | DROP | ask blocks + `ln_external_effects` | 02 §4.4 |
| 1200 | `ln_trading_opportunities` | `TradingOpportunityRow` | resource | UNRESOLVED | `10` decides | 02#2 |
| 1226 | `ln_owner_actions` | `OwnerActionRow` | table | DROP | ask blocks | 02 §4.4 |
| 1284 | `ln_supervision_holds` | `SupervisionHoldRow` | table | DROP | — | 02 §4.4 |
| 1338 | `ln_trusted_sources` | `TrustedSourceRow` | table | DROP | — | 02 §4.4 |

Tables created by the transformation (none exist at `daee8817`): `ln_users`, `ln_spaces`, `ln_space_members`, `ln_user_identities`, `ln_agent_instruction_versions`, `ln_chat_groups`, `ln_chat_group_members`, `ln_thread_reads`, `ln_pruned_message_nonces`, `ln_attempts`, `ln_external_effects`, `ln_workers`, `ln_action_approval_rules`, `ln_action_auto_review_prefs`, `ln_trading_limits`, `ln_memory_documents`, `ln_memory_document_revisions`, `ln_agent_skills`, `ln_scratchpad_items`, `ln_ticket_comments`, `ln_space_settings`, `ln_user_settings`, `ln_credit_accounts`, `ln_credit_entries`, `ln_usage_records`, `ln_subscription`, `ln_billing_config`, `ln_mcp_servers`, `ln_agent_mcp_servers`, `ln_mcp_oauth_sessions`, `ln_connections`, `ln_computers`, `ln_computer_execution_leases`, `ln_agent_homes`, `ln_pages`, `ln_page_versions`, `ln_page_images`, `ln_page_grants`, `ln_page_reader_states`, `ln_page_apps`, `ln_page_comments`, `ln_page_revision_requests` (from `02 §4` and the OWNER DECISIONS (2026-12-04)). Not created (owner decision): `ln_credit_lots`, `ln_billing_accounts`, `ln_payments`. The Lonora Cloud site's SQLite tables (`payments` rebuilt, `subscriptions`, `balance_adjustments`, `installation_billing`, `billing_config_versions`) are outside this index (§4.12).

---

## 7. What was verified and what was inferred

| Class of reference | How it was checked at the pinned commits | Result |
|---|---|---|
| Every Rakazo path in §4 | file existence at `a66c7260` (`find` on each basename, full path compared) | all exist; one note path (`rk:node_modules/...`) replaced by the npm tarball reference |
| Every Lonora path in §4 | file existence at `daee8817` | all exist, except `packages/trading/src/lonora_trading/economics.py`, which exists only on the Codex branch (marked) |
| Rakazo constants and symbols marked V | `grep -n` of the symbol in the file | e.g. `planActionGate` L816, `gateToolCall` L145, `MAX_SILENT_TOOL_CONTINUATIONS` L137, `TOOL_RESULT_TEXT_LIMIT` L70, retry delays L64, `EMPTY_REPLY_RETRIES` L66, `MAX_SELF_RECOVERIES_PER_RUN` L158, `STEERING_CONTINUATION_PROMPT` L188, `nextFence` L235, `BOT_MESSAGE_MAX_HOPS` L17, `CHAT_WAIT_MS` L17, `RUN_HEARTBEAT_MS` L45, `ROUTINE_FAILURE_PAUSE_AFTER` L13, `sendThreadMessage` L517, `NO_RESPONSE` L4, `AUTOMATED_MESSAGE_LABEL` L8, supervisor port L29, `BOT_INSTRUCTIONS_MAX_LENGTH` L130, `COMPACTION_BATCH_SIZE` L53, `MarkdownMemoryStore` L19, `AgentRuntime` L450, `AgentRunRequest` L742, `ConnectorTool` L354, `MAX_PARALLEL_SUBAGENTS` L3, stuck-work constants L6/L10, web limits L3–L9 |
| Lonora symbols marked V | `grep -n` of the `def`/`class`/constant | e.g. `ALLOWED` L11, `SYSTEM_ALERT` L69, `db/runs.py` functions, `db/messages.py` functions, `ExecutionService` L136/`execute` L140, door imports L29/L36/L42, `authorization` L146/L171/L304, thesis link L240–L244/L578, idempotency L7/L11/L17, Gateway steps L47–L102 and `iterations()` L461, `maximum_rounds` L113/L153, `maximum_tool_rounds` L89 |
| Line ranges marked P | taken from the investigation notes; the file exists but the range was not re-read | treat as approximate; the symbol name in the "Concept" column wins (§3 item 3) |
| Prisma model lines (§5) | parsed from `schema.prisma` (165 `model` blocks) | VERIFIED; target mapping VERIFIED against `02 §4` except where marked I |
| Lonora table lines (§6) | parsed from `schema.py` (74 `__tablename__` entries) | VERIFIED |
| Lonora Cloud references (§4.12) and Pages references (§4.13) | `grep -n` of each symbol and `wc -l` of each file at `daee8817` and `a66c7260` | VERIFIED, except rows marked P |
| Licence facts (§2) | `cmp` of the two `LICENSE` files; reading `NOTICE`, `THIRD_PARTY_NOTICES.md`, `package.json`, `pyproject.toml`, npm `package.json` of both Pi packages | VERIFIED |
| Statements cited from notes that did **not** hold | Gateway "~37 steps" (36 declared + 1 runtime liveness record, `12 §7`); reconciler lock id `1380019075` (not found, 15#4); `02 §3` supervisor path (15#3); `rakazo:packages/core/src/runs/approval/action-approval.ts` is only a 3-line re-export of `rakazo:packages/core/src/runs/action-approval.ts` | recorded here so nobody re-investigates them |

---

## 8. Unresolved (this document)

`15#1` is the only open owner question in the package. `15#2`–`15#6` are upstream or mapping details whose default Codex implements.

1. **15#1** Lonora's `LICENSE` is byte-identical to Rakazo's, including the appendix line `Copyright 2026 Rakazo contributors`. Owner decision: the copyright holder line Lonora wants in its own `LICENSE`. Default: keep the Apache-2.0 text unchanged and replace only the appendix holder line with Lonora's holder in Phase 0; Rakazo's copyright stays in the Rakazo section of `THIRD_PARTY_NOTICES.md` (§2.3).
2. **15#2** The Pi npm tarballs (`pi-agent-core` and `pi-ai` 1.7.0) ship no licence file, so the exact MIT copyright line cannot be read from the pinned artefacts. Default: reuse the wording of Lonora's existing pi-ai 1.6.0 section ("Copyright (c) Mario Zechner", the packages' `author`) with the full MIT permission notice, and check it against the upstream repository's licence file before Phase 0 closes.
3. **15#3** `02 §3` names the Rakazo supervisor `rakazo:infra/docker-supervisor`; the file at the pinned commit is `rk:infra/sandboxes/supervisor/src/index.ts`. Default: use the actual path; `02` is not edited by this document.
4. **15#4** A note cites advisory-lock id `1380019075` for Rakazo's job reconciler; no such constant exists at `a66c7260`. Rakazo derives lock keys from `hashtext(namespace), hashtext(key)` (`pair`) or `hashtextextended('namespace:key', 0)` (`joined`) in `RA/locks/advisory-lock.ts`. Default: Lonora's reconciler leadership lock uses the same derivation with a Lonora namespace; no numeric constant is copied.
5. **15#5** Rakazo models whose Lonora target is not named in `02 §4`: `BotSecret` → `ln_secrets` (scope agent), `AgentSecret` → `ln_secrets` (scope space, named). Default: as stated in §5; `09` may change the scope mapping.
6. **15#6** `SpaceInvite` (and the way a member joins a shared space). `02 §4.1` adds `ln_space_members` but names no invitation mechanism. Default: not ported; until a document specifies otherwise, only the personal space created at migration exists and no invitation flow is built (`12 §2`).
