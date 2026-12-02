# Lonora Cloud — owner decisions

This register holds current owner decisions, rejections still in force, and open company and legal decisions.
Confirmed decisions can describe work that is still in the [work plan](../plans/lonora-plan.md). IDs are stable.
Git history holds withdrawn, deferred and replaced rows.

## Product and architecture

| ID | Decision | Recommendation | Why | Blocks | Status |
|---|---|---|---|---|---|
| D6 | Model access | **The customer's own keys, own subscriptions or OpenCode's free models.** D52 and D53 record the approved subscription and free-model paths. | The customer controls provider access. The earlier owner decisions "D4" and "Q22" recorded in docs/usage-dashboard.md forbid spend caps and budgets. | — | Changed (2026-11-30): all five options in D53 are approved on Cloud. |
| D7 | Signing in with a website password | **One signup for Lonora Cloud.** For an email and password account, `customer.sh create` hands the salted website hash to the new installation. The installation checks it itself and replaces it with its own hash at first sign-in. Google and Telegram follow D50. The owner's installation created by hand still uses its one-time setup link. | The owner rejected signing up twice. Staff never receive the password. The website keeps its salted password hash, and each installation verifies its own sign-ins. | — | Confirmed (2026-11-27) |
| D52 | A provider's own program inside the owner's workspace | **Lonora owns the run and its tools.** Claude Code, Google's official CLI, Grok Build and OpenCode can reason for it inside the owner's workspace. Sign-in goes through the provider's page and credentials stay in the workspace. Orders use the execution door. Usage limits are shown in the status line and an attention item, with backup and return handled under D54. | Owner's decision in VISION Amendment 9. | Phase 5 of the Lonora work plan | Confirmed (2026-11-30) |
| D53 | Subscription and free-model options on Lonora Cloud | **Offer all five together.** Sign in with ChatGPT on Cloud, use the official programs for Claude, Gemini and Grok, and offer OpenCode's free models or own plans. Each option ships enabled. | The owner treats provider approval as given and accepts the risk to their subscription account (VISION Amendment 10). | Phase 5 of the Lonora work plan | Confirmed (2026-11-30) |
| D54 | How providers and models are connected and chosen | **Follow OpenBot's provider and agent settings design in Lonora.** Each provider can have named accounts. Each agent can choose an account, model, supported reasoning level and provider options, with automatic or ordered backups. Read each subscription program's models for the connected plan from the program. API-key providers use Lonora's fixed catalog and ChatGPT keeps its direct sign-in transport. | Owner's decision in VISION Amendment 12. | Phase 5 of the Lonora work plan | Confirmed (2026-12-01) |

## Broker connections (owner decision of 2026-11-22)

| ID | Decision | Recommendation | Why | Blocks | Status |
|---|---|---|---|---|---|
| D27 | Who provides MetaApi | **The company's MetaApi account.** The customer enters only account number, server and password. The operator pays MetaApi for every connected account (D28). | Owner: «لا يحتاج المستخدم غير رقم الحساب والخادم وكلمة المرور، وليس توكن … يتم محاسبتنا نحن». VISION Amendment 3 item 10 and Amendment 11. | — | Confirmed (2026-11-22) |
| D28 | Number and cost of trading connections | **Unlimited MetaTrader accounts per customer.** A plan cannot limit or bill the number of broker connections. The operator pays MetaApi for every connected account. | Owner: «كم حساب تداول غير محدود» (VISION Amendment 11). | — | Confirmed (2026-12-01) |
| D30 | Where the password is typed | **In Lonora's Secret card, as today**; it passes once through the provisioning service to MetaApi in memory. Alternative: MetaApi's own configuration link (the customer types the password on a MetaApi page; it never touches our servers) but the customer leaves Lonora. | Keeps the journey inside chat (VISION §9.2); honest disclosure of the single pass. | P1-T12 | Confirmed (2026-11-29) |
| D31 | Narrowed-token lifetime | **14 days, renewed every 3 days, or the longest MetaApi allows if it is shorter.** The installation publishes a broker health warning when renewal fails close to expiry. | The token is narrowed to the installation's own accounts. Short expiry limits exposure and renewal avoids interruption. | — | Confirmed (2026-11-29) |

## Open agent (owner requirement of 2026-11-22)

| ID | Decision | Recommendation | Why | Blocks | Status |
|---|---|---|---|---|---|
| D33 | Crypto as a first-class venue | — | Owner: «لا داعي للكريبتو نهائياً … على MT5 فقط». Lonora Cloud trades MT5 through MetaApi only, on any symbol the customer's broker offers (VISION Amendment 2). The crypto adapter spec was removed. | — | Rejected (2026-11-22) |

## Customer app (owner direction of 2026-11-22)

| ID | Decision | Recommendation | Why | Blocks | Status |
|---|---|---|---|---|---|
| D39 | Payments in Android | **The operator's website handles account payments.** Nothing is sold in Lonora's app. | VISION Amendment 3 items 5 and 13 and Amendment 8 item 3. | — | Confirmed (2026-11-22) |
| D49 | Mobile-only product | **The Python backend plus the Android app (Flutter, `apps/android`).** The agent's chart captures use KLineChart (Apache-2.0, `apps/chart-renderer`, served at `/charts/render`; `chart_snapshot` renderer `visual`). | The owner chose the backend and Android app and an open-source chart library. | — | Confirmed (2026-11-28) |

## Agent and product (owner, 2026-11-22)

