# 01 — RAKAZO ARCHITECTURE

**Scope.** This is a description of Rakazo as it exists at the pinned commit. It is the reference behavior that Lonora reproduces. It prescribes nothing for Lonora: decisions are in `00`, target names and tables in `02`, and the port of each subsystem in `03`–`11`. Rakazo's own names (bot, Space, `message_bot`, `update_bot` …) are used throughout. Lonora names (02 §6) appear only in "Lonora doc" pointers.

**Depends on:** 00, 02.

**Pinned commits:** Rakazo `a66c7260ea706b1342096a2a7c30850c1cdcad68` (2026-12-04), Lonora `daee88175241ae10913f83d3a55612e4241145ee`. Harness dependency: npm `@earendil-works/pi-agent-core` and `@earendil-works/pi-ai` `1.7.0`.

**Conventions.** A reference `rakazo:<path>:L<a>-L<b>` points into the pinned commit. Statements were checked in the source unless they carry **[I]** (inferred from names or code shape) or are listed in §7 as `UNRESOLVED(01#n)`. "Pi" means the `@earendil-works/pi-*` packages.

---

## 1. Repository layout and technology stack

### 1.1 Monorepo

- pnpm workspace (`pnpm@12.18.0`) whose members are `apps/*`, `packages/*`, `infra/sandboxes/protected-browser`, `infra/sandboxes/supervisor` and `infra/updater` (`rakazo:pnpm-workspace.yaml:L1-L6`).
- Turborepo for builds and checks (`rakazo:turbo.json`, `rakazo:package.json` scripts `build`, `check`). Node `^24.15.0 || >=26.0.0`. TypeScript, Biome lint, Vitest.
- License Apache-2.0 (`rakazo:LICENSE`, `rakazo:NOTICE`).

### 1.2 Apps

