> **Archived — not authoritative.** This document describes Lonora before the Rakazo-based
> transformation. It was superseded on 2026-12-04 by `docs/ARCHITECTURE.md`, `VISION.md`,
> `AGENTS.md` and the package in `docs/transformation/`. Nothing here requires keeping,
> restoring or extending a system those documents delete. Financial guarantees it describes
> that still hold are restated in `docs/transformation/10_*` and enforced by tests.

# Production W-AUTH counts (read-only, 2026-11-20 ~01:55Z, head 0155)
- ln_agents: personal/ask/no account 1; specialist template=trading, ask, account+symbol, not paused 2. No parents.
- ln_account_authorities: revoked 3, valid 0.
- agent-permission fallback_level: analysis 2, supervised 1 (was analysis 1 / supervised 2 on 11-19 14:00: one agent moved supervised->analysis since).
- ln_owner_actions: grant_authority confirmed 3; no trading_mode rows.
- holds unreleased: owner/watch/holder NULL 3.
- runs: no activation/queued/running; waiting_input 1 (11-15 broker_event wake); cancelled 4 completed 114 failed 9.
- device credentials: 1 active; challenges account_activate used 1.
- version table lonora_v2_alembic = 0155.
