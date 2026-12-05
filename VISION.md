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
