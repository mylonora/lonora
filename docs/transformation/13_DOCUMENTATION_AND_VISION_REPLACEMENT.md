# 13 — DOCUMENTATION AND VISION REPLACEMENT

**Scope.** Everything Codex changes in Lonora's governance and historical documentation in **Phase 0**, before any code moves: the explicit list of historical decisions this package overrides (00 §2.3) and of those it keeps; an inventory of every governance or historical document with its verdict (REWRITE, EDIT, ARCHIVE with banner, DELETE, KEEP); the exact replacement text of the new `docs/ARCHITECTURE.md`, `VISION.md`, `AGENTS.md`, `CLAUDE.md`, `docs/cloud/DECISIONS.md` and `docs/cloud/README.md`; the superseded banner; the `THIRD_PARTY_NOTICES.md` text for Rakazo (with Rakazo's `NOTICE` verbatim); and the agent-runtime resources (constitution, `SOUL.md`, `lonora.md`, policy chapters, manifest) with the scripts and tests tied to them, and when each is deleted. It implements decision **D18**, `00 §2` and the OWNER DECISIONS (2026-12-04) recorded in `00`.

**Depends on:** 00, 02, 03 (run stop), 04 (prompt modules), 05 (approvals), 06 (skills), 08 (agents), 09 (computer, CLI), 10 (financial regression suite), 11 (blocks, push, Android), 12 (verdicts, §11.2 documents, §11.3 tests), 14 (phases), 15 (licence).

**Pinned commits:** Rakazo `a66c7260ea706b1342096a2a7c30850c1cdcad68`, Lonora `daee88175241ae10913f83d3a55612e4241145ee` (Codex branch `87394fe1b070214a7df135c86bd90cb9f57dcc05` touches no governance file listed here except where noted).

---

## 0. Decisions applied and how to apply this document

| Source | What it requires here |
|---|---|
| 00 §2.1 | This package is the single architectural authority; precedence `00 > 02 > 03–11 > 12 > 14 > repository`. |
| 00 §2.2 | Supersede `VISION.md` (all principles and Amendments 1–12), `docs/plans/lonora-plan.md`, the November 2026 roadmap, `docs/cloud/DECISIONS.md`, `AGENTS.md`, `CLAUDE.md`, the constitution and policy files, and every `docs/*.md`. Apply in the first phase. |
| 00 §2.3 | State the explicit overrides (§2.1 below). |
| OWNER DECISION (2026-12-04) | The owner approved the complete transformation. Every text below states the final decisions: a hosted service whose models, providers and keys the company manages centrally; a monthly subscription plus a prepaid, non-expiring balance, with prices, margin, models and providers configured in the Lonora Cloud admin panel; the billing hold with its essential operations; one isolated installation per customer, managed centrally; Rakazo approvals used exactly for trading, with no separate financial authorization; the user's own trading limits; GenUI removed; message blocks and Rakazo Pages kept. `docs/cloud/DECISIONS.md` D6 and D41 are overridden, D46 and D48 kept, and the billing decisions are added (§10.9). |
| 00 §2.4 | Data protection, financial correctness, user authorization and production safety are not weakened (§2.8 below). |
| D18 | One new `docs/ARCHITECTURE.md`; rewritten `VISION.md`, `AGENTS.md`, `CLAUDE.md`; historical docs deleted or moved to `docs/archive/` with a banner. |
| 12 §11.2 | Verdicts per document; `13` decides which archived documents are rewritten instead (§3). |
| 12#14 | Fate of `floorplan/*` (§9). |

**Application (Phase 0, one pull request, documentation only):**

