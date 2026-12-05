# Lonora × Rakazo — Implementation Documentation Package

**Codex: start here.** This package tells you how to transform Lonora (`mylonora/lonora`, Python backend + Flutter Android app) into an architectural and behavioral equivalent of Rakazo (`elie222/rakazo`), while keeping Lonora's identity, trading specialization (MetaApi/MetaTrader), customer data and financial-execution guarantees.

**Status: APPROVED by the owner (Ahmed) on 2026-12-04.** This is the final, authoritative implementation reference. The owner approved the complete transformation and answered every owner decision (OD-1…OD-5, `00 §5`). Codex is authorised to replace conflicting historical Lonora decisions, vision documents, constitutions, system prompts and instructions (`00`, *Owner approval and final implementation authority*), while preserving customer data and the protected financial guarantees. Start implementing; do not repeat the investigation or reopen decisions.

## Pinned revisions

| Repository | Commit |
|---|---|
| Rakazo `main` | `a66c7260ea706b1342096a2a7c30850c1cdcad68` (2026-12-04) |
| Lonora `origin/main` | `daee88175241ae10913f83d3a55612e4241145ee` (2026-12-02) |
| Lonora `origin/codex/adaptive-agent-lifecycle` | `87394fe1b070214a7df135c86bd90cb9f57dcc05` (2026-12-04) — see `00 D19` |

No repository was modified to produce this package. Rakazo is Apache-2.0; attribution rules are in `00 §0` and `15 §License`.

## Reading order (mandatory)

1. `00_MASTER_IMPLEMENTATION_DIRECTIVE.md` — owner approval and authority, decisions D1–D21, protected requirements P-1…P-10, the owner's answers to OD-1…OD-5, phases. **Read fully first.**
2. `02_LONORA_TARGET_ARCHITECTURE.md` — target processes, packages, tables, name mapping (`02 §6`). Every name you use comes from here.
3. `01_RAKAZO_ARCHITECTURE.md` — the reference system you are reproducing.
4. Topic documents, in order:
   - `03_AGENT_HARNESS.md` — engine, runtime, runs, leases, pause/resume, recovery
   - `04_PERSONALITY_AND_PROMPT_ENGINEERING.md` — prompts, identity, instructions
   - `05_APPROVALS_AND_PERMISSIONS.md` — modes, rules, checker, effect ledger, cards, trading approvals
   - `06_MEMORY_CONTEXT_AND_SKILLS.md`
   - `07_MODELS_AND_PROVIDERS.md` — hosted models, subscription, prepaid balance, ledger, admin-panel billing config, billing hold
   - `08_AUTONOMY_AND_MULTI_AGENT.md` — routines, watches, subagents, peers, hold skip and resume
   - `09_COMPUTER_AND_CAPABILITIES.md` — computer, tools, MCP, secrets, Rakazo Pages (§9)
   - `10_NATIVE_TRADING_INTEGRATION.md` — trading tools under the gate, execution door, owner manual close, reconciliation
   - `11_COMMUNICATION_AND_MOBILE.md` — events, message blocks, GenUI removal, Android (chat, Pages, Billing), push, voice
5. `12_REMOVAL_AND_REPLACEMENT_MAP.md` — KEPT / SIMPLIFIED / REPLACED / MERGED / DELETED for every Lonora subsystem.
6. `13_DOCUMENTATION_AND_VISION_REPLACEMENT.md` — apply in Phase 0, before code.
7. `14_DIRECT_IMPLEMENTATION_PLAN.md` — the step-by-step plan you execute.
8. `15_SOURCE_REFERENCE_MAP.md` — evidence index (Rakazo and Lonora paths, symbols, lines).

## Conventions

- `rakazo:<path>:L<a>-L<b>` and `lonora:<path>:L<a>-L<b>` refer to the pinned commits.
- **OWNER DECISION (2026-12-04)** marks a product or business decision of the owner; it is binding even where Rakazo differs.
- **UPSTREAM** marks Rakazo behaviour verified in source at the pinned commit (with a `rakazo:` reference). Owner decisions and upstream facts are kept apart in every document.
- **UNRESOLVED(<doc>#<n>)** marks an upstream detail not verified in source. Its default is approved: implement it, leave a `# UNRESOLVED(<doc>#<n>)` comment, do not invent more. No UNRESOLVED item is an open owner question.
- Verdict words: **KEEP/KEPT, SIMPLIFY, REPLACE, MERGE, DELETE, INTRODUCE** as defined in `12`.
- Precedence when documents disagree: `00` > `02` > `03`–`11` > `12` > `14` > anything in the Lonora repository.

## Before you write code

- The package is approved; no owner decision is pending. The only open owner question is the `LICENSE` copyright line (`15#1`); leave `LICENSE` unchanged.
- Phase 0 is documentation and golden tests only (`14`).
- Never modify a financial guarantee (P-1…P-7) to make a phase easier; `00 §3` rule 11 overrides every retry rule.