| App | Package | Stack | What it owns |
|---|---|---|---|
| `apps/api` | `@rakazo/api` | Hono, `@hono/node-server`, `@orpc/server` | HTTP and oRPC surface (`routes/`, `threads/` send/stop/retry/answer, `billing`, `messaging` inbound, `webhooks`, `voice`, `calls`, `auth`). It also **hosts the run runtime**: `createRunRuntime` (`rakazo:apps/api/src/app.ts:L542`), the run reconciler (`L597`) and run drain on shutdown (`L300`). |
| `apps/worker` | `@rakazo/worker` | Node; Graphile Worker through adapters | A second run host (`createRunRuntime`, `rakazo:apps/worker/src/index.ts:L221`), the Graphile job worker for scheduled, maintenance and keyed backup jobs (`createReservedGraphileJobWorkerHost`, `L274`), the reconciler (`L279`). `AGENT_RUNTIME=scripted` swaps in the scripted runtime (`L125`). |
| `apps/web` | `@rakazo/web` | React, Vite, `@orpc/client`, TanStack Query | Web client; also loaded by Electron. |
| `apps/desktop` | `@rakazo/desktop` | Electron | Hosts the web UI. Also backs the `desktop` sandbox kind (the user's own machine). |
| `apps/mobile` | `@rakazo/mobile` | Expo SDK 58, `expo-router`, `expo-notifications`, `expo-speech`, `expo-speech-recognition` | Native client (iOS, Android). |
| `apps/cli` | `@rakazo/cli` | Node | "Hand work to your Rakazo bots from a terminal or script." |
| `apps/exact` | `@rakazo/exact` | Expo Exact (Rust engine) | Alpha client. Changed only when required (`rakazo:AGENTS.md:L8`). |
| `apps/www` | `@rakazo/www` | Astro | Marketing site. |

### 1.3 Packages

| Package | Owns |
|---|---|
| `adapter-kit` | Provider-neutral interfaces and types: `AgentRuntime`, `SandboxProvider`, `MessagingSurface`, `ConnectorTool`, `AgentRuntimeEvent`, `AgentRunRequest`, model error classes, background job types (`rakazo:packages/adapter-kit/src/interfaces.ts`, `types.ts`, `model-errors.ts`). |
| `adapters` | Every implementation. `runtime/` (Pi wrapper, context, thinking signatures), `runs/` (`assembly`, `turn`, `tools`, `lifecycle`, `wakeups`, `executor`), `approvals/`, `tools/` (`*.tool-definition.ts`), `mcp/`, `secrets/`, `computers/`, `providers/<family>/<id>/`, `models/`, `model-credits/`, `routines/`, `messaging/`, `notifications/`, `voice/`, `web/`, `tasks/`. Depends on `pi-agent-core`, `pi-ai`, `graphile-worker`. |
| `auth` | better-auth (with Expo plugin); lifecycle email keys (`rakazo:packages/auth/src/email-copy/email-keys.ts`). |
| `chat-ui` | Shared message rendering (Markdown for native and web, mermaid). |
| `contracts` | oRPC contracts and zod schemas: ids and run statuses (`ids.ts`), run triggers (`runs/runs.ts`), message blocks and product events (`threads/`), experiments. |
| `core` | Pure domain logic: run state (`runs/run-state.ts`), approval policy (`runs/action-approval.ts`), stuck work, bot messages, routine schedule math, product catalogs, `node/` helpers (effect keys, memory limit, sandbox command limits). |
| `db` | Prisma schema (`prisma/schema.prisma`) and all transactional SQL: thread events, asks, steering, run leases and checkpoints, lease signals, billing and credits, bot instructions. |
| `memory` | `MarkdownMemoryStore` (`rakazo:packages/memory/src/index.ts:L19-L170`). |
| `i18n`, `logging`, `page-kit`, `testkit`, `ui-tokens`, `ui-web` | Locale, logging, Pages mini-apps, offline test harness/evals/model emulator, design tokens, web UI kit. |

`infra/`: `sandboxes/computer` (Docker image: Xvfb + Chromium desktop, token-authenticated `control.py` on port 7070, `page_secrets.py`), `sandboxes/supervisor` (Hono service owning dockerode, port `SUPERVISOR_PORT ?? 7091`, `rakazo:infra/sandboxes/supervisor/src/index.ts:L29`), `sandboxes/protected-browser`, `sandboxes/desktop`, deploy targets (`compose`, `railway`, `render`, `systemd`, `cloud-init`, `preview`), `updater`.

### 1.4 Stack summary

| Concern | Technology | Where |
|---|---|---|
| Database | Postgres via Prisma (`@prisma/client`, `@prisma/adapter-pg`) | `packages/db` |
| Realtime | Postgres `LISTEN/NOTIFY` with content-free payloads | `rakazo:packages/db/src/threads/event-stream.ts:L17-L40` |
| RPC | oRPC contracts; server-sent events for subscriptions | `packages/contracts`, `apps/api/src/routes` |
| HTTP | Hono | `apps/api`, supervisor |
| Durable jobs | Graphile Worker, **only** for scheduled, maintenance and keyed backup jobs; never the normal start of a run | `rakazo:packages/adapters/src/runs/wakeups/wakeup.ts:L58-L227` |
| Agent loop | Pi `Agent` (`pi-agent-core` 1.7.0), model I/O `pi-ai` 1.7.0 | `packages/adapters/src/runtime/pi/` |
| Mobile | Expo (React Native), Expo push | `apps/mobile` |
| Secrets | AES-256-GCM, scrypt-derived key, AAD = row id | `rakazo:packages/adapters/src/secrets/secrets.ts:L80-L192` |
| Sandboxes | 18 provider kinds; Docker via supervisor | `rakazo:packages/adapters/src/computers/computer-providers.ts:L25-L44` |

### 1.5 Process topology

```
 clients: web / Electron / Expo mobile / CLI / Exact          messaging apps, webhooks, email
        │  oRPC POST /rpc/*  +  SSE threads.subscribe                │ inbound HTTP
        ▼                                                            ▼
 ┌──────────────────────── apps/api (N processes) ─────────────────────────┐
 │ Hono + oRPC · write rows in a tx · after commit: NOTIFY + wakeRun       │
 │ RunStarter (in-process) · RunWorkerHost scan · reconciler (leader)      │
 └───────────────┬──────────────────────────────────────────┬──────────────┘
                 │ Postgres rows + LISTEN/NOTIFY topics      │
 ┌───────────────▼──────────────────────────────┐            │
 │ Postgres: rows + NOTIFY topics                │◄───────────┤
 │ thread:<id>  space-changes:<spaceId>          │            │
 │ runs:ready  run-lease:<runId>                 │            │
 │ computer-lease:<id>  graphile job tables      │            │
 └───────────────▲──────────────────────────────┘            │
 ┌───────────────┴──────────── apps/worker (N processes) ────▼──────────────┐
 │ RunStarter / RunWorkerHost · Graphile Worker (routines, sweeps, backups)  │
 │ reconciler (leader via advisory lock)                                     │
 └──────┬──────────────────┬───────────────────────┬────────────────────────┘
        │ pi-ai             │ SandboxProvider        │ connectors
        ▼                   ▼                        ▼
  model providers    supervisor :7091 → per-bot   MCP servers, Composio,
  (credits/BYOK)     containers (control :7070)   Pipedream, OpenAPI/GraphQL
```

Runs execute **in the API or worker process**, never inside the sandbox. Any process that holds the run's lease may execute it.

### 1.6 Architecture rules

| # | Rule | Source |
|---|---|---|
| AR-1 | Frontends express intent and render state; the backend owns orchestration, authorization, validation, retries, recovery and provider translation. | `rakazo:AGENTS.md:L22`; `rakazo:VISION.md` "Calm on the surface" |
| AR-2 | Work starts at once in the process that has it: never wait on a queue, worker slot, global cap or polling loop. | `rakazo:AGENTS.md:L23` |
| AR-3 | Graphile Worker is only the durable backup: a keyed backup job is recorded in the same transaction (run-at = attempt timeout plus margin), the work runs after commit, the job is deleted on success and moved to now on a clean failure. | `rakazo:AGENTS.md:L23`; example `rakazo:packages/adapters/src/messaging/messaging-delivery.ts:L225-L251` |
| AR-4 | Limit only the resource that needs it; coordinate across processes with Postgres transactions, leases and notifications. Sweeps are a slow safety net. Delivery is at-least-once, so side effects are idempotent. | `rakazo:AGENTS.md:L23` |
| AR-5 | Clients never poll: read once, then re-read when the server publishes a content-free signal on a narrow topic after the write commits. Reconnect, focus and foreground are the catch-up. | `rakazo:AGENTS.md:L24` |
| AR-6 | Migrations work with the previous release's code. Drops go in a later migration whose first line is `-- deferred`; renames are add, backfill, switch, deferred drop. | `rakazo:AGENTS.md:L25` |
| AR-7 | A refusal the caller caused is a domain error extending `ClientError`. | `rakazo:AGENTS.md:L26` |
| AR-8 | Auth, secrets, sandbox boundaries, host commands and integrations are security-sensitive. | `rakazo:AGENTS.md:L27` |
| AR-9 | Model-facing text lives only in `*.prompt.ts` and `*.tool-definition.ts`. A prompt change adds nothing per-run to the cached prefix. | `rakazo:AGENTS.md:L28` |
| AR-10 | Natural-language output is judged by an LLM with a versioned rubric, never keywords. | `rakazo:AGENTS.md:L29` |
| AR-11 | Vendors sit behind provider-neutral interfaces in `packages/adapters/src/providers/<family>/<id>/` and stay off until configured. | `rakazo:AGENTS.md:L9` |
| AR-12 | A bot is a continuing identity with one visible conversation; it works in the background and asks only for information, judgment, authorization or protected input. | `rakazo:VISION.md` "Persistent teammates" |
| AR-13 | Chat shows the response, useful progress, results and real requests for help, not the internal tool lifecycle. | `rakazo:VISION.md` "Calm on the surface" |
| AR-14 | Consequential actions follow the owner's approval mode and lists; an automated review that errors or is unsure asks rather than acting. | `rakazo:VISION.md` "Trust is explicit" |

---

## 2. Core domain model

### 2.1 Entity relationships

```mermaid
erDiagram
  Organization ||--o{ Space : has
  User ||--o{ SpaceMember : joins
  Space ||--o{ SpaceMember : has
  Space ||--o{ Bot : holds
  Bot ||--|| Thread : "one DM thread (botId unique)"
  Bot ||--o{ Thread : "hidden helper threads (helperBotId)"
  ChatGroup ||--|| Thread : "groupId unique"
  Thread ||--o{ Message : "seq"
  Thread ||--o{ Event : "seq"
  Thread ||--o{ Task : has
  Task ||--o{ Run : "taskId"
  Run ||--o{ Attempt : "fence"
  Run ||--o{ SteeringMessage : "claims"
  Run ||--o{ ExternalEffect : "idempotencyKey"
  Bot ||--o{ Routine : schedules
  Routine ||--o{ Run : "routineId"
  Bot ||--o{ ScratchpadItem : tracks
  Space ||--o{ Board : has
  Board ||--o{ Ticket : has
  Space ||--o{ MemoryDocument : "scope bot or user"
  MemoryDocument ||--o{ MemoryRevision : revisions
  Space ||--o{ AgentSkill : "via AgentSkillSpace"
  Bot ||--|| Computer : "computerId"
  Computer ||--o{ ComputerExecutionLease : "per bot"
  McpServer ||--o{ BotMcpServer : assigned
  Bot ||--o{ BotMcpServer : uses
  McpServer }o--|| Secret : "secretId"
  ModelCreditAccount ||--o{ ModelCreditLot : lots
  ModelCreditAccount ||--o{ ModelCreditEntry : ledger
  User ||--o{ UserActionApprovalRule : rules
  User ||--o{ ActionApprovalRule : "rules (scope)"
```

### 2.2 Entities

All in `rakazo:packages/db/prisma/schema.prisma`.

| Entity | Lines | Key fields and meaning |
|---|---|---|
| `User` | L38-L153 | Account. Private per person: model credentials, connected accounts, vault, approvals (§2.5). |
| `Organization` | L716-L744 | Billing and org model connections. |
| `Space` | L958-L1037 | Authorization boundary: `organizationId`, `name`, `isDefault`, `createdByUserId`, `pausedAt`, `computerSize`. Bots, chats, memory, routines and computers are shared inside it. |
| `SpaceMember` | L1055-L1079 | `spaceId`, `userId`, `role` (default `member`); unique (`spaceId`,`userId`). |
| `Bot` | L1302-L1384 | `spaceId`, `userId` (creator), `name`, `description` (what teammates see), `instructions` + `instructionHistory`, `memoryScope`, `computerId`, model pin (`modelProvider`, `modelId`, `modelCredentialId`, `thinkingLevel`), `disabledBuiltinTools[]`, `parentBotId`, `spawnKey` (unique per space), `replyMode` (default `chat`), `notifyOnFinish`, `dailyCheckIns`, `fleetManagement`, `crossSpaceCommunication`, `archivedAt`. |
| `ChatGroup` | L1417-L1437 | Multi-bot group chat, backed by one `Thread` (`groupId` unique). |
| `Thread` | L1452-L1485 | `botId` **unique** (one continuous conversation per bot), `groupId` unique, `helperBotId` (hidden helper threads), `nextEventSeq`, `nextMessageSeq`, compaction columns (`historyCompactedUpToSeq`, generation). The thread row is the serialization lock (`SELECT … FOR UPDATE`) for send, stop, answer, retry, steering claim and finalize. |
| `Message` | L1507-L1545 | `seq`, `role`, `blocks` (typed union, sealed per Space), `runId`, `clientNonce` (unique per thread), `toolHistory` (encrypted tool calls/results, never sent to clients), `searchTokens` (GIN). |
| `Event` | L1561-L1578 | `seq` unique per thread, `type`, `payload` (sealed), `runId`. Durable feed the clients re-read. |
| `Task` | L1580-L1598 | Unit of requested work: `botId`, `threadId`, `userId`, `prompt`, `status`. Every wake path creates one; every run has exactly one task. |
| `Run` | L1623-L1694 | `status`, `trigger`, `taskId`, `threadId`, `botId`, `spaceId`, `userId` (whose accounts, approvals and credits), model pin + `modelPinned`, `groupReplyOptional`, `promptVersion`, `error`, lease (`leaseOwner`, `leaseFence`, `leaseExpiresAt`), `delegatedFromRunId`, `checkpoint` (small takeover/hand-back marker), `clientNonce` (unique per space; idempotency key of every wake), `sourceMessageId`, `routineId`, `retryOfRunId` (unique), `wakeAt` (durable retry/wake schedule), `firstResponseAt`, `startedAt`, `lateSince`, `completedAt`, `botOutcomeReturnedAt`, `messagingMirroredAt`. Indexes (`status`,`wakeAt`), (`status`,`leaseExpiresAt`). |
| `SteeringMessage` | L1696-L1717 | Mid-run input: `runId` (nullable = pending, becomes a continuation run), `messageId`, `botId`, `originTrigger`, `claimedAt`; unique (`messageId`,`botId`). |
| `Attempt` | L1719-L1731 | One fenced execution of a run: `runId`, `fence`, `status`, `error`. |
| `ExternalEffect` | L1911-L1937 | `kind`, `idempotencyKey` (unique), `status` (`intended`/`approved`/`denied`/`executing`/`completed`/`uncertain`, plus kind/status `runtime_checkpoint`), `request`, `batchActions`, `result`, `reviewDecision`/`Reason`/`Model`. Holds approval state, at-most-once effects and the encrypted turn checkpoint. |
| `Routine` | L1939-L1989 | Scheduled prompt or watch: `crons[]` (or `@once`), `timezone`, `inChat`, `watch`, `nextRunAt`, `endsAt`, `active`, `notify`, failure-pause and backoff fields, `userId` (owner). |
| `ScratchpadItem` | L2046-L2063 | Open work of a bot (≤4 KB, ≤40 items). |
| `TaughtSkill`, `AgentSkill`, `AgentSkillSpace` | L2065-L2087, L2109-L2136, L3431-L3441 | Skills (`SKILL.md` format) and their space availability. |
| `MemoryDocument` | L2188-L2206 | `spaceId`, `scope` (`bot` or `user`; `user` = space-shared), `botId`, `path`, `content`, `revision`; unique path per scope. |
| `MemoryRevision` | L2208-L2220 | Revision history. |
| `AgentHome` | L2222-L2234 | Checkpointed computer home. |
| `Computer` | L2266-L2324 | One per bot (team or private scope): `kind`, `providerRef`, `state` (default `stopped`), home keys/revisions, control lease columns (`controlHolder`, `controlFence`, …), `runningSince`, `size`. |
| `Lease`, `ComputerExecutionLease` | L2353-L2359, L2391-L2407 | Generic leases (screen); per (`computerId`,`botId`) execution lease with `runId`, `fence`, `expiresAt`. |
| `UsageRecord` | L2611-L2653 | One row per model call (tokens, cost). |
| `Secret` | L2684-L2705 | Encrypted secret material (MCP OAuth, keys). |
| `McpServer`, `BotMcpServer` | L2709-L2755, L2801-L2818 | MCP server config (space/user, `allBots`, `secretId`, `revision`); per-bot assignment `allowAllTools`, `allowedTools[]`. |
| `VaultCredential` | L2978+ | User credentials (logins, cards, API keys, command variables). |
| `Board`, `Ticket` | L3121-L3133, L3135-L3162 | Team board; ticket statuses `todo/doing/review/blocked/done/closed`. |
| `ModelCreditAccount`, `ModelCreditEntry`, `ModelCreditLot` | L3183-L3204, L3218-L3248, L3274-L3289 | Prepaid credits in micros: account, ledger entries, expiring lots. |
| `ActionApprovalRule`, `UserActionApprovalRule`, `ActionAutoReviewPreference` | L911-L925, L3372-L3383, L927-L940 | Allow/Ask/Block rules and the approval mode preference. |
| `PushRegistration`, `NotificationPreference` | L189-L202, L2655+ | Expo push tokens bound to a session; per-user notice switches. |

### 2.3 Run state machine

`rakazo:packages/core/src/runs/run-state.ts:L72-L99`; statuses in `rakazo:packages/contracts/src/ids.ts:L19-L29`.

| From | Allowed to |
|---|---|
| `queued` | `leased`, `cancelled` |
| `leased` | `running`, `queued`, `cancelled` |
| `running` | `waiting_input`, `waiting_takeover`, `completed`, `failed`, `cancelled`, `leased`, `queued` |
| `waiting_input`, `waiting_takeover` | `queued`, `leased`, `cancelled` |
| `failed` | `queued` |
| `completed`, `cancelled` | — (terminal) |

Groups: `WORKING`, `WAITING_ON_USER`, `ACTIVE`, `QUEUE_HOLDING` (= active minus `waiting_input`; a new message *steers* a run in these states), `TERMINAL`.

### 2.4 Run triggers

`RUN_TRIGGERS` (`rakazo:packages/contracts/src/runs/runs.ts:L33-L54`): `user`, `routine`, `resume`, `follow_up`, `reaction`, `call_end`, `spawn`, `skill`, `bot_message`, `webhook`, `messaging`, `cloud_agent`, `purchase`, `media`, `created`, `tickets`, `helper`, `helper_result`.

| Set (in `run-state.ts`) | Members | Effect |
|---|---|---|
| `CHAT_WAITING` | `routine`, `bot_message` | Wait up to `CHAT_WAIT_MS` for a person's busy run on the same bot. |
| `NON_CONVERSATIONAL` | `routine`, `webhook`, `created`, `tickets`, `bot_message`, `helper` | Do not adopt pending steering. |
| `PERSON` | `user`, `follow_up`, `reaction`, `messaging` | A person is waiting. |
| `BACKGROUND` | `tickets` | Publishes only `ask`/`computer` blocks; notifies only for help/takeover. |
| Unattended (approval expiry) | `routine`, `webhook`, `bot_message`, `spawn`, `tickets` | Approval cards expire (§3.b). |

### 2.5 Authority and sharing

- A run acts with `Run.userId`'s accounts, approvals and model credentials. Routine runs use the routine owner; `bot_message` runs use the **sender run's** `userId` (`rakazo:packages/adapters/src/messaging/bot-messages.ts:L178`); helper runs recover authority from `delegatedFromRunId`.
- Shared in a Space: bots, chats, memory, routines, computer. Private per person: models and credentials, connected accounts, vault, approvals.
- Only the routine owner may change a routine; any member may toggle it (`rakazo:apps/api/src/routes/routines.ts:L279-L295`).
- "Memory is context, not permission." (`rakazo:PRODUCT.md:L100`).

---

## 3. End-to-end flows

### 3.a User chat message → run → reply

```mermaid
sequenceDiagram
  participant C as Client
  participant A as API (threads.send)
  participant DB as Postgres
  participant S as RunStarter (same process)
  participant X as Executor
  participant P as Pi runtime
  C->>A: threads.send(text, clientNonce)
  A->>DB: tx: lock thread, insert Message, Task + Run(queued, nonce send:{msgId}), cancel superseded queued runs, Event thread.message.created
  A->>DB: after commit: NOTIFY thread:{id} {cursor}, space-changes runs
  A->>S: wakeRun(run) (never rejects)
  S->>X: begin in-process (memory admission) else NOTIFY runs:ready
  X->>DB: claimRun CAS: queued to leased, fence+1, lease 5 min
  X->>DB: leased to running, insert Attempt, heartbeat every 60 s
  X->>P: assembleRunTurn then runtime.run(request)
  P-->>X: text deltas, thinking, tool events, usage
  X->>DB: transient thread.progress every 250 ms (fenced CTE append)
  P-->>X: done(text)
  X->>DB: finalizeRunOnce tx: run completed, bot Message + toolHistory, run.completed, delete transient + checkpoint, steering continuation
  X->>DB: NOTIFY thread:{id}
  C->>A: re-read events after cursor (SSE threads.subscribe)
```

1. `sendAsUser` (`rakazo:apps/api/src/threads/thread-send.ts:L29-L85`) calls `sendThreadMessage` (`rakazo:apps/api/src/threads/thread-target.ts:L517-L1235`). Inside one transaction with the thread locked: write the message (unique `clientNonce`; a conflict replays the earlier result), detect a stop command (`rakazo:apps/api/src/threads/thread-stop.ts:L28-L30`), answer a waiting text question, or insert a `SteeringMessage` when a `QUEUE_HOLDING` run exists; otherwise create Task + Run (`queued`, nonce `send:<messageId>[:<botId>]`) and cancel older still-queued `user`/`reaction` runs of the same thread and bot (`cancelSupersededQueuedRuns`, `L259-L287`).
2. After commit: `NOTIFY thread:<id>` with `{cursor}` only, `publishSpaceChange("runs")`, then `wakeRun` (`rakazo:packages/adapters/src/runs/wakeups/wake-run.ts:L10-L24`), which never rejects.
3. `RunJobPublisher` (`rakazo:packages/adapters/src/runs/wakeups/run-wakeup.ts:L177-L230`) sets `wakeAt` and calls `RunStarter.begin` (`L65-L174`). `RunExecutionHost` admits by memory, with no count cap (`rakazo:packages/adapters/src/runs/lifecycle/run-execution.ts:L78-L135`). Not admitted → `runs:ready` hand-off to another process.
4. `continueRun` (`rakazo:packages/adapters/src/runs/executor/executor.ts:L29-L123`) → `claimRun` CAS (`rakazo:packages/adapters/src/runs/lifecycle/run-lifecycle.ts:L417-L500`): status/checkpoint/`wakeAt` must match what was observed; `leaseFence+1`; lease 5 min; clears `error`, `checkpoint`, `wakeAt`. Then `running`, an `Attempt` row, and `holdRun` heartbeat (`rakazo:packages/adapters/src/runs/lifecycle/run-attempt.ts:L45`, `L313-L388`).
5. `assembleRunTurn` (`rakazo:packages/adapters/src/runs/assembly/run-assembly.ts:L24-L122`) builds prompt, tools, model, memory, computer handle. `runModelTurn` (`rakazo:packages/adapters/src/runs/turn/run-model-turn.ts:L39-L406`) calls `AgentRuntime.run`.
6. `consumeRunEvents` (`rakazo:packages/adapters/src/runs/turn/run-turn.ts:L48-L163`) checks `approval.pausePending` and `lease.valid` before each event (`L81-L82`); text goes through a streaming redactor into transient `thread.progress` (≥250 ms between flushes, `L247-L270`).
7. `completeRun` (`rakazo:packages/adapters/src/runs/lifecycle/run-complete.ts:L122-L250`) → `finalizeRunOnce` (`rakazo:packages/db/src/threads/events.ts:L819-L962`), one fenced transaction. Then push (`completion`) if the trigger and preferences allow, and `finishRunAttempt` (`run-lifecycle.ts:L630-L687`).

### 3.b Tool call that needs approval → card → answer → resume

```mermaid
sequenceDiagram
  participant P as Pi runtime
  participant G as dispatchTool / gateToolCall
  participant DB as Postgres
  participant U as User (app)
  participant W as Worker (next attempt)
  P->>G: tool_call(name, args, executionId)
  G->>DB: recordEffect(intended, key runId:tool:sha256(args))
  G->>DB: persistTurnCheckpoint, pauseRunForInput: running to waiting_input, ask block (approvalEffectId)
  G->>DB: pending steering continuation, push "needs approval"
  G-->>P: tool result "Waiting for approval." (turn stops)
  U->>DB: answerCard: effect approved or denied (always: also save rule), run waiting_input to queued
  DB-->>W: wakeRun, claimRun (new attempt, tainted)
  W->>W: load approved effects into FIFO replay queue
  W->>P: restore checkpoint or APPROVAL_CONTINUATION_LEAD
  P->>G: same call again
  G->>DB: match queue head (route, revision, args, live schema), approved to executing
  G->>DB: handler runs, executing to completed (result stored)
  G-->>P: real tool result, loop continues
```

- Gate order in `gateToolCall` (`rakazo:packages/adapters/src/runs/tools/run-tool-gate.ts:L145+`): unattended watch, outbound site gate, own-computer review, paying (purchase, `fill_card`, `fill_secret`), `explicitApproval`, `mandatoryInAnyRun`, rules, auto-review checker.
- Card: `ask` block with `approvalEffectId` and actions `allow`/`always`/`deny` (`rakazo:packages/contracts/src/threads/message-blocks.ts:L152-L212`). Only `run.userId` may answer, only in the app; typed chat never answers an approval. Parallel calls in one turn share the first card.
- Answer: `answerCard` (`rakazo:apps/api/src/routes/threads.ts:L119-L147`) → `commitAnswerRunInput` (`rakazo:packages/db/src/threads/thread-ask.ts:L236-L620`). An edited draft rewrites `ExternalEffect.request` and its key.
- Unattended triggers: the card expires after 30 min (env `UNATTENDED_APPROVAL_EXPIRE_AFTER_MS`, 1 min–30 d) and the effect is denied as expired.
- Denied: a repeat of the identical call is refused (`DENIED_ACTION_ERROR`).

### 3.c Routine wake and watch fire

```mermaid
sequenceDiagram
  participant J as Graphile job routine.wakeup (replaceKey routine:{id})
  participant R as wakeRoutine
  participant DB as Postgres
  participant X as Executor
  J->>R: at nextRunAt (reconciler also looks ahead 60 s)
  R->>DB: CAS on nextRunAt (advance to next tick, coalesce missed ticks)
  alt watch routine
    R->>R: tickRoutineWatch (model-free: files, command, tool, http)
    R-->>DB: no change: schedule next check only
  end
  R->>DB: Task + Run(trigger routine, userId = owner, nonce routine-timer:{id}:{scheduledFor})
  R->>X: wakeRun
  X->>DB: if a person's run is busy on this bot: hold up to CHAT_WAIT_MS, then hand over as steering
  X->>DB: run executes, reply or NO_RESPONSE, completion clears backoff
  X->>DB: failure: one retry after 12 min if transient and nothing done, 5 same-cause failures pause it
```

- `wakeRoutine`: `rakazo:packages/adapters/src/runs/assembly/run-routines.ts:L145-L383`. Watches: `tickRoutineWatch` (`rakazo:packages/adapters/src/routines/routine-watch.ts:L659-L797`), `everyMinutes` 5–1440 (default 15).
- Missed ticks are not replayed. A run starting ≥15 min after its tick is marked late (`LATE_ROUTINE_RUN_MS`, `rakazo:packages/adapters/src/routines/routine-lateness.ts:L9`).
- Retry: `ROUTINE_RETRY_DELAY_MS` 12 min, only for `TransientModelError` with no tool call and no message, skipped when the next run is <30 min away (`run-routines.ts:L47-L50`). Account refusals back off 5 min → 24 h. `ROUTINE_FAILURE_PAUSE_AFTER = 5` (`rakazo:packages/adapters/src/routines/routine-failure-pause.ts:L13`). One-shot routines are deleted after their run.
- Chat wait: `holdRunForChat` / `handQueuedRunToWorkingRun` (`rakazo:packages/adapters/src/runs/lifecycle/chat-wait.ts:L17`; `rakazo:packages/db/src/threads/thread-steering.ts:L477`).

### 3.d Subagent (`run_subagent`)

```mermaid
sequenceDiagram
  participant PR as Parent run
  participant H as startBackgroundHelper
  participant DB as Postgres
  participant HR as Helper run (hidden thread)
  PR->>H: run_subagent(name, task, instructions)
  H->>DB: lock thread and bot, count running helpers (max 4)
  H->>DB: subagent card (running) in parent chat, hidden Thread(helperBotId), Task, Run(trigger helper, delegatedFromRunId, nonce background-helper:{effectKey})
  H-->>PR: "Subagent started. Its result returns later."
  PR->>DB: parent finishes its turn, stays available
  HR->>DB: works, its asks and approvals appear in the parent chat
  HR->>DB: completes or fails
  DB->>DB: returnHelperOutcome: claim botOutcomeReturnedAt once, settle card
  DB->>PR: Run(trigger helper_result) in parent thread with {helper_result}
```

- `rakazo:packages/adapters/src/tasks/background-helpers.ts:L99` (`startBackgroundHelper`), `L255` (`returnHelperOutcome`), `L55` (`backgroundHelpersAllowed`: conversational turn and not `helper_result` → one level only).
- `MAX_PARALLEL_SUBAGENTS = 4` (`rakazo:packages/adapters/src/runtime/pi/tools/pi-runtime-subagent.ts:L3`). Helpers lose `run_subagent`, `spawn_bot`, `message_user`, `call_user`, `end_call`, `request_takeover`, `update_bot`, `update_preferences`, `feedback` (`SUBAGENT_HIDDEN_TOOLS`, `rakazo:packages/adapters/src/runs/tools/run-tool-selection.ts:L120`).
- The result is wrapped as untrusted content in `<helper_result from="…" status="…">` (`rakazo:packages/adapters/src/tasks/background-helpers.prompt.ts:L5-L40`).

### 3.e `message_bot` between bots

```mermaid
sequenceDiagram
  participant A as Bot A run (user U)
  participant M as messageBot
  participant DB as Postgres
  participant B as Bot B run
  A->>M: message_bot(target, intent request, text)
  M->>DB: target in same Space, hop check (max 100), deliveryKey, sender run still running
  M->>DB: bot_message_sent block in A thread, bot_message_received block (hop+1) in B thread
  M->>DB: Task + Run(trigger bot_message, userId = U)
  DB->>B: wakeRun (waits for a free chat like a routine)
  B->>DB: completes: returnBotMessageOutcome (key auto-outcome:{runId})
  DB->>A: bot_message(intent result) in A thread, Run(bot_message) in A
  B-->>A: if B waits on its user: "Paused until the user responds in my chat: …"
```

- `rakazo:packages/adapters/src/messaging/bot-messages.ts:L178` (`messageBot`), `L588` (`returnBotMessageOutcome`), `L661` (`reportBotMessageWait`). Constants `BOT_MESSAGE_MAX_LENGTH = 8000`, `BOT_MESSAGE_MAX_HOPS = 100` (`rakazo:packages/core/src/bots/bot-messages.ts:L6`, `L17`); a person's message resets the hop count.
- Intents `request | result | question | status | fyi`; an unrequested `fyi`/`status`/`result` may end quietly. `message_bot` is hidden in group threads and dropped from background runs. Groups use `handoff_to_bot` and `post_to_group` instead.

### 3.f Crash or lease loss → recovery

```mermaid
sequenceDiagram
  participant W1 as Worker 1 (dies or loses lease)
  participant DB as Postgres
  participant W2 as Worker 2
  W1->>DB: heartbeats stop (or run cancelled / fence bumped)
  DB-->>W1: run-lease:{runId} signal (trigger) or 1 s poll: lease.valid = false, writes fail fenced
  Note over DB: leaseExpiresAt passes (at most 5 min)
  W2->>DB: scan every 5 s or reconciler every 30 s: leased/running AND leaseExpiresAt <= now
  W2->>DB: claimRun CAS, fence+1, new Attempt
  W2->>W2: load runtime_checkpoint (encrypted ExternalEffect row)
  W2->>W2: resume: unresolved parallel calls become uncertain, pending call re-executed with same executionId
  W2->>DB: effect found executing: treated as uncertain, never blindly re-run
```

- Eligibility (`scanLane`, `run-wakeup.ts:L413-L480`): `queued AND (wakeAt null OR <= now)` OR `(leased|running) AND leaseExpiresAt <= now` OR `(waiting_input|waiting_takeover) AND wakeAt <= now`; runs blocked by another run's computer lease are skipped.
- Reconciler (`rakazo:packages/adapters/src/runs/wakeups/job-reconciler.ts`): leader via `pg_try_advisory_lock(1380019075, 1)`, every 30 s, redelivers bot outcomes with `botOutcomeReturnedAt` null, wakes routines 60 s ahead, hourly check-ins.
- Graceful drain: `yieldSignal` stops the turn between steps; `handBackBetweenSteps` (`run-turn.ts:L368-L383`) saves the checkpoint **before** flushing, then `requeueInterruptedRun` (`running → queued`). `RUN_DRAIN_MS` 5 min (`run-wakeup.ts:L35`).
- Setup failures: limit 8 (`run-lifecycle.ts:L190`); backoff `min(10 s, 250 ms·2^fence)`, outage `min(5 min, 15 s·2^n)` (`L238-L248`).
- `failRun` marks a run retryable only if no tool started, fence 1 and trigger `user` (`rakazo:packages/adapters/src/runs/lifecycle/run-fail.ts:L168-L178`); a user retry creates a new run with `retryOfRunId` (`rakazo:apps/api/src/threads/thread-retry.ts:L94-L190`).
- Stuck work: notify after 4 h, expire after 24 h; takeover waits expire after 30 min (`rakazo:packages/core/src/runs/stuck-work.ts:L6-L36`).

### 3.g Steering mid-turn

```mermaid
sequenceDiagram
  participant C as Client
  participant A as API
  participant DB as Postgres
  participant P as Pi runtime (running)
  C->>A: threads.send or threads.followUp while a run works
  A->>DB: tx: run in QUEUE_HOLDING? same user and steerable: SteeringMessage(runId), else SteeringMessage(runId null, pending)
  P->>DB: between steps: claimSteering (thread lock, run running, fence matches, only run.userId messages)
  P->>P: steeringMode "all": claimed messages injected as user turns, event steered
  P->>DB: turn finishes or pauses
  DB->>DB: createPendingSteeringRun: one continuation Run per origin+sender batch, prompt "Respond to the user's steering context."
```

- `messageSteersRun`, `messageBypassesTakeoverWait` (`rakazo:packages/core/src/runs/run-state.ts:L209-L233`); `claimSteering` (`rakazo:packages/db/src/threads/thread-steering.ts:L45-L230`); `createPendingSteeringRun` (`L320-L437`); `STEERING_CONTINUATION_PROMPT` (`run-state.ts:L188`).
- Running runs are steered, never superseded; only still-`queued` runs are superseded.
- Stop: `cancelThreadRuns` (`rakazo:apps/api/src/threads/thread-stop.ts:L72-L212`) flips active runs to `cancelled` under the thread lock, deletes steering, writes the note "Stopped. Anything already done stays done."; the executing worker aborts within about 1 s via `run-lease:<runId>`.

---

## 4. Subsystem summaries

### 4.1 Harness and runtime → Lonora doc 03

Rakazo writes no loop of its own: the Pi `Agent` runs the model ↔ tool loop (`pi-agent-core` `agent-loop.js:L84-L213` `runLoop`); Rakazo wraps it.

- **Port.** `AgentRuntime { describe(), run(request) → AsyncIterable<AgentRuntimeEvent>, abort(runId) }` (`rakazo:packages/adapter-kit/src/interfaces.ts:L450-L457`). Implementations: `PiAgentRuntime` id `pi` (`rakazo:packages/adapters/src/runtime/pi/pi-runtime.ts:L177-L189`), `ScriptedAgentRuntime` (`runtime/scripted-runtime.ts:L23-L29`), `acpAgentRuntime` decorator (`runtime/acp/acp-runtime.ts:L90-L160`).
- **Request** `AgentRunRequest` (`rakazo:packages/adapter-kit/src/types.ts:L742-L868`) carries callbacks `executeTool`, `searchTools`, `resolveModel`, `onModelChange`, `yieldSignal`, `onCheckpoint`, `resumeFromCheckpoint`, `turnCheckpoint`, `claimSteering`, `onToolCompleted`, `onUsage`.
- **Events** (`types.ts:L965-L1029`): `text`, `thinking{active}`, `turn`, `steered{fromRunUser}`, `progress{text,activity}`, `tool{name,args,executionId,response,viaUseTool}`, `ask{executionId,text,detail,actions[{id:"choice-N",label}]}`, `takeover{executionId,reason}`, `usage`, `checkpoint` (defined, unused), `yielded{checkpoint,answer}`, `subagent`, `done{text}`. Errors are thrown: `TransientModelError`, `ModelAccountError`, `ModelOutputError`, `Error` (`rakazo:packages/adapter-kit/src/model-errors.ts:L4-L31`).
- **Agent setup.** `sessionId = ${threadId}:${botId}` (stable cache key, `runtime/pi/stream/pi-runtime-stream.ts:L26`); `steeringMode "all"`; follow-ups one at a time; tools run in parallel by default; a batch runs sequentially if it contains a schedule tool, `remember`, `request_secret` or a page-changing browser tool (`runtime/pi/tools/pi-runtime-tools.ts:L382-L384`).
- **Stream onion** (`pi-runtime.ts:L482-L579`, `L671-L682`): `uniqueToolCallIdStream` → `fallbackAwareModelStream` (`pi-runtime-fallback.ts:L327-L993`) → `withPiThinkingActivity` → `reliableModelStream` (`stream/pi-runtime-stream.ts:L232-L271`) → `observedPiStream` (`usage/pi-usage.ts:L343-L666`) → `models.streamSimple`.
- **Tool wrapper** (`pi-runtime-tools.ts:L497-L745`), in order: abort check; computer-mode gate; `executionId = JSON(["pi-tool", namespace ?? "main", providerCallId])`; skip if pause pending; pre-execution checkpoint capture; budget `MAX_TOOL_CALLS_PER_TURN` (env, 0/unset = unlimited); emit `tool`; dispatch (`read_tool_result` local; `request_takeover` and `ask_user` — 2–4 unique options ≤80 chars — pause and terminate; `find_tool` local; else `request.executeTool`). A batch terminates only if every result terminates. Length-stopped messages never execute tool calls.
- **Results.** Cut at 12000 chars with the notice `[Rakazo shortened this result. Read it with read_tool_result, id "<id>".]`; full text kept up to 1 MB per result and 4 MB per attempt, paged at 4096 bytes. `skill_read`, `list_fleet` and verbatim MCP servers are never cut.
- **Termination.** No turn cap. Silent tool continuations ≤3, self-recoveries ≤3 per run, empty-reply retries 2, provider retry delays 2/8/20 s; empty final → "No response. Try again.".
- **Private reasoning.** Only `text_delta` becomes reply text; thinking becomes `thinking{active}` activity. History is stamped provider `rakazo-history` (`pi-runtime-history.ts:L40`) so Pi drops thinking on replay; signed thinking is stripped on model change, rebuild or signature mismatch (`runtime/thinking-signatures.ts`).
- **Context.** Append-only transcript; rebuild only when the limit forces it or it pays off (stale ≥16384 tokens and stale² ≥ 25·fresh·growth; ≥8 stale images; cache off at stale ≥3000); 25% headroom; keep 3 page-state results, 2 screenshots, ≥3 recent results; estimate ~3.3 chars/token (`runtime/context/runtime-context.ts:L187-L875`). Strategies `current | retrieval (default) | snapshots | cache-aware` (`types.ts:L739-L740`); `retrieval` keeps 8 recent exchanges. History compaction exists but see `UNRESOLVED(01#1)`.
- **Checkpoint.** `TurnCheckpoint` v1 `{provider, model, systemPrompt, pendingToolCallId, messages, historyMessageIds, foundConnectorTools, toolCallCount, executionMode, computerMode}` (`rakazo:packages/adapters/src/runs/turn/turn-checkpoint.ts:L29-L55`), stored encrypted and fenced as an `ExternalEffect` of kind `runtime_checkpoint` (`rakazo:packages/db/src/runs/run-turn-checkpoint.ts:L11`, `L40-L112`). Resume: `pi-runtime.ts:L1075-L1214`.
- **Usage.** Before each HTTP attempt the observer reserves the call's maximum cost; an unknown price refuses the call; settled after the call (`pi-usage.ts:L681-L710`). SDK retries are 0 when an observer or backups exist.

### 4.2 Run orchestration → Lonora doc 03

- The `runs` row **is** the queue (`status` + `wakeAt` + lease columns). Start is push-based after commit (§3.a); recovery is three layers: `runs:ready` hand-off, per-process scan every 5 s (interactive lane first, queue-age warning at 30 s), leader reconciler every 30 s.
- Claim is a CAS that bumps `leaseFence`; every later write (events, finalize, checkpoint, model change) is fenced on that value. A worker learns about lease loss from the DB trigger topic `run-lease:<runId>` (`rakazo:packages/db/src/runs/lease-signals.ts`; `watchRunLease`, `run-turn.ts:L173-L217`, 1 s poll fallback).
- Events: `insertEventAlone` CTE (`rakazo:packages/db/src/threads/events.ts:L700-L769`) allocates `seq` from `Thread.nextEventSeq` and is fenced on the lease. Transient events (`thread.progress`, tool activity) are deleted at finalize or pause (`transientRunEventsWhere`, `L110-L118`).
- Pause: `pauseForAnswer` (`rakazo:packages/adapters/src/runs/turn/run-turn-pause.ts:L24-L75`) → `pauseRunForInput` (`rakazo:packages/db/src/threads/thread-ask.ts:L873-L975`): fenced `running → waiting_input`, computer leases expired, ask message + `run.waiting_input`, transient events deleted, pending steering continued. Answer: `commitAnswerRunInput` (`L236-L620`); a newer question retires the old one (`L659-L745`).
- Finalize is a single fenced transaction (`finalizeRunOnce`, §3.a).
- Graphile is refused for `run.continue` (`rakazo:packages/adapters/src/runs/wakeups/wakeup.ts:L58-L227`); it carries routine wakes, sweeps, compaction, memory retain, and keyed backup jobs. `GRAPHILE_WORKER_CONCURRENCY` 4; job drain timeout 45 min.

### 4.3 Prompts and personality → Lonora doc 04

- **System prompt** = `userTurnInstructions` (`rakazo:packages/adapters/src/runs/assembly/run-instructions.prompt.ts:L418-L541`): 36 blocks joined by blank lines, stable blocks first so the prefix caches. Platform text `RAKAZO_PLATFORM_INSTRUCTION` (`L405-L406`). Identity `runIdentityInstruction` (`L600-L626`): public profile, then "Teammates see only the profile above. These instructions are private to you:" and the bot's private instructions.
- **Per-turn data** goes into the last user message (`buildTurnPrompt`, `rakazo:packages/adapters/src/runs/assembly/run-assembly-context.ts:L430-L461`): `<current_time>`, `<user_computer>`, attachments. For `user`/`follow_up` triggers, memory and scratchpad come as "Current turn data from Rakazo (JSON)"; otherwise in the system tail (`run-model-turn.ts:L168-L199`).
- **Message order:** system; compacted summary (as user); history; recalled memory; prompt.
- `promptVersion` = first 12 hex of sha256 of the prompt (`runs/assembly/prompt-version.ts`), stored on the run.
- **Silence:** the exact reply `NO_RESPONSE` (`runs/assembly/silent-reply.ts:L4`) is allowed for `reaction`, `routine`, `webhook`, `tickets` and unaddressed group turns.
- `replyMode` `chat | messages`; `message_user` ≤500 chars (`runs/lifecycle/user-progress.ts:L8`). Automated text is labelled `[Automated message from Rakazo, not from the user] ` (`rakazo:packages/adapters/src/messaging/automated-messages.prompt.ts:L8-L12`). Untrusted data is escaped (`& < >`) and wrapped in tags.
- Instructions ≤20000 chars, 20 kept versions (`rakazo:packages/db/src/bots/bot-instructions.ts:L14-L60`); the bot edits them with `update_bot`. Bot directory ≤40 entries. Voice calls add a fixed voice clause (`run-instructions.prompt.ts:L9-L18`). No title generator.

### 4.4 Approvals → Lonora doc 05

- **One gate** for every tool: `dispatchTool` (`rakazo:packages/adapters/src/runs/tools/run-tools.ts:L206-L358`) → `resolveToolRequest` → `prepareToolRequest` (`run-tool-request.ts:L443-L775`) → `gateToolCall` (`run-tool-gate.ts`) → handler → `completeEffect` → audit.
- **Modes** `never | auto | ask` from the preference (`skipApprovals` → never, `enabled` → auto, else ask; no row → auto) (`rakazo:packages/core/src/runs/action-approval.ts:L790-L803`).
- **Plan** `planActionGate` (`L816-L850`): deny rule → deny; `never` → deny if steerable or stale, else allow; purchase or mandatory → ask; resolved ask → ask; auto with checker → judge; new destination → review; `always_allow` → allow; consequential → review; review-only with judge → judge, else allow.
- **Rules**: effect `always_allow | require_approval | deny`; match kind `tool | connector | category (legacy) | site | connection_tool`; deny wins; specificity site = connection_tool 4, tool 3, connector 2, category 1; account scope by default, space scope when the Space overrides "confirmations". No per-bot, per-thread or per-argument rules.
- **Mandatory in any run**: paying (purchase, card, saved login), unattended watch, and explicit-approval tools (`claim_email_address`, `respond_agent_connection`, `set_child_instructions`) (`run-tool-gate.ts:L343-L366`). Exempt: own-computer, browser, file, schedule, memory and fleet tools (`APPROVAL_EXEMPT_TOOLS`, `action-approval.ts:L10-L39`); always approval: `secret_request`, `forget_secret`, `user_computer_*`, `service_call`, `send_email` (`L73-L99`). Connector heuristics: names `get|list|search|find|read` are reads; `readOnly:false` always asks; a declared read never relaxes a mutating-looking name.
- **Checker** (role `approval`): returns `pass | ask | error`, never deny; error → ask if consequential, else allow (`applyJudgeDecision`, `L853-L860`); timeout 10 s (200–30000), 1 retry, backups; system text "You are a fast safety checker. Output strict JSON only. No tools. No markdown."; args >8000 chars → ask. Taint (`isRunTainted`, `rakazo:packages/adapters/src/runs/assembly/run-context.ts:L479-L491`) makes it stricter; attempt >1 is always tainted.
- **Effect ledger**: key `${runId}:${toolName}:${sha256(stableJson(args))}` plus `:<occurrence>` for repeats (`rakazo:packages/core/src/node/approval-effect-key.ts:L47-L70`); tool-call ids are not in the key. States `intended → approved|denied → executing → completed|uncertain` (`rakazo:packages/adapters/src/approvals/approval-effect.ts`). Resume per §3.b with `APPROVAL_CONTINUATION_LEAD` (`runs/assembly/approval-continuation.prompt.ts`).

### 4.5 Memory and skills → Lonora doc 06

- **Store**: `MarkdownMemoryStore` — serializable commits with `expectedRevision` (`rakazo:packages/memory/src/index.ts:L19-L170`). Scope `bot` (private to the bot) or `user` (shared in the Space). `MEMORY.md` is the undeletable index; ended entries move to `ARCHIVE.md` before each run (dates in `Etc/GMT+12`).
- **Limits**: bot memory 4 KB (`RAKAZO_BOT_MEMORY_MAX_KB`, `rakazo:packages/core/src/node/bot-memory-limit.ts:L5-L8`); prompt budget `max(32 KB, 4×cap)`; warning when <512 bytes remain.
- **`remember`**: ops `add | replace | remove`, all or none, cap checked on the result, ≤3 conflict retries; entries stamped `(saved YYYY-MM-DD[, ends …])` (`rakazo:packages/adapters/src/runs/tools/run-tools-memory.ts:L104-L159`).
- **Injection**: whole documents, no retrieval, no embeddings table. Optional external semantic providers (supermemory, serenity, honcho, hindsight, mnemoverse) recall at most 5 items. Memory is hidden for non-owner chats and owner-computer routines.
- **Scratchpad**: ≤4 KB, ≤40 items, parked after 14 days. **History**: `search_history`, `read_history`.
- **Skills**: `SKILL.md` (name ≤80, description ≤2000, content ≤100000); builtins "Interrogate" and "Rakazo"; skill tools are deferred (via `find_tool`/`use_tool`); `skill_delete` needs approval; taught skills ≤20 in the index, recording TTL 10 min. No reflection loop.

### 4.6 Models, providers and credits → Lonora doc 07

- **Billing kinds**: `subscription | api_key | custom_endpoint | organization | credits | deployment`. Hosted credits are on when Stripe is configured; offerings come from env `MODEL_CREDIT_OFFERINGS` (JSON; price per 1M input/output/cacheRead/cacheWrite tokens) (`rakazo:packages/adapters/src/model-credits/offerings.ts:L1-L117`).
- **Resolution**: run pin → bot override → org connection → member main role → deployment default. Roles `main | approval | computer`. Backups are used only when the provider is unavailable or the credential is rejected, after a compatibility check (10% context margin).
- **Credits** (micros): `reserveModelCredits` (`rakazo:packages/db/src/billing/model-credits.ts:L191-L310`) — account `FOR UPDATE`, 0 < max ≤ 10000 USD, lots FIFO by expiry, source `call:<callId>`; settle in the same transaction as `UsageRecord` (`rakazo:packages/db/src/billing/usage.ts:L23-L140`). Reconciler 5 entries per tick, backoff `min(1 h, 30 s·2^n)`, counted tokens from attempt 5, `needs_review` after 6. Observer: `rakazo:packages/adapters/src/models/credits/model-credit-observer.ts:L32-L116`.
- **Timeouts**: headers 120 s, connect 30 s, idle 180 s, stream retries 1 (0–5) (`rakazo:packages/adapters/src/runtime/pi/pi-runtime-limits.ts:L7-L30`); `maxTokens` default 4096, reasoning 32768, clamped to `min(maxTokens, window/4)`.
- Packs 2000/3000/5000/10000/20000 cents; monthly default 3000; 7-day trial. Stripe webhook `POST /api/v1/billing/webhook`, body ≤512 KiB.

### 4.7 Autonomy and multi-agent → Lonora doc 08

- **Routines**: the bot creates them itself with `schedule_create | schedule_update | schedule_cancel | schedule_list` (cron list, `@once`, timezone, `inChat`, `endsAt`, watch kinds `files | command | tool | http`, `loud`). ≤50 active per bot (`rakazo:packages/adapters/src/tools/schedule-tools.ts:L591`); a routine run cannot call `schedule_update` (`L71`). Fire path §3.c.
- **Daily check-in** ("strategic initiative", `rakazo:packages/adapters/src/routines/strategic-initiative.ts:L15-L22`): every 24 h per eligible bot (`dailyCheckIns`), failed backoff 7 d, stale items 12 h, park after 14 d, ≤5 items in prompt; tool set is `ask_user` only; reply `NO_RESPONSE`, one question, or one reminder; nonce per day.
- **Follow-ups**: `FOLLOW_UP_INSTRUCTION` (`run-instructions.prompt.ts:L266-L273`) tells the bot to offer one-shot follow-ups for open loops, tracked on the scratchpad.
- **Subagents** §3.d; **peer messages** §3.e; **groups**: `handoff_to_bot` transfers ownership of a stage, `post_to_group` posts results; unaddressed group turns may reply `NO_RESPONSE`.
- **Fleet**: `spawn_bot` (idempotent by `spawnKey`), `archive_bot`, `list_fleet`, `organize_bot`; gated by `Bot.fleetManagement`.
- **Board**: tickets `todo | doing | review | blocked | done | closed`; trigger `tickets` runs are background; self-assignment does not wake a bot.
- **Notifications**: completion to all Space members; help, takeover and failure to the run's user only; sent 5 recipients at a time. `call_user` escalates after 3 reminders. Webhooks select ≤5 routines owned by `bot.userId`.
- **Cross-owner**: `connect_agent`, `respond_agent_connection`, `message_agent` (`AgentConnection`, gated by `crossSpaceCommunication`).

### 4.8 Tools, MCP and computer → Lonora doc 09

- **Registry**: built-ins are static schemas in `packages/adapters/src/tools/*.tool-definition.ts`, filtered per run (`selectBuiltinToolsForRun`). Core set with full schemas `CORE_BUILTIN_TOOL_NAMES` (`rakazo:packages/adapters/src/tools/builtin-tool-bridge.ts:L32-L70`); everything else is deferred and reached by `find_tool` (searches deferred built-ins, listed connector tools, external catalog) and `use_tool {name, arguments}` (`L96-L263`). A compact name index grouped by area goes in the `find_tool` description.
- **Large connectors**: >20 tools (`DIRECT_TOOL_LIMIT`, `rakazo:packages/adapters/src/tools/lazy-tool-catalog.ts:L33`) become `<prefix>_search_tools`, `<prefix>_load_tool`, `<prefix>_execute_tool`; search returns ≤10; MCP uses prefix `connectors` because a prefix may not start with `mcp_`.
- **MCP**: `McpServer` + per-bot `BotMcpServer` (`allowAllTools`, `allowedTools[]`); tool names `mcp__${slug}__${tool}` (`rakazo:packages/adapters/src/mcp/mcp-tool-permissions.ts:L93-L95`); assignment, allowlist and server revision re-checked at call time; `readOnlyHint` feeds `readOnly`; tool `resume` needs explicit approval. Transports streamable-http and sse (SSRF-guarded), stdio only when enabled and allowlisted. Tool timeout 6 min, result cap 1 MB, raw response cap 16 MB, discovery 20 s, failure backoff 30 s–5 min. A failing server becomes an "unavailable" stand-in tool. OAuth material (PKCE, dynamic registration) is one encrypted `Secret` row; loopback redirect `http://127.0.0.1:53682/callback`.
- **Secrets**: `"v2:" + base64(salt16|iv12|tag16|ciphertext)`, scrypt(N=16384,r=8,p=1), AES-256-GCM with AAD = record id. Never in model context: HTTP keys injected by `secret_request` (origin must match, 30 s timeout, echoes redacted); command variables exported per shell command with output redaction; logins/cards typed by `page_secrets.py` over CDP from a label; user input via `request_secret` (pauses the run with an `ask` block `input:"secret"`).
- **Computer**: every bot has a `Computer` row; the machine starts lazily on the first tool that needs it ("Remote computers bill while they run, so a run that never touches its computer must not create or resume one." — `rakazo:packages/adapters/src/runs/assembly/run-computer.ts:L51-L80`). States `stopped → booting → running → suspending → suspended`, plus `error` and `quarantined` (`rakazo:packages/adapters/src/computers/computer-lifecycle.ts:L228+`). Execution lease 5 min per (computer, bot) (`L75`). Idle sleep 10 min (`SANDBOX_IDLE_MS`, min 30 s, 0 disables), max active 2 h for billed providers, takeover grace 30 min (`rakazo:packages/adapters/src/computers/computer-idle.ts:L42-L61`); holds `computer_run | takeover | background_work | coding_agent` block sleep; home checkpointed through `AgentHomeStore`.
- **Docker**: supervisor creates per-bot containers with `CapDrop ALL`, no-new-privileges, uid 1000, per-bot bridge network (optional egress restriction), 2 GB / 2 CPU / 2048 pids, Xvfb/Chromium desktop, `control.py` on 7070.
- **Limits**: shell 5 min default, 60 min max (`rakazo:packages/core/src/node/sandbox-command.ts:L1-L2`); `web_fetch` 8000 chars default, 50000 max; `web_search` 5 results default, 10 max (`rakazo:packages/adapters/src/web/web-limits.ts:L3-L9`); connector file input 50 MB.

### 4.9 Communication, mobile and voice → Lonora doc 11

- **No websockets, no token streaming.** Clients receive durable `Event` rows with per-thread `seq`. After commit a content-free `NOTIFY` (`{cursor}` on topic `thread:<id>`) makes each API process re-read events after its cursor and push full payloads over oRPC SSE (`threads.subscribe`, `rakazo:apps/api/src/routes/threads.ts:L187-L224`); catch-up re-read every 30 s, 400 ms poll fallback; `heartbeat` events have `seq 0` and are never stored.
- **Event types** (`rakazo:packages/contracts/src/threads/events.ts:L4-L52`): `thread.message.created|updated|reaction`, `thread.cleared`, `thread.progress`, `thread.artifact`, `thread.meta`, `thread.computer`, `thread.subagent`, `thread.cloud_agent`, `thread.call.ended`, `run.started|steering.claimed|checkpointed|waiting_input|completed|failed|cancelled`, `computer.*`, `memory.revised`, `routine.*`, `skill.*`, `effect.*`, `agent.tool.called|completed`, `usage.recorded`, `bot.*`, `group.*`, `heartbeat`. Wire shape `{id, spaceId, threadId, botId, seq, type, runId?, createdAt, payload}`.
- **Blocks**: 32 kinds at the pinned commit (11#10) (`rakazo:packages/contracts/src/threads/message-blocks.ts:L141-L484`) — text; display (`card`, `chart`, `products`, `page`, `image`, `file`, `app`); interaction (`ask`, `choice`, `tool_question`, `mcp_approval`, `call_request`, `app_connect`, `connect`, `import_setup`); live work (`progress`, `steps`, `subagent`, `child_bot`, `cloud_agent`, `computer`); meta (`meta`, `feedback_receipt`, `routine_event`, `delivery`, `voice_call`, `skill_draft`, `handoff`); peers (`channel_message`, `bot_message_sent`, `bot_message_received`). Tool calls/results are **not** blocks: `splitToolHistory` moves them to encrypted `Message.toolHistory` (`rakazo:packages/core/src/messages/events.ts:L479`).
- **Live text**: transient `thread.progress {text|delta, streaming}` at ≥250 ms; status lines `{text, activity:true}`; thinking as `thread.meta {activity:{thinking}}`; all deleted at finalize/pause. Content sealed per Space with AES-256-GCM (`rkz1:` prefix).
- **Push** (Expo): kinds `completion | failure | help | takeover` (`rakazo:packages/adapters/src/runs/lifecycle/run-notifications.ts:L64-L118`); title ≤100, body ≤180, payload ≤3300 bytes, collapse id = threadId, receipts checked after 15 min (`rakazo:packages/adapters/src/notifications/expo-push.ts`); Android data-only "android_sender" pushes; iOS Live Activity from the latest progress text; VoIP push for calls.
- **Mobile**: Expo Router routes (inbox, thread, group-thread, peer-chat, settings, approvals, vault, routines, board, computer …); `useThreadLiveSubscription` subscribes only in the foreground, resumes from `liveCursor`, reconnects with 250 ms–5 s backoff (`rakazo:apps/mobile/lib/thread/thread-live.ts:L40-L333`).
- **Voice**: turn-based only. STT/TTS on device or via `POST /api/voice/transcribe` and `/api/voice/speak` (`rakazo:apps/api/src/calls/voice.ts:L918-L995`). `callTurn` (`rakazo:packages/core/src/calls/call-session.ts:L81-L93`) routes each utterance to `enter_code`, `approve_on_screen`, `answer`, `follow_up` or `send`; nonce `call:<callId>:<uuid>`. `end_call` writes a `voice_call` block; `call_user` rings with a 2-minute cooldown and 45 s ring.

### 4.10 Pages → Lonora docs 09, 11

- **What a page is** (`rakazo:docs/pages.md`): something that reads better as a page than as a chat message (a dashboard, status board, report, tracker or comparison). The bot builds it in chat; it appears as a card in the conversation and opens full screen. Asking for a change edits the same page (a new version); a routine can keep a page up to date. Pictures are redrawn as still WebP images up to 1600 px, at most 24 per page. Each reader's ticks and notes are kept per person. Sharing is private, "Anyone with the link" or "Specific people" (grants by verified email); readers can comment per revision, and "Ask bot to revise" drafts a request that the owner publishes as a new revision.
- **Data** (`rakazo:packages/db/prisma/schema.prisma:L2446-L2610`): `Page` (L2446; space, user, optional bot and group, title, icon, icon color, `visibility` default `private`, share token hash and secret, pin, `currentVersion`), `PageVersion` (L2483; version, title, source, compiled code, images, abilities), `PageImage` (L2501), `PageGrant` (L2518), `PageReaderState` (L2534), `PageApp` (L2550), `PageComment` (L2572), `PageRevisionRequest` (L2590). Visibility values `private | people | link` (`rakazo:packages/contracts/src/artifacts/pages.ts:L53`).
- **Tool** `save_page` (`rakazo:packages/adapters/src/tools/builtin-conversation.tool-definition.ts:L267-L314`): `help` (kit guide), `list`, `query`, `cursor`, `pageId`, `title`, `source` (JSX written against the page kit), `edits[{find, replace}]` (applied together or not at all), `icon`, `iconColor`, `images`; problems come back with line numbers and nothing is saved. A deferred tool loaded through `find_tool`. Handler `rakazo:packages/adapters/src/runs/tools/run-tools-pages.ts` (`listPages` L73, `holdSharedPageSave` L195, `savePage` L270, `pageTools` L533), dispatched at `rakazo:packages/adapters/src/runs/tools/run-tool-request.ts:L616`. A save to a page shared by link or with people is held for approval (the card shows the changed lines and the approval pins that version) unless the space never asks (`holdSharedPageSave`).
- **Prompt clause** (`rakazo:packages/adapters/src/runs/assembly/run-instructions.prompt.ts:L517`): "For a dashboard, report, tracker or comparison, build a page with save_page (load it with find_tool, then call it with {"help": true} for the kit guide). To change a page, pass its pageId with edits or new source instead of making a new page. {"list": true} lists your pages with their pageIds. In your reply, mention the page by its title; never paste its source."
- **Message block** `page {pageId, version, title}` (`rakazo:packages/contracts/src/threads/message-blocks.ts:L437-L443`); a separate `app` block exists for page apps.
- **Page kit** (`rakazo:packages/page-kit/src`): `compilePageSource` (`compile.ts:L4`), `pageViewerCode` (`compile.ts:L38`), `checkPageSource` (`validate.ts:L83`), `pageAbilities` (`validate.ts:L262`), the kit guide (`guide.ts`, 162 lines), the runtime (`runtime.tsx`) and `buildPageRuntime` (`runtime-build.ts:L9`). Reviews of saved pages: `rakazo:packages/core/src/pages/review.ts`.
- **Sandbox**: `SANDBOXED_ARTIFACT_CSP` (`rakazo:packages/core/src/computers/artifact-sandbox.ts:L13`: no network, inline script and style only, `data:` images and fonts, no forms, no base URL), `withSandboxedArtifactCsp` (L24), `PAGE_RUNTIME_PATH` (L35), `pageViewerDocument` (L42), and the bridge messages that the viewer handles (reply, ask, copy, link; L97–L138). Mobile renders pages in a WebView with JavaScript on and DOM storage, file access, cookies and new windows off, navigation limited to the page document (`rakazo:apps/mobile/components/media/sandboxed-html-preview.tsx`, 100 lines; `apps/mobile/app/page.tsx`; `apps/mobile/lib/pages/pages.ts`).
- **API** (`rakazo:apps/api/src/content/pages.ts`, 597 lines): `getPageSummary` L115, `listPages` L166, `getPage` L214, `renamePage` L262, `pinPage` L283, `setPageVisibility` L386, `removePage` L466, `readSharedPage` L530, image reads L546 and L574; siblings `page-collaboration.ts`, `page-revisions.ts`, `page-apps.ts`, `page-app-routes.ts`, `page-ask.ts`, `page-web-app.ts`. Shared pages are served under `/api/v1/pages/shared/` (`pages.ts` contract L115).
- **Limits** (`rakazo:packages/contracts/src/artifacts/pages.ts`): `PAGE_TITLE_MAX_LENGTH` 200 (L6), `PAGE_LIST_MAX_LIMIT` 60 (L7), `PAGE_SOURCE_MAX_BYTES` 256 KiB (L9), image names `^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$` (L25), `PAGE_IMAGE_PREFIX` `"image:"` (L26), `PAGE_IMAGES_MAX` 24 (L27), `PAGE_ICON_COLORS` (L38).

---

## 5. Invariants Lonora must reproduce

1. **INV-1** A run row is the queue. Starting work never depends on a job queue; it starts in the committing process right after commit, and recovery is by `runs:ready`, a 5 s scan and a 30 s leader reconciler.
2. **INV-2** Every run is created with a `clientNonce` that is unique per Space; a duplicate wake replays, never duplicates.
3. **INV-3** Run transitions follow §2.3 exactly; `completed` and `cancelled` are terminal.
4. **INV-4** Claim is a compare-and-set that increments `leaseFence`; every later run-scoped write (events, checkpoint, finalize, model change, effect claim) is conditioned on that fence.
5. **INV-5** The executor checks pause-pending and lease validity before handling each runtime event and stops on lease loss within about 1 s (signal) or the poll fallback.
6. **INV-6** The thread row lock serializes send, stop, answer, retry, steering claim and finalize.
7. **INV-7** One conversation per bot (`Thread.botId` unique). A message to a bot whose run is `QUEUE_HOLDING` steers it (same user) or becomes pending steering; running runs are never superseded; only queued `user`/`reaction` runs are.
8. **INV-8** Pending steering after finalize or pause becomes exactly one continuation run per origin+sender batch with the prompt "Respond to the user's steering context."
9. **INV-9** Clients never poll: the server sends a content-free signal after commit, clients re-read by cursor. Event `seq` is per thread and monotonic.
10. **INV-10** Tool calls and results never reach clients; they live in encrypted `toolHistory` and are used only to rebuild model context.
11. **INV-11** Progress events are transient and deleted at finalize or pause; replaying a finished thread shows no progress rows.
12. **INV-12** Finalize is one transaction: run status, final bot message, terminal event, attempt and task status, checkpoint and transient deletion, steering continuation.
13. **INV-13** Every tool call goes through one gate; there is no tool outside the approval policy (exempt lists are part of the policy).
14. **INV-14** Approval is bound to an effect whose key is run + tool + hash of the exact arguments; resume executes only the persisted approved request, matched on name/route, revision, args and live schema.
15. **INV-15** An effect found `executing` after a crash is `uncertain` and is not re-run blindly; the model is told the outcome is unknown.
16. **INV-16** The approval checker can only pass or ask; an error asks when the action is consequential.
17. **INV-17** Only the run's user answers an approval card, only through the card; typed chat never answers an approval. Unattended cards expire to denied.
18. **INV-18** A pause (ask, approval, takeover, secret) persists the turn checkpoint before the run leaves `running`; resume restores it and re-issues the pending call with the same `executionId`.
19. **INV-19** In a parallel batch interrupted by a crash, unresolved non-pending calls resume as uncertain error results.
20. **INV-20** Graceful shutdown hands a run back between steps: checkpoint first, then `running → queued`.
21. **INV-21** Model reasoning is never shown as reply text and never replayed to a different provider/model; only text deltas form the reply.
22. **INV-22** The system prompt is cache-stable; per-turn data goes in the last user message.
23. **INV-23** A run nobody waits on may reply exactly `NO_RESPONSE` and publishes nothing.
24. **INV-24** Each model call reserves its maximum cost before the HTTP attempt and settles in the same transaction as its usage record; an unknown price refuses the call.
25. **INV-25** Memory is whole Markdown documents committed with an expected revision; `remember` is all-or-none and capped by size.
26. **INV-26** Subagents are one level deep, ≤4 in parallel, run in a hidden thread and return exactly once as an untrusted `<helper_result>`.
27. **INV-27** Bot-to-bot messages stay in one Space, carry a hop count (≤100), run with the sender run's user, and a request's final reply returns automatically exactly once.
28. **INV-28** Routines and `bot_message` runs wait for a person's busy run on the same bot (≤5 min), then join it as steering.
29. **INV-29** Missed routine ticks are coalesced, not replayed; a routine retries at most once and pauses after 5 same-cause failures.
30. **INV-30** Secrets never enter model context or tool output; they are injected server-side by label and redacted from results.
31. **INV-31** The computer row exists for every bot, but the machine starts only on the first tool that needs it and sleeps when idle.
32. **INV-32** Completion pushes go to Space members; help, takeover and failure pushes go only to the run's user.

---

## 6. Constants and limits

| Constant | Value | Source |
|---|---|---|
| Run lease | 5 min | `rakazo:packages/adapters/src/runs/lifecycle/run-lifecycle.ts:L468` |
| `RUN_HEARTBEAT_MS` | 60000 | `rakazo:packages/adapters/src/runs/lifecycle/run-attempt.ts:L45` |
| `RUN_DRAIN_MS` | 5 min | `rakazo:packages/adapters/src/runs/wakeups/run-wakeup.ts:L35` |
| Queue-age warning | 30 s | `run-wakeup.ts:L26` |
| Recovery scan | every 5 s | `run-wakeup.ts:L291` |
| Reconciler interval | 30 s | `rakazo:packages/adapters/src/runs/wakeups/job-reconciler.ts:L19` |
| Reconciler routine lookahead | 60 s | `job-reconciler.ts:L23` |
| Abandoned queued lock | 5 min | `job-reconciler.ts:L29` |
| `RUN_SETUP_FAILURE_LIMIT` | 8 | `run-lifecycle.ts:L190` |
| Setup / outage backoff | `min(10 s, 250 ms·2^fence)` / `min(5 min, 15 s·2^n)` | `run-lifecycle.ts:L238-L248` |
| `CHAT_WAIT_MS` | 5 min | `rakazo:packages/adapters/src/runs/lifecycle/chat-wait.ts:L17` |
| Stuck work notify / expire | 4 h / 24 h | `rakazo:packages/core/src/runs/stuck-work.ts:L6-L10` |
| Takeover wait expiry | 30 min | `stuck-work.ts:L36` |
| Progress flush interval | ≥250 ms | `rakazo:packages/adapters/src/runs/turn/run-turn.ts:L247-L270` |
| SSE catch-up / poll fallback | 30 s / 400 ms | `rakazo:packages/db/src/threads/event-stream.ts:L17-L40` |
| `MODEL_STREAM_TIMEOUT_MS` (headers) | 120000 | `rakazo:packages/adapters/src/runtime/pi/pi-runtime-limits.ts:L7` |
| `MODEL_CONNECT_TIMEOUT_MS` | 30000 | `pi-runtime-limits.ts:L9` |
| `MODEL_STREAM_IDLE_TIMEOUT_MS` | 180000 | `pi-runtime-limits.ts:L15` |
| `DEFAULT_MODEL_STREAM_MAX_RETRIES` | 1 (0–5) | `pi-runtime-limits.ts:L16-L30` |
| `TOOL_RESULT_TEXT_LIMIT` | 12000 chars | `pi-runtime-limits.ts:L70` |
| `REASONING_MODEL_MAX_TOKENS` | 32768 (default max 4096) | `pi-runtime-limits.ts:L140` |
| Tool result recovery | 1 MB / result, 4 MB / attempt, 4096-byte pages | `rakazo:packages/adapters/src/runtime/context/tool-result-recovery.ts:L10-L12` |
| `MAX_SILENT_TOOL_CONTINUATIONS` | 3 | `rakazo:packages/adapters/src/runtime/pi/pi-runtime.ts:L137` |
| `MAX_SELF_RECOVERIES_PER_RUN` | 3 | `rakazo:packages/adapters/src/runtime/pi/pi-runtime-fallback.ts:L158` |
| `EMPTY_REPLY_RETRIES` | 2 | `pi-runtime-fallback.ts:L66` |
| Provider retry delays | 2 s, 8 s, 20 s | `pi-runtime-fallback.ts:L64` |
| `MAX_TOOL_CALLS_PER_TURN` | env; 0/unset = unlimited | `rakazo:packages/adapters/src/runtime/pi/tools/pi-runtime-tools.ts:L71-L75` |
| `ask_user` options | 2–4 unique, ≤80 chars | `pi-runtime-tools.ts:L497-L745` |
| Context rebuild thresholds | stale ≥16384 tokens; ≥8 stale images; cache off at ≥3000; 25% headroom | `rakazo:packages/adapters/src/runtime/context/runtime-context.ts:L187-L875` |
| Compaction | batch 50, window 50, transcript ≤40000, summary ≤20000, 120 s–8 min | A1 notes; see 01#1 |
| Turn transcript | ≤256000 chars; `HISTORY_FORMAT_VERSION` 5 | A1 notes |
| Approval checker timeout | 10 s (200–30000), 1 retry | C notes; `rakazo:packages/core/src/runs/action-approval.ts` |
| Checker argument limit | 8000 chars, else ask | C notes |
| Unattended approval expiry | 30 min (1 min–30 d) | env `UNATTENDED_APPROVAL_EXPIRE_AFTER_MS` |
| URL limit for site rules | 2048 | C notes |
| Bot memory | 4 KB (`RAKAZO_BOT_MEMORY_MAX_KB`) | `rakazo:packages/core/src/node/bot-memory-limit.ts:L5-L8` |
| Memory prompt budget | `max(32 KB, 4×cap)` | D notes |
| `remember` conflict retries | 3 | `rakazo:packages/adapters/src/runs/tools/run-tools-memory.ts:L104-L159` |
| External recall | ≤5 items | D notes |
| Scratchpad | ≤4 KB, ≤40 items, park after 14 d | D notes |
| Skill fields | name ≤80, description ≤2000, content ≤100000 | D notes |
| Bot instructions | ≤20000 chars, 20 versions | `rakazo:packages/db/src/bots/bot-instructions.ts:L14-L60` |
| `message_user` | ≤500 chars | `rakazo:packages/adapters/src/runs/lifecycle/user-progress.ts:L8` |
| `MAX_PARALLEL_SUBAGENTS` | 4 | `rakazo:packages/adapters/src/runtime/pi/tools/pi-runtime-subagent.ts:L3` |
| `BOT_MESSAGE_MAX_LENGTH` / `_MAX_HOPS` | 8000 / 100 | `rakazo:packages/core/src/bots/bot-messages.ts:L6`, `L17` |
| `MAX_ACTIVE_ROUTINES_PER_BOT` | 50 | `rakazo:packages/adapters/src/tools/schedule-tools.ts:L591` |
| Watch interval | 5–1440 min, default 15 | F notes |
| `LATE_ROUTINE_RUN_MS` | 15 min | `rakazo:packages/adapters/src/routines/routine-lateness.ts:L9` |
| `ROUTINE_RETRY_DELAY_MS` / next-run window | 12 min / 30 min | `rakazo:packages/adapters/src/runs/assembly/run-routines.ts:L47-L50` |
| `ROUTINE_FAILURE_PAUSE_AFTER` | 5 | `rakazo:packages/adapters/src/routines/routine-failure-pause.ts:L13` |
| Account-refusal backoff | 5 min → 24 h | F notes |
| Check-in interval / failed backoff / stale / park / items | 24 h / 7 d / 12 h / 14 d / 5 | `rakazo:packages/adapters/src/routines/strategic-initiative.ts:L15-L21` |
| Push recipients per batch | 5 | `run-notifications.ts` (`deliverChatNotice`) |
| Push title / body / payload | 100 / 180 chars / 3300 bytes | `rakazo:packages/adapters/src/notifications/expo-push.ts` |
| `call_user` cooldown / ring | 2 min / 45 s | H notes |
| `CALL_FAREWELL_TIMEOUT_MS` | 20000 | H notes |
| `DIRECT_TOOL_LIMIT` | 20 | `rakazo:packages/adapters/src/tools/lazy-tool-catalog.ts:L33` |
| Catalog search results | 10 | `lazy-tool-catalog.tool-definition.ts:L3-L91` |
| MCP tool timeout | 6 min | `rakazo:packages/adapters/src/mcp/remote-mcp.ts:L58` |
| MCP result / raw response cap | 1 MB / 16 MB | `mcp-result-limit.ts`, `mcp-response-limit.ts` |
| MCP discovery / backoff / session idle | 20 s / 30 s–5 min / 10 min | `rakazo:packages/adapters/src/mcp/mcp-connector.ts:L136-L145`; `remote-mcp.ts:L315` |
| `EXECUTION_LEASE_MS` (computer) | 5 min | `rakazo:packages/adapters/src/computers/computer-lifecycle.ts:L75` |
| `DEFAULT_SANDBOX_IDLE_MS` | 10 min (min 30 s, 0 = off) | `rakazo:packages/adapters/src/computers/computer-idle.ts:L42` |
| `DEFAULT_COMPUTER_MAX_ACTIVE_MS` | 2 h | `computer-idle.ts:L49` |
| `TAKEOVER_IDLE_GRACE_MS` | 30 min | `computer-idle.ts:L55` |
| Docker container | 2 GB, 2 CPU, 2048 pids, uid 1000 | G notes |
| Shell command | 5 min default, 60 min max | `rakazo:packages/core/src/node/sandbox-command.ts:L1-L2` |
| `web_fetch` / `web_search` | 8000 (≤50000) chars / 5 (≤10) results | `rakazo:packages/adapters/src/web/web-limits.ts:L3-L9` |
| `secret_request` timeout | 30 s | `rakazo:packages/adapters/src/secrets/bot-secret-request.ts:L205-L285` |
| Credit reservation bound | 0 < max ≤ 10000 USD | `rakazo:packages/db/src/billing/model-credits.ts:L191-L310` |
| Credit reconciler | 5 entries/tick; backoff `min(1 h, 30 s·2^n)`; review after 6 | E notes |
| `GRAPHILE_WORKER_CONCURRENCY` / job drain | 4 / 45 min | A2 notes |
| Supervisor port / control port | 7091 / 7070 | `rakazo:infra/sandboxes/supervisor/src/index.ts:L29`; G notes |

Rows whose source reads "A1/A2/C/D/E/F/G/H notes" were verified during research but are not re-cited to a line here; check the value at the pinned commit before relying on it.

---

## 7. Unresolved

1. **01#1 History compaction appears dormant.** The compaction job is enqueued only under context strategy `current` (`rakazo:packages/adapters/src/runs/lifecycle/run-complete.ts:L425-L449`; `rakazo:packages/adapters/src/runs/wakeups/background-job-handlers.ts:L482-L485`), but the default strategy is `retrieval`. Default: treat the `retrieval` strategy (append-only transcript, rebuild when forced, 8 recent exchanges) as the reference; compaction is optional.
2. **01#2 Event `seq` gaps.** It is not confirmed whether a fenced-out `insertEventAlone` can consume a `seq` without inserting a row. Default: clients treat `seq` as an ordered cursor and tolerate gaps.
3. **01#3 Checkpoint persistence frequency.** The runtime calls `onCheckpoint` before every tool; whether each capture is written to the database or only at pause and hand-back is not confirmed. Default: persist before every tool that is not read-only, and always at pause and hand-back.
4. **01#4 Exact trigger of `settleUncertainEffect`.** Default: when a new attempt meets an effect of an earlier attempt still `executing`, it becomes `uncertain`.
5. **01#5 Use of `failed → queued`.** The transition is allowed, but the user retry path creates a new run (`retryOfRunId`). Default: retries create a new run; `failed → queued` is unused.
6. **01#6 `thread.ask` and `thread.choice` events** have no emitter; asks travel inside `thread.message.created/updated`. Default: do not emit them.
7. **01#7 Durable `steps`/`progress` blocks.** When the runtime persists them in the final message is not confirmed. Default: progress is live-only; final messages carry text and interactive blocks.
8. **01#8 Runtime `checkpoint` and `subagent` events.** Defined in the event union; no emitter was confirmed for `checkpoint`. Default: checkpoints go through `onCheckpoint`; subagent state goes through the `subagent` card block.
9. **01#9 Approval mode default.** The Prisma column default and the "no row → auto" rule were read in different places. Default: no preference row means `auto`.
10. **01#10 Paying under `never` mode.** `planActionGate` checks `never` before purchase/mandatory, while `gateToolCall` checks paying earlier. Default: paying, card use and saved-login use always ask a person, in every mode.
11. **01#11 Metering of approval-checker calls** under hosted credits is not confirmed. Default: meter them like any model call on the run user's account.
12. **01#12 Credit pack amounts** differ between docs and code. Default: the code values in §4.6.
13. **01#13 Lease-change trigger SQL** (`lease_change_signals` migration) was not read. Default: a trigger on run status or lease columns notifies `run-lease:<runId>` after commit.
14. **01#14 Placement of stdio MCP servers** (API host process vs sandbox) is inferred, not confirmed. Default: they run on the server host, allowlisted by the operator.
15. **01#15 Inbound messaging-app flow** (`rakazo:apps/api/src/messaging/messaging-inbound.ts`) was not traced line by line. Default: it ends in `sendUserMessage` (`rakazo:packages/db/src/threads/events.ts:L435-L665`) exactly like an app message, with `originTrigger` set on steering.
16. **01#16 oRPC SSE framing** (`event`/`id`/`retry:` lines) was not read in the oRPC server encoder. Default: one `data:` line per event with the JSON payload; the client resumes by its own cursor.
