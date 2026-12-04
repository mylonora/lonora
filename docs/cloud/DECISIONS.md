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
| D7 | Signing in with a website password | **One signup for Lonora Cloud.** For an email and password account, `customer.sh create` hands the salted website hash to the new installation. The installation checks it itself and replaces it with its own hash at first sign-in. Google and Telegram follow D50. The owner's installation created by hand still uses its one-time setup link. | The owner rejected signing up twice. Staff never receive the password. The website keeps its salted password hash, and each installation verifies its own sign-ins. | — | Confirmed (2026-11-27) |
| D46 | How customers sign up | **Website registration, staff approval, then activation.** The account starts pending. Staff approve and activate a dedicated installation from the admin panel (D48), or reject or suspend the account. The site records each decision. Signup and sign-in choices are in D50. Activation follows the first verified subscription payment (D57). | Owner: «يسجل طبيعي لكن الموافقة والتفعيل من لوحة الادمن». | — | Confirmed (2026-11-25) |
| D48 | Where Lonora Cloud runs | **One Hostinger KVM 4 server** (4 vCPU, 16 GB, 200 GB NVMe) holds the site, admin panel, build and installations. Caddy, search and PostgreSQL are shared. Each customer has their own API, gateway, database and database role, encryption key, and workspace and browser on demand. A release builds once for the host. Measure memory against the initial estimate of six to eight customers before upgrading the host. | Owner: «عند تحديث lonora و تفعيل مستخدم لا تاخذ اكثر من دقيقه», «سيرفر واحد بدل ان يكون اكثر من مكان مثل كلودفلير», «KVM 4 الا تكفي لي 8 عملاء», «نعم موافق». | — | Confirmed (2026-11-26) |
| D50 | How the app finds and signs in to the owner's installation | **The app carries Lonora Cloud's address** (a build setting of the server's release script). The owner signs in with email and password, Google or Telegram; the site's `/api/app/locate` answers the account's state and, once active, its installation's address, only after that proof. The installation checks the proof itself (Google's keys and the configured client id; Telegram's Ed25519 key and the sign-in bot's public id), with a one-time commitment only the app knows, so nothing the site sees signs in. Accounts are made on the website with any of the three ways. | Owner: «واجهة البداية لاداعي لي ادخال عنوان السيرفر … نضيف تسجيل بستخدام جوجل و تلجرام» (VISION Amendment 8). | — | Confirmed (2026-11-29) |
| D39 | Payments | **The website handles payments.** Payments are USDT (TRC-20) transfers verified by staff (D57, D58). The app's billing screen may submit a transfer id through the customer's installation; nothing is charged by a card or a processor. | Owner decisions of 2026-11-22 and 2026-11-27 (USDT), amended 2026-12-04. | — | Confirmed (2026-11-22), amended (2026-12-04) |
| D49 | Mobile-only product | **The Python backend plus the Android app (Flutter, `apps/android`).** The agent's chart captures use KLineChart (Apache-2.0, `apps/chart-renderer`, served at `/charts/render`; `chart_snapshot` renderer `visual`). | The owner chose the backend and Android app and an open-source chart library. | — | Confirmed (2026-11-28) |

## Broker connections (owner decision of 2026-11-22)

Rows D27, D28, D30 and D31 copied [in D28 replace "A plan cannot limit or bill" with "The subscription cannot limit or bill"; in D30 replace "In Lonora's Secret card, as today" with "In Lonora's secret request in chat"].

## Rejections in force

| ID | Decision | Recommendation | Why | Blocks | Status |
|---|---|---|---|---|---|
| D33 | Crypto as a first-class venue | — | Owner: «لا داعي للكريبتو نهائياً … على MT5 فقط». Lonora Cloud trades MT5 through MetaApi only, on any symbol the customer's broker offers (VISION Amendment 2). The crypto adapter spec was removed. | — | Rejected (2026-11-22) |
| D42 | A terminal client for the owner (nanobot style) | — | Owner: «CLI للوكيل وليس المستخدم». The spec was removed. | — | Rejected (2026-11-22) |

## Integrations

| ID | Decision | Recommendation | Why | Blocks | Status |
|---|---|---|---|---|---|
| D45 | Signing in to remote MCP servers by OAuth | **Support OAuth for owner-trusted remote MCP servers.** Discovery, client registration, PKCE with `resource`, issuer checks, an Android sign-in card, and encrypted tokens with refresh. The existing MCP client has OAuth helpers. The sign-in flow is specified in [docs/proposals/mcp-oauth.md](../archive/proposals/mcp-oauth.md). | Owner: «يلزم MCP OAuth». This decision concerns Lonora connecting to a remote server. | PT-7 | Confirmed (2026-11-22) |

## Overridden

| ID | Was | Now |
|---|---|---|
| D6, D41 | Customers bring their own model access; the company sells none | D55, D56 |
| D43 | The agents' workspace `lonora` CLI | the agent computer (`docs/ARCHITECTURE.md`) |
| D51 | Telegram channels as signals | removed |
| D52, D53, D54 | Provider programs, subscription sign-ins, OpenBot provider settings | D55 |

## Company and legal (owner + counsel; never settled by an implementer)

Rows D19, D20, D21, D23, D24 and D32 copied [none].