| ID | Decision | Recommendation | Why | Blocks | Status |
|---|---|---|---|---|---|
| D41 | Who pays for model usage | **The customer uses their own provider account or OpenCode's free models (D6).** The company sells no model access and pays for none. Help-centre guides explain how to connect supported providers. | Owner: «المستخدم هو من يضع حساب المزود الخاص به». | — | Changed (2026-11-30): includes the approved options in D53. |
| D42 | A terminal client for the owner (nanobot style) | — | Owner: «CLI للوكيل وليس المستخدم». The spec was removed. | — | Rejected (2026-11-22) |
| D43 | The agents' workspace CLI | **The agent's `lonora` command runs under its own token.** It reads the agent's market and account data, posts messages to the owner and wakes agents. The workspace cannot reach MetaApi or its token directly. Order commands specified in VISION §7.3 still require the execution door. | Owner: the CLI is for the agent, and tools run under the agent's identity (D42, VISION §7). | — | Confirmed in VISION §7.3 |
| D45 | Signing in to remote MCP servers by OAuth | **Support OAuth for owner-trusted remote MCP servers.** Discovery, client registration, PKCE with `resource`, issuer checks, an Android sign-in card, and encrypted tokens with refresh. The existing MCP client has OAuth helpers. The sign-in flow is specified in [docs/proposals/mcp-oauth.md](../proposals/mcp-oauth.md). | Owner: «يلزم MCP OAuth». This decision concerns Lonora connecting to a remote server. | PT-7 | Confirmed (2026-11-22) |

## Signup (owner decision of 2026-11-25)

| ID | Decision | Recommendation | Why | Blocks | Status |
|---|---|---|---|---|---|
| D46 | How customers sign up | **Website registration, staff approval, then activation.** The account starts pending. Staff approve and activate a dedicated installation from the admin panel (D48), or reject or suspend the account. The site records each decision. Signup and sign-in choices are in D50. | Owner: «يسجل طبيعي لكن الموافقة والتفعيل من لوحة الادمن». | — | Confirmed (2026-11-25) |
| D48 | Where Lonora Cloud runs | **One Hostinger KVM 4 server** (4 vCPU, 16 GB, 200 GB NVMe) holds the site, admin panel, build and installations. Caddy, search and PostgreSQL are shared. Each customer has their own API, gateway, database and database role, encryption key, and workspace and browser on demand. A release builds once for the host. Measure memory against the initial estimate of six to eight customers before upgrading the host. | Owner: «عند تحديث lonora و تفعيل مستخدم لا تاخذ اكثر من دقيقه», «سيرفر واحد بدل ان يكون اكثر من مكان مثل كلودفلير», «KVM 4 الا تكفي لي 8 عملاء», «نعم موافق». | — | Confirmed (2026-11-26) |
| D50 | How the app finds and signs in to the owner's installation | **The app carries Lonora Cloud's address** (a build setting of the server's release script). The owner signs in with email and password, Google or Telegram; the site's `/api/app/locate` answers the account's state and, once active, its installation's address, only after that proof. The installation checks the proof itself (Google's keys and the configured client id; Telegram's Ed25519 key and the sign-in bot's public id), with a one-time commitment only the app knows, so nothing the site sees signs in. Accounts are made on the website with any of the three ways. | Owner: «واجهة البداية لاداعي لي ادخال عنوان السيرفر … نضيف تسجيل بستخدام جوجل و تلجرام» (VISION Amendment 8). | — | Confirmed (2026-11-29) |
| D51 | Telegram channels as signals | **The owner links their own Telegram account in fixed screens of the app** (Telethon, a narrow read-only client); the session is one encrypted secret of the installation. Agents read the chosen channels, and a watch of kind `telegram_channel` wakes its agent on each new post, carried as untrusted outside content; trades still go only through the execution door under the agent's mode. The operator supplies the Telegram API id and hash in the admin panel. | Owner: «يمكن للمستخدم ان يربط حسابه telegram … يراقب و ينفذ توصيات من قنوات تلجرام» (VISION Amendment 6). | — | Confirmed (2026-11-29) |

## Company and legal (owner + counsel; never settled by Claude Code)

| ID | Decision | Notes | Blocks | Status |
|---|---|---|---|---|
| D19 | Company jurisdiction | Drives payment provider, tax, licensing and contracts. | P0 | Proposed |
| D20 | Regulatory position | Counsel confirms the positioning "software the customer runs on their own accounts; we host it; our systems never place orders" in each target market, and whether any licence (investment advice, portfolio management, signal provider) applies. Since D27 the company also holds the MetaApi key behind every customer connection: counsel assesses that specifically. | Launch (P8) | Proposed |
| D21 | Target markets and geo-blocking | Counsel lists countries to serve and to block (including sanctions). | P4-T2 | Proposed |
| D23 | Unlicensed assets | `nvstly/icons` states no licence (THIRD_PARTY_NOTICES.md). Get permission or replace before commercial launch. SearXNG (AGPL-3.0) stays unmodified from upstream. | Launch (P8) | Proposed |
| D24 | Data retention | The owner and counsel set retention for account records, suspended and deleted installations, and backups. The current host keeps seven nightly local backups. | Privacy and launch policy | Proposed |
| D32 | MetaApi commercial agreement | No public partner or resale terms were found. Get a **written agreement** from MetaApi that allows serving the company's customers from the company's account, with volume pricing, a DPA and sub-processor terms. Counsel also assesses what holding one key that reaches every customer's trading connection means for licensing (D20). | Launch (P8); start in P0-T9 | Proposed |
