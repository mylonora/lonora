# 07 — MODELS, PROVIDERS, CREDITS AND BILLING

**Scope.** Everything between an agent run and the language model it talks to, and everything that pays for that conversation: the billing configuration that staff edit in the Lonora Cloud admin panel (models, providers, cost rates, margin, subscription price, top-up options, minimum balance, voice rates), how that versioned configuration reaches each customer installation, model resolution per run, the provider clients (the only code that speaks HTTP to a model), the provider error taxonomy that drives retries and fallback, usage normalization and usage records, thinking levels, prompt caching, the installation's prepaid balance ledger (reserve/settle per HTTP attempt, reconciler), the monthly subscription, balance purchases through the staff-verified USDT (TRC-20) rail of Lonora Cloud, the billing hold (insufficient balance or expired subscription) and the resume after it, and the billing API used by the Android app. Decision **D8**, **OWNER DECISION (2026-12-04)** OD-1 and OD-4 (both resolved), and the owner's commercial model (`00`, D20 billing hold). The stream wrappers that *call* this layer (`runtime/stream/fallback.py`, `observed.py`) are specified in `03 §3.4–3.6`; this document owns what they call. This document is also the specification for the billing parts of the Lonora Cloud site (`cloud/site`): admin pages, `site.db` tables and the two installation operations.

**Depends on:** 00, 02 (names, §3 package layout, §4.7 tables), 03 (stream wrappers, `AgentRunModel`, `AgentUsage`, run admission and error codes, thinking and cache keys), 05 (approval checker calls, Allow during a hold), 08 (routines, watches and the resume job during and after a hold), 09 (computer role, Pages), 10 (operations that stay available during a hold), 11 (`billing_notice` block, push kind `billing`, billing and usage screens, voice), 12 (removal map), 13 (documentation replacement), 14 (phases).

**Pinned commits:** Rakazo `a66c7260…`, Lonora `daee8817…` (as in `00`). Line references below are to those commits; `rakazo:` and `lonora:` prefixes name the repository.

**Labels.** **OWNER DECISION (2026-12-04)** marks a product or business rule that departs from Rakazo and is authoritative. **UPSTREAM (verified)** marks Rakazo behaviour read in source. `UNRESOLVED(07#n)` marks only an upstream detail that was not verified in source; the stated default is approved and is implemented.

---

## 0. Summary

**OWNER DECISION (2026-12-04).** Lonora is hosted. The company manages models, providers and API keys centrally; customers never connect a provider and never bring keys or subscriptions. Every customer has one isolated installation (OD-3). A customer pays two separate things, both through Lonora Cloud's staff-verified USDT (TRC-20) rail: a fixed **monthly subscription** (server, hosting, infrastructure) and a **prepaid balance** that every model call made for the customer is charged against at Lonora's configured price (provider cost rate × (1 + margin)). The balance never expires and is never touched by renewal, cancellation or expiry of the subscription. There are no tiers, plans, monthly allocations, lots, expiries, trials, referral codes, separate balances, or Stripe. Staff change models, providers, prices, margin, top-up options, subscription price and minimum balance in the admin panel without a code change or redeploy. Rakazo's model-runtime architecture is kept: offerings, roles, fallback offerings, metering per HTTP attempt, fail-closed pricing.

| Subject | Rakazo (UPSTREAM) | Lonora today | Verdict | Lonora v2 home |
|---|---|---|---|---|
| Model and price configuration | env `MODEL_CREDIT_OFFERINGS`; tariff = customer price | none (per-agent picker, list prices) | **REPLACED** | admin panel → versioned billing config on the site → `ln_billing_config` in each installation; `lonora_agent.models.config` |
| Model choice | catalog + roles + per-bot override + connections | `GlobalModelRouter`, per-agent primary + ≤3 fallbacks, capability routes | **REPLACED** | `lonora_agent.models.resolution` (offerings, roles, fallbacks from the billing config only) |
| Provider connections (keys, OAuth subscriptions, custom endpoints, org connections) | user/org-facing | workspace secrets, ChatGPT sign-in, CLI programs | **DELETED** (customer-facing) | operator keys sealed on the site, delivered as `LONORA_PROVIDER_KEY_<NAME>` env vars |
| Wire clients | pi-ai `dist/api/*` | `lonora_adapters.models.*` | **MERGED** | `lonora_agent.models.providers.*` |
| Error taxonomy | `model-errors.ts` | `adapter-kit/model_errors.py`, `resilience.py` | **REPLACED** (port of Rakazo) | `lonora_agent.models.errors` |
| Fallback/retry | `pi-runtime-fallback.ts` | router chain + bench | **REPLACED** | `runtime/stream/fallback.py` (03) + configured fallback offerings |
| Pricing | offering tariff, fail-closed | list price at read time, "never limits anything" | **REPLACED** | `lonora_agent.models.pricing` (charge = cost × (1 + margin), fail-closed) |
| Usage | `UsageRecord`, cost stored at call | `ln_usage` tokens only | **REPLACED** | `ln_usage_records` (charge and provider cost) |
| Balance ledger | per-organization account, entries, lots, holds, reconciler | none | **NEW (port, reduced)**: no lots, no expiry, no disputes, one account per installation | `lonora_agent.models.credits` |
| Purchases | Stripe Checkout + webhook sync | one activation payment per account, USDT TRC-20, staff-verified (`cloud/site`) | **CHANGED**: Stripe **not ported**; the USDT rail is extended to many payments (subscription, balance) | `cloud/site` payments queue + `lonora_agent.models.billing.payments` / `config_sync` |
| Subscription | Stripe subscription → plan access | none (activation only) | **NEW (Lonora)** | `cloud/site` `subscriptions` (authority) → `ln_subscription` |
| No access / zero balance | run refused with access/credit error texts | none | **REPLACED** | billing hold and resume (`lonora_agent.models.billing.hold`) |
| Model tools (`model_request`, `model_list`, `consult_model`) | none | present | **DELETED** | — |

---

## 1. Rakazo source

### 1.1 Catalog and provider registry

- Rakazo ships pi-ai's model catalog (pi-ai **1.7.0**; Lonora's `models.json` is from **1.6.0**). Each model descriptor carries provider, id, wire API (`anthropic-messages`, `openai-responses`, `openai-completions`, …), context window, max output tokens, `reasoning`, image input, and price tiers in USD per 1M tokens (input, output, cacheRead, cacheWrite).
- Every model call carries a billing kind, `ModelBilling` = `"subscription" | "api_key" | "custom_endpoint" | "organization" | "credits" | "deployment"` (`rakazo:packages/adapter-kit/src/types.ts:L672`).
- Connections are rows owned by a user or an organization: API keys, OAuth subscriptions (device-code flows, `ModelOAuthSession`), custom endpoints (probed), CLI and host credentials. Keys are stored encrypted (`EncryptedSecretStore`, `v2:` prefix, AES-GCM with the row as associated data).

### 1.2 Roles and resolution order

Roles: `main`, `approval`, `computer`. `selectConfiguredModel` (`rakazo:packages/adapters/src/models/model-roles.ts:L196-L260`) resolves a run's model in this order:

1. **Routine/run pin** — a model recorded for the run (a routine's pinned model, or the model a resumed run started on).
2. **Bot override** — the bot's own model choice, if runnable for this member.
3. **Organization connection** — the member's organization connection.
4. **Main role** — the Space's or user's main-role choice (with its backups).
5. **Deployment default** — `defaultOfferingId`; while a one-time grant is unspent, the cheapest offering.

Fallback offerings ("backups") are resolved lazily (`resolveNext`), each with **its own** credential. `fallbackIncompatibility` (`model-roles.ts:L262-L325`) skips a backup when the estimated prompt does not fit its context window with a 10% margin and at least 256 tokens of headroom, when the context carries images and the backup takes none or fewer, or when the run needs reasoning and the backup has none.

### 1.3 Retries, fallback and the error taxonomy

- SDK clients are created with `maxRetries: 0`; retries belong to the runtime.
- `rakazo:packages/adapters/src/runtime/pi/pi-runtime-fallback.ts` holds the delays **2 s, 8 s, 20 s** for transient errors on the same model (L64, L66, L158), and switches to the next backup only on *provider unavailable* or *credential rejected*.
- `rakazo:packages/adapter-kit/src/model-errors.ts`:
  - L102: **credential rejected** — HTTP 401 or `invalid_api_key` wording.
  - L120–L189: **provider unavailable** — account exhaustion on 400/402/403, 408, 429, 5xx, overload or rate-limit wording.
  - L191+: **transient** — excludes 402 and quota/billing exhaustion except short per-minute windows.
- Credit errors raised by the meter (`HostedModelCreditsRequiredError`, exhausted, unpriced) are **account errors**: no retry, no backup advance (E §11.4; INFERRED for every path, 07#11).

### 1.4 Hosted mode and offerings

- Stripe configured with the model-credits capability → `DeploymentSettings.modelCreditsEnabled = true` (`rakazo:apps/api/src/app.ts:L359-L404`, `rakazo:packages/adapters/src/providers/billing/stripe/stripe-billing.ts:L160`).
- `MODEL_CREDIT_OFFERINGS` (`rakazo:packages/adapters/src/model-credits/offerings.ts:L1-L117`):

  ```json
  {"defaultOfferingId": "main",
   "offerings": [{"id": "main", "connectionId": "<operator connection id>",
                  "provider": "<provider>", "modelId": "<model>",
                  "price": {"input": X, "output": Y, "cacheRead": Z, "cacheWrite": W}}]}
  ```

  At most 200 offerings; `price.input > 0`; prices in USD per 1M tokens. The tariff *is* the customer price (the operator's margin is the difference to the provider's own price).

UPSTREAM (verified) only for the env source and the tariff meaning. Lonora keeps the offering structure (id, provider, model, rates, default, fallbacks, roles) but its offerings come from the admin-panel billing config, and staff enter the provider cost rate, not the customer price (§1.14, §4.2, §4.7).

### 1.5 Hosted call path

1. Select the model (§1.2) — in hosted mode the default offering.
2. `resolveModelKey` (`rakazo:packages/adapters/src/runs/turn/run-model.ts:L190-L264`): credits enabled, no explicit credential, `hasHostedModelCredits(...)` (`rakazo:packages/adapters/src/models/model-selection.ts:L1190-L1230`) → deployment credentials.
3. Attach `hostedModelCreditObserver` (`rakazo:packages/adapters/src/models/credits/model-credit-observer.ts:L32-L116`); `billing = "credits"`, `connectionId = "credits:<offeringId>"`.
4. Load the operator key (`approvedModelCreditMaterial`).
5. Per HTTP attempt: `observer.beforeCall({callId, runId, provider, modelId, inputTokensEstimate, maxOutputTokens, maxCostUsd, cacheWriteRetention})` (`pi-usage.ts:L452`) → reserve; `onRequestId` stores the provider request id; `afterCall(reservationId, usage)` (`pi-usage.ts:L573`, `L603`) prices usage at the tariff and records it; `recordUsage` inserts the `UsageRecord` and settles the hold **in the same transaction**.
6. The reconciler settles holds whose usage never arrived.

Observer rules (verified, `model-credit-observer.ts`):
- account `mode != "credits"` and `balanceMicros <= 0` → `HostedModelCreditsRequiredError`;
- a configured offering list that does not hold the called provider/model → refused ("This model requires a personal connection");
- `maxOutputTokens === null` (protocol cannot cap output) and `price.output > 0` → refused ("This protocol requires a zero output tariff"); a hold must always be bounded;
- maximum = `maximumModelCallCost(price, inputEstimate, maxOutput ?? 0, cacheWriteRetention)`.

### 1.6 Maximum call cost

`maximumModelCallCost` (`rakazo:packages/adapters/src/runtime/pi/usage/pi-usage.ts:L681-L710`): uses the **highest** rate across price tiers; cache writes with 1-hour retention cost twice the cache-write rate; returns `undefined` when no rate is positive, and the reservation then refuses (fail-closed: a model without a price is never run on credits).

### 1.7 Ledger

Tables (`rakazo:packages/db/prisma/schema.prisma`): `ModelCreditAccount` (L3183, per organization: `mode`, `balanceMicros`, `pendingCreditCheckout`, `grantSpentAt`, `auditedMicros`, …), `ModelCreditEntry` (L3218: `source` unique, `amountMicros`, `disputedMicros`, `pending`, `callId` unique, attribution, `providerRequestId`, `usage` JSON, `reconciliationState`, `reconciliationAttempts`, `nextReconcileAt`, `allocations`, `fundedMicros`), `BillingAuditEvent` (L3251, immutable journal, "Database triggers journal every change"), `ModelCreditLot` (L3274: `amountMicros`, `availableMicros`, `usedMicros`, `expiredMicros`, `expiresAt` null = non-expiring).

`reserveModelCredits` (`rakazo:packages/db/src/billing/model-credits.ts:L191-L260`), in order:
1. `0 < maxCostUsd ≤ 10_000`, else `MODEL_UNPRICED_FOR_CREDITS_ERROR`.
2. Dollars → micros with `ceil`.
3. One transaction: lock the account `FOR UPDATE`; an existing `callId` is idempotent, but changed attribution or funding snapshot is refused; enforce the per-user cap; prepare and expire lots; conditional decrement `balanceMicros >= amount + withheld` (no row → `MODEL_CREDITS_EXHAUSTED_ERROR`); allocate lots FIFO by `expiresAt` (nulls last) then `createdAt`; create entry `source = "call:<callId>"`, `pending = true`, `amountMicros = -max`, `reconciliationState = "pending"`, `nextReconcileAt = now + 5 min`.

`settleModelCreditsTx`: lock account and entry; compute the difference; return lots on over-reservation or allocate more on under-reservation; update the entry (`pending = false`, `amountMicros = -actual`) and the balance; `syncLotBalance`. **`costUsd === null` leaves the hold visible** — source comment: "Unknown usage leaves a visible hold; no timeout can invent a zero-cost result".

`hasFinalModelCost`: final when `costSource ∈ {provider-reported, deployment-tariff, free-endpoint, reconciled-estimate}`, or cost 0 for a call that never started or was rejected.

`recordUsage` (`rakazo:packages/db/src/billing/usage.ts:L23-L140`): insert `UsageRecord` (duplicate `callId` skipped); `fundingSource = "operator"` never settles credits; otherwise attribution must match the entry, then settle in the same transaction.

Reconciler (`rakazo:packages/adapters/src/models/credits/model-credit-reconciler.ts:L186+`): each tick expires lots, takes up to **5** pending entries past `nextReconcileAt`; asks the provider's usage lookup by request id (OpenRouter only) or re-prices the stored snapshot at the offering tariff; on attempts ≥ 5 with no answer uses the **counted tokens** (full rate if the user stopped the run, `countedTokens.ifStopped`), `costSource = "reconciled-estimate"`; backoff `min(1 h, 30 s · 2^attempts)`; after 6 attempts `needs_review` ("Model credit hold requires review").

Lonora ports the account, the entries, reservation, settlement, `recordUsage` and the reconciler; it does **not** port lots, expiry, `disputedMicros`, withheld amounts, the per-user cap, grants or `fundingSource = "operator"` (OWNER DECISION 2026-12-04, §4.9).

### 1.8 Purchases and Stripe

`stripe-billing.ts`:
- `createCreditCheckout` (≈L228–L275): Checkout Session, `mode: "payment"` for one-time packs or `"subscription"` for monthly credits; card only; `request_three_d_secure: "any"`; `metadata.rakazo_credit_cents`; monthly prices found or created by lookup key `rakazo_monthly_credits_<cents>`.
- `listCreditPurchases` (L484–L655): a one-time session counts only if paid, USD, and `amount_total` equals the metadata amount; credit = `min(amount, net paid)` (refunds and disputes subtracted). One-time packs get no expiry (INFERRED). Monthly invoices grant the subscription-line amount (minus discounts) scaled by net paid / amount paid, expiring at the end of the service period.
- `reconcileCreditPurchase` (`model-credits.ts:L80-L189`) books `source = "purchase:<id>"` and a lot; disputes tracked by `disputedMicros`.
- Webhook (`rakazo:apps/api/src/billing/billing-webhook.ts:L23-L51`): `POST /api/v1/billing/webhook`, body capped at **512 KiB**, signature verified, then `billing.sync(customerId)` — the payload is never trusted, sync re-reads Stripe; **500 on failure** so Stripe retries.
- Credit amounts: `MODEL_CREDIT_AMOUNTS` (`rakazo:packages/contracts/src/billing/billing.ts:L5`) $20, 30, 50, 100, 200; retired $10 and $500 (L7). Rakazo's docs disagree (E §8.1).

**OWNER DECISION (2026-12-04): Lonora ports nothing of §1.8.** No Stripe, no Checkout, no webhook, no packs, no monthly plan credits, no expiring credit. Purchases are USDT (TRC-20) transfers verified by staff on Lonora Cloud (§4.10).

### 1.9 Access gating

`hasModelAccess` (`rakazo:packages/db/src/billing/billing.ts:L19-L32`): an active or trialing plan → access; BYOK branches; `balanceMicros > 0` → access; else no access. `startRunModel` refuses a run without access when credits are enabled. Per-user cap: `User.modelCreditCapMicros`, set by an operator CLI, enforced in `reserveModelCredits`.

Lonora: access is decided by the billing hold (§4.11); plans, trials, BYOK branches and the per-user cap are not ported.

### 1.10 Usage normalization and `UsageRecord`

`UsageRecord` (`schema.prisma:L2611`): `fundingSource` (`customer` default, `operator`), `spaceId`, `botId` (deliberately not a relation, survives bot deletion), `userId`, `runId`, `provider`, `model`, `inputTokens` (uncached), `outputTokens`, `cacheReadTokens`, `cacheWriteTokens`, `cacheWrite1hTokens`, `reasoningTokens` (subset of output), `totalTokens`, `costUsd`, `providerRequestId`, `currency` (`usd`), `costSource`, `pricingVersion` (`deployment-tariff:<offeringId>` for credits), `pricingSnapshot`, `usageSource`, `callId` unique, `operationId`, `operationKind` (`answer | setup | retrieval | subagent | compaction`), `billing`, `parentRunId`, `agentId`, `createdAt`.

Normalization (A1 §14.2, `pi-usage.ts`):
- a provider-reported `0` is trusted only when the raw frame carried the field; otherwise the bucket is `null`;
- `input = prompt − cached − cacheWrite` for families that report prompt tokens inclusive;
- cost precedence: provider-reported → catalog/tariff estimate → `null`;
- a local free endpoint is priced 0 with `costSource = "free-endpoint"`;
- a provider rejection (request never served) is all zeros;
- `billedPromptTokens = input + cacheRead + cacheWrite`.

### 1.11 Thinking levels and limits

- Levels: `off`, `minimal`, `low`, `medium`, `high`, `xhigh`, `max`; `DEFAULT_THINKING_LEVEL = "medium"` (`rakazo:packages/contracts/src/ids.ts:L43`); a requested level is clamped to what the model supports; a reasoning model is never sent `off`.
- `REASONING_MODEL_MAX_TOKENS = 32768`, default max tokens 4096; output reserve `min(maxTokens, contextWindow / 4)`.
- HTTP timeouts: 120 s to headers, 30 s connect, 180 s idle between stream frames.

### 1.12 Prompt caching

`resolvePiCacheRetention` → `"short"` by default for `openai-responses`, `openai-completions`, `anthropic-messages`. Anthropic: `cache_control: {type: "ephemeral"}` (plus `ttl: "1h"` for long retention) on the last system block, the last user block and the last tool. OpenAI Responses: `prompt_cache_key = sessionId`. `sessionId` is stable per thread + bot (03 §6.6).

### 1.13 Verbatim user-facing error texts

From `rakazo:packages/core/src/runs/run-error.ts:L45-L60` and `rakazo:apps/api/src/threads/thread-send.ts:L45`:

| Constant | Text |
|---|---|
| `HOSTED_MODEL_CREDITS_REQUIRED_ERROR` | `Connect your own API key in Models or choose Rakazo credits in Billing.` |
| `MODEL_CREDITS_EXHAUSTED_ERROR` | `Not enough model credits. Add credits in Billing or connect your own API key.` |
| `MODEL_UNPRICED_FOR_CREDITS_ERROR` | `This model has no reliable price. Connect your own API key to use it.` |
| `MODEL_CREDIT_CAP_REACHED_ERROR` | `Usage limit reached. Contact support to continue.` |
| `MODEL_ACCESS_REQUIRED_RUN_ERROR` | `Subscribe in Billing to keep running bots.` |
| `MODEL_REQUIRED_SEND_ERROR` | `Connect a model to start a run.` (send rejected when no model) |

Four of these texts point to the user's own key, which Lonora does not offer; Lonora's texts are in §4.11.

### 1.14 Rakazo's provider model versus the owner's decision (OD-1, OD-4 resolved)

**UPSTREAM (verified).** Rakazo is **not** a single-model service. Even with Stripe and credits enabled it keeps personal connections (API keys, OAuth subscriptions, custom endpoints; billing `api_key`, `subscription`, `custom_endpoint`), organization connections (billing `organization`, exempt from the access check), a per-bot and per-role model picker, backups chosen by users, and BYOK plans (`standard` 1500, `pro` 4900, `max` 9900, `ultra` 19900 cents per month). No single switch disables personal connections; `RAKAZO_MODEL_PROVIDER_ALLOWLIST` only narrows providers (E §13 item 6). Its offerings come from an environment variable (§1.4), so changing a model or a price is a redeploy, and its tariff is the customer price.

**OWNER DECISION (2026-12-04), OD-1 resolved.** Lonora is hosted. The company manages models, providers and API keys centrally. Customers never connect a provider and never bring keys or provider subscriptions. Staff choose and change models, providers and usage cost in the **Lonora Cloud administration panel** (`cloud/site`, `/admin`, staff behind Caddy basic auth) without a code change, while Lonora keeps Rakazo's model-runtime architecture: offerings, roles (`main`, `approval`, `computer`), fallback offerings resolved lazily with their own credentials, metering per HTTP attempt, fail-closed pricing. Lonora therefore ports Rakazo's hosted model-credits path (§1.4–§1.7, §1.10–§1.13) and none of the first paragraph of this section.

**OWNER DECISION (2026-12-04), OD-4 resolved.** Every model, provider, cost rate, margin, subscription price, top-up option and minimum balance is configured in the admin panel. None is hard-coded or written by a migration.

Where Lonora departs from the ported path:

| Rakazo (UPSTREAM) | Lonora (OWNER DECISION 2026-12-04) |
|---|---|
| Offerings in `MODEL_CREDIT_OFFERINGS` env (§1.4) | Offerings in the versioned billing config, edited in the admin panel, pulled by each installation into `ln_billing_config` (§4.2, §4.10) |
| Tariff is the customer price | Staff enter the **provider cost rate**; customer charge rate = cost rate × (1 + `margin_bps`/10000) (§4.7); provider cost stored beside the charge |
| `connectionId` → operator credential row | `credential_env` → env var `LONORA_PROVIDER_KEY_<NAME>`, sealed on the site and delivered by the existing settings delivery (§4.2) |
| Stripe Checkout, webhook, packs, monthly plan credits (§1.8) | USDT (TRC-20) transfers submitted from the app or the website and verified by staff on the site (owner decision 2026-11-27, kept); no payment processor, no webhook |
| Lots, FIFO allocation, expiry, disputes, withheld credit (§1.7, §1.8) | One balance per installation, never expires; corrections are staff adjustments with a reason |
| Access = plan or positive balance (§1.9); per-user cap | Access = subscription active **and** balance above the configured minimum; otherwise a **billing hold** (§4.11); no per-user cap |
| `fundingSource = "operator"` calls never settle (§1.7) | No operator-funded path: every model call made for the customer is charged, including the approval checker (`review`), compaction, setup and voice |
| Personal connections, BYOK plans, model picker | Not ported. The app shows the model's `display_name` read-only |

## 2. Lonora today

### 2.1 Installation (Python backend, Android app)

| Area | Location | What it does |
|---|---|---|
| Provider ids | `lonora:packages/contracts/src/lonora_contracts/model_routing.py:L13-L25` | `openai, openai_chatgpt, anthropic, deepseek, zai, openrouter, openai_compatible, claude_subscription, gemini_subscription, grok_subscription, opencode`; `WORKSPACE_PROVIDERS` (L26-L28) = CLI/subscription providers |
| Keys | `PROVIDER_KEY_NAMES` (L32-L39); `lonora_providers/credentials.py` (131 lines) | provider keys stored as the owner's workspace secrets in `ln_secrets` |
| Capabilities | `Capability` enum (L42+) | conversation, reasoning, research, vision, realtime_voice, stt, tts, background |
| Routing | `RoutingPolicy` (L73+), `AgentModelPreference` (L90-L99), `ModelAvailabilityHold` (L148-L152) | unified/custom capability routes; per-agent primary + ≤3 fallbacks, `backup_mode`; rate-limit/billing holds |
| Router | `lonora_providers/router.py` (779 lines), `GlobalModelRouter` (L198+) | candidate chain: run choice → agent primary → global route → agent fallbacks → global backups |
| Resilience | `lonora_providers/resilience.py` (230 lines) | `Recovery`, `classified`, `is_transient`, `backoff_delay`, `credential_fingerprint`, `Bench`, `ProviderHealth`, `benched` |
| ChatGPT sign-in | `lonora_providers/chatgpt_sign_in.py` (956 lines) | OAuth sign-in to a ChatGPT subscription |
| Catalog | `lonora_providers/catalog.py`, `models.json` (pi-ai 1.6.0), `lonora_core/model_list.py`, `model_windows.py`, `default_model.py`, `discovery.py`, `key_check.py`, `registry.py`, `routing_policy.py`, `context.py`, `capabilities.py` | model list, windows, defaults, key checks |
| Wire adapters | `lonora:packages/adapters/src/lonora_adapters/models/` — `anthropic.py` (270), `openai_responses.py` (278), `openai_compatible.py` (247), `base.py` (139), thin `deepseek/openrouter/zai/compatible_endpoint.py`, `fake.py` | HTTP + SSE per wire API; Anthropic already places one `cache_control` on the system text (`anthropic.py:L84`) |
| Errors | `lonora_adapter_kit/model_errors.py` (557), `tokenization.py` (61) | error classes and token estimates |
| Workspace programs | `lonora_agent/workspace_program.py`, `workspace_acp.py`, `workspace_login.py`, `workspace_usage.py` | CLI coding agents (ACP) used as models |
| Pricing | `lonora_core/model_pricing.py` (92) | list price per provider/model; docstring: "Cost is a view of what a request cost at list price; it never limits anything"; `PRICES_AS_OF`, `model_price` (L58), `usage_cost` (L73) |
| Usage | `ln_usage` (`UsageRow`, `schema.py:L989-L991`, a `ResourceRow`: owner/agent/thread, JSON payload `provider`, `model`, `input_tokens`, `output_tokens`, `cached_tokens`); `lonora_db/usage.py` (480) dashboards; `packages/llm-usage` | tokens only; cost computed at read time |
| Voice adapters | `lonora:packages/adapters/src/lonora_adapters/voice/stt.py:L5-L36` `OpenAISpeechToText`, `tts.py` `OpenAITextToSpeech` | OpenAI audio endpoints with a key resolved from workspace secrets (`lonora_voice/synthesis.py`, `voice_notes.py`); not metered |
| Tools | `lonora_tools/models.py` (329): `model_request`, `model_list` (owner-action cards); `lonora_tools/consult.py` (156): `consult_model` (independent reviewer, 180 s timeout, 8000-char critique cap) | agent-initiated model changes and second opinions |
| API | `routes/providers.py` (`/providers`, accounts, key card, refresh, login, credential, usage, models), `routes/agent_models.py` (`GET/PUT /agents/{id}/model`, `/model/summary`), `routes/model_router.py`, `routes/chatgpt_sign_in.py`, `routes/usage.py` (`/usage/summary`, `/agents`, `/series`, `/rank`, `/export.csv`) | |
| Site calls | `lonora:apps/api/src/lonora_api/sign_in_ways.py:L153-L172` `tell_site` | posts `{op, …}` to `urljoin(LONORA_BROKER_PROVISIONER_URL, "installation")` with `Authorization: Bearer <LONORA_BROKER_PROVISIONER_KEY>`, 20 s timeout; the same pattern starts the workspace (`lonora:packages/workspace/src/lonora_workspace/client.py:L159-L200`, https only, no redirects) |
| Settings | `ln_settings` key `agent-model:<sha256>`; migrations `0196_model_provider_cards`, `0201_fixed_model_list` | |
| Android | uses `/agents/{id}/model`, `/usage/*`, `/owner-actions/{id}/chatgpt/start|finish` | |
| Docs | VISION Amendments 3/4/9/10/12, `DECISIONS.md` D6/D41 ("operator sells no model access") | **overridden** by `00 §2.3` / D8 and **OWNER DECISION (2026-12-04)** |

Not present in the installation: billing, subscription state, balance, ledger, holds, priced usage, multi-user funding.

### 2.2 Lonora Cloud site and host (`cloud/site`, `cloud/host`)

The company website, customer portal and staff admin panel, one Node process with a SQLite `site.db` on the shared host (`lonora:cloud/site/README.md:L1-L8`, L61). It provisions one isolated installation per customer and is the admin system that this document extends.

| Area | Location | What it does |
|---|---|---|
| Tables | `lonora:cloud/site/schema.sql:L3-L26` `accounts` (status `pending`/`approved`/`provisioning`/`active`/`rejected`/`suspended`, L15), L34-L42 `audit`, L43-L47 `rate`, L64-L69 `settings (key, value, updated_at, updated_by)`, L70-L74 `payments (account_id PRIMARY KEY, tx UNIQUE, submitted_at)`, L95-L102 `settings_jobs` | one payment row per account; no amount, status or kind |
| Schema application | `lonora:cloud/host/server.mjs:L39-L48` `openDb` | applies `schema.sql` (`CREATE TABLE IF NOT EXISTS`) at every start, then inline upgrades detected with `pragma_table_info` (example: `accounts.language`, L45-L47) |
| Payment rail | `lonora:cloud/site/functions/_lib/payment.js:L1-L20` | USDT on TRON (TRC-20), owner decision 2026-11-27: `WALLET = /^T[1-9A-HJ-NP-Za-km-z]{33}$/` (L3), `TX = /^[0-9a-f]{64}$/` (L4), `WAITING = ["pending","approved"]` (L5); `paymentSettings` reads settings `wallet` and `price` (L7-L11); `customerPayment` shows wallet, free-text price, network `"TRON (TRC-20)"` and the submitted tx only while the account waits (L14-L20) |
| Customer payment | `lonora:cloud/site/functions/api/payment.js:L1-L22` | `POST /api/payment {tx}`: same-origin, signed-in, rate limit 10 per hour (L10), only while waiting; tx lower-cased, `0x` stripped, must match `TX`; a tx used by another account → `409 tx_used`; upsert of the account's one row; audit `payment_submitted` |
| Staff payment settings | `lonora:cloud/site/functions/api/admin/settings.js:L1-L26` | `GET/POST /api/admin/settings {wallet, price}`; wallet validated with `WALLET`, price free text ≤ 200 chars; audit `payment_settings` |
| Staff decisions | `lonora:cloud/site/functions/api/admin/decide.js:L6-L13` `MOVES` (approve, activate, reject, suspend, reinstate), L25-L78 | staff check the tx on tronscan.org and activate; activation by one click runs `startProvisioning` (`lonora:cloud/site/functions/_lib/provision.js:L85-L131`); `accounts.js:L28` joins the payment row into the staff list |
| Staff auth | `lonora:cloud/site/functions/api/admin/_middleware.js:L1-L9`; `lonora:cloud/site/functions/_lib/core.js:L188-L195` `staffEmail`; `lonora:cloud/host/Caddyfile:L36-L42` | Caddy `basic_auth` on `/admin`, `/admin/*`, `/api/admin/*` sets `X-Staff-Email`; the site also requires the email in `ADMIN_EMAILS`; every decision is audited with the staff email |
| Operator settings | `lonora:cloud/site/functions/_lib/operator.js:L9-L20` `OPERATOR_SETTINGS` (fixed map: MetaApi token, Google client id, Telegram bot and API settings), L51-L69 `seal`/`unseal` (AES-256-GCM with `SETTINGS_KEY`, setting name as associated data, `v1.` prefix), L86-L102 `setOperatorSetting` (empty value clears), L105-L109 `operatorValue`; `functions/api/admin/operator.js:L12-L22` | secrets never returned; audit names the setting, never its value |
| Settings delivery | `operator.js:L24-L32` `deliveredEnv`; `lonora:cloud/site/functions/_lib/provision.js:L156-L178` `deliverSettings`; `lonora:cloud/host/customer.sh:L74` `OPERATOR_SETTINGS` (allow-list regex of env names), L75-L84 `merge_operator`, L158-L165 `settings` | the site writes `operator.env` (mode 600); `customer.sh settings` merges only allow-listed names whose values match `[A-Za-z0-9._:-]*` into every customer's `.env` and restarts each customer (`update`) |
| Installation auth | `lonora:cloud/site/functions/_lib/installation.js:L10-L24` `installation()` | `Bearer <handle>.<secret>` checked against the SHA-256 that `customer.sh broker_key` wrote (`customer.sh:L62-L70`); accepted only while the account is `active` (L22) |
| Installation ops | `lonora:cloud/site/functions/api/installation.js:L1-L47` | `POST /api/installation {op}`: `password`, `identity`, `workspace_start`, `workspace_start_program`; changes only the calling installation's account |
| Body limits | `core.js:L142` `readJson(request, maxBytes = 8192)`; `Caddyfile:L31-L33` `request_body max_size 64KB` | |
| README | `lonora:cloud/site/README.md:L12` (Arabic: the company does not enter the customer's installation; **model keys are entered by the customer inside it (BYOK)**), L85 (payment: wallet + price text, staff check the transfer on tronscan.org and activate) | the BYOK sentence is **overridden** by the OWNER DECISION; replacement text is in `13` |

Not present on the site: billing configuration, provider keys, subscriptions and renewal, balance top-ups, balance adjustments, any report from installations, any billing operation for installations.

## 3. Verdicts

### 3.1 Installation

| Lonora item | Verdict | Reason / replacement |
|---|---|---|
| `packages/providers` (all modules, `models.json`) | **DELETED** after Phase 9 | offerings come from the billing config; capability descriptors move to `lonora_agent.models.catalog` (descriptor file copied, not the package) |
| `GlobalModelRouter`, `RoutingPolicy`, `AgentModelPreference`, capability routes | **DELETED** | resolution §4.4; fallback in `runtime/stream/fallback.py` (03 §3.4) |
| `resilience.py` holds, bench, `ProviderHealth` | **DELETED** | Rakazo has no benching; transient retry 2/8/20 s and configured fallback offerings replace it |
| `chatgpt_sign_in.py`, `/chatgpt/*` owner actions, ChatGPT OAuth tokens | **DELETED** | no subscription sign-ins (D8, OD-1) |
| Provider keys in workspace secrets, key cards, key check, discovery | **DELETED** | no BYOK (OD-1); old customer keys deleted at migration with a names-only report (§5.6) |
| Workspace programs (ACP CLI models) | **DELETED** | no workspace CLI programs as models (D8) |
| `lonora_adapters.models.anthropic/openai_responses/openai_compatible` | **MERGED** into `lonora_agent.models.providers` | wire code reused, rewrapped to emit `AssistantMessageEvent` and never raise (03 §1.4.2) |
| `deepseek/openrouter/zai/compatible_endpoint` adapters | **DELETED** | a provider is `wire_api + base_url` in the billing config |
| `fake.py` | **KEPT** as the engine test model | `lonora_agent.models.providers.fake` |
| `adapter-kit/model_errors.py` | **REPLACED** | port of Rakazo taxonomy, §4.6 |
| `adapter-kit/tokenization.py` | **SIMPLIFIED** | estimate only, used by `prepare_context` and `maximum_model_call_cost` |
| `lonora_core/model_pricing.py`, `model_list.py` | **REPLACED** | configured cost rates × margin, §4.7; kept until the Phase 9 usage migration has run (§5.5), then deleted |
| `ln_usage`, `lonora_db/usage.py`, `packages/llm-usage` | **REPLACED** | `ln_usage_records` + usage endpoints §4.15 |
| `lonora_adapters/voice/stt.py`, `tts.py` | **KEPT**, credentials and model from the billing config `voice` block; every call metered (§4.14) | |
| `model_request`, `model_list` tools | **DELETED** | there is nothing to choose |
| `consult_model` | **DELETED** | a second model is not offered; the approval checker (05) is the only second-model call, and it is charged |
| API `providers.py`, `agent_models.py`, `model_router.py`, `chatgpt_sign_in.py` | **DELETED** | billing endpoints §4.15 |
| API `usage.py` | **REPLACED** | §4.15 |
| `ln_settings` `agent-model:*` keys | **DELETED** (deferred) | — |
| VISION Am. 3 item 4, Am. 4, Am. 10; DECISIONS D6/D41 | **SUPERSEDED** by D8 and OWNER DECISION (2026-12-04) | docs replaced in Phase 9 (13) |

### 3.2 Lonora Cloud (`cloud/site`, `cloud/host`)

| Item | Verdict | Change |
|---|---|---|
| Admin panel (`/admin`, `/api/admin/*`, Caddy basic auth, audit) | **KEPT, EXTENDED** | three new pages: Billing settings, Payments queue, Account billing (§4.10.5); no second admin app |
| `payments` (one row per account) | **CHANGED** | many rows per account with `kind`, `status`, amount snapshot (§5.2); existing rows migrated |
| USDT (TRC-20) rail, `WALLET`/`TX` checks, staff verification on tronscan.org | **KEPT** | used for subscription renewals and balance top-ups too |
| `settings.price` (free text) | **REPLACED** by `billing_config.subscription.price_usd` | kept only as the text of migrated payments |
| `settings.wallet` | **KEPT** | returned to installations by `billing_sync` (§4.10.3) |
| `OPERATOR_SETTINGS`, `deliveredEnv`, `customer.sh` `OPERATOR_SETTINGS` | **EXTENDED** | provider keys `provider_key_<name>` delivered as `LONORA_PROVIDER_KEY_<NAME>` (§4.2.4) |
| `POST /api/installation` | **EXTENDED** | ops `billing_sync`, `payment_submit` (§4.10.3) |
| `POST /api/payment` (website, waiting account) | **KEPT, CHANGED** | writes a `subscription` payment row (the activation payment) (§4.10.4) |
| Activation flow (`decide.js`, `provision.js`) | **KEPT** | the first verified subscription payment is the activation payment; activation itself is unchanged |
| README BYOK sentence (`README.md:L12`) and payment paragraph (L85) | **SUPERSEDED** | replacement text in 13 |
| Stripe, payment processor, webhook | **NOT INTRODUCED** | OWNER DECISION (2026-12-04) |

## 4. Python specification

### 4.1 Package layout

```
packages/agent-runtime/src/lonora_agent/models/
  __init__.py
  config.py          BillingConfig, Offering, CostRates, Topup, VoiceConfig,
                     validate_billing_config(), current_config(), config_at(version)
  catalog.py         ModelDescriptor, descriptor(offering) from models_catalog.json
  models_catalog.json  copied capability descriptors (no prices are read from it)
  resolution.py      resolve_run_model(), resolve_fallback_model(), fallback_incompatibility()
  errors.py          classification: is_model_credential_rejected, is_retryable_provider_unavailable,
                     is_transient_model_error; account errors (BillingHold, ModelUnpriced,
                     ModelNotConfigured)
  pricing.py         charge_rates(), maximum_model_call_cost(), price_usage(), price_call(), price_voice()
  usage.py           normalize_usage(), record_usage()
  thinking.py        THINKING_LEVELS, clamp_thinking_level()
  caching.py         resolve_cache_retention(), cache markers per wire API
  providers/
    base.py          ProviderClient protocol, HTTP timeouts, SSE reader
    anthropic_messages.py
    openai_completions.py
    openai_responses.py
    fake.py
  credits/
    ledger.py        reserve(), settle(), apply_purchase(), apply_adjustment()
    meter.py         CreditMeter (the ModelCallObserver of 03 §3.6), meter_voice_call()
    reconciler.py    reconcile_tick()
    admission.py     admit_run()
  billing/
    config_sync.py   billing_sync(): the site sync (config, subscription, purchases, adjustments, report)
    subscription.py  subscription_active(), read_subscription()
    hold.py          evaluate_hold(), set_hold(), cancel_queued_runs(), current_billing_hold(),
                     billing_hold_reason()   (the resume job is 08's lonora_agent/autonomy/hold.py)
    payments.py      submit_payment(): payment_submit to the site
```

`lonora_agent.runtime.stream.*` (03) imports `models.errors`, `models.pricing`, `models.usage`, `models.credits.meter`; nothing in `models/` imports the engine. There is no Stripe module, no plan or pack module, no checkout, portal or webhook.

### 4.2 Billing configuration and operator credentials (`config.py`)

**OWNER DECISION (2026-12-04).** Offerings, prices and options come from one versioned **billing config** that staff edit in the admin panel. The site stores it (§4.10.1); each installation pulls new versions through `billing_sync` (§4.10.2) into `ln_billing_config` and the model layer reads offerings from there. There is no `LONORA_MODEL_OFFERINGS` env variable and no redeploy to change a model, a provider or a price.

#### 4.2.1 Shape

Wire format (JSON). Money amounts and rates are **decimal strings** matching `^\d{1,9}(\.\d{1,6})?$` so no float rounding enters the ledger; `margin_bps` and micros are integers.

```json
{
  "version": 7,
  "currency": "usd",
  "margin_bps": 3000,
  "minimum_balance_micros": 500000,
  "subscription": {"price_usd": "29"},
  "topups": [{"id": "t20", "price_usd": "20", "credit_usd": "20"},
             {"id": "t50", "price_usd": "50", "credit_usd": "52"}],
  "offerings": [{
    "id": "main", "display_name": "Lonora", "provider": "anthropic",
    "wire_api": "anthropic-messages", "base_url": "https://api.anthropic.com",
    "model_id": "<model id>", "credential_env": "LONORA_PROVIDER_KEY_ANTHROPIC",
    "enabled": true,
    "cost": {"input": "3", "output": "15", "cache_read": "0.3", "cache_write": "3.75"},
    "margin_bps": null, "thinking_level": "medium", "cache_retention": "short",
    "overrides": null}],
  "default_offering_id": "main",
  "fallback_offering_ids": [],
  "roles": {"main": "main", "approval": "main", "computer": "main"},
  "voice": {"base_url": "https://api.openai.com", "credential_env": "LONORA_PROVIDER_KEY_OPENAI",
            "stt_model_id": "<stt model>", "tts_model_id": "<tts model>", "tts_voice": "alloy",
            "stt_cost_per_minute_usd": "0.006", "tts_cost_per_million_chars_usd": "15",
            "margin_bps": null}
}
```

The values above illustrate the shape only; no value is seeded anywhere (OD-4). `cost` rates are the **provider's** prices in USD per 1M tokens, as staff enter them. The `voice` block carries, besides the D.1 rates, the voice endpoint, credential and model ids, because voice models are configured in the admin panel like every other model (D.6); `voice` is optional (absent → voice endpoints answer `503 voice_not_configured`).

```python
WireApi = Literal["anthropic-messages", "openai-completions", "openai-responses"]
Usd = Annotated[Decimal, BeforeValidator(parse_decimal_string)]     # ^\d{1,9}(\.\d{1,6})?$

class CostRates(BaseModel, frozen=True):        # provider cost, USD per 1M tokens
    input: Usd                                  # > 0
    output: Usd                                 # >= 0
    cache_read: Usd                             # >= 0
    cache_write: Usd                            # >= 0

class Offering(BaseModel, frozen=True):
    id: str                                     # ^[a-z0-9-]{1,40}$, unique
    display_name: str                           # 1..60 chars, shown read-only to users (04#4)
    provider: str                               # ^[a-z0-9_-]{1,40}$, label recorded in usage
    wire_api: WireApi
    base_url: HttpUrl                           # https only
    model_id: str                               # 1..200 chars
    credential_env: str                         # ^LONORA_PROVIDER_KEY_[A-Z0-9_]{1,40}$
    enabled: bool
    cost: CostRates
    margin_bps: int | None = None               # 0..100_000; None -> config margin_bps
    thinking_level: ThinkingLevel = "medium"    # clamped to the model (§4.12)
    cache_retention: Literal["short", "long", "none"] = "short"
    overrides: DescriptorOverrides | None = None  # context_window, max_tokens, reasoning, accepts_images, ...

class Topup(BaseModel, frozen=True):
    id: str                                     # ^[a-z0-9-]{1,40}$, unique
    price_usd: Usd                              # > 0, what the customer transfers
    credit_usd: Usd                             # > 0, what the balance receives

class VoiceConfig(BaseModel, frozen=True):
    base_url: HttpUrl
    credential_env: str
    stt_model_id: str
    tts_model_id: str
    tts_voice: str = "alloy"
    stt_cost_per_minute_usd: Usd                # > 0
    tts_cost_per_million_chars_usd: Usd         # > 0
    margin_bps: int | None = None

class BillingConfig(BaseModel, frozen=True):
    version: int                                # >= 1, assigned by the site
    currency: Literal["usd"]
    margin_bps: int                             # 0..100_000
    minimum_balance_micros: int                 # >= 0
    subscription: SubscriptionPrice             # {price_usd: Usd > 0}
    topups: tuple[Topup, ...]                   # 1..20
    offerings: tuple[Offering, ...]             # 1..20
    default_offering_id: str
    fallback_offering_ids: tuple[str, ...] = ()
    roles: dict[Literal["main", "approval", "computer"], str] = {}   # missing role -> default
    voice: VoiceConfig | None = None

    def offering(self, offering_id: str) -> Offering | None: ...
    def effective_margin_bps(self, offering: Offering) -> int:
        return self.margin_bps if offering.margin_bps is None else offering.margin_bps
```

Rakazo's limit of 200 offerings is reduced to 20 (Lonora runs one model plus a few fallbacks; a larger list indicates a misconfiguration).

#### 4.2.2 Validation

The same rules run on the site when staff save (JavaScript, §4.10.1) and in the installation when a version arrives (`validate_billing_config(raw) -> BillingConfig`):

- Unknown keys are refused at every level; `currency == "usd"`; `version` is a positive integer.
- At least one offering; ids unique; `default_offering_id`, every `fallback_offering_ids` entry and every `roles` value name an existing **enabled** offering; fallback ids are distinct and differ from the default.
- `cost.input > 0` (fail-closed: an offering whose charge could be 0 is refused, as Rakazo requires `price.input > 0`); `output`, `cache_read`, `cache_write ≥ 0`; `margin_bps` 0..100 000.
- `cache_retention = "long"` only where the descriptor's cache capabilities allow it (§4.13).
- A model absent from `models_catalog.json` is valid only if `overrides` gives every descriptor field (§4.3).
- `topups` 1..20, ids unique, `price_usd > 0`, `credit_usd > 0`; `subscription.price_usd > 0`; `minimum_balance_micros ≥ 0`.
- `credential_env` matches `^LONORA_PROVIDER_KEY_[A-Z0-9_]{1,40}$`. On the site, saving is refused when no sealed provider key of that name is stored (§4.2.4). In the installation, a missing env var does not invalidate the config: the offering behaves as credential-rejected at call time (§4.6).
- Validation errors name the **field path only** and **never echo values** (Rakazo rule: configuration validation must not echo input, which can contain a secret pasted by mistake). The config itself never contains a credential; a value that looks like a key in any string field (`sk-`, `Bearer `, JWT shape, 32+ base64 characters in a non-URL field) is refused with the field path.

#### 4.2.3 Reading the current config

- `ln_billing_config` keeps every version received; the **current** config is the highest `version`. Old versions stay for pricing of pending holds (§4.9.3).
- `current_config()` returns a process-wide cached `BillingConfig` for the highest version. The worker refreshes it when `billing_sync` stores a version; the sync transaction runs `NOTIFY billing_config, '<version>'`, the API and worker processes `LISTEN billing_config` and reload; a 30 s poll of `SELECT max(version)` covers a lost notification.
- `config_at(version)` returns a stored version (LRU cache, 16 entries); used by settle and the reconciler.
- There is no customer-facing endpoint that reads or changes the configuration. `GET /api/billing` exposes only `display_name` of the main offering, the subscription price and the top-up options (§4.15).

#### 4.2.4 Provider credentials (`credential_env`)

**OWNER DECISION (2026-12-04).** Provider API keys stay operator keys: staff paste them in the admin panel, the site seals them with `SETTINGS_KEY` exactly like the existing secret settings (`lonora:cloud/site/functions/_lib/operator.js:L51-L57`), and the existing settings delivery puts them into each installation's environment.

- Site: `OPERATOR_SETTINGS` gains a family of secret settings named `provider_key_<name>` (`<name>` = `^[a-z0-9_]{1,40}$`), `{secret: true, max: 4096, pattern: /^[A-Za-z0-9._:-]{8,4096}$/}`. The pattern is the character set `customer.sh merge_operator` accepts (`customer.sh:L79`); a key outside it is refused at save (`setting_value`) instead of being silently dropped at delivery. The panel's operator-keys section gets an "add provider key" row (name + value); stored names are listed with "set" and the date, never the value.
- `deliveredEnv` (`operator.js:L24-L32`) adds one line per stored `provider_key_<name>` row: `LONORA_PROVIDER_KEY_<NAME>=<unsealed value>`, empty when cleared (so the merge clears it in every `.env`).
- `customer.sh` `OPERATOR_SETTINGS` (`customer.sh:L74`) adds `LONORA_PROVIDER_KEY_[A-Z0-9_]{1,40}` to the allow-list. Saving a key therefore runs `customer.sh settings`, which restarts every installation with the new key (`provision.js:L156-L178`).
- Installation: an offering names its credential by env name (`credential_env`); the provider client reads `os.environ[credential_env]` when it builds the request. The value is never logged, never stored in the database, never sent to the site, never returned by any API, never part of the billing config. `AgentRunModel.credential_ref` (03 §2.4.1) carries the env **name**.
- Order for staff: paste a new provider key (delivery restarts installations), then save a config version that names it. The site refuses the reverse order (§4.2.2).

#### 4.2.5 Before the first config, and development

- An installation that has no row in `ln_billing_config` (fresh installation, site not yet reached) starts normally: the worker runs `billing_sync` at start (§4.10.2). Until a config is stored, `admit_run` fails runs with `model_not_configured` and `POST /threads/{id}/messages` answers `503 model_not_configured` without storing the message; hold evaluation does not run (there is no subscription state yet); model-free features work.
- A received config that fails validation is not stored; the installation logs `billing_config_invalid` with the version and field path (once per version per hour), keeps the last valid version, and reports that version in its next sync, so the admin panel shows the mismatch.
- `LONORA_BILLING=dev-unmetered` (development only) loads a config from the file named by `LONORA_DEV_BILLING_CONFIG` into `ln_billing_config` at worker start, skips `billing_sync`, never reserves, never holds, and records usage rows with `billing = 'dev-unmetered'`. The API and worker refuse to start (`exit 78`, `dev-unmetered billing is refused in production`) when `LONORA_ENV=production`. There is no other unmetered mode and no operator-funded path.

### 4.3 Capability descriptors (`catalog.py`)

```python
@dataclass(frozen=True)
class ModelDescriptor:
    context_window: int
    max_tokens: int
    reasoning: bool
    accepts_images: bool
    max_images_per_prompt: int | None
    supported_thinking_levels: tuple[ThinkingLevel, ...]
    cache_capabilities: CacheCapabilities       # retention modes the wire API accepts
```

- `descriptor(offering)` looks up `(provider, model_id)` in `models_catalog.json` (copied from pi-ai's catalog at the version Rakazo pins, 1.7.0; prices in the file are ignored) and applies `offering.overrides`. A model absent from the file is valid only if `overrides` gives every field; otherwise config validation fails.
- `AgentRunModel` (03 §2.4.1) is built from offering + descriptor: `provider`, `id=model_id`, `api=wire_api`, `base_url`, `credential_ref` (= `offering.credential_env`, the env var name), `reasoning`, `accepts_images`, `max_images_per_prompt`, `max_tokens`, `context_window`, `thinking_level`, `cache_capabilities`, `offering_id`, and `config_version` (the billing config version the model was built from; used by pricing, §4.7).
- `max_tokens` used per call: `REASONING_MODEL_MAX_TOKENS = 32768` for a reasoning model, else `DEFAULT_MAX_TOKENS = 4096`, both capped by `descriptor.max_tokens`; the context policy reserves `min(max_tokens, context_window // 4)` for output (03 §6.3).

### 4.4 Model resolution (`resolution.py`)

```python
def resolve_run_model(run: RunRecord, role: Role = "main") -> AgentRunModel:
    cfg = current_config()                          # raises ModelNotConfigured when none
    # 1. run pin: the offering the run started on (set at first resolution, kept across
    #    resume, retry and pause) — keeps thinking continuity (03 §6.5)
    pinned = cfg.offering(run.offering_id) if run.offering_id else None
    if pinned and pinned.enabled:
        return build(cfg, pinned)
    # 2. role: approval / computer may name their own offering
    offering_id = cfg.roles.get(role, cfg.default_offering_id)
    # 3. default offering
    model = build(cfg, cfg.offering(offering_id))
    record_run_model(run, model)    # ln_runs: offering_id, model provider/id, thinking level, config version
    return model

def resolve_fallback_model(current: AgentRunModel, tried: set[str],
                           estimate: ContextEstimate) -> AgentRunModel | None:
    cfg = current_config()
    for oid in cfg.fallback_offering_ids:
        if oid in tried or oid == current.offering_id:
            continue
        candidate = build(cfg, cfg.offering(oid))
        if fallback_incompatibility(candidate, estimate) is None:
            return candidate
    return None
```

- Rakazo steps 2 (bot override) and 3 (organization connection) are **DELETED**. Routine pins are **not** a separate step: a routine does not pin a model in Lonora, and its runs use the run pin like any other run.
- A run pinned to an offering that staff have since removed or disabled resolves to the role/default offering; the model change strips thinking blocks (03 §6.5).
- `fallback_incompatibility(candidate, estimate)` is a port of `model-roles.ts:L262-L325`: returns a reason string when `estimate.tokens > candidate.context_window * 0.9 - 256` (prompt must fit with 10% margin and 256 tokens headroom; the exact formula combining both is UNRESOLVED 07#12, default as written), when `estimate.image_count > 0` and the candidate takes no images or fewer than `estimate.image_count`, or when `estimate.requires_reasoning` and not `candidate.reasoning`.
- `ln_agents.settings` (02 §4.1) holds **no** model key: the API rejects such a key (`422 unknown_setting`). There is no model picker anywhere (D.6); the only model choice is the admin panel's.

### 4.5 Provider clients (`providers/`)

```python
class ProviderClient(Protocol):
    async def stream(self, model: AgentRunModel, context: PreparedContext,
                     options: StreamOptions) -> AsyncIterator[AssistantMessageEvent]: ...
```

Contract (03 §1.4.2): never raises — every failure is a terminal `Error` event with `stop_reason` `"error"` or `"aborted"` and the classified error attached; `max_retries = 0`; emits `start`, `text_*`, `thinking_*`, `toolcall_*`, `done`/`error`; reports the raw usage frame (`AgentUsage.raw`) and the provider request id (header `request-id` for Anthropic, `x-request-id` for OpenAI-compatible) as soon as it is known so the meter can store it.

- HTTP: `httpx.AsyncClient` with `connect=30 s`, read-to-headers 120 s, idle-between-frames 180 s (Rakazo values). One client per `(wire_api, base_url, credential_env)`, created lazily, closed on worker shutdown and when a new config version changes any of the three.
- `anthropic_messages.py`: merged from `lonora_adapters/models/anthropic.py`; adds cache markers on the last system block, last user block and last tool (§4.13), adaptive effort/`budget_tokens` mapping (§4.12), thinking signatures kept for continuity, `cache_creation_input_tokens` and the 1-hour bucket read into usage (today's adapter does not record cache writes, `model_pricing.py` docstring).
- `openai_completions.py`: merged from `openai_compatible.py`; covers any OpenAI-compatible endpoint (OpenRouter, DeepSeek, z.ai are configurations, not modules); `stream_options.include_usage = true`; leading `<think>…</think>` converted to a thinking block (03 §6.5).
- `openai_responses.py`: merged from `openai_responses.py`; `prompt_cache_key = session_id`, `prompt_cache_retention`, `reasoning.effort`.
- **All three clients and `fake` ship in Phase 5**, because staff may switch an offering to any supported `wire_api` in the admin panel without a code change (OD-1, OD-4). Wire-format translation for tools and images is taken from the existing Lonora adapters, because pi-ai's `dist/api/*.js` translation was not read (E §13 item 1).
- Images: before the first call, if the turn carries images and `accepts_images` is false, the engine raises `ModelOutputError(MODEL_IMAGE_INPUT_ERROR)` (03 §4.5). Text key `model.image_input_unsupported`, English default `This model cannot read images.`

### 4.6 Error classification (`errors.py`)

Port of `rakazo:packages/adapter-kit/src/model-errors.ts`:

```python
def is_model_credential_rejected(e: ProviderError) -> bool:
    return e.status == 401 or "invalid_api_key" in e.code_or_message

def is_retryable_provider_unavailable(e: ProviderError) -> bool:
    return (e.status in (408, 429) or (e.status or 0) >= 500
            or OVERLOAD_PATTERN.search(e.message)            # overloaded / rate limit wording
            or (e.status in (400, 402, 403) and EXHAUSTION_PATTERN.search(e.message)))

def is_transient_model_error(e: ProviderError) -> bool:
    if e.status == 402 or (EXHAUSTION_PATTERN.search(e.message) and not PER_MINUTE_PATTERN.search(e.message)):
        return False
    return e.status in (408, 429) or (e.status or 0) >= 500 or e.is_network or e.is_idle_timeout
```

- The three regexes are copied from `model-errors.ts` L120–L189 when the module is written (they were summarized, not quoted, in the notes; UNRESOLVED 07#15).
- Account errors are subclasses of `AccountModelError` and the fallback state machine never retries or switches on them (03 §3.4): `BillingHold(reason)` (a reservation refused because the installation is on hold, or the refusal that set the hold, §4.9.2), `ModelUnpriced` (unknown or disabled offering, or no bounded price), `ModelNotConfigured` (no config stored yet).
- A missing `credential_env` variable is classified as **credential rejected** before any HTTP request (no reservation is made for it): the fallback machine moves to the next fallback offering.
- **Operator alert.** Credential rejection, a missing credential or provider exhaustion on the company's key is a company problem, not a customer one: the worker logs `model_operator_key_problem` with offering id, config version and status (never the key), increments the metric `lonora_model_operator_key_problems_total{offering}`, and the run proceeds through fallback offerings; when none is left, the run fails with `model_unavailable` (§4.11.6). Delivery of operator alerts is the structured log and the metric; staff see the effect in the admin panel through the installation's report (§4.10.2).

### 4.7 Pricing (`pricing.py`)

**OWNER DECISION (2026-12-04).** The customer is charged at Lonora's configured price, derived from the provider cost rate staff enter: **charge rate = cost rate × (1 + margin_bps / 10 000)**, per token class (input, output, cache read, cache write), using the offering's `margin_bps` when set, else the config's. Rakazo's rule "the tariff *is* the customer price" (§1.4) becomes "the charge rates are the customer price"; fail-closed pricing is unchanged.

```python
@dataclass(frozen=True)
class Rates:                                   # USD per 1M tokens, exact Decimals (never rounded)
    input: Decimal; output: Decimal; cache_read: Decimal; cache_write: Decimal

def charge_rates(cfg: BillingConfig, o: Offering) -> Rates:
    f = (Decimal(10_000) + cfg.effective_margin_bps(o)) / Decimal(10_000)
    return Rates(o.cost.input * f, o.cost.output * f, o.cost.cache_read * f, o.cost.cache_write * f)

def maximum_model_call_cost(r: Rates, input_estimate: int, max_output_tokens: int | None,
                            cache_write_retention: Literal["short", "long", "none"]) -> Decimal | None:
    if max_output_tokens is None and r.output > 0:
        return None                                   # unbounded output, priced output: refuse
    write_rate = r.cache_write * (2 if cache_write_retention == "long" else 1)
    input_rate = max(r.input, r.cache_read, write_rate)    # highest rate any input token can cost
    cost = (input_estimate * input_rate + (max_output_tokens or 0) * r.output) / 1_000_000
    return cost if cost > 0 else None

def price_usage(r: Rates, u: AgentUsage) -> Decimal | None:
    # None when every bucket is None (usage unknown); otherwise a None bucket counts as 0
    return (u.input * r.input + u.cache_read * r.cache_read + u.cache_write * r.cache_write
            + u.cache_write_1h * r.cache_write * 2 + u.output * r.output) / 1_000_000

def price_call(version: int, offering_id: str, u: AgentUsage) -> PricedCall | None:
    cfg = config_at(version); o = cfg.offering(offering_id)
    charge = price_usage(charge_rates(cfg, o), u)
    if charge is None:
        return None
    return PricedCall(charge_usd=charge,
                      provider_cost_usd=price_usage(o.cost_as_rates(), u),
                      pricing_version=version,
                      pricing_snapshot={"config_version": version, "offering_id": o.id,
                                        "cost": o.cost.json(), "margin_bps": cfg.effective_margin_bps(o),
                                        "charge": charge_rates(cfg, o).json()},
                      cost_source="deployment-tariff")
```

- Lonora rates have one tier, so Rakazo's "highest rate across tiers" reduces to the highest input-side rate. The `×2` for long-retention cache writes follows Rakazo (`pi-usage.ts:L681-L710`). `reasoning` tokens are part of `output` and not added again.
- **Pinned version.** The meter prices a call at the charge rates of the offering in the **current** config version at reservation time and pins that version on the reservation (`pricing_version`); settlement and the reconciler always price at the pinned version, even if a newer version arrived meanwhile. One exception keeps the price tied to the model actually called: when the current version's offering with the run model's `offering_id` names a different `(provider, model_id, wire_api, base_url)` than the run model (staff changed the model of an offering mid-run), the call is priced and pinned at the run model's own `config_version`. A price change therefore applies to the next HTTP attempt; a model change applies at the next resolution (next run, resume or retry).
- A **disabled or missing** offering in the current version refuses the reservation (`ModelUnpriced`, D.4): staff disabling an offering stops spending on it at once.
- `pricing_version` is the integer config version. The provider cost (`provider_cost_usd`) is kept beside the charge on the usage record and the ledger entry for the company's margin reporting; it is never shown to the customer. A provider-reported cost, when the frame carries one, is stored in `pricing_snapshot.provider_reported_usd` and never used to charge.
- Money arithmetic is `Decimal` throughout; conversion to micros only in the ledger (`ceil` for reservations, round-half-up for settlements).

### 4.8 Usage (`usage.py`)

`normalize_usage(raw, family, outcome) -> AgentUsage` implements §1.10 exactly:
- buckets `input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_write_tokens`, `cache_write_1h_tokens`, `reasoning_tokens`, `total_tokens`; a bucket is `0` only if the raw frame carried that field, else `None`;
- Anthropic reports `input_tokens` exclusive of cache; OpenAI-family `prompt_tokens` is inclusive → `input = prompt − cached − cache_write`;
- `outcome == "rejected"` (request refused before being served) → all zeros, `cost_source = "provider-rejection"`;
- `usage_source = "provider"` when a usage frame arrived, `"counted"` when only counted tokens exist;
- `counted_tokens = {input_tokens, output_tokens, if_stopped}` always filled by the stream wrapper (03 §3.6 step 9).

`record_usage(session, usage, attribution, priced)` — one transaction:
1. `INSERT INTO ln_usage_records … ON CONFLICT (call_id) DO NOTHING` with `cost_usd = priced.charge_usd`, `provider_cost_usd`, `pricing_version`, `pricing_snapshot`, `billing = 'credits'`; a skipped duplicate returns the existing row and does nothing else.
2. Load the call's entry (`source = 'call:<call_id>'`) `FOR UPDATE`; attribution (space, user, agent, run, operation kind) must equal the entry's, else raise `LedgerAttributionMismatch` (logged, the hold stays for the reconciler).
3. `ledger.settle(entry, priced)` in the same transaction.

There is no `funding_source`: every call is customer-funded (§4.9.2).

### 4.9 Balance ledger (`credits/`)

**OWNER DECISION (2026-12-04).** One prepaid balance per installation, in one reliable ledger with accurate usage accounting and duplicate-charge prevention. The balance rolls over and **never expires**; there are no lots, no allocations, no expiry, no disputes, no withheld amounts, no per-user cap, no grants, no operator-funded calls. The ledger, usage and holds live in the installation's Postgres because the model calls happen there (UPSTREAM pattern: reserve and settle in the same database as the run). Purchases and staff adjustments arrive from the site through `billing_sync` (§4.10.2).

#### 4.9.1 Ledger (`ledger.py`)

All amounts are integer **micros of USD** (`1 USD = 1_000_000`), `BIGINT`. There is exactly one account row, `id = 'customer'` (§5.1). `balance_micros` is the **available** balance, already net of open holds; `held_micros` is the sum of pending call holds (display). `ln_credit_entries.source` is the idempotency key: `call:<call_id>`, `purchase:<site payment id>`, `adjust:<site adjustment id>`.

```python
async def reserve(s, max_cost_usd: Decimal | None, call: CallAttribution,
                  pricing_version: int) -> Entry | Refused:
    if max_cost_usd is None or not (0 < max_cost_usd <= 10_000):
        raise ModelUnpriced()
    amount = ceil_micros(max_cost_usd)
    acct = await lock_account(s)                                     # SELECT … FOR UPDATE
    existing = await entry_by_call(s, call.call_id)
    if existing:
        if existing.attribution != call.attribution:
            raise LedgerAttributionMismatch()
        return existing                                              # idempotent
    if acct.hold_reason is not None:
        return Refused(acct.hold_reason)
    if not subscription_active(await read_subscription(s), now()):
        await set_hold(s, acct, "subscription")                      # §4.11.1
        return Refused("subscription")
    if acct.balance_micros < amount:
        await set_hold(s, acct, "balance")
        return Refused("balance")
    acct.balance_micros -= amount
    acct.held_micros += amount
    entry = await insert_entry(s, source=f"call:{call.call_id}", call_id=call.call_id,
                               amount_micros=-amount, pending=True, pricing_version=pricing_version,
                               reconciliation_state="pending",
                               next_reconcile_at=now() + timedelta(minutes=5), **call.fields)
    if acct.balance_micros <= current_config().minimum_balance_micros:
        await set_hold(s, acct, "balance")       # this call proceeds; the next reservation is refused
    return entry
```

```python
async def settle(s, entry: Entry, priced: PricedCall | None) -> None:
    acct = await lock_account(s)
    entry = await lock_entry(s, entry.id)
    if not entry.pending:
        return                                                       # already settled
    if priced is None:
        entry.usage = merge_pending_usage(entry.usage)               # keep hold visible
        return                                                       # reconciler will finish it
    actual = round_half_up_micros(priced.charge_usd)
    held = -entry.amount_micros
    acct.held_micros -= held
    acct.balance_micros += held - actual                             # > 0 returns, < 0 takes more
    entry.amount_micros = -actual
    entry.charge_micros = actual
    entry.provider_cost_micros = round_half_up_micros(priced.provider_cost_usd)
    entry.pending = False
    entry.reconciliation_state = "complete"
    if acct.balance_micros <= config_at(entry.pricing_version).minimum_balance_micros:
        await set_hold(s, acct, "balance")
```

- `reserve` **returns** `Refused(reason)` instead of raising, so the transaction that set the hold commits; the meter raises `BillingHold` after the commit.
- Rakazo's lot allocation, `syncLotBalance`, expiry and `withheld` terms are **not ported**; the conditional decrement and row lock are.
- An under-reservation can only happen through a provider reporting more tokens than the cap allowed; the extra is taken even if it makes the balance negative (the call has been served). A balance at or below the minimum sets the hold (§4.11).
- `apply_purchase(s, purchase_id, credit_micros, verified_at) -> bool`: `INSERT … source = 'purchase:<id>' … ON CONFLICT (source) DO NOTHING`; only when a row was inserted, `balance_micros += credit_micros`. Returns whether it applied. `actor = 'site'`, `reason = 'balance top-up'`.
- `apply_adjustment(s, adjustment_id, micros, reason, actor, created_at) -> bool`: same pattern with `source = 'adjust:<id>'`, `amount_micros = micros` (positive or negative), the staff `reason` and `actor` (the staff email recorded on the site). A negative adjustment may make the balance negative.
- Renewing, cancelling or expiring the subscription never writes an entry and never changes `balance_micros` (D.3).
- Every function is safe to call twice with the same `source`/`call_id`. Non-call entries are append-only; a call entry is updated only while `pending` (settle, reconciliation bookkeeping), enforced by a trigger (§5.1).

#### 4.9.2 Meter (`meter.py`)

`CreditMeter` implements the `ModelCallObserver` called by `runtime/stream/observed.py` (03 §3.6):

```python
class CreditMeter:
    def __init__(self, space_id, user_id, agent_id, run_id, parent_run_id, operation_kind): ...

    async def before_call(self, call: CallStart) -> Reservation:
        cfg = current_config()                                       # ModelNotConfigured if none
        version, offering = pricing_target(cfg, call.model)          # §4.7 "Pinned version"
        if offering is None or not offering.enabled:
            raise ModelUnpriced()                                    # never run an unknown model
        rates = charge_rates(config_at(version), offering)
        max_cost = maximum_model_call_cost(rates, call.input_tokens_estimate,
                                           call.max_output_tokens, call.cache_write_retention)
        async with tx() as s:
            entry = await ledger.reserve(s, max_cost, self.attribution(call), pricing_version=version)
        if isinstance(entry, Refused):                               # raised after the commit, so
            raise BillingHold(entry.reason)                          # the hold it set is kept
        return Reservation(entry_id=entry.id, call_id=call.call_id,
                           offering_id=offering.id, pricing_version=version)

    async def on_request_id(self, r: Reservation, request_id: str) -> None:
        # stored on the entry (and later on the usage record) for reconciliation
        ...

    async def after_call(self, r: Reservation, usage: AgentUsage) -> UsageRecord | None:
        priced = price_call(r.pricing_version, r.offering_id, usage)  # None if usage unknown
        async with tx() as s:
            return await record_usage(s, usage, self.attribution_for(r), priced)
```

- One `call_id` per **HTTP attempt** (03 §3.6): a retry after 2/8/20 s, a backup switch, a length recovery or an empty-reply repeat each reserve and settle separately.
- A call that never reached the provider (connection refused, aborted before headers) settles at 0 with `cost_source = "provider-rejection"`; a call aborted by Stop after output began settles at counted tokens with `if_stopped = True` (full rate on what was counted).
- Usage that cannot be priced (all buckets `None`) leaves the hold for the reconciler; the run continues.
- **OWNER DECISION (2026-12-04): every model call made for the customer is charged.** `operation_kind` ∈ `answer`, `retrieval`, `subagent`, `compaction`, `setup`, `review` (the approval checker of 05, `operation_kind = "review"`), `voice` (§4.14). There is no `funding` parameter and no operator-funded path. (UPSTREAM contrast: Rakazo records `fundingSource = "operator"` calls that never settle, §1.7.)
- With `LONORA_BILLING=dev-unmetered` (§4.2.5) `before_call` returns a reservation without a ledger entry and `after_call` records the usage row with `billing = 'dev-unmetered'` and no settlement.
- `BillingHold` raised by `before_call` ends the step with an account error (03 §3.4: no retry, no fallback). The executor fails the run with `error_code = 'billing_hold'` (§4.11.3).

#### 4.9.3 Reconciler (`reconciler.py`)

Worker job `credit_reconcile`, every 60 s. Upstream algorithm minus lots:

```
reconcile_tick():
    entries = SELECT … FROM ln_credit_entries
              WHERE pending AND reconciliation_state = 'pending' AND next_reconcile_at <= now()
              ORDER BY next_reconcile_at LIMIT 5 FOR UPDATE SKIP LOCKED
    for e in entries:
        usage = record_for_call(e.call_id)                         # a late after_call may have written it
        priced = price_call(e.pricing_version, e.offering_id, usage) if usage and priced(usage)
                 else price_call(e.pricing_version, e.offering_id, snapshot(e.usage)) if e.usage has buckets
                 else None
        if priced is None and e.reconciliation_attempts + 1 >= 5:
            priced = price_call(e.pricing_version, e.offering_id, counted_tokens(e.usage),
                                full_rate=e.usage.counted.if_stopped)
            priced.cost_source = "reconciled-estimate"
        if priced is not None:
            settle(e, priced); write/patch the usage record (ON CONFLICT (call_id) DO UPDATE only while unpriced)
        else:
            e.reconciliation_attempts += 1
            if e.reconciliation_attempts >= 6:
                e.reconciliation_state = "needs_review"; log "Model credit hold requires review"
            else:
                e.next_reconcile_at = now() + min(3600 s, 30 s * 2 ** e.reconciliation_attempts)
```

- Pricing always uses the entry's pinned `pricing_version` (`config_at`), so a config change never re-prices an open hold.
- No provider usage lookup by request id (Rakazo supports it only for OpenRouter); the reconciler re-prices the stored snapshot or the counted tokens.
- `needs_review` holds stay subtracted from the available balance (they count in `held_micros`, which the installation reports to the site) until staff settle them with the installation CLI (§4.16).

#### 4.9.4 Run admission (`admission.py`)

`admit_run(run)`: called by the run executor after claim and before the first model call (03 §2.4.2 step 5):

1. `LONORA_BILLING=dev-unmetered` → admit.
2. No stored config → fail the run with `model_not_configured`.
3. `current_billing_hold(session)` is not `None` → cancel the run with `error_code = 'billing_hold'` (§4.11.3); no model call, no reservation. For a run started by a person (`trigger ∈ {user, follow_up, reaction}`) it also calls 11's `post_billing_notice(stopped="run", run_id=run.id)` in the same transaction; routine and background runs are recorded in their history (08 §3.11).
4. Otherwise admit. The first reservation still checks hold, subscription and balance (§4.9.1), so admission is an early exit, not the guarantee.

`billing/hold.py` exposes the one read every other subsystem (03, 05, 08, 09, 11; never `lonora_trading`, 10 §1.7) uses to ask "is the installation on hold":

```python
@dataclass(frozen=True)
class HoldState:                         # the value 08's autonomy/hold.py imports
    reason: Literal["balance", "subscription"]
    since: datetime                      # ln_credit_accounts.hold_since

async def current_billing_hold(session) -> HoldState | None:
    """Reads ln_credit_accounts (id='customer') in the caller's transaction; never cached.
    None when hold_reason is NULL, when LONORA_BILLING=dev-unmetered, or before the first
    config/sync (§4.2.5)."""

async def billing_hold_reason(session) -> str | None:   # shorthand: current_billing_hold(...).reason
```

`HoldState` is the state read; the exception raised by the meter is `BillingHold(reason)` in `models.errors` (§4.6), a different object with the same `reason`.

### 4.10 Subscription, purchases and site sync (`billing/`, `cloud/site`)

**OWNER DECISION (2026-12-04).** Two separate things, in separate tables and separate admin settings: a fixed **monthly subscription** (server, hosting, infrastructure) and a **prepaid balance** bought from Lonora. Both are paid with the existing staff-verified USDT (TRC-20) rail of Lonora Cloud (owner decision 2026-11-27, `lonora:cloud/site/functions/_lib/payment.js:L1-L20`). **Subscription authority and purchase verification live on the site; the ledger lives in the installation.** No payment processor, no webhook, no Stripe (UPSTREAM contrast: §1.8).

#### 4.10.1 Site: billing config versions

- The current config is stored in `settings` under key `billing_config` (JSON text, `updated_by` = staff email) and every version in `billing_config_versions` (§5.2). Old versions are never deleted.
- `GET /api/admin/billing` → `{ok, config | null, versions: [{version, created_by, created_at}], provider_keys: [{name, set, updated_at}]}` (provider key names from the `provider_key_*` settings, never values).
- `POST /api/admin/billing {config}` (same-origin, staff; `readJson(request, 65536)`, inside Caddy's 64 KB body limit): the body's config **without** `version`; the site validates it with the rules of §4.2.2 (a shared JSON schema file `cloud/site/functions/_lib/billing-config.schema.json` plus the cross-field checks, mirrored by the Python validator and tested against the same fixtures, §6), refuses a `credential_env` whose `provider_key_<name>` is not set (`400 {error: "credential_env", path}`), then in one transaction assigns `version = max(version) + 1` (1 for the first), inserts `billing_config_versions`, upserts `settings.billing_config`, and audits `billing_config_saved {version}` (no values). Errors answer `400 {error: "billing_config", path}` with the field path only.
- Every change in the panel writes a new version; there is no in-place edit. Installations pick the new version up at their next sync (≤ 60 s); no installation restarts.

#### 4.10.2 Installation: `billing_sync` (`config_sync.py`)

Worker job `billing_sync`: every **60 s**, once at worker start, and on demand (`POST /api/billing/refresh`, the app's pull-to-refresh, and right after `POST /api/billing/payments`). Serialized by a Postgres advisory lock (`pg_try_advisory_lock(hashtext('billing_sync'))`; a second caller waits up to 10 s for the running sync and returns its result).

```python
SITE_URL, SITE_KEY = "LONORA_BROKER_PROVISIONER_URL", "LONORA_BROKER_PROVISIONER_KEY"

async def billing_sync(*, trigger: Literal["interval", "start", "on_demand"]) -> SyncResult:
    acct = await read_account()                                     # no lock
    for _page in range(10):                                         # at most 10 pages per sync
        body = {"op": "billing_sync",
                "purchases_after": acct.purchases_cursor,           # null on the first sync
                "config_version": acct.config_version or 0,
                "report": {"balance_micros": acct.balance_micros,
                           "held_micros": acct.held_micros,
                           "hold_reason": acct.hold_reason}}
        resp = await post_site(body)        # urljoin(SITE_URL, "installation"), Bearer SITE_KEY,
                                            # https only, follow_redirects=False, timeout 20 s
        if resp is None:                    # network error, non-200, or a body failing SyncResponse
            log("billing_sync_failed", status=...); return SyncResult.unchanged()
        async with tx() as s:
            acct = await lock_account(s)
            applied = False
            if resp.config and resp.config["version"] > (acct.config_version or 0):
                cfg = validate_billing_config(resp.config)          # invalid: log, keep old (§4.2.5)
                if cfg:
                    await insert_config(s, cfg)                     # ON CONFLICT (version) DO NOTHING
                    acct.config_version = cfg.version
                    await s.execute(text("NOTIFY billing_config, :v"), {"v": str(cfg.version)})
                    applied = True
            for item in resp.feed:                                  # purchases and adjustments, in order
                if item.kind == "purchase":
                    applied |= await ledger.apply_purchase(s, item.id, item.credit_micros, item.at)
                else:
                    applied |= await ledger.apply_adjustment(s, item.id, item.micros, item.reason,
                                                             item.created_by, item.at)
            await write_subscription(s, resp.subscription, wallet=resp.payment.wallet,
                                     recent_payments=resp.payments)
            acct.purchases_cursor = resp.cursor
            acct.last_sync_at = now()
            await evaluate_hold(s, acct, after_sync=True, applied_since_hold=applied)   # §4.11.1
        if not resp.more:
            break
    return SyncResult(...)
```

- Purchases and adjustments are applied **idempotently by `source`** in the **same transaction** as the cursor update: a crash between pages repeats at most one page, and a repeated item is a no-op (`ON CONFLICT (source) DO NOTHING`). A duplicate sync (two workers, a retried request, an overlapping on-demand sync) never credits twice.
- `SyncResponse` is validated strictly (pydantic, unknown keys refused at the top level, amounts integers, ids `^[0-9a-f]{32}$`); a response that fails validation changes nothing.
- **Site unreachable** (network error, 5xx, 401 because the account is suspended): the installation keeps working on its last known state and retries at the next interval. The subscription end date is known locally, so an expiry still sets the hold on time (§4.11.1). New purchases simply wait for the next successful sync.
- Under `LONORA_ENGINE=v1` (before cut-over) the sync runs and stores state, but `evaluate_hold` does not set holds or post notifications (v1 runs are not metered).

#### 4.10.3 Site: installation operations

`POST /api/installation` (`lonora:cloud/site/functions/api/installation.js`) gains two ops, authenticated by the existing installation key (`_lib/installation.js:L10-L24`, account `active` only). Both act only on the calling installation's account.

**`billing_sync`.** Request `{op, purchases_after: string | null, config_version: int ≥ 0, report: {balance_micros: int, held_micros: int ≥ 0, hold_reason: null | "balance" | "subscription"}}`; any other key → `400 bad_request`. In one transaction:

1. Upsert `installation_billing (account_id, balance_micros, held_micros, hold_reason, config_version, reported_at = now)`.
2. `subscription`: from `subscriptions`; `status = "cancelled"` if cancelled; `"active"` if `status = 'active'` and `current_period_end > now`; otherwise `"expired"` (also when there is no row; `current_period_end` null then). A row found `active` with a past end is rewritten to `expired` (`updated_by = 'system'`).
3. `config`: the current `billing_config` if its `version > config_version`, else `null`.
4. `feed`: the account's verified `balance` payments (`at = decided_at`) and its `balance_adjustments` (`at = created_at`), merged and ordered by `(at, id)`, strictly after the cursor, at most 200 items; `more = true` when more remain. The cursor is the opaque string `"<at>|<id>"` of the last item returned (unchanged when none). Writers keep `at` monotonic per account: `decided_at` of a verified balance payment and `created_at` of an adjustment are `max(nowIso(), last feed at of that account)`.
5. Response:

```json
{"ok": true,
 "subscription": {"status": "active", "current_period_end": "2027-01-04T10:00:00.000Z"},
 "config": null,
 "purchases": [{"id": "…", "kind": "balance", "credit_micros": 20000000, "verified_at": "…"}],
 "adjustments": [{"id": "…", "micros": -1500000, "reason": "…", "created_by": "…", "created_at": "…"}],
 "cursor": "2026-12-04T10:00:00.000Z|…", "more": false,
 "payment": {"wallet": "T…", "network": "TRON (TRC-20)"},
 "payments": [{"id": "…", "kind": "balance", "option_id": "t20", "price_usd": "20",
               "credit_micros": 20000000, "months": null, "tx": "…", "status": "submitted",
               "reason": null, "submitted_at": "…", "decided_at": null}]}
```

`purchases` and `adjustments` are the D.2 lists; the installation merges them by `(at, id)` into `resp.feed`. `payment` is the site's `settings.wallet` (null when unset). `payments` is the account's 20 most recent payments (both kinds), so the app can list submitted payments and their status. Subscription payments are never in `purchases`: they change only the subscription.

**`payment_submit`.** Request `{op, kind: "subscription" | "balance", option_id?: string, tx: string}`. Same validation as today's `/api/payment` (`lonora:cloud/site/functions/api/payment.js:L10-L16`): rate limit 10 per hour per account (`rateLimited(env, "payment", account.id, 10, 3600)` → `429 rate_limited`), tx lower-cased, `0x` stripped, must match `TX` (`400 tx`), unique across all payments (`409 tx_used`). Further: no wallet set → `409 no_wallet`; no billing config → `409 no_config`; `kind = "balance"` requires an `option_id` present in the current config's `topups` (`400 option`); `kind = "subscription"` takes no `option_id`. Inserts a `payments` row: `id = randomToken(16)`, `status = 'submitted'`, `price_usd` and (balance) `credit_micros = credit_usd × 10^6` **snapshotted** from the current config, `months = 1` for a subscription; audits `payment_submitted {kind, option_id, tx}`; answers `{ok, payment}`. Allowed while the subscription is expired and while the installation is on hold.

#### 4.10.4 Payment submission and verification

- **Installation** (`payments.py`): `submit_payment(user, kind, option_id, tx)` — installation owner only (`403 billing_owner_only`); local checks of `kind`, `option_id` against the current config and the tx format; posts `payment_submit`; maps the site's errors to the same codes (`400 tx`, `409 tx_used`, `429 rate_limited`, `400 option`, `409 no_wallet`, `409 no_config`, `503 billing_site_unavailable` on network error or 5xx); on success triggers an on-demand sync and returns the payment. It never writes the ledger: the balance changes only when staff have verified the transfer and the purchase arrives through `billing_sync`.
- **Website** (`POST /api/payment`, waiting account, unchanged route): writes a `subscription` payment (the activation payment). While the account has a `submitted` subscription payment, a new tx replaces that row's tx (today's "correct it until then" behaviour); otherwise it inserts one. `customerPayment` shows the latest subscription payment, the wallet, `network` and `price = billing_config.subscription.price_usd` (the legacy `settings.price` text while no config exists).
- **Staff verify** (`POST /api/admin/payments {id, action: "verify"}`), only from `submitted`, one transaction: `status = 'verified'`, `decided_at`, `decided_by = staff`; then
  - `subscription`: upsert `subscriptions`: `current_period_end = add_calendar_months(max(now, current_period_end), months)`, `status = 'active'`, `updated_at`, `updated_by = staff`. `add_calendar_months` works in UTC and clamps the day to the target month's last day (Jan 31 + 1 month = Feb 28/29). The first verified subscription payment of a waiting account is also its activation payment: staff then activate with the existing flow (`decide.js`, one click or by hand), unchanged.
  - `balance`: nothing else; the payment becomes a deliverable purchase in the account's feed (`decided_at` monotonic, §4.10.3).
  - audit `payment_verified {id, kind}`.
- **Staff reject** (`{id, action: "reject", reason}`), only from `submitted`; reason 1..500 chars required (`400 reason_required`); `status = 'rejected'`; audit `payment_rejected`. A verified payment is never un-verified; a correction is a balance adjustment with a reason.
- **Staff cancel subscription** (`POST /api/admin/subscriptions {account, action: "cancel_subscription", reason}`): `status = 'cancelled'`, `current_period_end = now` (ends now); the balance is untouched; the installation is never deleted or suspended by billing (deletion stays the existing "delete on request" action). A later verified subscription payment reactivates it from now.
- **Staff adjust balance** (`POST /api/admin/subscriptions {account, action: "adjust", micros, reason}`): `micros` non-zero integer, `|micros| ≤ 10_000_000_000`; reason 1..500 chars required; inserts `balance_adjustments` (`id = randomToken(16)`, `created_by = staff`, `created_at` monotonic); audit `balance_adjusted {id, micros}`. Delivered to the installation like a purchase.
- Activating an account that has no verified subscription payment is allowed (manual activation stays available) and leaves its installation on a subscription hold until a subscription payment is verified; the activate dialog shows that warning.

#### 4.10.5 Admin panel pages

The existing panel (`cloud/site/public/admin/index.html`, Arabic UI) gains three sections, all behind the same Caddy basic auth and `ADMIN_EMAILS` check, all audited with the staff email:

| Page | Endpoints | Content |
|---|---|---|
| Billing settings | `GET/POST /api/admin/billing`; provider keys through the existing `GET/POST /api/admin/operator` | subscription price; top-up options (price paid, balance credited); default margin; minimum balance; offerings (provider, wire API, base URL, model id, display name, credential env, enabled, cost rates, margin override, thinking level, cache retention); default, fallbacks, roles; voice block; version history. Shows the resulting charge rates per offering next to the cost rates. |
| Payments queue | `GET /api/admin/payments?status=submitted|verified|rejected&account=<id>`; `POST /api/admin/payments {id, action, reason?}` | account, kind, option, price, credit, tx with a tronscan.org link (as today), submitted at; Verify / Reject |
| Account billing | `GET /api/admin/subscriptions?account=<id>`; `POST /api/admin/subscriptions {account, action, …}` | subscription (status, end); last installation report (`installation_billing`: available, held, hold reason, config version, reported at — "stale" after 10 minutes); payment history; adjustments with reasons; Adjust balance; Cancel subscription |

The wallet stays where it is today (`GET/POST /api/admin/settings`); the free-text `price` field is removed from that form once a billing config exists.

#### 4.10.6 Subscription state in the installation (`subscription.py`)

```python
def subscription_active(sub: SubscriptionRow | None, at: datetime) -> bool:
    return sub is not None and sub.status == "active" and sub.current_period_end is not None \
        and sub.current_period_end > at
```

`ln_subscription` is written only by `billing_sync` with the site's answer (`status`, `current_period_end`, `synced_at`, `wallet`, `recent_payments`). Before the first successful sync `status = 'unknown'`. The installation evaluates expiry itself from `current_period_end`, so it needs no sync to notice that a period ended.

### 4.11 Billing hold and resume — user-facing behaviour (`billing/hold.py`)

**OWNER DECISION (2026-12-04), D20.** When the balance is insufficient or the subscription is not active, the installation goes on a **billing hold**: no new billable AI activity starts, nothing is deleted, every model-free operation stays available, and activity resumes by itself once the customer has topped up or renewed. (UPSTREAM contrast: Rakazo refuses each run with an access or credit error text, §1.9, §1.13.)

#### 4.11.1 Setting, switching and clearing the hold

State lives on `ln_credit_accounts`: `hold_reason` (`'balance' | 'subscription' | NULL`) and `hold_since`. `'subscription'` takes precedence over `'balance'`.

The hold is **set** when:
- a reservation is refused for lack of balance (`balance_micros < amount`, §4.9.1);
- the available balance is at or below `minimum_balance_micros` (after a reservation, a settlement, a negative adjustment, or at the periodic check);
- the subscription is not active (`subscription_active()` false) — checked at each reservation, at each sync and **every minute** by the worker job `billing_hold_check`.

```python
async def set_hold(s, acct, reason: Literal["balance", "subscription"]) -> None:
    if acct.hold_reason == reason or (acct.hold_reason == "subscription" and reason == "balance"):
        return                                                     # already held (precedence)
    first = acct.hold_reason is None
    acct.hold_reason = reason
    if first:
        acct.hold_since = now()
        await cancel_queued_runs(s, acct.hold_since)               # §4.11.3
    await notify_owner(s, kind="billing", key=f"billing.hold.{reason}")   # one per transition (11 §8)
    publish_change_after_commit(s, "billing")      # 11 §2.3: publish_change([owner], "billing") after commit

async def cancel_queued_runs(s, hold_since) -> None:
    """UPDATE ln_runs SET status='cancelled', error_code='billing_hold', finished_at=now()
    WHERE status='queued' (never started) RETURNING id, trigger, thread_id.
    For each returned run started by a person (trigger in {user, follow_up, reaction}):
    11's post_billing_notice(thread, reason, stopped="run", run_id, hold_since).
    Routine and background runs get no notice; their history shows the cancellation (08 §3.11).
    No run_failed push (11 §8: billing_hold failures are never pushed)."""

async def evaluate_hold(s, acct, *, after_sync: bool, applied_since_hold: bool = False) -> None:
    cfg = current_config_or_none()
    if engine() != "v2" or cfg is None or acct.last_sync_at is None:
        return                                                     # no state yet (§4.2.5)
    sub_ok = subscription_active(await read_subscription(s), now())
    bal_ok = acct.balance_micros > cfg.minimum_balance_micros
    if not sub_ok:
        await set_hold(s, acct, "subscription")
    elif not bal_ok:
        if acct.hold_reason == "subscription":
            acct.hold_reason = "balance"                           # renewed, balance still too low
            await notify_owner(s, kind="billing", key="billing.hold.balance")
            publish_change_after_commit(s, "billing")
        else:
            await set_hold(s, acct, "balance")
    elif acct.hold_reason is not None and after_sync and (
            acct.hold_reason == "subscription" or applied_since_hold):
        since = acct.hold_since
        acct.hold_reason = None; acct.hold_since = None
        await enqueue_job(s, "resume_after_hold", args={"hold_since": since},
                          key=f"resume_after_hold:{since.isoformat()}")   # same transaction (08 §3.11.2)
        publish_change_after_commit(s, "billing")
```

- **Clearing happens only in the sync transaction** (D.5) and only when the sync leaves the subscription active **and** the balance above the minimum. A `'balance'` hold clears only when that sync applied a purchase, an adjustment or a new config version (`applied_since_hold`); a settlement that returns part of a hold never clears it. This prevents a hold that was set by a refused reservation (balance still above the minimum but below the call's maximum cost) from flapping on and off without new money.
- `billing_hold_check` (every 60 s) only sets or switches holds, never clears them.
- Every `billing_sync` that changes `hold_reason`, the balance, the subscription status or a payment status publishes the content-free change frame `billing` to the installation owner after commit (`publish_change(user_ids, "billing")`, 11 §2.3); the app re-reads `GET /api/billing`.
- The periodic check, the sync and the reservation take the same account row lock, so a hold transition happens once.

#### 4.11.2 Owner notification

Setting or switching the hold posts **one** in-app notification and one push of kind **`billing`** (11) to the installation owner — what stopped and how to continue. The agent writes nothing about it. Texts are i18n keys translated by the app (the product UI is Arabic-first); the English defaults below are the owner-facing source strings:

| Key | English default |
|---|---|
| `billing.hold.balance` (title / body) | `Your Lonora balance is too low` / `Your agents have paused new work. Top up your balance to continue.` |
| `billing.hold.subscription` (title / body) | `Your Lonora subscription has ended` / `Your agents have paused new work. Renew your subscription to continue. Your balance is kept.` |
| `billing.resumed` (title / body) | `Activity resumed` / `Your agents' routines and watches are running again. Anything that was skipped while billing was on hold was not run.` |

The push carries the key and `hold_reason` only; the app renders the text and opens the Billing screen on tap. Delivery (`notify_owner`, idempotency key `billing:<key>:<hold_since>`, never filtered by mute or preferences) is 11 §8; `billing.resumed` is posted by 08's `resume_after_hold` (§4.11.5).

#### 4.11.3 While on hold

No new billable AI activity starts:

| Activity | Behaviour |
|---|---|
| User message to an agent | Stored as usual (202, 11 §10.1); **no run starts**; the thread gets one system-authored message with a `billing_notice` block `{reason, stopped: "message", run_id: null}` (11 §3.5.2, one per thread per hold) — written without a model call. It is not replayed later; the user sends again after resume. The send response carries `run_id: null` and `billing_hold: "<reason>"`. |
| Runs queued, not yet started | Cancelled with `error_code = 'billing_hold'` by `cancel_queued_runs` when the hold is set (and by `admit_run` if one slips through, §4.9.4). A run started by a person gets `billing_notice {reason, stopped: "run", run_id}`; routine and background runs are recorded in their history (08 §3.11). No `run_failed` push (the `billing` push already told the owner). |
| A running run | Fails at its **next reservation** with `error_code = 'billing_hold'` (03 §3.6) and `billing_notice {reason, stopped: "run", run_id}` in its thread. Work already recorded stays (messages, tool results, effect ledger); a pending financial effect follows P-3 (reconcile, never resend). Not auto-resumed. |
| Routine occurrences | Skipped, history entry `skipped: billing_hold`, `next_run_at` advances; no catch-up. A one-shot routine whose time passed during the hold is marked `missed` (no run). (08) |
| Watches | Model-free checks continue; a fire that would start a run is suppressed without consuming the watch; on resume the watch is re-evaluated against current state. (08) |
| Approval cards | Stay visible. **Deny** is always applied. **Allow** is refused with `409 billing_hold` and one `billing_notice {reason, stopped: "approval", run_id}` per (run, hold) (no execution; the card stays pending until its normal expiry). (05, 11 §6.4) |
| Answers to a question or choice ask that would resume a paused run | Refused like Allow (`409 billing_hold`), the ask stays pending. (11) |
| Voice transcribe / speak | Refused `409 billing_hold` (they are model calls, §4.14). |
| Agent-driven page refresh or edit | A run like any other: not started. Viewing pages is model-free and stays available (09). |

Nothing is deleted: agents, memories, conversations, routines, tasks, scratchpad, connected accounts and pages stay.

#### 4.11.4 Always allowed (no model call; never blocked by a hold or by the subscription)

Sign-in and account security (password, sessions, passkeys); data export and deletion; connecting and disconnecting the broker account and the broker relay; owner trading limits; viewing accounts, positions, history and pages; pausing and archiving agents; cancelling routines; denying approvals; **owner manual position close** (10); reconciliation of uncertain operations and owner attestation; broker sync and closed-trade sync; billing screens; top-up and renewal submission (`POST /api/billing/payments`, `POST /api/billing/refresh`).

#### 4.11.5 Resume

No separate scheduler or runtime. When a sync clears the hold (§4.11.1), the same transaction enqueues one worker job `resume_after_hold` with job key `resume_after_hold:<hold_since ISO>` (a second enqueue with the same key is a no-op). The job is specified and owned by 08 §3.11.2 (`lonora_agent/autonomy/hold.py`); in summary:

1. It first re-reads `ln_credit_accounts` and `ln_subscription` and does nothing if a new hold is set, the subscription is not active or the balance is not above `minimum_balance_micros`.
2. For every agent that is not archived, in a space that is not paused: recompute each active, not-ended routine's next occurrence **from now** (no replay of missed occurrences); mark one-shots whose time passed as `missed`; re-evaluate every active watch now.
3. Leave runs cancelled or failed by the hold as they are; leave answered or expired cards as they are; never touch the trading journal.
4. Post one notification `billing.resumed` (§4.11.2, push kind `billing`).
5. Write its receipt (`ln_effect_receipts` key `resume-after-hold:<hold_since ISO>`), so a second execution returns the stored report.

The normal autonomy scheduler then continues; check-ins and follow-ups resume at their next normal time.

#### 4.11.6 Other model failures

| Code | When | User text key → English default | Source |
|---|---|---|---|
| `billing_hold` | hold set (§4.11.1–§4.11.3) | the `billing_notice` catalog below | OWNER DECISION (2026-12-04); replaces Rakazo `MODEL_ACCESS_REQUIRED_RUN_ERROR`, `MODEL_CREDITS_EXHAUSTED_ERROR`, `HOSTED_MODEL_CREDITS_REQUIRED_ERROR` |
| `model_unpriced` | offering unknown or disabled in the current config, or no bounded price | `model.unpriced` → `The model is not available right now. Contact support.` | Lonora (company misconfiguration; operator alert) |
| `model_unavailable` | every offering failed with provider-unavailable / credential-rejected | composed by `model_fallback_failure` (03 §3.4) | 03 |
| `model_not_configured` | no billing config stored yet (§4.2.5) | `model.not_configured` → `Lonora is not set up yet. Contact support.` | Lonora |

`billing_notice` text catalog (owned here; 11 §3.5.2 `BILLING_NOTICE_TEXT` uses exactly these keys and English defaults; the app renders its own Arabic and English strings by key):

| `reason` / `stopped` | Key → English default |
|---|---|
| `balance` / `message` | `billing.notice.balance` → `Not started: your balance is too low. Top up to continue, then send your message again.` |
| `subscription` / `message` | `billing.notice.subscription` → `Not started: your subscription has ended. Renew it to continue, then send your message again.` |
| `balance` / `run` | `billing.notice.balance.run` → `Stopped: your balance is too low. What was already done stays done. Top up, then send your request again.` |
| `subscription` / `run` | `billing.notice.subscription.run` → `Stopped: your subscription has ended. What was already done stays done. Renew it, then send your request again.` |
| `balance` / `approval` | `billing.notice.balance.approval` → `Not done yet: your balance is too low. Top up, then tap Allow again.` |
| `subscription` / `approval` | `billing.notice.subscription.approval` → `Not done yet: your subscription has ended. Renew it, then tap Allow again.` |

The block is `{kind: "billing_notice", reason, stopped: "message" | "run" | "approval", run_id: str | null}` (11 §3.5.2); it holds no text, only the key inputs.

Rules:
- The error is shown once per run, as the run's failure block (`billing_notice` with `stopped="run"` for `billing_hold`); the agent does not write a message about it.
- Rakazo's `MODEL_CREDIT_CAP_REACHED_ERROR` and its per-user cap are not ported. Rakazo's `MODEL_REQUIRED_SEND_ERROR` path (reject the send when no model) is replaced by `model_not_configured`, returned as `503` on send.

### 4.12 Thinking levels (`thinking.py`)

- `THINKING_LEVELS = ("off", "minimal", "low", "medium", "high", "xhigh", "max")`, default `"medium"`.
- The level is **set per offering in the billing config** (`Offering.thinking_level`); there is no per-agent or per-user setting (no picker, D.6).
- `clamp_thinking_level(descriptor, level)`: non-reasoning model → `"off"`; reasoning model → nearest supported level at or below the request, never `"off"` (lowest supported if `off` requested).
- Mapping: Anthropic — adaptive effort where the model supports it, else `budget_tokens` (budgets per level: 03#13); OpenAI — `reasoning.effort` (`minimal|low|medium|high`, `xhigh`/`max` → `high`). A rejected effort narrows the accepted set and retries (03 §3.4).
- Thinking content is never shown or persisted as text (P-10, 03 §6.5).

### 4.13 Prompt caching (`caching.py`)

- `resolve_cache_retention(model, requested)`: `"short"` default for all three wire APIs; `"long"` only where `cache_capabilities` allows it, else a validation error at config validation (§4.2.2).
- Anthropic: `cache_control: {"type": "ephemeral"}` (+ `"ttl": "1h"` for long) on the last system block, the last user-message block and the last tool definition (three breakpoints; 04 §1.3 requires the same placement).
- OpenAI Responses: `prompt_cache_key = session_id`, `prompt_cache_retention` when long.
- OpenAI completions: no request field; caching is provider-side and automatic; cached tokens are read from `prompt_tokens_details.cached_tokens`.
- `session_id = f"{thread_id}:{agent_id}"` (+ namespace) per 03 §6.6. The charge rates for `cache_read` and `cache_write` (cost × (1 + margin)) pass caching savings and costs through to the customer.

### 4.14 Media and voice

- `generate_image` needs a hosted image model; not ported (02#4).
- **OWNER DECISION (2026-12-04): voice is charged.** Speech-to-text (`POST /api/voice/transcribe`, voice notes) and text-to-speech (`POST /api/voice/speak`) (11 §12) use the billing config `voice` block: `base_url`, `credential_env`, `stt_model_id`, `tts_model_id`, `tts_voice` (the existing OpenAI-compatible adapters `OpenAISpeechToText` / `OpenAITextToSpeech`, given the base URL and the env-delivered key). No `voice` block → `503 voice_not_configured`.
- Metering, `meter_voice_call(kind, units, attribution) -> context manager`, one HTTP attempt = one `call_id`, `operation_kind = "voice"`, through the same `reserve`/`settle`/`record_usage` (hold, subscription and balance checks included):
  - STT: `units` = audio duration in seconds, measured server-side from the audio container before the call (`audio_duration_seconds(audio, mime_type)`, `mutagen`); unreadable duration → `400 voice_audio_unreadable`, no call. Charge = `ceil(seconds) / 60 × stt_cost_per_minute_usd × (1 + margin)`.
  - TTS: `units` = characters of the text sent (≤ `SPEAK_MAX_CHARS`). Charge = `chars / 1_000_000 × tts_cost_per_million_chars_usd × (1 + margin)`.
  - `margin` = `voice.margin_bps` when set, else the config's `margin_bps`. The amount is known before the call, so reservation = settlement; a provider error or timeout settles at 0 (`cost_source = "provider-rejection"`).
  - The usage record has `provider = "voice"`, `model = stt_model_id | tts_model_id`, token buckets `NULL`, `pricing_snapshot = {config_version, kind, units, cost_rate, margin_bps}`.
- During a hold both endpoints answer `409 billing_hold` (§4.11.3).

### 4.15 Installation API and clients

**OWNER DECISION (2026-12-04), D.7.** Replaces every Stripe endpoint. All amounts are decimal strings in USD.

| Endpoint | Who | Purpose |
|---|---|---|
| `GET /api/billing` | any member | `{subscription: {status, current_period_end, price_usd}, balance: {available_usd, held_usd, hold_reason, hold_since}, model: {display_name}, topups: [{id, price_usd, credit_usd}], payment: {wallet, network}, payments: [{id, kind, option_id, price_usd, credit_usd, tx, status, reason, submitted_at, decided_at}], config_version, last_sync_at}`. `display_name` is the main role's offering; topups and subscription price from the current config; wallet and payments from the last sync. Members other than the owner get `payments: []` and `payment: null`. |
| `POST /api/billing/payments` | installation owner | `{kind: "subscription" \| "balance", option_id?, tx}` → `201 {payment}`; errors per §4.10.4. Allowed during a hold and with an expired subscription. |
| `POST /api/billing/refresh` | any member | runs `billing_sync` on demand (waits ≤ 10 s) and returns the `GET /api/billing` body; `503 billing_site_unavailable` body still includes the last known state. |
| `GET /api/usage` | any member (members: their own rows; owner: all) | `ln_usage_records`, filters `from`, `to`, `agent_id`, `user_id`, `operation_kind`; grouped by day, agent, operation kind; amounts from stored `cost_usd` (the charge) only; `provider_cost_usd` is never returned. Rows with `billing = 'legacy-v1'` are returned with `legacy_estimate_usd` (§5.5) and excluded from charged totals. |
| `GET /api/usage/export.csv` | same | same rows, CSV (cells starting with `= + - @` neutralised) |

There is no checkout, portal or webhook endpoint. All `/providers*`, `/agents/{id}/model*`, `/model-router*`, `/chatgpt*`, `/usage/summary|agents|series|rank` endpoints are deleted (12).

Android (11): the model screen is removed; the **Billing screen** shows subscription status and end date; balance (available and on hold); usage by day / agent / operation from `/api/usage`; the top-up options and the subscription price; wallet address and network; a field to submit the transfer id (`POST /api/billing/payments`); the list of submitted payments with status; pull-to-refresh (`POST /api/billing/refresh`). A hold banner shows the reason with a "Top up" or "Renew" action that opens the Billing screen. The model is shown read-only (`display_name`); there is no model picker. `update_agent` with no fields reports the offering's `display_name` read-only (04#4).

### 4.16 Staff and operator actions

- **In the admin panel** (§4.10.5), audited with the staff email: provider keys, billing config versions, payment verification and rejection, subscription cancellation, balance adjustments with a mandatory reason (delivered to the installation through `billing_sync` like a purchase, applied once by `source = 'adjust:<id>'`). There is no other way to change a balance: no grant, no installation-side adjust.
- **Installation CLI** (`lonora-admin credits`, packaged with the API image, run by staff on the host with `docker exec`), only for holds that the reconciler could not settle:
  - `lonora-admin credits holds [--needs-review]` — lists pending and `needs_review` call entries (call id, run, offering, reserved amount, attempts, created at);
  - `lonora-admin credits settle <entry-id> <usd> --reason <text> --actor <staff email>` — settles one `needs_review` hold at the given charge (≤ the reserved amount), `cost_source = "reconciled-estimate"`, writing `actor` and `reason` on the entry;
  - `lonora-admin credits balance` — prints available, held, hold reason, config version, last sync.
- Margin reporting is a read of `ln_usage_records` (`sum(cost_usd) - sum(provider_cost_usd)` by period, offering and operation kind); no extra table.

## 5. Data and migrations

### 5.1 Installation tables (Postgres, Phase 1 expand migration)

**OWNER DECISION (2026-12-04), D.3.** These five tables replace the earlier set; `ln_credit_lots`, `ln_billing_accounts`, the Stripe `ln_payments`, `pending_checkout`, plans and packs are not created.

```sql
CREATE TABLE ln_credit_accounts (
    id                text        PRIMARY KEY DEFAULT 'customer' CHECK (id = 'customer'),
    balance_micros    bigint      NOT NULL DEFAULT 0,      -- available, net of open holds; < 0 only by
                                                           -- an under-reservation settle or a negative adjustment
    held_micros       bigint      NOT NULL DEFAULT 0 CHECK (held_micros >= 0),
    hold_reason       text        NULL CHECK (hold_reason IN ('balance', 'subscription')),
    hold_since        timestamptz NULL,
    purchases_cursor  text        NULL,                    -- the site's opaque feed cursor
    config_version    integer     NULL,                    -- highest valid billing config stored
    last_sync_at      timestamptz NULL,
    updated_at        timestamptz NOT NULL DEFAULT now(),
    CHECK ((hold_reason IS NULL) = (hold_since IS NULL))
);

CREATE TABLE ln_credit_entries (
    id                      varchar(36) PRIMARY KEY,
    source                  text        NOT NULL UNIQUE
        CHECK (source ~ '^(call|purchase|adjust):[A-Za-z0-9:_-]{1,100}$'),
    amount_micros           bigint      NOT NULL,        -- effect on the available balance:
                                                         -- call: -held then -charge; purchase: +credit; adjust: ±
    pending                 boolean     NOT NULL DEFAULT false,
    call_id                 text        NULL UNIQUE,
    space_id                varchar(36) NULL,            -- attribution; no FKs: spend survives deletion (Rakazo)
    user_id                 varchar(36) NULL,
    agent_id                varchar(36) NULL,
    run_id                  varchar(36) NULL,
    operation_kind          text        NULL,
    offering_id             text        NULL,
    provider                text        NULL,
    model                   text        NULL,
    provider_request_id     text        NULL,
    usage                   jsonb       NULL,            -- pending snapshot / counted tokens
    charge_micros           bigint      NULL,            -- settled charge (call entries)
    provider_cost_micros    bigint      NULL,            -- settled provider cost (margin reporting)
    pricing_version         integer     NULL,            -- billing config version pinned at reservation
    reconciliation_state    text        NULL CHECK (reconciliation_state IN ('pending', 'complete', 'needs_review')),
    reconciliation_attempts integer     NOT NULL DEFAULT 0,
    next_reconcile_at       timestamptz NULL,
    actor                   text        NULL,            -- 'site', staff email (adjustments, CLI settle)
    reason                  text        NULL,            -- adjustment / CLI settle reason
    created_at              timestamptz NOT NULL DEFAULT now(),
    updated_at              timestamptz NOT NULL DEFAULT now(),
    CHECK ((source LIKE 'call:%') = (call_id IS NOT NULL)),
    CHECK (source NOT LIKE 'purchase:%' OR amount_micros > 0),
    CHECK (source NOT LIKE 'adjust:%' OR (amount_micros <> 0 AND reason IS NOT NULL)),
    CHECK (pending = false OR source LIKE 'call:%')
);
CREATE INDEX ln_credit_entries_reconcile ON ln_credit_entries (reconciliation_state, next_reconcile_at)
    WHERE pending;
CREATE INDEX ln_credit_entries_time ON ln_credit_entries (created_at);

-- Non-call entries are append-only; a call entry changes only while pending; nothing is deleted.
CREATE FUNCTION ln_credit_entries_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'ln_credit_entries rows are never deleted';
    END IF;
    IF OLD.source NOT LIKE 'call:%' OR OLD.pending = false
       OR NEW.source <> OLD.source OR NEW.call_id IS DISTINCT FROM OLD.call_id THEN
        RAISE EXCEPTION 'ln_credit_entries row % is final', OLD.id;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER ln_credit_entries_guard BEFORE UPDATE OR DELETE ON ln_credit_entries
    FOR EACH ROW EXECUTE FUNCTION ln_credit_entries_guard();

CREATE TABLE ln_usage_records (
    id                     varchar(36) PRIMARY KEY,
    call_id                text        NOT NULL UNIQUE,
    space_id               varchar(36) NOT NULL,        -- no FKs (Rakazo: usage outlives agents/runs)
    user_id                varchar(36) NULL,
    agent_id               varchar(36) NULL,
    run_id                 varchar(36) NULL,
    parent_run_id          varchar(36) NULL,
    thread_id              varchar(36) NULL,
    offering_id            text        NULL,
    provider               text        NOT NULL,
    model                  text        NOT NULL,
    operation_kind         text        NOT NULL DEFAULT 'answer'
        CHECK (operation_kind IN ('answer','setup','retrieval','subagent','compaction','review','voice')),
    billing                text        NOT NULL DEFAULT 'credits'
        CHECK (billing IN ('credits','legacy-v1','dev-unmetered')),
    input_tokens           integer NULL, output_tokens integer NULL,
    cache_read_tokens      integer NULL, cache_write_tokens integer NULL,
    cache_write_1h_tokens  integer NULL, reasoning_tokens integer NULL, total_tokens integer NULL,
    cost_usd               numeric(18,8) NULL,          -- charge to the customer
    provider_cost_usd      numeric(18,8) NULL,          -- provider cost (company margin reporting)
    currency               text        NOT NULL DEFAULT 'usd',
    cost_source            text        NULL,            -- deployment-tariff | provider-rejection | reconciled-estimate | list-estimate
    pricing_version        integer     NULL,            -- billing config version; NULL for legacy-v1
    pricing_snapshot       jsonb       NULL,
    usage_source           text        NULL,
    provider_request_id    text        NULL,
    created_at             timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ln_usage_records_space_time ON ln_usage_records (space_id, created_at)
    INCLUDE (agent_id, user_id, cost_usd, operation_kind);

CREATE TABLE ln_subscription (
    id                  text        PRIMARY KEY DEFAULT 'customer' CHECK (id = 'customer'),
    status              text        NOT NULL DEFAULT 'unknown'
        CHECK (status IN ('active','expired','cancelled','unknown')),
    current_period_end  timestamptz NULL,
    synced_at           timestamptz NULL,
    wallet              text        NULL,               -- site wallet at last sync (display)
    recent_payments     jsonb       NOT NULL DEFAULT '[]'::jsonb   -- site's last 20 payments (display)
);

CREATE TABLE ln_billing_config (
    version      integer     PRIMARY KEY CHECK (version >= 1),
    config       jsonb       NOT NULL,                  -- validated BillingConfig, never a credential
    received_at  timestamptz NOT NULL DEFAULT now()
);

INSERT INTO ln_credit_accounts (id) VALUES ('customer');
INSERT INTO ln_subscription (id) VALUES ('customer');
```

Notes:
- The account is a singleton per installation (one installation per customer, OD-3). Attribution columns (`space_id`, `user_id`, `agent_id`, `run_id`) keep Rakazo's per-call detail for usage screens; they never select an account.
- `ln_subscription.wallet` and `recent_payments` are a display cache of the site's answer so `GET /api/billing` needs no live call; they are never used for a decision.
- `billing = 'dev-unmetered'` exists only in development databases (§4.2.5).
- `ln_runs` gains `offering_id`, `model_provider`, `model_id`, `thinking_level`, `model_config_version` (listed in 03 §9.1; `model_config_version` = `AgentRunModel.config_version`, 03 §2.4.1); `error_code` gains `billing_hold`, `model_unpriced`, `model_unavailable`, `model_not_configured` (03 §7.15).
- Rakazo's separate immutable `BillingAuditEvent` journal (trigger-written) is carried by the append-only entries, the guard trigger, `actor` and `reason`; the site's `audit` table records every staff action that produced an entry.
- Rakazo's `Payment` model (a bot paying at a website, `schema.prisma:L1784`) is not ported and Lonora has no `ln_payments` table; payments are site rows (§5.2).

### 5.2 Site tables (`cloud/site/schema.sql`, SQLite)

`schema.sql` gets the new definitions; `openDb` (`lonora:cloud/host/server.mjs:L39-L48`) gets the upgrade of §5.4, run **before** `schema.sql` is applied (so the new `payments` indexes never meet the old table).

```sql
CREATE TABLE IF NOT EXISTS payments (
  id TEXT PRIMARY KEY,
  account_id TEXT NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK (kind IN ('subscription', 'balance')),
  option_id TEXT,
  price_usd TEXT NOT NULL,
  credit_micros INTEGER,
  months INTEGER,
  tx TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL DEFAULT 'submitted' CHECK (status IN ('submitted', 'verified', 'rejected')),
  reason TEXT,
  submitted_at TEXT NOT NULL,
  decided_at TEXT,
  decided_by TEXT,
  CHECK ((kind = 'balance' AND option_id IS NOT NULL AND credit_micros > 0 AND months IS NULL)
      OR (kind = 'subscription' AND credit_micros IS NULL AND months = 1)),
  CHECK ((status = 'submitted') = (decided_at IS NULL))
);
CREATE INDEX IF NOT EXISTS payments_account ON payments (account_id, submitted_at);
CREATE INDEX IF NOT EXISTS payments_status ON payments (status, submitted_at);
CREATE INDEX IF NOT EXISTS payments_feed ON payments (account_id, decided_at, id)
  WHERE kind = 'balance' AND status = 'verified';

CREATE TABLE IF NOT EXISTS subscriptions (
  account_id TEXT PRIMARY KEY REFERENCES accounts (id) ON DELETE CASCADE,
  status TEXT NOT NULL CHECK (status IN ('active', 'expired', 'cancelled')),
  current_period_end TEXT,
  updated_at TEXT NOT NULL,
  updated_by TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS balance_adjustments (
  id TEXT PRIMARY KEY,
  account_id TEXT NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
  micros INTEGER NOT NULL CHECK (micros <> 0),
  reason TEXT NOT NULL CHECK (length(reason) BETWEEN 1 AND 500),
  created_by TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS balance_adjustments_feed ON balance_adjustments (account_id, created_at, id);

CREATE TABLE IF NOT EXISTS installation_billing (
  account_id TEXT PRIMARY KEY REFERENCES accounts (id) ON DELETE CASCADE,
  balance_micros INTEGER NOT NULL,
  held_micros INTEGER NOT NULL,
  hold_reason TEXT CHECK (hold_reason IN ('balance', 'subscription')),
  config_version INTEGER NOT NULL,
  reported_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS billing_config_versions (
  version INTEGER PRIMARY KEY CHECK (version >= 1),
  config TEXT NOT NULL,
  created_by TEXT NOT NULL,
  created_at TEXT NOT NULL
);
```

- The current config is also in `settings` (`key = 'billing_config'`), as D.1 requires; `billing_config_versions` is the history.
- Provider keys are rows of the existing `settings` table (`provider_key_<name>`, sealed values, §4.2.4); no new table.
- `ON DELETE CASCADE` keeps today's "delete on request" behaviour: deleting an account removes its billing rows; the audit keeps only the email hash (`decide.js:L50-L54`).

### 5.3 Installation rows

The Phase 1 migration inserts the singleton rows (§5.1). No other row is seeded: no config, no offering, no price, no balance (OD-4). The first successful `billing_sync` fills `ln_billing_config`, `ln_subscription` and any delivered purchases.

### 5.4 Site data migration (`openDb` upgrade, one transaction)

Detected by `SELECT 1 FROM pragma_table_info('payments') WHERE name = 'kind'` returning no row while a `payments` table exists:

```sql
BEGIN;
CREATE TABLE payments_v2 (/* the payments definition of §5.2 */);
INSERT INTO payments_v2 (id, account_id, kind, option_id, price_usd, credit_micros, months, tx,
                         status, reason, submitted_at, decided_at, decided_by)
SELECT lower(hex(randomblob(16))), p.account_id, 'subscription', NULL,
       COALESCE((SELECT value FROM settings WHERE key = 'price'), ''), NULL, 1, p.tx,
       CASE WHEN a.status = 'active' THEN 'verified' ELSE 'submitted' END, NULL, p.submitted_at,
       CASE WHEN a.status = 'active' THEN COALESCE(a.decided_at, p.submitted_at) END,
       CASE WHEN a.status = 'active' THEN COALESCE(a.decided_by, 'migration') END
FROM payments p JOIN accounts a ON a.id = p.account_id;
DROP TABLE payments;
ALTER TABLE payments_v2 RENAME TO payments;
INSERT INTO subscriptions (account_id, status, current_period_end, updated_at, updated_by)
SELECT id, 'active',
       strftime('%Y-%m-%dT%H:%M:%fZ', 'now', '+1 month'),
       strftime('%Y-%m-%dT%H:%M:%fZ', 'now'), 'migration'
FROM accounts WHERE status = 'active'
ON CONFLICT (account_id) DO NOTHING;
INSERT INTO audit (id, at, actor, action, account_id, details)
VALUES (lower(hex(randomblob(16))), strftime('%Y-%m-%dT%H:%M:%fZ', 'now'), 'system', 'billing_migrated', NULL, '{}');
COMMIT;
```

- Existing rows become `kind = 'subscription'`, `status = 'verified'` if the account is active, else `submitted` (D.2); their `price_usd` is the legacy price text the customer saw.
- Every account that is `active` at migration gets an active subscription ending one month after the migration, so no running customer is put on hold by the cut-over; from then on renewal follows §4.10.4. Accounts in other states get no row (their first verified subscription payment creates it).
- Strings are ISO-8601 UTC with milliseconds, the format of `nowIso()` (`core.js:L19-L21`), so string comparison orders them.

### 5.5 Usage migration (Phase 9)

For each `ln_usage` row (owner-scoped `ResourceRow`):
- `space_id` = the space created for the owner (Phase 9 owner→space mapping, 14); `agent_id`, `thread_id` from the row; `user_id` = the owner's user.
- `call_id = f"v1:{row.id}"`, `provider`, `model` from `payload`; `input_tokens` = payload `input_tokens` minus `cached_tokens` where `lonora_core.model_pricing.prompt_tokens` says the provider reports inclusive input, else as is; `cache_read_tokens` = `cached_tokens`; `output_tokens`.
- `cost_usd = NULL` (Lonora never charged these calls); `provider_cost_usd` = `model_pricing.usage_cost(...)` (may be `None`), `cost_source = "list-estimate"`, `pricing_version = NULL`, `pricing_snapshot = {"list_prices_as_of": PRICES_AS_OF}`, `billing = "legacy-v1"`, `operation_kind = "answer"`, `created_at` preserved. `/api/usage` shows `provider_cost_usd` of these rows as `legacy_estimate_usd`.
- **No ledger entry** is created: historic usage was paid with the owner's own keys and is never charged.
- Idempotent (`ON CONFLICT (call_id) DO NOTHING`). Runs before `model_pricing.py` and `ln_usage` are removed.
- `ln_usage` is dropped by a later `# deferred` migration.

### 5.6 Credentials and settings migration (Phase 9)

- **OWNER DECISION (2026-12-04): customers bring no keys.** Provider keys in `ln_secrets` under `PROVIDER_KEY_NAMES`: **deleted** after cut-over (12: "credentials discarded"). Before deletion the migration writes a report listing, per installation, which provider names had keys (**names only, never values**), so staff can tell the customer that their keys are no longer used; the report is written to the migration log and is never sent to the site. These keys belonged to the customer; Lonora v2 never uses them.
- ChatGPT sign-in tokens and workspace-program login state: deleted.
- `ln_settings` keys `agent-model:*`, routing policy, model-router settings: deleted (no copy into `ln_space_settings`).
- No offering is migrated into the installation: offerings arrive from the site's billing config (§4.10.2). Staff paste the company's provider keys and save the first billing config **before** any installation is switched to `LONORA_ENGINE=v2`.

### 5.7 Opening balance

None. Migrated customers start with balance 0 and pay top-ups like everyone else. Staff who want to give a customer a starting amount add a **balance adjustment with a reason** in Account billing (§4.10.4); it is delivered by the next sync.

### 5.8 Order

1. **Site release** (before any installation runs v2 billing code): `site.db` upgrade (§5.4), new tables and indexes (§5.2), the two installation ops, the admin pages, the provider-key settings and delivery, the `customer.sh` allow-list change. Staff paste provider keys (delivered by `customer.sh settings`) and save billing config version 1 (subscription price, top-ups, margin, minimum balance, offerings, voice).
2. **Installation Phase 1** (expand only): create the five tables of §5.1 with their singleton rows.
3. **Installation Phase 5**: code (`models/`, meter, ledger, `billing/`, endpoints) behind `LONORA_ENGINE=v2`; `billing_sync` runs from this release on in every engine mode, so state is ready at cut-over; holds are evaluated only under v2 (§4.10.2).
4. **Phase 9 cut-over** per installation: migrate usage (§5.5) → write the credential report → switch the engine to v2.
5. **Next release** (`# deferred`): drop `ln_usage`; delete provider secrets and settings keys (§5.6); remove `packages/providers`, `packages/llm-usage`, model adapters, model tools and routes (12).

---

## 6. Expected behavior and acceptance tests

Tests live in `packages/agent-runtime/tests/models/` (unit; Postgres for ledger, sync and hold), `apps/api/tests/billing/` (endpoints) and `cloud/site/tests/billing.test.js` (site, Node test runner with the in-memory `openDb`, as the existing `payment.test.js`). The fake provider client and a **site stub** (an in-process HTTP server answering `billing_sync` and `payment_submit` from fixtures; no network) are used throughout. Config fixtures in `tests/fixtures/billing_config/*.json` are shared by the Python and JavaScript validators.

**Configuration**
- C1 A valid config with one offering, stored as version 1, loads; `resolve_run_model` returns it for `main`, `approval`, `computer`.
- C2 Each invalid case (missing default id, duplicate id, `cost.input = 0`, role or fallback naming a missing or disabled offering, unknown key, malformed decimal string, `credential_env` not matching the pattern) fails with the field path on both validators, and the error contains none of the input values (the test injects a recognisable secret string and asserts it is absent from the error, the log and the HTTP body).
- C3 No config stored: the worker starts and runs `billing_sync`; a send answers `503 model_not_configured` and stores nothing; a queued run fails `model_not_configured`; no hold is set and no billing notification is posted.
- C4 No endpoint returns `credential_env` values, `base_url`, cost rates, charge rates or `provider_cost_usd`; `GET /api/billing` returns only `display_name`, subscription price and top-ups from the config.
- C5 The site refuses to save a config naming `LONORA_PROVIDER_KEY_X` when `provider_key_x` is not set (`400 credential_env`); after setting the key, the save succeeds with `version = previous + 1` and an audit row without values.
- C6 `deliveredEnv` includes `LONORA_PROVIDER_KEY_X=<value>` for a set key and `LONORA_PROVIDER_KEY_X=` after clearing; a key with a character outside `[A-Za-z0-9._:-]` is refused at save (`setting_value`); `customer.sh --dry-run settings` merges the line into a scratch `.env`.
- C7 `LONORA_BILLING=dev-unmetered` with `LONORA_ENV=production` → API and worker exit 78.
- C8 An invalid config version from the site is not stored; the installation keeps the previous version and reports it; the log line names the version and path once per hour.

**Resolution and fallback**
- R1 A run resumed after pause keeps its `offering_id` even if `default_offering_id` changed.
- R2 A pinned offering removed or disabled in a newer version → default offering, thinking blocks stripped.
- R3 Provider 503 on primary with a fallback offering configured → next HTTP attempt goes to the fallback, using the fallback's `credential_env` (assert header), and is reserved and settled at the **fallback's** charge rates.
- R4 Provider 503 with no fallback → retries after 2 s, 8 s, 20 s (clock fake), then `model_unavailable`.
- R5 401 on primary → switch to fallback; operator log `model_operator_key_problem`; no key in logs. Unset `credential_env` → same path, no HTTP request, no reservation for that attempt.
- R6 Fallback skipped when the prompt exceeds 90% of its window minus 256 tokens, when images are present and it takes none, when reasoning is required and it has none.
- R7 `BillingHold` raised by the meter → no retry, no fallback; run fails `billing_hold`.
- R8 400 "invalid request" → no fallback, no retry.

**Pricing**
- P1 Margin math: cost input 3, output 15, cache read 0.3, cache write 3.75 USD/1M, `margin_bps = 3000` → charge rates 3.9, 19.5, 0.39, 4.875; 1 000 input + 500 output tokens → charge 0.0039 + 0.00975 = 0.01365 USD = 13 650 micros, provider cost 10 500 micros; an offering `margin_bps = 0` override charges the cost exactly.
- P2 `maximum_model_call_cost` with long cache retention uses `2 × cache_write` (charge rate) when it is the highest input rate.
- P3 Unbounded output with `output > 0` → `None` → `ModelUnpriced`.
- P4 `price_usage` does not add reasoning tokens on top of output; a `None` bucket counts as 0 unless all are `None`.
- P5 **Config version change mid-run uses the pinned version:** reserve under version 3; the site delivers version 4 with doubled cost rates before the provider answers; the call settles at version 3 rates and both the entry and the usage record carry `pricing_version = 3`; the next HTTP attempt of the same run reserves at version 4.
- P6 Version 4 changes the `model_id` of the run's offering: further attempts of the running run are priced and pinned at the run model's own version; the next run resolves the new model.
- P7 **Disabled offering refused:** version 5 sets the run's offering `enabled = false` → the next reservation raises `ModelUnpriced`, the run fails `model_unpriced`, no HTTP request is sent.

**Usage normalization**
- U1 Anthropic frame without `cache_creation_input_tokens` → `cache_write_tokens is None`; with `0` → `0`.
- U2 OpenAI frame `prompt_tokens=1000, cached=600` → `input_tokens=400, cache_read_tokens=600`.
- U3 Request refused before being served → zeros, `cost_source="provider-rejection"`, hold released fully.
- U4 Duplicate `after_call` for the same `call_id` inserts one row and settles once.

**Ledger**
- L1 Reserve then settle lower: available balance decreases by the actual charge; `held_micros` returns to 0.
- L2 Settle higher than held: extra taken; balance may go negative; the hold is set (`balance`).
- L3 Reserve with insufficient balance → `BillingHold("balance")`; no entry; balance unchanged; hold set with one notification.
- L4 Concurrent reservations (20 tasks) never drive the available balance below zero at reserve time (row lock + conditional check).
- L5 **No expiry:** a balance credited by a purchase dated two years ago (clock fake) is unchanged after every worker job has run; there is no expiry job, no `expiry:` entry and no lot table.
- L6 `settle(None)` keeps the hold pending; the reconciler re-prices the snapshot at the entry's `pricing_version`; after 5 failed attempts with counted tokens available, settles as `reconciled-estimate` (full rate when `if_stopped`); with nothing available, `needs_review` after 6 attempts; backoff values 60, 120, 240, 480, 960 s (`30·2^n` capped at 3600).
- L7 Same `call_id` reserved twice with different `run_id` → `LedgerAttributionMismatch`.
- L8 A run stopped by the user mid-output settles at counted tokens with `if_stopped=true`; no hold remains pending.
- L9 Every HTTP attempt of a run (two retries + one fallback + one length recovery) has its own `call:` entry and usage record; the sum of usage `cost_usd` equals the balance decrease.
- L10 The guard trigger refuses `UPDATE` of a `purchase:`/`adjust:` entry and of a settled `call:` entry, and every `DELETE`.
- L11 **Charge for review:** an approval checker call (05) reserves and settles against the balance with `operation_kind = "review"`; with the installation on hold the checker call is refused like any other.
- L12 Compaction and setup calls are charged (`operation_kind` `compaction`, `setup`).

**Purchases, adjustments and sync**
- S1 **Idempotent purchase delivery:** the site stub returns the same purchase on two pages and again on the next sync (cursor not advanced, simulating a crash after apply); the balance rises exactly once and one `purchase:<id>` entry exists.
- S2 **Duplicate sync:** two `billing_sync` calls run concurrently against the same stub response; one applies, the other waits on the advisory lock and applies nothing; balance and entry count match a single sync.
- S3 A staff adjustment (+5 USD, reason) and a negative adjustment (−2 USD) are applied once each with `actor` = staff email and the reason; a negative adjustment below the minimum sets the `balance` hold.
- S4 Site unreachable (stub down) for 3 intervals: state unchanged, runs continue while the subscription end is in the future; when the end passes, the minute check sets the `subscription` hold without any sync.
- S5 The sync stores a new config version, emits `NOTIFY billing_config`, and the API process serves the new `display_name` within 30 s even when the notification is dropped.
- S6 `POST /api/billing/payments` by a member → `403 billing_owner_only`; by the owner with a malformed tx → `400 tx` without calling the site; with a used tx → site `409 tx_used` passed through; success → `201`, an on-demand sync runs, the payment appears with `status = "submitted"`, the balance is unchanged until staff verify.
- S7 Site: `payment_submit` snapshots `price_usd` and `credit_micros` of the option; a later config change does not alter the submitted payment; staff verify → the purchase appears in the next `billing_sync` feed with `credit_micros` of the snapshot.
- S8 Site: feed paging with 450 items returns 200, 200, 50 with `more` true, true, false; items ordered by `(at, id)`; repeated call with the last cursor returns nothing.
- S9 Site: `billing_sync` from a suspended account → `401`; from another installation's key → `401`; unknown op key → `400`.
- S10 Site migration (§5.4) on a fixture `site.db` with one active and one approved account: two `subscription` payments (`verified`, `submitted`), one `subscriptions` row ending one month later, `schema.sql` applies cleanly afterwards, and a second start changes nothing.

**Subscription**
- B1 **Renewal does not touch the balance:** a verified subscription payment extends `current_period_end` by one calendar month from `max(now, end)` (Jan 31 → Feb 28/29); after the sync `ln_subscription` shows the new end; `balance_micros`, `held_micros` and the entry count are unchanged.
- B2 **Expiry and cancel do not touch the balance:** the period ends (clock fake) → `subscription` hold, balance unchanged; staff cancel → `status = cancelled`, end = now, hold set at the next sync, balance unchanged; no entry is written in either case.
- B3 **Top-up while expired:** with the subscription expired and the `subscription` hold set, the owner submits a balance payment, staff verify it, the next sync credits the balance; the hold stays `subscription` (no resume) until a subscription payment is verified, then the hold clears and resume runs.
- B4 Renewed while the balance is at the minimum → the hold switches from `subscription` to `balance` with one `billing.hold.balance` notification.

**Hold and resume**
- H1 **Hold set:** a settlement leaves the balance at the minimum → `hold_reason = 'balance'`, `hold_since` set, queued runs cancelled `billing_hold`, one notification and one push of kind `billing`, no `run_failed` push.
- H2 While on hold: a user message is stored (202, `run_id: null`), one `billing_notice` system message is written, no model call is made (fake client asserts zero calls); a routine occurrence is skipped with `skipped: billing_hold` and `next_run_at` advances; a watch fire is suppressed and the watch is not consumed; Deny on an approval card is applied.
- H3 **Refused Allow during hold:** Allow on a pending approval card → `409 billing_hold`; the tool does not execute; the card stays pending and expires at its normal time.
- H4 A running run whose next reservation meets the hold fails `billing_hold`; its earlier tool results, messages and effect ledger rows remain; a pending financial effect is reconciled, never resent (P-3).
- H5 Always-allowed operations (data export, broker disconnect, trading limits, owner manual close, denying, viewing pages, billing screens, payment submission) succeed during the hold without any reservation.
- H6 **Hold clear:** a sync that applies a purchase leaving subscription active and balance above the minimum clears the hold in the same transaction and enqueues `resume_after_hold`; a sync without new money, adjustments or config does not clear a `balance` hold even when settlements raised the balance above the minimum.
- H7 **Resume job idempotent:** the job enqueued twice with the same `hold_since` runs once; a second execution returns without effect; routines' next occurrences are computed from now (a daily routine missed twice during the hold runs zero catch-up occurrences); watches are re-evaluated; one `billing.resumed` notification is posted; runs cancelled by the hold stay cancelled.
- H8 Under `LONORA_ENGINE=v1` the sync stores state but sets no hold and posts nothing.

**Voice**
- V1 **Charge for voice:** a 61-second voice note reserves and settles `ceil(61)/60 × stt_cost × (1 + margin)`; a 1 000-character TTS request settles `1000/1e6 × tts_cost × (1 + margin)`; both records have `operation_kind = "voice"`; a provider error settles 0.
- V2 Voice endpoints during a hold → `409 billing_hold`; without a `voice` block → `503 voice_not_configured`; unreadable audio → `400 voice_audio_unreadable` and no reservation.

**Removal**
- D1 No module under `lonora_agent` imports `lonora_providers`, `lonora_llm_usage`, `lonora_core.model_pricing` (import-linter contract) after Phase 9; no module imports `stripe`.
- D2 The tool registry contains no `model_request`, `model_list`, `consult_model`.
- D3 Migration §5.5 on a fixture DB: every `ln_usage` row has one `ln_usage_records` row with `billing="legacy-v1"` and `cost_usd IS NULL`; `ln_credit_entries` is empty.
- D4 The credential report lists provider key names per installation and contains no key value; afterwards `ln_secrets` holds no `PROVIDER_KEY_NAMES` entry.
- D5 No table `ln_credit_lots`, `ln_billing_accounts` or `ln_payments` exists after the migrations; no endpoint `/api/billing/checkout`, `/portal` or `/webhook` is routed.

---

## 7. Unresolved

Only upstream details not verified in source remain; each default is approved and is implemented. Ids are stable; answered ids are not reused.

| Id | Question | Default |
|---|---|---|
| 07#11 | Do credit errors bypass backups in every Rakazo path (inferred)? | Lonora: always — account errors (`BillingHold`, `ModelUnpriced`, `ModelNotConfigured`) never retry and never switch (03 §3.4). |
| 07#12 | Exact `fallbackIncompatibility` window formula (margin and headroom combined how). | `tokens ≤ window × 0.9 − 256`. |
| 07#15 | Exact overload/exhaustion/per-minute regexes. | Copy verbatim from `model-errors.ts:L120-L189` when porting. |