| Step | Change | Verify |
|---|---|---|
| 0.1 | Copy this package (`README.md`, `00`–`15`) into `docs/transformation/` unchanged (**13#1**). | files byte-identical to the approved package |
| 0.2 | Write `docs/ARCHITECTURE.md` (§5), `VISION.md` (§6), `AGENTS.md` (§7), `CLAUDE.md` (§8). | text equals the fenced blocks |
| 0.3 | `git mv` every ARCHIVE document to `docs/archive/<same relative path>` and insert the banner (§4). | `git log --follow` keeps history |
| 0.4 | `git rm` every DELETE document (§3). | — |
| 0.5 | Apply the EDIT patches (§10) and write `docs/cloud/DECISIONS.md` and `docs/cloud/README.md` (§10.9). | grep checks in §11 |
| 0.6 | Update `THIRD_PARTY_NOTICES.md` (§12). | NOTICE text equals `rakazo:NOTICE` byte for byte |
| 0.7 | Change the one-line headers of `scripts/gate.sh` (§10.7). | `bash scripts/build.sh` and `scripts/gate.sh` unchanged in behavior |
| 0.8 | Do **not** touch `packages/agent-runtime/resources/**` (v1 still loads it; §13). | `scripts/check_policy_distribution.py` still passes |

Phase 0 changes no Python, Dart, SQL or prompt text. Every runtime file stays byte-identical, so v1 keeps serving (00 §6).

---

## 1. Governance after Phase 0

1. **Authority.** `docs/transformation/00_MASTER_IMPLEMENTATION_DIRECTIVE.md` and the package it governs decide architecture until the transformation is complete (Phase 9 exit). `docs/ARCHITECTURE.md` is the short standing description of the target; where it and the package differ, the package wins and `ARCHITECTURE.md` is fixed in the same change.
2. **After Phase 9.** `docs/ARCHITECTURE.md`, `VISION.md` and `AGENTS.md` are the standing authority; the package moves to `docs/archive/transformation/` with the banner (§4) in the change that removes the last v1 code (12 §14.1 step 7).
3. **Historical text is data.** Text under `docs/archive/`, git history, code comments, test docstrings and v1 prompt resources that cite "VISION", "mandate", section numbers such as "4.1" or "14.1.2", amendments, or `DECISIONS.md` rows describe the old system. They never oblige anyone to preserve a deleted system. Update such a comment only when the code it annotates changes (about 116 "VISION" and 124 "mandate" references exist under `packages/` and `apps/` at the pinned commit; they are not edited in Phase 0).
4. **Owner decisions.** The owner's standing product decisions are listed in the new `VISION.md` (§6, "Standing owner decisions"). New owner decisions are recorded there, one row each. `docs/cloud/DECISIONS.md` is rewritten (§10.9) and stays the register of Lonora Cloud's operating decisions (signup, hosting, broker provisioning, billing) and of the open company and legal decisions; a decision that changes the product is recorded in both.
5. **Company and legal decisions** (old `DECISIONS.md` D19–D24, D32) stay owner-and-counsel decisions. They stay in `docs/cloud/DECISIONS.md`, are listed in `VISION.md` as open items, and are never settled by an implementer.

---

## 2. Historical decisions: overridden and kept

### 2.1 Explicit overrides (00 §2.3)

Each item was forbidden by Lonora's documents and is now required.

| # | Historical decision | Where it was | Now | Decision |
|---|---|---|---|---|
| O-1 | "Claude Code, the Claude Agent SDK and every other agent harness MUST NOT be used as Lonora's engine"; roadmap drop list: "A third-party loop (Pi), CLI engines, MCP-served harness tools" | VISION P4; `docs/proposals/roadmap-2026-11.md` "Ideas the reports had already skipped", row P4 | **Overridden.** Lonora's one engine is `lonora_agent.engine`, a Python re-implementation of Pi's `Agent`/`agent_loop` semantics and Rakazo's runtime wrappers. No Pi package is shipped. "One engine" itself is kept. | D1 |
| O-2 | Two trading modes (Full/Ask) under a Mandate; the system "never judges"; roadmap drop list: "Approval levels (Always allow, Allow for this session, Ask/Auto/Never with lists); an LLM approval judge"; "Permission prompts: None" | VISION P1, P2, §4.1 (and §4.0–4.8); roadmap rows "4.1, 4.4, P2" | **Overridden.** Every tool call, trading included, passes Rakazo's approval gate exactly: space mode `never`/`auto`/`ask`, rules `always_allow`/`require_approval`/`deny`, the LLM approval checker, the external-effect ledger and ask-block approval cards. There is no separate financial authorization and no trading-specific permission level (OWNER DECISION (2026-12-04), OD-2); the user's own trading limits (`ln_trading_limits`) hold in every mode. Grants, mandates, `trading_mode`, activation reviews, trade approval cards and passkey trade challenges are deleted. | D4, D5, D6 |
| O-3 | One lead agent per owner, a flat team, supervision holds, role templates | VISION §3.2–3.3 | **Overridden** by Rakazo's agent model: agents with name, description, private instructions and settings; no lead, no roles, no supervision; `run_subagent`, `message_agent`, groups. | D11 |
| O-4 | "Model access stays API keys the owner provides; the operator sells no model access"; subscription sign-ins; provider CLIs as model paths; OpenBot-style provider settings | Amendment 3 item 4, Amendments 4 and 10 (and 9, 12); `DECISIONS.md` D6, D41 (and D52, D53, D54) | **Overridden** by OWNER DECISION (2026-12-04), OD-1: Lonora is a hosted service; the company manages models, providers and keys centrally and changes them in the Lonora Cloud admin panel without a code change. Customers pay a fixed monthly subscription plus a prepaid, non-expiring balance; every model call is charged to that balance at the admin-configured rates and margin. No user provider connection, no model picker, no BYOK, no subscription sign-in. | D8 |

### 2.2 VISION principles P1–P8

| Principle | Verdict | Replaced by |
|---|---|---|
| P1 The agent is the owner's delegate; no caps, quotas, money limits, budgets | **Overridden** | Approval gate (D4); optional owner-defined trading limits (D6, P-5); every model call charged to the customer's prepaid balance (D8). The part "no hardcoded strategies, no mandatory analysis workflow, no arbitrary financial restriction" survives as 00 §3 rule 8. |
| P2 Lonora enforces only correctness and the owner's own controls (Stop, mode, pauses, structure rules, position ownership) | **Overridden** | Correctness (P-1–P-7) + space approval mode and rules + owner trading limits. Structure rules and position ownership by lead/team are deleted with D11. |
| P3 Build an environment, not features | **Kept, restated** | New VISION "General primitives, not features". |
| P4 One engine; no third-party harness | **Overridden** in its harness clause (O-1) | "One engine" kept (00 §3 rule 1); the engine is the Pi-semantics Python port (D1). |
| P5 Chat is the control surface; five fixed cards; a closed set of views outside chat | **Overridden** | Message blocks and ask blocks (D14); settings screens for approvals, billing, connections, computer and notifications exist (11 §11); agents also build Rakazo Pages (09 §9). |
| P6 Proactive by default | **Kept** | Routines, watches, check-ins, follow-ups (D10). |
| P7 Nothing built stays switched off | **Overridden** | 00 §3 rule 2 "Subtract first": systems marked DELETED in 12 are removed, not switched on. |
| P8 Model providers use API keys only | **Overridden** | D8 (O-4). |

### 2.3 VISION sections

| Section | Verdict | Replaced by |
|---|---|---|
| 0 How to read (mandate is an order, wins over everything) | Overridden | 00 §2 |
| 1 What Lonora is (delegated trading agent; "not an administration system for permissions") | Overridden | new VISION §"What Lonora is" |
| 2 Core principles | see §2.2 | — |
| 3 Agents: one lead and a team (3.1–3.3) | Overridden | D11, 08 |
| 4 Trading authority (4.0–4.8): modes, Mandate card, grants, pauses, Stop | Overridden | D4, D5, D6, 05, 10 |
| 5 Judgment (5.1–5.8), system prompt contents | Overridden | D3, 04 (Rakazo prompt architecture; trading knowledge only in tool descriptions and built-in skills) |
| 6 Invisible safety core (6.1–6.10) | **Kept** in substance as P-1–P-9 | 10; the "6.7 ordering against mode changes" becomes ordering against approval-rule changes (05) |
| 7 Environment, workspace, secrets, `lonora` CLI | Overridden | D12, D13, 09; the workspace CLI's fate is **02#1** |
| 8 Knowing the owner (profile, signals, "What I know about you") | Overridden | D7, 06 |
| 9 Brokers (MetaApi, verification, broker health) | **Kept** | D17, P-4, 10 |
| 10 Interface: clay and the five fixed cards (10.3.1, 10.3.2) | Overridden | D14, 11 |
| 11 Proactivity (attention, push list, quiet hours) | Overridden | D10, D14 push kinds, 11 §8 |
| 12 Model providers | Overridden | D8, 07 |
| 13 Nothing built stays off | Overridden | 00 §3 rule 2 |
| 14 Removal plan; 14.1 core regression tests | Overridden by 12 and 14; the **14.1 financial test list is kept** inside the financial regression suite (10 §Tests, 12 §11.3 "Keep unchanged") | — |
| 15 Phases | Overridden | 00 §7, 14 |
| 16 Acceptance scenario | Overridden | 14 acceptance tests |
| 17 Carried over | Mixed: "the model decides" kept (rule 8); "no backtesting gate" kept; "Arabic and right-to-left first" kept; "no raw tool names, ids, JSON" kept; "durable runs with checkpoints, recovery, fallback" kept (D1, D2); "one plain status line" replaced by Rakazo activity/progress (08, 11); "self-hosted for a single owner" overridden (D8, D9) | new VISION |

### 2.4 Owner amendments 1–12

| Amendment | Verdict | Note |
|---|---|---|
| 1 No Stop control | **Overridden in part.** No trading kill switch, no `TradingControl`, no `emergency_stop` is reintroduced (Rakazo has none). Rakazo's run Stop (cancel the active runs of a thread; work already done stays done; an `executing` effect becomes `uncertain`, never resent) is adopted (03 `cancel_thread_runs`, 11 `POST /threads/{id}/stop`). `tests/test_no_stop_control.py` is deleted with the code it guards (12 §11.3). | OWNER DECISION (2026-12-04): the complete transformation, Rakazo's run Stop included, is approved |
| 2 MetaTrader only, through MetaApi, any symbol the broker offers, no other venue | **Kept** | P-7, D17; text moves into VISION "Scope" and the `trading` connector tool descriptions (04, 10). The sentence about `lonora.md` is void (file deleted, D3). |
| 3 Lonora Cloud | Split: item 1 (one installation per customer; shared installation out of scope) **kept**, permanently (OWNER DECISION (2026-12-04), OD-3: installations are never consolidated; D9 users and spaces live inside one installation); items 2–3 (operator is not an owner; operator never reads secrets, conversations, memory or trading data; never trades) **kept**; item 4 **overridden** (O-4); item 5 (portal link, nothing sold in the app) **overridden in part**: payments stay the website's staff-verified USDT TRC-20 transfers, and the app's billing screen may submit a subscription or top-up payment through the installation (`POST /api/billing/payments` → site op `payment_submit`, 07); item 6 kept where it concerns hosting hooks; item 7 (billing outside the image) **overridden in part**: the subscription authority, payment verification and the billing configuration stay on the site, while the ledger, usage, the subscription mirror and the billing hold live in each installation (`ln_credit_accounts`, `ln_credit_entries`, `ln_usage_records`, `ln_subscription`, `ln_billing_config`); provisioning and administration stay outside; item 8 kept ("one engine"); items 9–10 kept (suspension and a billing hold never close positions; operator's MetaApi provisioning, narrowed token); item 11 kept for egress limits, "workspace" read as "computer" (D12); items 12–13 kept. | — |
| 4 Subscription sign-in; fixed Pi model list | **Overridden** | D8; OWNER DECISION (2026-12-04) |
| 5 Sixth push kind (stopped Gateway, provider refusal) | **Overridden** | D14 push kinds `completion/failure/help/takeover` plus `incoming_call` and `billing`; a stopped worker is an operator alert (11 §8). |
| 6 Owner's Telegram account and channel signals | **Overridden** | 12#3: Telegram channel reading deleted; a Telegram MCP server can be connected through D13. |
| 7 Lonora is not distributed (repository private) | **Kept** | AGENTS.md does not adopt Rakazo's "public repository" wording; it keeps "never commit secrets or customer data". |
| 8 One app bound to Lonora Cloud; sign-in with email/password, Google, Telegram | **Kept** | D15; identities in `ln_user_identities` (02 §4.1). Whether the Telegram sign-in identity survives the Telegram deletion is **13#5**. |
| 9 Provider CLIs think runs | **Overridden** | D1, D8 |
| 10 All five subscription paths on Cloud | **Overridden** | D8; OWNER DECISION (2026-12-04) |
| 11 No limit on trading accounts | **Kept** | D17 |
| 12 Providers and models as in OpenBot | **Overridden** | D8 |

### 2.5 `docs/cloud/DECISIONS.md` rows

| Row | Verdict |
|---|---|
| D6 Model access (own keys/subscriptions), D41 Who pays for model usage | **Overridden** by OWNER DECISION (2026-12-04) (O-4, D8); replaced by the new rows D55–D60 (§10.9) |
| D52 Provider program in the workspace, D53 Subscription options, D54 OpenBot provider settings | **Overridden** (D1, D8) |
| D43 Workspace `lonora` CLI under the agent's token | **Superseded** by 09; kept only if **02#1** keeps the CLI |
| D46 Signup with staff approval, D48 Where Lonora Cloud runs | **Kept** (OWNER DECISION (2026-12-04), OD-3: one installation per customer, permanently). D46 gains one sentence: activation follows the first verified subscription payment (D57). |
| D7 Website password sign-in, D50 App locates the installation | **Kept** (OD-3); the Telegram sign-in way in D50 follows **13#5** |
| D27, D28, D30, D31 MetaApi provisioning, unlimited connections, Secret card for the broker password, narrowed-token lifetime | **Kept** (D17). "Secret card" becomes the `request_secret` ask block (09, 11); in D28 "a plan" reads "the subscription". |
| D33 Crypto as a venue (rejected) | **Kept** (Amendment 2) |
| D39 Payments on the website | **Kept, amended**: payments are the website's staff-verified USDT TRC-20 transfers; the app's billing screen may submit a payment through the installation (D57, D58) |
| D42 Terminal client for the owner (rejected) | **Kept** rejected |
| D45 MCP OAuth | **Kept** (D13) |
| D49 Mobile-only product | **Kept** (D15) |
| D51 Telegram channels as signals | **Overridden** (12#3) |
| New: D55 Hosted models and provider keys, D56 Subscription plus prepaid balance, D57 Subscription payment and activation, D58 Balance top-ups, D59 Billing configuration, D60 Billing hold | **Added** (OWNER DECISION (2026-12-04)); text in §10.9 |
| D19, D20, D21, D23, D24, D32 Company and legal | **Kept open**, owner and counsel only |

### 2.6 Roadmap "Ideas the reports had already skipped" now adopted

| Skipped idea (row) | Now |
|---|---|
| Approval levels with lists; an LLM approval judge (4.1, 4.4, P2) | Adopted (D4) |
| Expiring approval cards after 30 minutes (10.3) | Adopted for unattended cards (D4, 05) |
| A third-party loop (Pi) (P4) | Adopted as a Python port (D1) |
| Shared team memory every agent can write (3.2.3) | Adopted as space-shared memory documents (D7) |
| Multi-tenant row security; a leader-elected reconciler (Amendment 3.1) | Users and spaces inside one installation adopted (D9); installations stay one per customer (OD-3); leader reconciler adopted (D2) |
| Per-turn tool-call fuse (P1) | Optional env budget, **unset by default** (D1) |
| A model picker (12.2, 12.3) | Still not built (D8) |
| Spend caps, money never-lists, leverage caps (P1) | Only owner-defined optional limits (D6); nothing imposed by Lonora |
| External semantic memory providers (P3) | Only Rakazo's optional provider interface, none configured (D7) |

### 2.7 `docs/plans/lonora-plan.md` §4 "Fixed rules"

| Rule | Verdict |
|---|---|
| No Stop control; no interrupt button in voice calls | Overridden in part (§2.4 Amendment 1) |
| MT5 through MetaApi only | Kept |
| One installation per customer; operator never reads customer data, never trades; `cloud/` not in the image | Operator rules kept; one installation per customer kept permanently (OWNER DECISION (2026-12-04), OD-3); "`cloud/` not in the image" kept |
| Every order through `ExecutionService.execute` "under the agent's Full or Ask mandate" | Door kept (P-1); "Full or Ask mandate" replaced by "under the approval gate and owner limits" (D4, D6) |
| The model decides; "no caps or money limits" | "Model decides" kept; owner-defined limits allowed (D6) |
| Never weaken, skip or delete a test to get a green run; never bypass git hooks | Kept; tests of DELETED systems are deleted in the change that deletes their subject (12 §11.3) — that is not "to get a green run" |
| Secrets never printed, logged or committed | Kept |
| The three product names banned from Android files and images (listed in the message of commit `2f1d349c9`) | Kept |
| "The design does not change"; `DESIGN.md` binds UI work | Kept, with the edits of §10.2 approved as part of this package |
| Read only on a live installation | Kept |

### 2.8 What is not overridden (00 §2.4)

Protected requirements P-1–P-10 (00 §4); Amendment 2; Amendment 3 items 1, 2, 3, 9, 10; the operator's data rules; the financial regression suite; secret handling and redaction; user authorization; production continuity (00 §6). A historical document may be archived while the guarantee it described survives in code and tests.

---

## 3. Inventory and verdicts

Verdicts: **REWRITE** (replaced by text in this document), **EDIT** (kept; passages changed per §10), **ARCHIVE** (moved to `docs/archive/<path>` with the banner), **DELETE** (removed; git history keeps it), **KEEP** (unchanged), **NEW**.

### 3.1 Root and app-level documents

| Path | Lines | Conflicts | Verdict |
|---|---|---|---|
| `VISION.md` | 919 | the whole mandate (§2.2–2.4) | **REWRITE** (§6) |
| `AGENTS.md` | 19 | none in its workflow bullets; lacks the architecture rules | **REWRITE** (§7), workflow bullets and Turborepo block kept |
| `CLAUDE.md` | 73 | §5 points at `docs/plans/lonora-plan.md`; §3 "don't delete dead code" conflicts with subtract-first | **REWRITE** (§8) |
| `docs/ARCHITECTURE.md` | — | — | **NEW** (§5) |
| `README.md` | 74 | first line "Superseded by VISION.md"; body describes the v1 product | **EDIT** (§10.1) |
| `DESIGN.md` | 420 | L15, L24 cite VISION; L174–179 approval/permission card and "five fixed cards"; L306–309 no Stop, five fixed cards | **EDIT** (§10.2) |
| `THIRD_PARTY_NOTICES.md` | ~330 | no Rakazo entry for this transformation | **EDIT** (§12) |
| `apps/android/ARCHITECTURE.md` | 117 | L21 `workmanager` attention polling; L57–68 safety rules naming trading modes; L106 trade approval | **EDIT** (§10.3) |
| `apps/android/README.md` | 274 | L197 trade approval's decision | **EDIT** (§10.4) |
| `apps/chart-renderer/README.md` | 20 | none | KEEP |
| `cloud/site/README.md` | 103 | L8, L73, L75, L79 cite VISION Amendments 3, 6, 8; L12 says customers bring their own model keys (BYOK); L85 describes the one-time activation payment | **EDIT** (§10.5) |
| `packages/ui-tokens/TOKENS.md` | 106 | one VISION mention | **EDIT**: replace the citation with `DESIGN.md` |
| `.claude/settings.json` | — | none | KEEP (floorplan plugin, `SessionStart` hook) |
| `.claude/skills/**` (incl. `ponytail`) | — | none | KEEP |
| `floorplan/*` | — | describes the v1 tree | KEEP as a navigation aid (§9) |
| `infra/release/compatibility.json` | — | — | KEEP; changed only by 11 §10 release sequence |

### 3.2 `docs/*.md` (top level)

| Path | Lines | What conflicts | Verdict |
|---|---|---|---|
| `GPT_LIVE.md` | 37 | realtime voice bridge (D16 deleted) | ARCHIVE |
| `acceptance-scenario.md` | 124 | VISION §16 scenario | ARCHIVE (14 holds acceptance) |
| `account-authority.md` | 245 | authority/delegation | ARCHIVE |
| `agent-eval.md` | 430 | evals of the old prompts/policy | ARCHIVE |
| `agent-memory-and-recall.md` | 477 | semantic/ranked memory | ARCHIVE |
| `agent-operating-policy.md` | 139 | constitution/policy chapters | ARCHIVE |
| `agents-from-chat.md` | 192 | lead/team creation | ARCHIVE |
| `attention.md` | 112 | attention projection | ARCHIVE |
| `avatar-facial-geometry.md` | 115 | first line "Superseded by VISION.md" only | **EDIT** (drop that line; content is the avatar painter, kept code) — 12 §11.2 lists `avatar-*.md` as archived; **13#6** |
| `avatar-motion.md` | 48 | same | **EDIT** (same, **13#6**) |
| `brand-kit.md` | 22 | none | KEEP |
| `broker-position-sizing.md` | 52 | 2 passages naming mode/grant | **EDIT** (§10.6) |
| `chart-use-verification.md` | 58 | 4 passages | **EDIT** (§10.6) |
| `chat-delivery-and-stream.md` | 40 | v1 reply stream | ARCHIVE |
| `context-budgeting.md` | 52 | context engine | ARCHIVE |
| `context-engine.md` | 269 | context engine | ARCHIVE |
| `decision-readiness.md` | 94 | decision gates (10) | ARCHIVE |
| `demo-broker-verification.md` | 56 | 1 passage | **EDIT** (§10.6) |
| `financial-execution-recovery.md` | 231 | journal/door/reconciliation (kept); 8 passages on mode/grant/approval | **EDIT** (§10.6) |
| `flexible-agent-scope.md` | 103 | scope modes | ARCHIVE |
| `gateway-reliability.md` | 314 | Gateway loop design | ARCHIVE |
| `genui.md` | 266 | GenUI (D14 deleted) | ARCHIVE |
| `incoming-attention.md` | 158 | attention | ARCHIVE |
| `market-analysis.md` | 246 | 14 passages; decision workflows | **EDIT** (§10.6) |
| `market-structure.md` | 36 | 2 passages | **EDIT** (§10.6) |
| `mcp-boundary.md` | 72 | old MCP trust model | ARCHIVE |
| `morning-brief.md` | 98 | morning brief (D10 deleted) | ARCHIVE |
| `open-web-research.md` | 194 | 2 passages | **EDIT** (§10.6) |
| `operations.md` | 835 | v1 operations runbook (Gateway, resident, workspace) | ARCHIVE; a v2 runbook is written by 14 Phase 9 (**13#7**) |
| `owner-actions.md` | 485 | owner-action cards | ARCHIVE |
| `owner-vocabulary.md` | 112 | mandate vocabulary | ARCHIVE |
| `proactive-wakes.md` | 203 | v1 wakes | ARCHIVE |
| `proactivity.md` | 204 | attention/proactivity | ARCHIVE |
| `provider-resilience.md` | 383 | provider routing (D8) | ARCHIVE |
| `skill-executable-lifecycle.md` | 101 | v1 skill packages | ARCHIVE |
| `skill-repository-inspection.md` | 75 | v1 skill sources | ARCHIVE |
| `supervision.md` | 221 | supervision | ARCHIVE |
| `thread-preferences.md` | 90 | L1 banner; L48 "flat team (mandate 14.2.6)" | **EDIT** (§10.6) |
| `tool-execution-runtime.md` | 641 | old engine | ARCHIVE |
| `trading-safety.md` | 147 | "one line" of whether an agent can trade from mode, grant and Stop | ARCHIVE (its never-resend content is kept in `financial-execution-recovery.md` and 10) |
| `trading-skills.md` | 58 | 2 passages | **EDIT** (§10.6); 06 decides skill contents |
| `trusted-sources.md` | 361 | trusted sources (deleted) | ARCHIVE |
| `usage-dashboard.md` | 70 | provider usage dashboard | ARCHIVE |
| `wauth-plan.md` | 509 | historical plan | ARCHIVE |
| `workspace-created-skills.md` | 58 | workspace skills | ARCHIVE |

No top-level document is DELETED: 12 §11.2 moves them to the archive, and the archive keeps them readable for owners and auditors. `trading-safety.md` is the one document 12 lists as KEPT that this document archives (12 gave `13` that choice).

### 3.3 `docs/` subfolders

| Path | Content | Verdict |
|---|---|---|
| `docs/android/` (PARITY 172, analysis/README 14, forui-0.15.1-baseline 341, lonora-api-contract 1347, lonora-local-runtime 262, lonora-mobile-inventory 867, lonora-web-inventory 523) | v1 API contract, parity and inventories | ARCHIVE whole folder; 11 §10 is the API plan. `forui-0.15.1-baseline.md` is also archived (the Android design baseline is `DESIGN.md`). |
| `docs/cloud/DECISIONS.md` (66) | Cloud decision register; D6 and D41 say customers bring their own model access | **REWRITE** (§10.9) |
| `docs/cloud/README.md` (28) | Cloud entry page; L8 says customers bring model provider accounts; links archived plans | **REWRITE** (§10.9) |
| `docs/cloud/` other files (AMENDMENT-3-DRAFT 75, JOURNEY 13, PHASES 292, PLAN 888, website/README 52, website/Lonora_Website_v03.html) | original hosting plan, journey and website draft | ARCHIVE |
| `docs/handoff/` (CURSOR_HANDOFF 220, prod-counts-2026-11-20, v38-open-findings.json, wauth-plan 509) | handoffs | ARCHIVE |
| `docs/plans/lonora-plan.md` (644) | the v1 plan | ARCHIVE |
| `docs/proposals/` (README, agent-environment, mcp-oauth, model-catalog-and-chatgpt-signin, roadmap-2026-11.ar, roadmap-2026-11 1362, trading-expertise 685, web-research) | proposals and the November roadmap | ARCHIVE |
| `docs/reference/` (README, floorplans, studies/rakazo-*, studies/openmausbot-*, gap-*, lonora-providers, lonora-trading-knowledge, aichart-*, policy-subscription-signin) | research material | ARCHIVE |
| `docs/i18n/` (README 38, glossary 70) | translations | **EDIT** (§10.8) |
| `docs/mobile/` (ota 48, voice-native-verification 64, screenshots/) | v1 OTA and realtime voice checks | ARCHIVE |
| `docs/ui-reference/` (Lonora-Desktop-37/38.html, PORT_MAP-38, UI_BUGS-38, UI_CHANGES-38) | desktop UI references | ARCHIVE |
| `docs/visual/` (avatar-refinement) | avatar refinement | ARCHIVE |
| `docs/transformation/` | this package | **NEW** (step 0.1) |

### 3.4 Agent-runtime resources (model-facing; v1 runtime data)

These are not documentation for engineers; v1 loads them at runtime. They are **frozen** in Phase 0 (no edits) and deleted when v1 code is removed (12 §14.1 step 7c). No v2 module may read them (import/path lint, 14).

| Path | Verdict | Replacement | When |
|---|---|---|---|
| `resources/bootstrap/AGENTS.md` | DELETE | 04 prompt modules | Phase 9 |
| `resources/bootstrap/SOUL.md` | DELETE | 04 (Rakazo identity prompt) | Phase 9 |
| `resources/bootstrap/LICENSE.nanobot` | KEEP while a nanobot-derived file remains; then DELETE with its notice entry (12 §4) | — | — |
| `resources/constitution/{collaboration-policy,identity,memory-policy,security-policy,tool-policy,trading-policy}.md` | DELETE | 04, 05, 06, 08 prompt modules | Phase 9 |
| `resources/system/lonora.md` (574 lines; chapters core, voice_surface, voice, market, charts, account, trading, tasks, memory, collaboration, research, files, intelligence) | DELETE | 04; trading knowledge → tool descriptions and built-in skills (D3) | Phase 9 |
| `resources/system/manifest.json` | DELETE | prompt version constant (04) | Phase 9 |
| `resources/prompts/genui_v2.md`, `genui_v2_teaching.md` | DELETE | blocks; GenUI complete removal (OWNER DECISION (2026-12-04), 12 §9.16) | Phase 9 |
| `resources/prompts/consolidator_archive.md` | DELETE | memory documents (D7) | Phase 9 |
| `resources/prompts/group_behavior.md`, `subagent_system.md` | DELETE | 08 prompt modules (Rakazo text) | Phase 9 |
| `resources/prompts/run_context_summary.md` | DELETE | `compaction_prompt.py` (03, 04) | Phase 9 |
| `resources/prompts/command_search.md`, `command_skill.md`, `command_summary.md`, `command_task.md`, `suggested_reply.md`, `web_search_on.md` | DELETE | 04 decides whether any survives as a prompt module | Phase 9 |
| `resources/device-connector/{README.md,lonora-device.py}` | DELETE | user computer not ported (12 §4) | Phase 9 |
| `resources/skills/*` (26 folders) | per 06 and 12 §4 (SIMPLIFIED; `following-signal-channels` DELETED; `memory` REPLACED) | `ln_agent_skills` built-ins | Phase 5 |

Code and packaging tied to these files, removed in the same change as the files:

| Item | Verdict |
|---|---|
| `packages/agent-runtime/pyproject.toml` L16–20 shared-data entries for `resources/` | narrow to the skills folder (and `LICENSE.nanobot` while kept) |
| `lonora_agent/skills/loader.py` `load_constitution`, `system_policy.py`, `visual_policy.py` | DELETE (12 §4) |
| `scripts/export_agent_tool_reference.py`, `scripts/check_policy_distribution.py`, `scripts/export_genui_catalog.py` and their three lines in `scripts/build.sh` (L8–L10) | DELETE |
| The rest of GenUI (contracts, compiler and vocabulary incl. `display_bindings.py`, persistence and submit, `run.rich_partial` streaming, the ui-state API, Android `features/rich/{genui,visual}/*`, `rich_content_view.dart`, `rich_actions.dart`, `rich_slider.dart`, `rich_parts.dart`, `rich_strings.dart`, and their tests and goldens) and the Android model picker (`features/settings/models_screen.dart`, `features/settings/models/*`) | DELETE with the code, per the one list in 11 §3.7 / 12 §9.16; this document only archives `docs/genui.md` and `docs/owner-actions.md` (§3.2) and deletes the two GenUI prompts above |
| tests `test_system_policy.py`, `test_native_visual_policy.py`; and in the same change review `check_task_wake_context.py`, `test_conversation_conveniences.py`, `test_device_connector.py`, `test_workspace_package.py`, `test_no_stop_control.py`, `test_capability_exposure.py`, `test_skill_runtime.py`, `test_teammate_runtime.py`, `test_backtesting_excluded.py` | follow 12 §11.3; `test_backtesting_excluded.py` is **kept** (financial suite) with its resource reads repointed to skills/prompt modules |

---

## 4. Archive procedure and banner

1. `git mv <path> docs/archive/<path relative to repo root, without the leading docs/>` (example: `docs/genui.md` → `docs/archive/genui.md`; `docs/cloud/PLAN.md` → `docs/archive/cloud/PLAN.md`). Non-Markdown files (HTML, JSON, PNG) move without a banner.
2. Insert the banner as the first lines of every archived Markdown file. If the file starts with `Superseded by VISION.md`, replace that line with the banner.
3. Fix relative links inside archived files only where a link checker fails the build; otherwise leave archived text untouched.
4. Add `docs/archive/README.md` (text below).

Banner (exact; `<DATE>` is the merge date, ISO format):

```markdown
> **Archived — not authoritative.** This document describes Lonora before the Rakazo-based
> transformation. It was superseded on <DATE> by `docs/ARCHITECTURE.md`, `VISION.md`,
> `AGENTS.md` and the package in `docs/transformation/`. Nothing here requires keeping,
> restoring or extending a system those documents delete. Financial guarantees it describes
> that still hold are restated in `docs/transformation/10_*` and enforced by tests.

```

`docs/archive/README.md` (exact):

```markdown
# Archive

Historical Lonora documents, kept for reference and audit. None of them is an instruction.
Current authority: `docs/ARCHITECTURE.md`, `VISION.md`, `AGENTS.md`, and, until the
transformation is complete, `docs/transformation/00_MASTER_IMPLEMENTATION_DIRECTIVE.md`.

Paths below this folder mirror their original place under `docs/`. Git history keeps
every earlier version.
```

---

## 5. New `docs/ARCHITECTURE.md`

Condensed from 02 with the rules of 00 §3–§4. Exact text:

````markdown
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
````

---

## 6. Rewritten `VISION.md`

````markdown
# Vision

Lonora exists so that people can have AI agents that trade their MetaTrader accounts with
them, keep working while they are away, and come back with results.
It is a hosted service used from one Android app. It is built on Rakazo's agent architecture
and specialized for trading.
It owns exactly one thing: the durable home in which each agent's identity, conversation,
memory, routines, trading work and computer remain available over time.

## Persistent agents, not disposable chats

An agent is a continuing identity with a name, a description, private instructions, one
visible conversation and durable working state.
An agent works in the background, returns with a result, and asks for help only when it
needs information, judgment, authorization or protected input.
An agent stays available for conversation while its work continues.
A person may have several agents; none is a lead, and no agent supervises another. Agents
cooperate by messages, helpers and groups.
The first agent of a new user is named Lonora. Its trading skill comes from its
instructions, the built-in trading skills and the trading connector, not from a fixed role.

## The model decides; the system keeps it correct

Lonora has no hardcoded trading strategy, no mandatory analysis workflow, no backtesting gate
and no financial restriction of its own. The agent chooses its approach.
The system enforces correctness: one financial door, a journal, idempotency, broker
verification, reconciliation, and never resending an order whose result is unknown.
The only financial limits are the ones the user sets, and they hold in every approval mode.

## Trust is explicit and verified

Every consequential action, trading included, follows the user's approval mode (Ask, Auto or
Never) and their allow, ask and block rules. Trading has no separate authorization of its
own. An automated review that errors or is unsure asks rather than acting.
Authorization is never carried over implicitly: no earlier permission becomes a new one, and
an approval that waited too long while nobody was there expires.
Spaces are authorization boundaries: chats, files, memory, computers, secrets and trading
accounts do not mix across them.
Secrets never reach a model. Private model reasoning is never shown as a message.
Important effects are verified independently, and recovery preserves known-good user state.

## General primitives, not features

People ask for millions of things. Lonora gives agents general primitives (tools,
connections, a computer when needed, memory, skills, routines, watches, messages) and lets
the model compose them, instead of building one feature per request.
Agents learn by editing their own memory, skills and instructions.
Routines remain scheduled prompts or watches; they do not become a workflow language.

## Calm on the surface, rigorous underneath

Chat shows the agent's reply, useful progress, results and genuine requests for help, not
its internal tool lifecycle, raw tool names, ids or JSON.
Replies are message blocks. For a dashboard, report, tracker or comparison an agent builds a
page that opens in the app and that it keeps up to date. There is no other generated
interface.
Arabic and right to left come first; agents reply in the user's language.
The Android app expresses intent and renders state; the backend owns orchestration,
authorization, validation, retries, recovery and provider translation.
Implementation complexity is acceptable only when it protects a real boundary or makes the
experience simpler and more reliable.

## A hosted service

Lonora is operated as a hosted service. Each customer has one isolated Lonora installation
of their own, permanently; installations are never merged. Lonora Cloud, the company's site
and admin panel, provisions, updates, monitors and bills every installation from one place.
Inside an installation, people sign in to the app and work in their spaces.
The company manages the models, the providers and their keys centrally and changes them in
the admin panel without a code change. Customers never bring keys, connect providers or pick
models; the app shows which model is in use.
A customer pays a fixed monthly subscription for their server and its hosting, and keeps a
prepaid balance for model use. Every model call is charged to that balance (answers, helpers,
summaries, setup, the automated approval review and voice) at the prices and margin the
company sets in the admin panel; the company funds no model use. The balance never expires,
a subscription change never resets it, and it can be topped up at any time, also while the
subscription has lapsed. Payments are transfers in USDT (TRC-20) that staff verify.
When the subscription is not active or the balance runs low, the installation is put on a
billing hold: no new agent work starts, routines skip and watches stay quiet, but nothing is
deleted, and signing in, security, export and deletion, broker connections, trading limits,
viewing, pausing agents and routines, denying approvals, closing a position by hand,
reconciliation, billing and top-up stay available. Work resumes when the hold is cleared.
Users set their own limits: trading limits on their accounts, and the approval mode and
rules for everything their agents do.
The operator is not an owner of anyone's work: no operator person reads a user's secrets,
conversations, memory or trading data, places or changes an order, or changes an agent,
except by restoring that user's own backup at their request. Running the user's agents on
the company's models is the service itself.
Suspending a user, or a billing hold, never closes or changes their open positions.

## Scope

Lonora trades only MetaTrader accounts connected through MetaApi, on any symbol the user's
broker offers, through the one execution door. It places, modifies or cancels no order and
moves no funds on any other venue, by any path. Reading public information about other
markets is not trading.
A user may connect as many MetaTrader accounts as they want.
Lonora is not a broker, a trading platform, a model marketplace, a general virtual-machine
manager or a visual workflow builder. It is not distributed: the code is private.
The product is the Android app. There is no web client and no messaging-app surface.
`docs/ARCHITECTURE.md` describes the mechanics; they follow this vision.
A change aligns when it strengthens persistent useful work, correct trading, explicit trust
or calm interaction. A change should be resisted when it adds a second engine, a fixed
strategy, a hidden restriction, a way around the execution door, or internal machinery shown
to the user.

## Standing owner decisions

| Decision | Since |
|---|---|
| The owner approved the complete transformation: Rakazo's architecture, re-implemented in Python, is Lonora's architecture; one engine | 2026-12-04 |
| Rakazo is the authority for the engine, personality, prompts, context, memory, skills, approvals, autonomy, scheduling, collaboration, computer, capabilities, message blocks and Pages; Lonora keeps Python, its trading specialization and its identity | 2026-12-04 |
| A hosted service: the company manages models, providers and keys centrally in the admin panel; customers never bring keys or pick models | 2026-12-04 |
| A fixed monthly subscription plus a prepaid model balance that never expires; prices, top-ups, margin, minimum balance, models, providers and voice rates are set in the admin panel; no plans, tiers, packs, trials, referrals or card processor | 2026-12-04 |
| Every model call is charged to the balance; a billing hold stops new work, keeps the essential operations and deletes nothing | 2026-12-04 |
| One isolated installation per customer, permanently, managed centrally by Lonora Cloud | 2026-12-04 |
| Every tool, trading included, follows Rakazo's approvals exactly; no separate financial authorization; the user's own trading limits always hold; old trading authorization is never carried over | 2026-12-04 |
| GenUI is removed; message blocks and Pages are the rich surfaces | 2026-12-04 |
| Payments are USDT (TRC-20) transfers on the company website, verified by staff | 2026-11-27 |
| Signup on the website, staff approval, then activation of the customer's installation | 2026-11-25 |
| MetaTrader only, through MetaApi; no crypto or other venue | 2026-11-22 |
| The operator's MetaApi account provides connections; the user enters account number, server and password once | 2026-11-22 |
| Unlimited trading accounts per user | 2026-12-01 |
| Mobile-only: the Python backend and the Android app | 2026-11-22 |
| One app bound to the service; sign-in with email and password or Google | 2026-11-29 |
| The code is private and not distributed | 2026-11-29 |
| Remote MCP servers may be connected with OAuth | 2026-11-22 |

## Questions the owner answered (2026-12-04)

| Question | Answer |
|---|---|
| OD-1 How is model access provided? | Hosted: the company manages models, providers and keys centrally; customers never bring keys; Rakazo's model runtime (offerings, roles, fallback, per-attempt metering, fail-closed pricing) is kept |
| OD-2 Should risk-increasing orders always ask a person, in every mode? | No. Trading follows Rakazo's approvals exactly, with the user's own limits; execution correctness, broker-result verification and duplicate prevention stay |
| OD-3 Consolidate per-customer installations into one deployment? | Never. One isolated installation per customer, permanently, managed centrally by Lonora Cloud |
| OD-4 Where are models, prices and margins set? | In the admin panel; nothing is hard-coded or seeded in a migration |
| OD-5 Agent-built pages in the app? | Yes: Rakazo Pages, rendered in the Android app in Lonora's visual identity |

## Open decisions

| Question | Who decides |
|---|---|
| Company jurisdiction, regulatory position, target markets and geo-blocking, unlicensed assets, data retention, MetaApi commercial agreement (`docs/cloud/DECISIONS.md`) | owner and counsel; implementers never settle these |
````

---

## 7. Rewritten `AGENTS.md`

The new file is the fenced text below, followed by the existing Turborepo managed block copied byte for byte from the current `AGENTS.md` (from `<!-- BEGIN:turborepo-agent-rules -->` through `<!-- END:turborepo-agent-rules -->`, lines 10–19 at the pinned commit). `turbo` re-adds that block, so it is kept.

````markdown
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
````

---

## 8. Rewritten `CLAUDE.md`

Rakazo's `CLAUDE.md` is the single line `@AGENTS.md`. Lonora keeps that import first and keeps its own behavioral guidelines (§1, §2, §4 unchanged; §3 adjusted for subtract-first; §5 rewritten).

````markdown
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
````

---

## 9. Floorplan (12#14)

| Item | Verdict |
|---|---|
| `floorplan/architecture.json`, `descriptions/*`, `recent-work.json` | **KEEP** as a navigation aid. CLAUDE.md demotes it from "read first, before any search" to "read to find an area, confirm in code". |
| Map updates | Each phase that adds, moves or deletes files updates the map in the same commit (existing rule). New nodes use 02 §3 package names. |
| Regeneration | After Phase 9 removes v1 code, rebuild the map for the v2 tree in one commit. |
| `docs/reference/floorplans/{rakazo,openmausbot}.json` | ARCHIVE with `docs/reference/` |

---

## 10. EDIT patches

Each patch changes only the named passage. "Remove" means delete the sentence or bullet; do not leave a placeholder.

### 10.1 `README.md`

| Passage | Change |
|---|---|
| L1 `Superseded by VISION.md` | delete the line |
| Product description (Arabic paragraph after the title) and any sentence naming the lead agent, trading modes, the "five fixed cards", the web client, model provider keys or the workspace | rewrite to one paragraph: Lonora is a hosted, mobile-only agent service specialized in trading MetaTrader accounts; the Python backend and the Flutter app in `apps/android`; agents keep working on the server when the app is closed. Then link `VISION.md`, `docs/ARCHITECTURE.md`, `AGENTS.md`. Keep build and run instructions that still work at the commit; mark none as future work. |

### 10.2 `DESIGN.md`

| Line(s) | Old | New |
|---|---|---|
| 15 | "The conversation is the product (VISION P5):" | "The conversation is the product:" |
| 24 | "first (VISION 17);" | "first;" |
| 174–176 | "`ActionCard` and `LnCardSurface`: the bordered conversation card for approvals and permissions:" (rest of bullet unchanged) | "`ActionCard` and `LnCardSurface`: the bordered conversation card for ask blocks (approvals, questions, secret requests, choices):" (rest unchanged) |
| 177–179 | "The five fixed cards (VISION 10.3) are built on these: the Trade Approval card (`features/cards/trade_approval_card.dart`), the Execution Receipt, the owner-action cards (Secret, Mandate and the others in `features/cards/`). Their layout is fixed: an agent never restyles them." | "Ask blocks and the trade receipt are built on these. Their layout is fixed by the app; an agent's content fills them and never restyles them." |
| 306 | "No Stop control anywhere and no interrupt button in voice calls (VISION Amendment 1)." | "No trading kill switch. The only stop is the conversation's run Stop, which stops agent work and never cancels or closes a broker order." |
| 307 | "(VISION 17)." | "." |
| 308–309 | "No restyling of the five fixed cards from agent content; an agent's presentation lives inside the conversation only (VISION 10)." | "No restyling of ask blocks or receipts from agent content; an agent's presentation lives in message blocks only." |

The run Stop control and ask-block variants reuse existing tokens and components (`ActionCard`, `LnCardSurface`, header circles); their goldens are added in Phase 8 (11 §11). No new token is introduced (**13#3**).

### 10.3 `apps/android/ARCHITECTURE.md`

| Line(s) | Change |
|---|---|
| 21 (Notifications row) | "`flutter_local_notifications` + `workmanager` (attention polling fallback)" → "`firebase_messaging` (FCM) + `flutter_local_notifications`; no polling" — applied in Phase 8 with the code (11 §11), not in Phase 0 |
| Realtime section (about L70–83) | in Phase 8: describe hello with cursor, `{cursor}` signal, re-read events in batches of 200 (11 §2) |
| Safety section (about L57–68) | in Phase 8: replace mode/approval wording by "ask blocks are answered with `POST /threads/{id}/answer`; trading orders the user places go through `/trading/execute`; held order identities (`held_operations.dart`) are never resent" |
| L106 "or a trade approval's decision" | in Phase 8: "or an ask block's answer" |

Phase 0 adds only one line under the title: "Contracts change in Phase 8; see `docs/transformation/11_COMMUNICATION_AND_MOBILE.md`." The file describes the code at each commit, so its body changes with the code.

### 10.4 `apps/android/README.md`

L197 ("…or while an order or a trade approval's…") changes in Phase 8 with the trade approval card deletion: "…or while an order or an ask block's answer…". L47 ("never call order execution, `POST /api/runs`, webhooks or approval decisions") changes in Phase 8 to name the new endpoints (`/threads/{id}/answer`).

### 10.5 `cloud/site/README.md`

| Line | Change |
|---|---|
| 8 "(VISION Amendment 3 §7)" | "(`VISION.md`, A hosted service)" |
| 73 "(VISION Amendment 3 item …)" | cite `VISION.md` "Standing owner decisions" |
| 75 "### Sign-in with Google and Telegram (VISION Amendment 8)" | keep the heading text until **13#5** is decided; drop the citation |
| 79 section "The owner's own Telegram account (VISION Amendment 6)" | delete the section in the change that deletes Telegram channel reading (12#3), not in Phase 0; Phase 0 drops only the citation |
| 3 "(docs/cloud/DECISIONS.md D46)" | keep; append "Billing follows D55–D61." (Phase 0) |
| 12, last sentence "…ومفاتيح النماذج يضعها العميل بنفسه داخلها (BYOK)." | Phase 0: replace with "وتدير الشركة نماذج الذكاء الاصطناعي ومزوّديها ومفاتيحها مركزياً من لوحة الإدارة، ولا يضع العميل أي مفتاح." |
| 36–45 and 69–73 "Operator keys" | Phase 5, with the code: add one bullet in each language: model provider keys are pasted under the operator keys, one per provider, sealed with `SETTINGS_KEY`, delivered to every installation as `LONORA_PROVIDER_KEY_<NAME>` by `customer.sh settings`, and named by an offering's `credential_env` in the billing settings; never shown again. Delete the "Telegram API ID / hash" bullet (L44) with 12#3 |
| 51 (Arabic) and 88 (English) workspace bullet | Phase 7, with the code: delete the sentence about a provider program raising the workspace limit to 4 GiB; the rest follows 09 (computer) |
| 67 sudoers sentence naming `workspace * start-program` | Phase 7: drop `start-program` (12 §9.17) |
| 85 "Payment (USDT on TRON, TRC-20)" bullet | Phase 5, with the code: "**Billing (USDT on TRON, TRC-20).** Set the wallet under «الدفع بـ USDT» and everything else under **Billing settings**: the subscription price, the top-up options (price paid, credit granted), the offerings (provider, model, cost per million tokens, key name), the margin, the minimum balance, the default, fallback and role offerings and the voice rates. Each save is a new version; installations pick it up within a minute. Customers submit a transfer id for a subscription or a top-up on their account page or in the app. Check the amount and the address on tronscan.org, then verify or reject it (with a reason) in the **Payments** queue: a verified subscription payment extends the period by one calendar month from the later of today and the current end, and the first one is also the activation payment; a verified top-up reaches the installation's balance once. **Account billing** shows the subscription, the last balance the installation reported, cancellation (ends the subscription now; the balance stays) and adjustments, which always need a reason. Billing never deletes an installation or closes a position." |
| 103 test count | updated with the tests that the billing change adds (12 §9.17) |

### 10.6 Kept trading and research documents

For `financial-execution-recovery.md`, `broker-position-sizing.md`, `demo-broker-verification.md`, `market-analysis.md`, `market-structure.md`, `chart-use-verification.md`, `trading-skills.md`, `open-web-research.md`, `thread-preferences.md`:

1. Delete a first line `Superseded by VISION.md`.
2. Find the passages with `grep -n -i -E "mandate|trading_mode|full mode|ask mode|grant|trade approval|activation review|supervis|lead agent|genui|owner.action|attention|VISION|task_wait|continuous task|morning brief|provider program|subscription|api key"`.
3. For each hit: if it states a guarantee of P-1–P-9 (journal, door, idempotency, reconciliation, verification, sizing, egress), keep the sentence and replace the authority words: "under the agent's mode / grant / mandate" → "after the approval gate allows it"; "Trade Approval card" → "approval ask"; "VISION n.n" → remove the citation. If it describes a deleted system (mode switching, drift renewal, decision readiness, opportunities, Tasks, attention, supervision, flat team), delete the sentence.
4. `market-analysis.md`: delete any required analysis sequence or gate (00 §3 rule 8); keep descriptions of tools and data.
5. `financial-execution-recovery.md`: keep the journal, uncertain-outcome, reconciliation and attestation sections intact; the owner attestation is now the system settle ask (11 §6).
6. `thread-preferences.md` L48: delete "(mandate 14.2.6)" and the clause about the flat team template.

Counts of hits at the pinned commit (for review): financial-execution-recovery 8, broker-position-sizing 2, demo-broker-verification 1, market-analysis 14, market-structure 2, chart-use-verification 4, trading-skills 2, open-web-research 2, thread-preferences 5. Exact sentence-level edits are left to the patch (**13#8**).

### 10.7 Scripts

| File | Change |
|---|---|
| `scripts/gate.sh` L2 `# The one gate (VISION 14.1.2): run it in full before every merge to main.` | `# The one gate (AGENTS.md): run it in full before every merge to main.` |
| `scripts/build.sh` L8–L10 (tool reference, GenUI catalog, policy distribution checks) | unchanged in Phase 0; removed with the resources in Phase 9 (§3.4) |

### 10.8 `docs/i18n/`

| Passage | Change |
|---|---|
| `README.md` L3 "(VISION 17)" | remove the citation |
| `glossary.md` L5 "(VISION 17)" | remove the citation |
| `glossary.md` rows "Mandate card", "supervised, asks first (Ask)", "Trade Approval card", L68 note | removed in Phase 8 together with the catalog strings they govern; the approval vocabulary rows are added by the change that adds the new strings (05, 11). Phase 0 adds nothing. |

### 10.9 `docs/cloud/` (DECISIONS.md and README.md rewritten)

Both files stay in `docs/cloud/`; the other files of the folder are archived (§3.3).

**`docs/cloud/DECISIONS.md`.** The new file is the text below. A row or line marked `copied [...]` is replaced by the whole row of that ID from the file at the pinned commit, byte for byte, with only the edit named in the brackets; a line "Rows … copied" becomes a table with the six-column header used above and those rows in that order.

````markdown
# Lonora Cloud — decisions

This register holds the current decisions for Lonora Cloud (signup, hosting, broker
provisioning and billing), rejections still in force, and open company and legal decisions.
Product decisions are also listed in `VISION.md`. IDs are stable; git history and
`docs/archive/` hold withdrawn and replaced rows. The owner approved the complete
transformation of Lonora on 2026-12-04 (`docs/ARCHITECTURE.md`).

## Hosting, models and billing (owner decision of 2026-12-04)

| ID | Decision | Recommendation | Why | Blocks | Status |
|---|---|---|---|---|---|
| D55 | Model access and provider keys | **Models, providers and keys are managed by the company.** Lonora is a hosted service. Staff configure models, providers and their keys in the admin panel; changing a model, a provider or a cost needs no code change. Provider keys are operator settings sealed with `SETTINGS_KEY` and delivered to each installation as `LONORA_PROVIDER_KEY_<NAME>`; they never appear in the billing configuration or in any API response. Customers never bring keys, connect providers or pick models. Replaces D6 and D41. | Owner decision of 2026-12-04 (complete transformation approved). | — | Confirmed (2026-12-04) |
| D56 | How customers pay for Lonora | **A monthly subscription plus a prepaid balance.** The subscription is a fixed monthly price for the customer's server and hosting. Model use is paid from a prepaid balance: every model call (answers, helpers, compaction, setup, the automated approval review, speech to text and text to speech) is charged at cost × (1 + margin). The company funds no model use. The balance never expires and is never reset by a subscription change. There are no tiers, plans, monthly allocations, credit lots, expiries, packs, trials or referrals, and no card processor. | Owner decision of 2026-12-04 (complete transformation approved). | — | Confirmed (2026-12-04) |
| D57 | Subscription payment and activation | **Subscription payment and activation.** The customer sends a USDT (TRC-20) transfer for the subscription and submits its transfer id on the website or in the app. Staff verify it in the payments queue: the period ends one calendar month after the later of now and the current end, and the subscription is active. The first verified subscription payment is also the activation payment (D46). Staff may cancel a subscription, which ends it now; the balance is untouched, and billing never deletes an installation. | Owner decision of 2026-12-04 (complete transformation approved). | — | Confirmed (2026-12-04) |
| D58 | Balance top-ups and adjustments | **Balance top-ups.** The customer may top up at any time, also while the subscription has lapsed, choosing one of the top-up options staff configured (price paid, credit granted) and submitting the transfer id. A verified top-up is delivered to the installation once. Staff may adjust a balance up or down, always with a written reason. Every payment can be rejected with a reason. | Owner decision of 2026-12-04 (complete transformation approved). | — | Confirmed (2026-12-04) |
| D59 | Where billing is configured | **The billing configuration lives in the admin panel.** Subscription price, top-up options, offerings (provider, model, cost rates per million tokens, optional margin), the margin, the minimum balance, the default, fallback and role offerings, and voice rates form one versioned configuration. Each change writes a new version and keeps the old ones. Installations receive it through the installation API and run on their last known configuration and state when the site cannot be reached. Nothing is hard-coded or seeded in a migration. | Owner decision of 2026-12-04 (complete transformation approved). | — | Confirmed (2026-12-04) |
| D60 | Billing hold | **Billing hold.** An installation is on hold when its subscription is not active or its balance is at or below the minimum (the subscription reason wins). The owner is notified once. During a hold no new agent work starts, queued work is cancelled, routines skip their occurrences and watches do not start work; denials are applied and approvals are refused; nothing is deleted. Signing in and security, export and deletion, broker connections, trading limits, viewing, pausing agents and routines, denying approvals, closing a position by hand, reconciliation, broker sync, billing and top-up stay available. Work resumes once the hold is cleared. A hold never closes or changes a position. | Owner decision of 2026-12-04 (complete transformation approved). | — | Confirmed (2026-12-04) |
| D61 | Installations per customer | **One installation per customer, permanently.** Each customer keeps one isolated installation; installations are never consolidated. Lonora Cloud provisions, updates, monitors and bills them. Users and spaces live inside an installation. | Owner decision of 2026-12-04 (complete transformation approved). | — | Confirmed (2026-12-04) |

## Signup and hosting

| ID | Decision | Recommendation | Why | Blocks | Status |
|---|---|---|---|---|---|
| D7 | copied [none] | | | | |
| D46 | copied [append to the Recommendation cell: " Activation follows the first verified subscription payment (D57)."] | | | | |
| D48 | copied [none] | | | | |
| D50 | copied [none; the Telegram sign-in way follows 13#5] | | | | |
| D39 | Payments | **The website handles payments.** Payments are USDT (TRC-20) transfers verified by staff (D57, D58). The app's billing screen may submit a transfer id through the customer's installation; nothing is charged by a card or a processor. | Owner decisions of 2026-11-22 and 2026-11-27 (USDT), amended 2026-12-04. | — | Confirmed (2026-11-22), amended (2026-12-04) |
| D49 | copied [none] | | | | |

## Broker connections (owner decision of 2026-11-22)

Rows D27, D28, D30 and D31 copied [in D28 replace "A plan cannot limit or bill" with "The subscription cannot limit or bill"; in D30 replace "In Lonora's Secret card, as today" with "In Lonora's secret request in chat"].

## Rejections in force

Rows D33 and D42 copied [none]. D45 copied [none] under a heading "Integrations".

## Overridden

| ID | Was | Now |
|---|---|---|
| D6, D41 | Customers bring their own model access; the company sells none | D55, D56 |
| D43 | The agents' workspace `lonora` CLI | the agent computer (`docs/ARCHITECTURE.md`) |
| D51 | Telegram channels as signals | removed |
| D52, D53, D54 | Provider programs, subscription sign-ins, OpenBot provider settings | D55 |

## Company and legal (owner + counsel; never settled by an implementer)

Rows D19, D20, D21, D23, D24 and D32 copied [none].
````

**`docs/cloud/README.md`.** The new file is:

````markdown
# Lonora Cloud

Lonora Cloud runs one isolated Lonora installation for each customer and manages all of them
from one place: the company website, the customer's portal account, and the staff admin
panel. Customers use the Android app; their installation keeps its own database, keys and
computer.

- Customers register on the website; staff approve them, verify the first subscription
  payment and activate their installation.
- Customers connect any number of MetaTrader 5 accounts in chat with the account number,
  server and password. The company pays MetaApi for every connection.
- The company manages the models, providers and keys in the admin panel. Customers pay a
  monthly subscription plus a prepaid model balance, both by USDT (TRC-20) transfer that
  staff verify; every model call is charged to the balance.

## Files

| File | Purpose |
|---|---|
| [DECISIONS.md](DECISIONS.md) | Current Lonora Cloud decisions, standing rejections, and open company and legal decisions. |
| [Cloud site runbook](../../cloud/site/README.md) | Host setup, activation, releases, site, admin panel, billing and backups. |
| [Architecture](../ARCHITECTURE.md) | The installation and its link to Lonora Cloud. |

## Working on Cloud

1. Read `VISION.md`, `AGENTS.md`, `docs/ARCHITECTURE.md` and the decisions.
2. Keep the site and the admin panel under `cloud/`, outside the installation image.
3. Preserve the installation's ownership and execution boundaries. The site verifies a customer
   to look up their installation; the installation checks its own sign-ins; the broker
   provisioner gives each installation a token scoped to its accounts; every order goes
   through the installation's execution door. The site holds the subscription and verifies
   payments; the installation holds the ledger and the billing hold.
4. Use fakes and fixtures for testing. Keep credentials and customer data out of logs and
   commits.
5. Design and check customer-facing interfaces in Arabic and right to left first.
````

---

## 11. Phase 0 acceptance checks

| Check | Command or test | Expected |
|---|---|---|
| No live document cites the old mandate as authority | `grep -rn -E "VISION (P[0-9]|[0-9]+\.|Amendment)|mandate [0-9]" --include=*.md . \| grep -v -E "^./docs/(archive\|transformation)/"` | no hits except §10.4/§10.3 lines deferred to Phase 8 (listed in the PR) |
| No live document says "Superseded by VISION.md" | `grep -rln "Superseded by VISION.md" --include=*.md . \| grep -v docs/archive/` | empty |
| Archive banner present | every `docs/archive/**/*.md` except `docs/archive/README.md` starts with the banner | yes |
| Package copied | `diff -r <approved package> docs/transformation/` | empty |
| Notices | the Rakazo NOTICE block in `THIRD_PARTY_NOTICES.md` equals `rakazo:NOTICE` at `a66c7260` | identical |
| Runtime untouched | `git diff --name-only main -- packages apps infra scripts \| grep -v -E '\.md$'` | only `scripts/gate.sh` (header comment); no `.py`, `.dart`, `.sql`, `.json` or `resources/` file changed |
| No live document offers bring-your-own model keys or plans | `grep -rn -i -E "BYOK\|sells no model access\|provider account" --include=*.md . \| grep -v -E "^./docs/(archive\|transformation)/"` | empty (the `cloud/site/public` pages change with the billing code in Phase 5, 12 §9.17) |
| Build | `bash scripts/build.sh`; `scripts/gate.sh` | green |
| Financial suite frozen | the suite listed in 10 §Tests | green |

---

## 12. `THIRD_PARTY_NOTICES.md`

### 12.1 Section to append (Phase 0)

Append the following at the end of the file, unchanged. The fenced inner block is Rakazo's `NOTICE` at `a66c7260…`, copied verbatim (29 lines).

````markdown
## Rakazo (architecture and prompt port)

Lonora's agent engine, run orchestration, prompts, approvals, memory, skills, autonomy,
multi-agent tools, computer lifecycle, communication model and Pages are derived from Rakazo,
https://github.com/elie222/rakazo, revision a66c7260ea706b1342096a2a7c30850c1cdcad68.
Copyright the Rakazo authors. Licensed under the Apache License, Version 2.0, included in
LICENSE. The engine re-implements in Python the loop semantics of
@earendil-works/pi-agent-core 1.7.0, which Rakazo uses; no Pi package is shipped.

Changes: re-implemented in Python; "bot" renamed "agent" and "Rakazo" renamed "Lonora" in
ported prompt text; trading connector, financial execution door, trading limits and
MetaTrader integration added; Pages rendered in the Android app; web, desktop, messaging
channels, purchases, email and user computers not ported. Each file that contains prompt text or logic ported from Rakazo
starts with the line `# Derived from Rakazo (Apache-2.0): <rakazo path>`.

Rakazo's NOTICE file reads:

```text
Rakazo includes third-party code under the notices below.

Importing a Grok Bot (packages/core/src/agent-import/grok-bot.ts) adapts the
export prompt, reply repairs and export reading of
OpenMausBot's shared/grok-import.ts, https://github.com/milind-soni/OpenMausBot,
Copyright 2026 Milind Soni and OpenMausBot contributors, used under the Apache
License, Version 2.0.

That code in turn adapts the agent-importers plugin in hermes-official-plugins,
https://github.com/NousResearch/hermes-official-plugins, Copyright (c) 2026
Nous Research, used under the MIT License:

  Permission is hereby granted, free of charge, to any person obtaining a copy
  of this software and associated documentation files (the "Software"), to deal
  in the Software without restriction, including without limitation the rights
  to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
  copies of the Software, and to permit persons to whom the Software is
  furnished to do so, subject to the following conditions:

  The above copyright notice and this permission notice shall be included in
  all copies or substantial portions of the Software.

  THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
  IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
  FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
  AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
  LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
  OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
  SOFTWARE.
```
````

Lonora does not port Rakazo's Grok Bot import (`packages/core/src/agent-import/`); the NOTICE is copied whole as 00 §0 and 15 §License require (**13#9**).

### 12.2 Existing entries

Rule (existing): an entry is removed only in the change that deletes the code it covers.

| Entry | Verdict | When |
|---|---|---|
| L1 "Lonora incorporates modified UI primitives and design tokens from Rakazo." | KEEP | — |
| nanobot (bootstrap profiles, retention instructions, description-first SKILL.md organization; `LICENSE.nanobot`) | EDIT: drop "Agent bootstrap profiles, retention instructions and" when `bootstrap/` is deleted; keep the SKILL.md organization sentence while skills keep that layout; delete the entry and `LICENSE.nanobot` if no derived file remains (12 §4) | Phase 9 |
| Hermes Agent progressive tool discovery (`lonora_tools/tool_discovery.py`) | KEEP while the file exists; delete with it if `find_tool` (09) replaces it | Phase 7/9 |
| Hermes memory adaptation (`lonora_memory/edits.py`, `sessions.py`) | DELETE with `packages/memory` | Phase 9 |
| Rakazo revision `2d666c4e…` (Python runtime, single-owner API, …) | KEEP while code from that port remains; its "single-owner API" and "removal of … billing" wording is corrected in the change that adds `ln_spaces` and the billing ledger (Phase 1/5) | Phase 1/5 |
| Tampletgrok / Rakazo UI adaptation (Web and Expo interface) | KEEP while `apps/web`/Expo-derived code remains in the repository; delete with it (12#4) | Phase 9 |
| KLineChart and Lightweight Charts (chart renderer, Android assets) | KEEP | — |
| "Voice uses browser WebRTC and the OpenAI GPT-Live API." | DELETE with the realtime voice bridge (D16) | Phase 8 |
| SearXNG, Playwright, MetaApi SDK, beautifului.dev | KEEP | — |
| `## tiktoken` | KEEP while used | — |
| `## Telegram channel reading` | DELETE with Telegram code (12#3) | Phase 9 |
| `## Server chart captures` | KEEP | — |
| `## OpenUI conversational experience`, `## Open Intelligent UI runtime repair patterns` | DELETE in the change that deletes the last file adapted from them (GenUI complete removal, 12 §9.16) | Phase 8/9 |
| `## Model list (@earendil-works/pi-ai)` | DELETE with the fixed model catalog (D8) | Phase 5 |
| `## Pair icons (nvstly/icons)` | KEEP | — |

---

## 13. Agent-runtime resources: deletion summary

| What | Count | Verdict | Phase |
|---|---|---|---|
| Constitution chapters `resources/constitution/*.md` | 6 | DELETE | 9 |
| `resources/bootstrap/SOUL.md`, `resources/bootstrap/AGENTS.md` | 2 | DELETE | 9 |
| Persona and policy chapters `resources/system/lonora.md` | 1 (13 chapters) | DELETE | 9 |
| Manifest hashes `resources/system/manifest.json` | 1 | DELETE | 9 |
| Prompt files `resources/prompts/*.md` | 12 | DELETE (texts needed in v2 are re-authored or ported in 04/08 prompt modules) | 9 |
| Device connector | 2 | DELETE | 9 |
| Policy tooling: `system_policy.py`, `visual_policy.py`, `load_constitution`, three `scripts/*` checks, `test_system_policy.py`, `test_native_visual_policy.py` | — | DELETE | 9 |
| Skills | 26 folders | 06 / 12 §4 | 5 |

Why Phase 9 and not Phase 0: v1 serves production until each deployment cuts over (00 §6) and loads these files at runtime; editing them would change v1 behavior. v2 never reads them (04 builds prompts from modules; 06 builds skills from `ln_agent_skills`). Nothing in them may be copied into v2 prompt modules except through 04, which decides what Lonora-specific trading knowledge becomes tool descriptions or built-in skills (D3).

---

## 14. Unresolved

Each item is a detail with a default that Codex implements; none is an open owner question (the only one in the package is `15#1`).

1. **13#1** Location of this package inside the repository. Default: `docs/transformation/` with file names unchanged; moved to `docs/archive/transformation/` after Phase 9.
2. **13#3** Visual design of the run Stop control and of ask-block variants. Default: existing `ActionCard`/`LnCardSurface` and header-circle components and tokens; goldens added in Phase 8; no new token.
3. **13#5** Whether Telegram remains a sign-in identity (Amendment 8, D50) after Telegram channel reading is deleted (12#3). Default: VISION lists email/password and Google only; the Telegram identity provider stays in code until 12/07 decide; the README heading in §10.5 is kept meanwhile.
4. **13#6** `docs/avatar-facial-geometry.md` and `docs/avatar-motion.md`: 12 §11.2 lists `avatar-*.md` as archived, but they describe the kept avatar painter. Default: EDIT (remove the banner line only) and keep them in `docs/`. If the reviewer follows 12 literally, archive them; nothing depends on them.
5. **13#7** A v2 operations runbook replacing archived `docs/operations.md`. Default: written in 14 Phase 9 with the cut-over procedure; until then the archived runbook serves v1 operations and is referenced from `docs/archive/README.md` only.
6. **13#8** Sentence-level edits in the nine kept trading and research documents (§10.6) are rule-based, not enumerated here. Default: apply §10.6 rules; the reviewer checks each grep hit.
7. **13#9** Rakazo's NOTICE covers code Lonora does not port (Grok Bot import). Default: copy it whole as 00 requires.
8. **13#10** The roadmap path: 00 §2.2 names `docs/plans/roadmap-2026-11.md`; the file is `docs/proposals/roadmap-2026-11.md` (with `roadmap-2026-11.ar.md`). Default: treat 00's reference as the proposals file; both are archived.
9. **13#11** Hosted data wording in VISION ("running the user's agents on the hosted model is the service itself") narrows Amendment 3 item 3 for model processing only. Default: as written.
