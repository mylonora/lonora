# 11 — COMMUNICATION AND MOBILE

**Scope.** How work becomes visible to people: durable events and the content-free realtime signal, the WebSocket `/api/ws/events` protocol, the `Message.blocks` typed union (Rakazo's block kinds plus two justified Lonora extensions), the encrypted `tool_history` that never reaches a client, transient live progress, asks and answers (approval, question, secret, choice, system cards), `message_user`, the `[Automated message from Lonora, not from the user]` label on the UI side, push notifications (FCM), notification preferences, unread state, attachments, the API endpoint plan (new / kept for the shipped APK / deleted), the Android Flutter client adaptation (chat, Pages, Billing), and turn-based voice. It implements decisions **D14, D15, D16**, the mobile side of **D20** (billing hold) and **D21** (Rakazo Pages), the complete removal of GenUI, and protected requirement **P-10** (private model reasoning is never shown as a conversational message).

**Depends on:** 00, 02, 03 (runs, executor, finalize, pause/resume, `billing_hold` failure), 04 (prompt text, automated label wording, voice note, block 23 `save_page`), 05 (approval gate, approval card content, effect ledger, 30-minute expiry, answers during a billing hold), 06 (`search_history`), 07 (billing config, balance, holds, `/api/billing`, `/api/usage`), 08 (routines, subagents, agent messages, groups, hold/resume), 09 (secrets, artifacts, MCP apps, **§Pages** backend: tables `ln_pages*`, tool `save_page`, page routes, page runtime), 10 (trading receipts, uncertain operations, owner manual close), 12, 14.

**Pinned commits:** Rakazo `a66c7260ea706b1342096a2a7c30850c1cdcad68`, Lonora `daee88175241ae10913f83d3a55612e4241145ee` (Codex branch `87394fe1b070214a7df135c86bd90cb9f57dcc05` noted where it touches this area).

Labels: **OWNER DECISION (2026-12-04)** marks a product decision of the owner that is authoritative where Rakazo differs; **UPSTREAM (verified)** marks Rakazo behaviour read in source at the pinned commit; `UNRESOLVED(11#n)` marks an upstream detail not verified in source, with the default to implement.

---

## 0. Decisions applied in this document

| ID | What this document makes concrete |
|---|---|
| D14 | Durable `ln_events` (global public `cursor` + per-thread `seq`), `NOTIFY` with `{cursor}` only, server re-read in batches of 200, no polling; `Message.blocks` typed union; `tool_history` encrypted and never sent; `thread.progress` transient events (250 ms) deleted at finalize/pause; ask blocks + `POST /api/threads/{id}/answer`; `message_user` ≤500 chars; push kinds `completion/failure/help/takeover` (Rakazo) plus `incoming_call` and `billing`; transport stays `/api/ws/events` with Rakazo frame semantics; GenUI and owner-action cards **DELETED** (§3.7). |
| D15 | Mobile-only. `apps/android` is the only client. FCM registration added. No web client. Remote polling (WorkManager) deleted. |
| D16 | Turn-based voice: STT → normal send/answer path with the voice note → reply → TTS; `call_user` / `end_call` tools. Realtime model voice bridge **DELETED**. |
| D20 (OWNER DECISION (2026-12-04), D.5–D.7) | Billing hold on the mobile side: the system-authored `billing_notice` block (§3.5.2), push and in-app notification kind `billing` (§8), refusal of approval **Allow** during a hold while **Deny** is always applied (§6.4, 05 §10), the Android **Billing** screen and hold banner (§11.6.3). The monthly subscription and the prepaid balance are two separate things, both paid by a staff-verified USDT (TRON TRC-20) transfer whose transfer id the owner submits in the app; the app offers no other way to pay. Ledger, holds and the billing API are specified in 07. |
| D21 (OWNER DECISION (2026-12-04), OD-5) | Rakazo Pages are **in scope**: the `page` block kind is ported (§3.3), and the Android app lists, opens (sandboxed WebView host with Rakazo's CSP and bridge rules), shares and follows pages in Lonora's visual identity (§11.6.2). Backend (tables `ln_pages`, `ln_page_versions`, `ln_page_images`, `ln_page_grants`, `ln_page_reader_states`, `ln_page_apps`, `ln_page_comments`, `ln_page_revision_requests`; tool `save_page`; routes `apps/api/.../routes/pages.py`) is owned by 09 §9. |
| GenUI (OWNER DECISION (2026-12-04), §C) | Complete removal of GenUI: components, contracts, renderers, compilers, prompts, APIs, client code. No recreation under another name and no parallel UI system. Rakazo Message Blocks and Rakazo Pages are the only structured UI. Trading information travels in native blocks (§3.4.1). Historical GenUI messages are migrated without losing meaningful content (§3.6). |
| P-10 | Thinking is published only as `thread.meta {activity:{thinking:bool}}`; reasoning text never enters `blocks`, `thread.progress`, push bodies or any client payload. |

Verdict summary (words from `12`):

| Lonora subsystem | Verdict |
|---|---|
| `lonora_bus.durable_events.stream_events` (0.1 s / 0.5 s polling) | **REPLACED** by LISTEN/NOTIFY latch + re-read |
| `ln_events` + `publish_committed` public cursor | **KEPT** (cursor), **CHANGED** (adds `seq`, `space_id`, `transient`, `public_cursor` column) |
| `/api/ws/events` handshake (`token,cursor,live` → `ready`) and 15 s ping | **KEPT** (protocol 2 adds frame types) |
| `GET /api/events/stream` (SSE) | **DELETED** (one transport) |
| `run.reply_started` / `run.delta` / `run.rich_partial` stream generations, `public_stream.py`, `stream_publication.py`, `model_metadata["reply_stream"]` | **REPLACED** by `thread.progress` transient events |
| `ln_messages.content`/`rich_content`/`ui_submit`/`ui_state`, role `tool` rows | **REPLACED** by `blocks` + `tool_history` |
| GenUI and visual responses (contracts, compiler, vocabulary, slots, submit, renderers, prompts, routes, Android `features/rich/genui|visual`) | **DELETED**, no successor UI system (§3.7) |
| Owner-action cards, Mandate card, Trade Approval card, Secret card routes | **DELETED** → ask blocks |
| Settle-uncertain-operation card | **REPLACED** by a system ask block (P-3 kept) |
| Execution Receipt card | **KEPT** as `trade_receipt` block |
| — | **INTRODUCED**: `page` and `app` blocks with the sandboxed WebView host; Pages screens (§11.6.2) |
| — | **INTRODUCED**: `billing_notice` block, `billing` push kind, Billing screen (§3.5.2, §8, §11.6.3) |
| Attention projection, attention view, `PUSH_CODES`, Expo push | **REPLACED** by Rakazo notifications (FCM) |
| `lonora_voice` realtime bridge, `/ws/voice`, WebRTC client | **DELETED** |
| Voice notes (transcribe then send) | **KEPT** (moved to `lonora_agent.voice`) |
| `ln_thread_prefs` | **KEPT** (mute, archive, pins, hidden-before); read state **MOVED** to `ln_thread_reads` |

---

## 1. Event model

### 1.1 Rakazo source

- `rakazo:packages/db/prisma/schema.prisma:L1561-1578` `model Event`: `threadId`, `seq` (unique per thread), `type`, `payload Json`, `runId`, `botId`, `createdAt`. `Thread.nextEventSeq` and `Thread.nextMessageSeq` are separate counters incremented in the inserting transaction (`schema.prisma:L1452-1488`).
- `rakazo:packages/db/src/threads/events.ts:L964-1022` `appendEventInTransaction`: allocates `seq` from `thread.nextEventSeq`; refuses a write from a run that lost its lease; refuses cancelled runs unless `allowCancelledRun`; sanitizes the payload; stamps `firstResponseAt` on the first activity event (`isActivityEvent` L1024).
- `rakazo:packages/db/src/threads/event-stream.ts:L32-40` `notifyRealtime`: after commit, best-effort `realtime.publish(threadTopic(threadId), JSON.stringify({ cursor }))`; content-free.
- `rakazo:packages/db/src/.../realtime.ts:L32-240` (path summarized in note H §3.2): one `LISTEN rakazo_events` connection per process; payload `{"topic":"thread:<id>","payload":"{\"cursor\":N}"}` (≤7,900 bytes); reconnect backoff 250 ms–10 s; on reconnect every subscriber receives an empty notify (= catch-up).
- `rakazo:packages/db/src/threads/event-stream.ts:L55-88` `followThreadEvents(threadId, cursor)`: loop `eventsAfter(seq, 200)` → yield mapped events → `latch.waitForChange(generation, catchUpMs)` with `catchUpMs = 30 s` when LISTEN is up, `400 ms` without it.
- `rakazo:packages/contracts/src/threads/events.ts:L4-52` `ProductEventType` (verified list): `thread.message.created`, `thread.cleared`, `thread.message.updated`, `thread.message.reaction`, `thread.progress`, `thread.artifact`, `thread.ask`, `thread.choice`, `thread.meta`, `thread.computer`, `thread.subagent`, `thread.cloud_agent`, `thread.call.ended`, `run.started`, `run.steering.claimed`, `run.checkpointed`, `run.waiting_input`, `run.completed`, `run.failed`, `run.cancelled`, `computer.status`, `computer.takeover.requested|granted|released`, `computer.command`, `memory.revised`, `routine.created|updated|fired`, `skill.teaching.started|stopped`, `skill.draft.created`, `skill.saved`, `effect.recorded`, `agent.tool.called`, `agent.tool.completed`, `effect.reconciled`, `usage.recorded`, `bot.spawned|updated|archived|deleted`, `group.created|updated|handoff`, `heartbeat` (never persisted, `seq: 0`).
- `ProductEventSchema` (`events.ts:L70-87`): `{id, spaceId, threadId, botId, seq, type, runId?, createdAt, payload}`; a `thread.meta` with an `activity` marker must be exactly `{activity:{thinking:boolean}}` and carry a `runId` (`ThreadActivityPayloadSchema`, "Never accepts provider reasoning content or partial messages").
- Every message write also appends `thread.message.created` whose payload copies the blocks, so a client can render from the event alone (`events.ts:L600-662` `sendUserMessage`; `messages.ts:L376-427`).

### 1.2 Lonora today

- `lonora:packages/db/src/lonora_db/schema.py:L461-486` `EventRow` (`ln_events`): `cursor` autoincrement PK, `owner_id`, `thread_id`, `agent_id`, `run_id`, `kind` (80), `payload` JSON, `created_at`. The delivery order is a **public cursor** stored inside the payload as `_ln_public_cursor`.
- `lonora:packages/db/src/lonora_db/events.py:L28-61` `publish_committed`: under `pg_advisory_xact_lock(1524053101)` assigns consecutive public cursors to committed-but-unpublished rows (≤1,000 per call) so a late commit never falls behind a reader. `events_after` (L76-88, limit ≤500, default 200), `current_event_cursor` (L91-101), `emit` (L104-123, inserts in the caller's transaction).
- `lonora:packages/bus/src/lonora_bus/durable_events.py:L10-27` `stream_events`: **polls** the database every 0.1 s for 5 s after activity, else every 0.5 s, per open socket.
- Kinds emitted today include `run.queued/leased/recovered/context_started/running/reply_started/delta/rich_partial/reply_committed/waiting_input/retry_scheduled/completed/failed/cancelled`, `message.created`, `tool.started/completed` (note L1 §4.2), plus `trading.*`, `watch.*`, `market.quote_updated`, `broker_identity.updated`, `cloud_charts.scene_updated`, `voice.*`, `session.closed`, `artifacts.updated`, `agent.updated`, `thread.updated/read/prefs_updated` (note L3 §11.5).

### 1.3 Verdict

**CHANGED.** Keep `ln_events` and the global public cursor (the WebSocket is per user across threads, so one global order is required; Rakazo's per-thread stream is the special case). Add Rakazo's per-thread `seq`. Replace polling with `LISTEN/NOTIFY` + an in-process latch. Payloads take Rakazo event shapes; kinds take Rakazo names with `bot.*` → `agent.*`.

### 1.4 Python specification

**Module `lonora_db.events`** (CHANGED):

```python
EVENT_BATCH = 200                       # re-read batch size (Rakazo eventsAfter(seq, 200))
NOTIFY_CHANNEL = "lonora_events"
PUBLICATION_LOCK = 1524053101           # unchanged advisory lock id

class EventAppendRefused(LonoraError): ...   # code "run_lease_lost" | "run_cancelled"

async def append_event(
    session: AsyncSession, *, space_id: str, kind: str, payload: dict,
    thread_id: str | None = None, agent_id: str | None = None, run_id: str | None = None,
    transient: bool = False, lease_fence: int | None = None, allow_cancelled_run: bool = False,
) -> EventRow:
    """Insert one event in the caller's transaction (port of appendEventInTransaction).
    1. If run_id and lease_fence: SELECT status, lease_fence FROM ln_runs WHERE id=:run_id FOR SHARE;
       refuse with run_lease_lost when lease_fence differs; refuse run_cancelled when status is
       'cancelled' unless allow_cancelled_run.
    2. If thread_id: UPDATE ln_threads SET next_event_seq = next_event_seq + 1 WHERE id=:thread_id
       RETURNING next_event_seq - 1  -> seq. (Row lock held to commit: per-thread order = seq order.)
    3. payload = sanitize_json(payload)  # drop NaN/Infinity, cap strings at 100,000 chars, no bytes
    4. INSERT ln_events(..., seq, transient, public_cursor=NULL).
    5. session.info.setdefault("lonora_notify", set()).add(space_id)
    """

def emit(...)  # kept as a thin compat wrapper for v1 code until Phase 9 (compat-shim(after v0.3.0))

async def publish_committed(session, force=False) -> int:
    """Unchanged algorithm, but writes the new column public_cursor instead of the JSON key and
    returns the highest public cursor assigned (0 when none)."""

async def events_after(session, *, space_ids: list[str], cursor: int,
                       thread_id: str | None = None, limit: int = EVENT_BATCH) -> list[EventRow]:
    """publish_committed(); SELECT ... WHERE space_id = ANY(:space_ids) AND public_cursor > :cursor
    [AND thread_id = :thread_id] ORDER BY public_cursor LIMIT min(limit, 500)."""

async def thread_events_after_seq(session, thread_id: str, seq: int, limit=EVENT_BATCH) -> list[EventRow]

async def delete_transient_run_events(session, run_id: str) -> int:
    """DELETE FROM ln_events WHERE run_id=:run_id AND transient (port of transientRunEventsWhere,
    rakazo:packages/db/src/threads/events.ts:L110-118). Called inside finalize and pause (03)."""
```

**Module `lonora_bus.realtime`** (NEW, replaces `durable_events.py`):

```python
class ChangeLatch:
    """Port of Rakazo's latch: generation counter + asyncio.Event per subscriber."""
    generation: int
    def bump(self) -> None
    async def wait_for_change(self, generation: int, catch_up_seconds: float) -> int

class RealtimeListener:
    """One asyncpg connection per process: LISTEN lonora_events.
    on notify {"topic": "space:<id>", "cursor": N}: bump every latch subscribed to that topic.
    on connection loss: reconnect with backoff 0.25 s doubling to 10 s; after reconnect bump ALL
    latches (empty notify = catch-up). listening: bool exposes health."""
    async def start(self) -> None
    def subscribe(self, topic: str) -> ChangeLatch
    def unsubscribe(self, topic: str, latch: ChangeLatch) -> None

async def notify_after_commit(db: Database, session_info: dict) -> None:
    """Call immediately after a writer's commit (best effort, never raises):
    open a short session, cursor = await publish_committed(session), then for each space id in
    session_info['lonora_notify']: SELECT pg_notify('lonora_events',
    json.dumps({'topic': f'space:{space_id}', 'cursor': cursor})). Payload must stay < 7,900 bytes;
    it never contains content."""

CATCH_UP_SECONDS_LISTENING = 30.0
CATCH_UP_SECONDS_NOT_LISTENING = 0.4
```

`notify_after_commit` is wired once: `lonora_db.client.Database.sessions()` gains an `after_commit` hook that calls it whenever `session.info["lonora_notify"]` is non-empty. Every writer (API routes, run executor, worker jobs) therefore notifies without extra code. The 30 s catch-up wait is a safety net for a lost notify, not polling of a quiet stream: it runs only while a WebSocket is open and reads at most one empty batch per 30 s.

**Wire envelope** (`lonora_contracts.events.ClientEvent`, NEW; Lonora envelope names kept, Rakazo fields added):

```json
{"cursor": 9123, "id": "evt-uuid", "kind": "thread.message.created", "space_id": "...",
 "thread_id": "...", "agent_id": "...", "seq": 41, "run_id": "...", "created_at": "2026-...Z",
 "payload": {...}}
```

`cursor` = public cursor (global order for the user's spaces), `seq` = per-thread order (null for thread-less events such as `trading.operation_updated`). Rakazo `type` → Lonora `kind`; `botId` → `agent_id`; `spaceId` → `space_id`.

**Event kinds (v2).** Rakazo names, with `bot.*` → `agent.*`. Kinds not listed are not emitted.

| Kind | Payload (Rakazo shape) | Transient | Emitted by |
|---|---|---|---|
| `thread.message.created` | `{message_id, role, author_kind, author_agent_id?, blocks, reply_to?, call_id?, automated}` | no | message insert (§3) |
| `thread.message.updated` | same, full blocks after the change | no | ask answered, receipt update, edit |
| `thread.message.reaction` | `{message_id, reactor, emoji|null}` | no | reactions route |
| `thread.cleared` | `{through_seq}` | no | `POST /threads/{id}/clear` |
| `thread.progress` | `{text}|{delta}` + `streaming:true` + `shown?`, or `{text, activity:true}`, or `{reset:true, text, activity:true}` | **yes** | §4 |
| `thread.meta` | `{activity:{thinking:bool}}` only (P-10) | **yes** | §4 |
| `thread.subagent` | `{agent_run_id, name, task, status, progress?}` | yes while running | 08 |
| `thread.computer` | `{state, text}` | yes | 09 |
| `thread.artifact` | `{artifact_id, name, mime_type}` | no | 09 |
| `thread.call.ended` | `{call_id, title, farewell, duration_seconds?}` | no | §12 |
| `run.started` | `{trigger, user_id}` | no | 03 claim |
| `run.steering.claimed` | `{message_ids}` | no | 03 |
| `run.checkpointed` | `{}` | yes | 03 |
| `run.waiting_input` | `{user_id, message_id}` | no | §6 pause |
| `run.completed` / `run.failed` / `run.cancelled` | `{}` / `{error_code, retryable}` / `{}` | no | 03 finalize |
| `agent.tool.called` / `agent.tool.completed` | `{name, execution_id}` / `{name, execution_id, ok}` — never arguments or results | **yes** | 03 tool wrapper |
| `computer.status`, `computer.takeover.requested|granted|released` | 09 shapes | no | 09 |
| `memory.revised`, `routine.created|updated|fired`, `skill.saved`, `skill.draft.created` | ids and names only | no | 06, 08 |
| `effect.recorded`, `effect.reconciled` | `{effect_id, tool, state}` | no | 05 |
| `agent.created|updated|archived|deleted` (Rakazo `bot.spawned|updated|archived|deleted`) | `{agent_id, name}` | no | 08 |
| `group.created|updated|handoff` | 08 shapes | no | 08 |
| `trading.operation_updated`, `trading.operation_resolved`, `trading.operation_answered`, `broker_identity.updated`, `cloud_charts.scene_updated` | unchanged Lonora payloads (10) | no | 10 (Lonora-only, thread-less) |
| `session.closed` | unchanged | no | auth |

Not emitted: `thread.ask`, `thread.choice` (no Rakazo emitter found; asks travel inside `thread.message.*`, UNRESOLVED(11#6)), `usage.recorded` (in Rakazo's `ProductEventType` list but no emitter exists at the pinned commit; usage is read from `GET /api/usage`, 07), `skill.teaching.*`, `thread.cloud_agent`, `computer.command` (not ported features), all v1 kinds listed in §1.2 except the trading ones. No billing or page event kind is added to `ln_events`: a saved page reaches clients as the `page` block of a `thread.message.created`, and billing and page-list changes reach open apps as transient `change` frames (§2.3), exactly like Rakazo's space change signals.

### 1.5 Data & migrations

Expand (Phase 1, Alembic `NNNN_events_seq_expand`):

```sql
ALTER TABLE ln_events ADD COLUMN seq INTEGER NULL;
ALTER TABLE ln_events ADD COLUMN space_id VARCHAR(36) NULL;
ALTER TABLE ln_events ADD COLUMN transient BOOLEAN NOT NULL DEFAULT false;
ALTER TABLE ln_events ADD COLUMN public_cursor BIGINT NULL;
ALTER TABLE ln_threads ADD COLUMN next_event_seq INTEGER NOT NULL DEFAULT 1;   -- 02 §4.2
CREATE UNIQUE INDEX CONCURRENTLY ln_events_thread_seq ON ln_events(thread_id, seq) WHERE seq IS NOT NULL;
CREATE INDEX CONCURRENTLY ln_events_space_public ON ln_events(space_id, public_cursor);
CREATE INDEX CONCURRENTLY ln_events_unpublished ON ln_events(cursor) WHERE public_cursor IS NULL;
CREATE INDEX CONCURRENTLY ln_events_run_transient ON ln_events(run_id) WHERE transient;
```

Backfill (`NNNN_events_seq_backfill`, batched 10,000 rows, idempotent): `public_cursor = (payload->>'_ln_public_cursor')::bigint`; `space_id` from the owner's personal space (08/02 §4.1 mapping `owner_id → space_id`); `seq` per thread = `row_number() over (partition by thread_id order by public_cursor)`; then `next_event_seq = max(seq)+1`. v1 code keeps reading the JSON key until the switch; during the expand window `publish_committed` writes both the column and the key. Contract (next release, first line `# deferred`): stop writing `_ln_public_cursor`, drop index `ln_events_owner_public_cursor`, drop `owner_id` (with all owner columns, Phase 9).

Retention: transient rows exist only while a run is active; finalize/pause deletes them in the same transaction (§4). A startup sweep in the reconciler (03) deletes transient rows of runs in a terminal state (crash leftovers).

### 1.6 Acceptance tests

- `test_event_seq_per_thread`: two concurrent writers on one thread get consecutive `seq` with no gap; commit order = seq order.
- `test_public_cursor_late_commit`: a transaction that commits after a later one never yields a public cursor below one already read (existing `test_durable_event_delivery.py` behaviour kept).
- `test_notify_content_free`: the NOTIFY payload parses to exactly `{"topic","cursor"}` and is < 7,900 bytes for any event.
- `test_no_polling`: with LISTEN up, an idle subscriber issues ≤1 `events_after` query per 30 s (count queries with an instrumented session).
- `test_listener_reconnect_catch_up`: dropping the LISTEN connection bumps all latches after reconnect; events written during the gap are delivered.
- `test_append_refused_after_lease_loss`: an event append with a stale `lease_fence` raises `run_lease_lost` and writes nothing.

---

## 2. WebSocket `/api/ws/events`, protocol 2

### 2.1 Rakazo source and the mapping

Rakazo has **no websockets**: `threads.subscribe` is an oRPC event iterator (`rakazo:packages/contracts/src/threads/threads-rpc.ts:L93-95`), served as SSE on `POST /rpc/threads/subscribe` with body `{"json":{botId|groupId, cursor}}`, frames `data: {"json": ProductEvent}` (`rakazo:apps/mobile/lib/api/api-live.ts` ~L130-281). The server handler (`rakazo:apps/api/src/routes/threads.ts:L187-217`) wraps `followThreadEvents` with `withHeartbeats(20 s)` and a session recheck every 10 s (`shared.ts:L212-283`), and filters events for background and peer threads (`thread-message-pages.ts:L192-268`). The client reconnects after 45 s idle. A separate per-user stream `notifications.subscribe` (`threads-rpc.ts:L254-267`) carries `ChatAlert {kind: completion|failure|help|takeover}` from the transient topic `chat-alerts:<userId>` (≤20 queued, `rakazo:packages/db/src/threads/chat-alerts.ts`) plus roster/space change signals.

| Rakazo | Lonora protocol 2 |
|---|---|
| `POST /rpc/threads/subscribe` per thread, SSE | one `wss://…/api/ws/events` per signed-in device, all threads of the user's spaces |
| body `{cursor}` = last thread `seq` from snapshot | hello `{protocol:2, token, cursor, live}` = last public cursor |
| `data: {"json": ProductEvent}` | text frame `{"type":"event", "event": ClientEvent}` (full payload, server re-read in batches of 200) |
| `heartbeat` event every 20 s, `seq 0`, never stored | `{"type":"ping"}` every 15 s (Lonora constant kept); never moves the cursor |
| session recheck 10 s | session recheck 5 s (Lonora `guarded_stream` kept) |
| `notifications.subscribe` `ChatAlert` stream | `{"type":"alert", "alert": ChatAlert}` frames on the same socket |
| space change signals on `notifications.subscribe` (`SpaceChangeKind`, `rakazo:packages/contracts/src/spaces/space.ts:L140-L160`, e.g. `"pages"`; mobile `usePageReviewSignals`, `rakazo:apps/mobile/lib/pages/page-review-reads.ts`) | `{"type":"change", "change": <kind>}` frames on the same socket; kinds `pages`, `routines`, `memory`, `preferences`, `artifacts` (Rakazo names) and `billing` (Lonora, OWNER DECISION (2026-12-04)) |
| background/peer forwarding filters | same filters, applied per event (§2.3) |
| client re-fetches snapshot after `run.waiting_input` and terminal events (`needsThreadSnapshotAfterEvent`, `core/src/messages/events.ts:L288`) | same rule in the Android reducer (§11.4) |
| reconnect after 45 s idle | same |

`00 D14` fixes "Rakazo frame semantics", so the server pushes full event payloads it re-read after the content-free signal; the client does not issue a GET per signal. `GET /api/threads/{id}/events?after=` exists for snapshot replay and gap healing (§10). See UNRESOLVED(11#1) for the wording difference with `02 §5.3`.

### 2.2 Lonora today

`lonora:apps/api/src/lonora_api/websocket/events.py:L64-121`: origin check; hello `{token, cursor, live}` within 10 s; `live:true, cursor:0` → `current_event_cursor`; sends `{"type":"ready","cursor"}`; then `stream_events` (polling) events as raw envelopes; `{"type":"ping"}` every 15 s (`PING_SECONDS`, L18); `guarded_stream` (L21-61) rechecks the session every 5 s and closes 1008 on rejection.

### 2.3 Python specification (`apps/api/src/lonora_api/websocket/events.py`, CHANGED)

```python
PING_SECONDS = 15
HELLO_TIMEOUT_SECONDS = 10
ALERT_QUEUE_MAX = 20
CHANGE_KINDS = frozenset({"pages", "routines", "memory", "preferences", "artifacts", "billing"})

async def events(socket: WebSocket) -> None:
    # 1. origin check (kept), accept, read hello within 10 s
    # 2. hello = {"protocol": 2, "token": str|None, "cursor": int>=0, "live": bool}
    #    protocol absent or 1 -> legacy projection (§2.4); any other value -> close 1008
    # 3. user = read_session(token); space_ids = member spaces of user
    # 4. if live and cursor == 0: cursor = current_event_cursor(space_ids)
    # 5. send {"type":"ready","cursor":cursor,"protocol":2}
    # 6. latch = realtime.subscribe(f"user:{user.id}") plus one latch per space topic
    # 7. loop:
    #      rows = events_after(space_ids, cursor, limit=EVENT_BATCH)
    #      for row in rows: if forward(row, user): send {"type":"event","event":client_event(row)}
    #                       cursor = row.public_cursor          # advance even when filtered
    #      if len(rows) == EVENT_BATCH: continue                  # drain without waiting
    #      drain alert queue -> {"type":"alert","alert":...}
    #      drain change queue -> {"type":"change","change":kind}   # deduplicated per kind
    #      generation = await latch.wait_for_change(generation, catch_up)  # catch_up per §1.4
    #      every 15 s without a frame: {"type":"ping"}
    # 8. guarded_stream unchanged: session recheck 5 s, close 1008 on revocation/expiry
```

`forward(row, user)` (pure, `lonora_agent.notifications.policy.forward_event`), port of `rakazo:apps/api/src/threads/thread-message-pages.ts:L192-268`:

1. Events of threads with `kind='helper'` are never forwarded (helper results return to the parent run; 08).
2. Background runs (trigger in `BACKGROUND_RUN_TRIGGERS`, today `tickets`; 03) forward only: `run.completed|failed|cancelled|waiting_input`, `computer.takeover.requested`, and `thread.message.created|updated` whose blocks contain an `ask` or `computer` block. Starts, progress, steps and final text are dropped.
3. Peer threads (agent-to-agent, 08) additionally let through `bot_message_sent`/`bot_message_received` blocks, asks and user-facing peer replies (`shouldForwardPeerThreadEvent`, L211-243).
4. Everything else in the user's spaces is forwarded.

**Change frames** (port of Rakazo's space change signals). `publish_change(user_ids, kind)` (`lonora_agent.notifications.policy`) puts `kind` on the transient in-process topic `changes:<user_id>` (same bounded queue as alerts, one entry per kind). A `change` frame carries no content and no ids; the app re-reads the affected screen's API. Writers: page create/rename/visibility/pin/delete/save and grant changes → `pages` to the page owner and its grantees (09 §9); every `billing_sync` that changes `hold_reason`, balance, subscription status or a payment status → `billing` to the installation owner (07); routine, memory, preference and artifact writes → their kinds (06, 08, 09). A change frame is never persisted; after a reconnect the app re-reads the inbox, the open screen and `GET /api/billing` (§11.4), so a missed frame loses nothing.

Close codes: `1000` normal; `1008` token rejected, protocol invalid, origin refused (kept); `1013` server draining (new; client reconnects with backoff).

### 2.4 Legacy projection for the shipped APK (`compat-shim(after v0.3.0)`)

A hello without `protocol` is a shipped APK (≤ the current release). The server serves it until the new APK is the minimum (`infra/release/compatibility.json`, §10.4):

- `ready` frame unchanged; `ping` unchanged.
- Every forwarded v2 event is sent in the v1 envelope `{cursor, kind, thread_id, agent_id, run_id, payload, created_at}` with `kind` prefixed `v2.` (for example `v2.thread.message.created`). The shipped app treats unknown kinds as "refetch the affected snapshot" (debounced; `lonora:apps/android/lib/state/realtime.dart`, note L3 §11.5), so it re-reads through the kept legacy GET endpoints (§10.3), which render blocks as plain text. No legacy stream kinds (`run.delta`, `run.rich_partial`) are produced.
- `alert` and `change` frames are not sent on protocol 1.

### 2.5 Acceptance tests

- `test_ws_protocol2_ready_then_events`: hello → `ready{cursor,protocol:2}` → an event committed after hello arrives as `{"type":"event"}` within 1 s without any poll.
- `test_ws_filters_background_and_helper`: a `tickets` run's progress and final text never reach the socket; its ask block does.
- `test_ws_ping_never_moves_cursor`, `test_ws_session_revoked_closes_1008` (kept from `tests/test_websocket_events.py`).
- `test_ws_legacy_projection`: a hello without `protocol` receives `v2.`-prefixed kinds only.
- `test_ws_change_frames`: a page rename sends `{"type":"change","change":"pages"}` to the owner's socket only; a hold set by `billing_sync` sends `change: billing` to the installation owner; frames carry no ids or amounts.

---

## 3. Messages and blocks

### 3.1 Rakazo source

- `rakazo:packages/db/prisma/schema.prisma:L1507-1547` `model Message`: `seq` (from `Thread.nextMessageSeq`), `role` (`user|bot|system`, `message-blocks.ts:L16`), `blocks Json`, `botId`, `authorUserId`, `replyToMessageId`, `replyQuote(s)`, `runId`, `clientNonce` (unique per thread), `searchTokens`, `toolHistory String` (encrypted JSON, **never sent to clients**), `pinnedAt`. `PrunedMessageNonce` (`L1549-1559`) keeps nonce dedupe after pruning.
- `rakazo:packages/contracts/src/threads/message-blocks.ts:L141-484` `MessageBlock = z.discriminatedUnion("kind", …)`. Counted at the pinned commit: **32 kinds** (00/02 say 31; see the final list below).
- `ToolStepCallSchema` (`L488-496`) and `ToolHistorySchema` (`L504-512`): `{steps: [{tool, calls:[{arguments?, result?, image?:{artifactId}, failed?}]} | null], transcript?}`; "Stored encrypted beside the message, never in its blocks, so clients never receive it. One entry per step of the message's steps blocks, in order." `splitToolHistory` (`packages/core/src/messages/events.ts:L479`) removes it from blocks before persistence.
- `rakazo:packages/contracts/src/threads/thread-message.ts:L44-61` `ThreadMessageSchema` (client DTO): `{id, threadId, seq, role, blocks, botId, author, replyTo/replyQuote(s), runId, callId, createdAt}`. `ThreadSnapshotSchema` (`thread.ts:L55-68`): `{cursor, messages, olderCursor, run, activeRuns, computer, members}`. `THREAD_MESSAGE_TEXT_MAX_LENGTH = 100000`, page size 100 (`apps/api/src/routes/shared.ts:L209`).
- `createThreadMessageInTransaction` (`rakazo:packages/db/src/threads/messages.ts:L376-427`): increments `nextMessageSeq`; marks `ThreadRead.unread` (agent messages: every member; user messages: other members; the author has read their own); splits `toolHistory`.
- Rakazo mobile does not show tool activity (`rakazo:docs/tool-activity.md` "Expo mobile — Not included. Mobile keeps hiding tool activity").
- `page` block (`message-blocks.ts:L437-L443`, UPSTREAM verified): `{kind:"page", pageId, version (int ≥1), title (≤ PAGE_TITLE_MAX_LENGTH = 200)}` — "A page the bot saved. Title and version are as sent; read the page for its latest." Written by `save_page` (`rakazo:packages/adapters/src/runs/tools/run-tools-pages.ts`). Mobile draws it as its own card with a live, scaled preview (`rakazo:apps/mobile/lib/pages/page-card.tsx`, `pagePreviewLayout`: scale 0.6, aspect 630/1200) and opens the latest version full screen (`rakazo:apps/mobile/app/page.tsx`).
- `app` block (`message-blocks.ts:L405-L418`, UPSTREAM verified): "An MCP server's app showing one tool call. The app's HTML is a hidden artifact; the arguments and result are what its view receives": `{kind:"app", artifactId, server ≤200, tool ≤200, toolArguments, toolResult, csp?, prefersBorder?}`. Mobile: `rakazo:apps/mobile/components/thread/mcp-app-card.tsx` (`MIN_HEIGHT 80`, `MAX_HEIGHT 560`, `START_TIMEOUT_MS 15000`; one tap, one action; tool calls from the view refused) inside the MCP app shell (`rakazo:packages/core/src/integrations/mcp-app.ts`, `MCP_APP_SHELL_HTML`, frame `sandbox="allow-scripts allow-forms"`).
- `meta` block `{kind:"meta", text}` (`message-blocks.ts:L272`): Rakazo's only system notice; server-worded English text in a `role:"system"` message (e.g. `rakazo:packages/db/src/runs/expire-stuck-run.ts:L117-L126`, `rakazo:apps/api/src/threads/thread-stop.ts:L180-L186`). Rakazo has **no** block for running out of model credits or for a lapsed subscription: it fails the run with an error string (`MODEL_CREDITS_EXHAUSTED_ERROR`, `MODEL_ACCESS_REQUIRED_RUN_ERROR`, `rakazo:packages/core/src/runs/run-error.ts:L48-L60`).
- Sandboxed HTML host (UPSTREAM verified): `rakazo:apps/mobile/components/media/sandboxed-html-preview.tsx` — WebView loading `source.html` with `baseUrl: "about:blank"`, `javaScriptEnabled`, `domStorageEnabled=false`, no file access, no multiple windows, no link preview, no third-party or shared cookies, `mixedContentMode="never"`, `cacheEnabled=false`, navigation allowed only to `about:blank` (pages) or `about:blank`/`about:srcdoc` (MCP app shell); the CSP `SANDBOXED_ARTIFACT_CSP` = `default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; media-src data: blob:; font-src data:; form-action 'none'; base-uri 'none'` (`rakazo:packages/core/src/computers/artifact-sandbox.ts:L13-L30`); messages from the document reach the host only through the WebView bridge (`FORWARD_WINDOW_MESSAGES`).

### 3.2 Lonora today

`lonora:packages/db/src/lonora_db/schema.py:L290-322` `MessageRow`: `role ∈ user|assistant|system|tool` (tool results stored as rows), `content` Text, `rich_content` JSON (GenUI/visual), `client_nonce` (unique per thread), `reply_to`, `attachment_ids`, `suggested_reply`, `edited_from`, `origin ∈ owner|ui_submit|ui_follow_up`, `ui_submit`, `ui_state`, `mentions`. GenUI: `lonora_contracts/{genui,genui_expr,genui_functions,genui_intents,visual_response}.py`, `lonora_db/genui_submit.py`, prompts `resources/prompts/genui_v2*.md`, Android `features/rich/genui/*`, `features/rich/visual/*`. Owner-action cards: `lonora_db/owner_actions.py` (1,352 lines), `secret_cards.py`, `trade_approvals.py`, `lonora_gateway/owner_cards.py`, Android `features/cards/*`.

### 3.3 Verdict: block kinds

Rakazo's `MessageBlock` union is the authority (OWNER DECISION (2026-12-04), §C). Lonora ports its kinds unchanged in meaning and adds a kind **only** where no Rakazo kind can carry a Lonora need; each addition is justified in §3.3.1.

| # | Rakazo kind | Lonora v2 | Notes |
|---|---|---|---|
| 1 | `text` (+`peerInline`) | **PORT** | Markdown; final reply text |
| 2 | `card` (`lines:{k,v}[]`) | **PORT** | key/value facts; no runtime writer in Rakazo or Lonora (parsed and rendered only) |
| 3 | `ask` | **PORT** + Lonora fields `trade_order`, `settle_operation` | universal interactive card (§6); the two fields are ask variants, not new kinds |
| 4 | `choice` | **PORT** (schema only; no runtime emitter, UNRESOLVED(11#6)) | rendered like a question ask |
| 5 | `app_connect` | **PORT** | connector authorization card (09) |
| 6 | `connect` | NOT PORTED | onboarding connect tile (Rakazo account onboarding; Lonora onboarding is the Cloud site) |
| 7 | `computer` | **PORT** | computer state card (09) |
| 8 | `voice_call` | **PORT** | call summary (§12) |
| 9 | `call_request` | **PORT** | agent rings the user (§12) |
| 10 | `meta` | **PORT** | small system line (stop notes, stuck work, voice-note failure) |
| 11 | `feedback_receipt` | **PORT** | `feedback` tool (09) |
| 12 | `routine_event` | **PORT** | routine created/changed/deleted row (08) |
| 13 | `delivery` | **PORT** | marks a user-role prompt that woke the agent; hidden in UI |
| 14 | `progress` | **PORT** | durable only where the runtime keeps one; hidden on mobile |
| 15 | `steps` | **PORT** | aligns with `tool_history.steps`; hidden on mobile |
| 16 | `subagent` | **PORT** | helper card (08) |
| 17 | `child_bot` | NOT PORTED | child-bot tools not ported (02#3) |
| 18 | `cloud_agent` | NOT PORTED | `cloud_agent_*` not ported (02 §6.2) |
| 19 | `skill_draft` | **PORT** | skill teaching drafts (06) |
| 20 | `chart` | **PORT** | `render_plot` Observable Plot spec, ≤5,000 rows; Lonora's chart capability (§3.4.1) |
| 21 | `products` | NOT PORTED | purchases not ported (02 §6.2) |
| 22 | `mcp_approval` | **PORT** | agent-added MCP server approval (09) |
| 23 | `import_setup` | NOT PORTED | Grok-bot import not ported |
| 24 | `image` | **PORT** | artifact reference |
| 25 | `file` | **PORT** | artifact reference |
| 26 | `app` | **PORT** | MCP app view of one tool call (09 produces it from an MCP App resource); rendered in the sandboxed WebView host (§11.5.1) |
| 27 | `tool_question` | **PORT** | MCP elicitation (09) |
| 28 | `page` | **PORT** (OWNER DECISION (2026-12-04), OD-5 / D21) | written by `save_page` (09 §9); card + full-screen page (§11.6.2) |
| 29 | `handoff` | **PORT** | group handoff (08) |
| 30 | `channel_message` | **PORT** | group message delivered into a member agent's thread (08) |
| 31 | `bot_message_sent` | **PORT** as `agent_message_sent` | 08 naming (`toBotId`→`to_agent_id`) |
| 32 | `bot_message_received` | **PORT** as `agent_message_received` | 08 naming |
| L1 | — | **`trade_receipt`** (Lonora extension) | broker-confirmed execution (§3.5.1) |
| L2 | — | **`billing_notice`** (Lonora extension, OWNER DECISION (2026-12-04)) | system notice of a billing hold (§3.5.2) |

Unknown kinds in stored data are preserved verbatim by the server and rendered as nothing by the app (forward compatibility).

#### 3.3.1 Why exactly two extensions

| Need | Existing kinds considered | Why they do not fit | Decision |
|---|---|---|---|
| A broker-confirmed execution record | `text` (agent prose), `card` (k/v lines), `meta` (system line) | The record must be **system-authored broker facts only**, carry the `operation_id` that makes it idempotent with `ln_execution_receipts` (backfill and `post_receipt` share one key), keep decimal fields exact, carry the `simulation` flag, and keep the shipped rule that it "never reads as verified before the account state was read back". `card` has no identity, no types and no author guarantee; `text`/`meta` are prose. Reusing `card` would also make a receipt indistinguishable from any future card. | `trade_receipt` |
| Telling the user that nothing ran because of a billing hold | `meta` (Rakazo's only system notice); Rakazo's run-failure strings | `meta` is a fixed English server sentence with no structure: the Arabic-first app cannot localize it, cannot attach the **Top up** / **Renew** action that opens the Billing screen, cannot tell `balance` from `subscription`, and cannot mark which of the user's actions did not run. Rakazo's failure string exists only on a run; during a hold **no run is created** for a new message, so there is nothing to fail. | `billing_notice` |
| Account information, positions, charts, approvals, results, uncertain operations | — | Covered by native kinds (§3.4.1). | no new kind |

### 3.4 Python specification: `lonora_contracts.blocks` (NEW)

Pydantic v2 discriminated union, snake_case wire names (the Rakazo camelCase fields map 1:1: `approvalEffectId` → `approval_effect_id`, `detailFormat` → `detail_format`, `answerMessageId` → `answer_message_id`, …). `model_config = ConfigDict(extra="forbid")` for blocks the server writes; reading stored JSON uses `extra="ignore"` through `parse_blocks_lenient()`.

```python
class TextBlock(BaseModel):      kind: Literal["text"]; text: str; peer_inline: Literal[True] | None = None
class CardLine(BaseModel):       k: str; v: str
class CardBlock(BaseModel):      kind: Literal["card"]; lines: list[CardLine]
class AskAction(BaseModel):      id: str; label: str; outcome: Literal["created","cancelled"] | None = None
class TradeOrderFacts(BaseModel):            # Lonora extension, filled by the server from tool args (05/10)
    account_label: str; symbol: str; side: Literal["buy","sell"]; volume: Decimal
    order_type: str; entry: Decimal | None = None; stop_loss: Decimal | None = None
    take_profit: Decimal | None = None; simulation: bool = False
class SettleOperation(BaseModel):            # Lonora extension: uncertain operation (P-3, 10)
    operation_id: str; account_label: str; summary: str
class AskBlock(BaseModel):
    kind: Literal["ask"]; text: str
    detail: str | None = None; detail_format: Literal["text","code"] | None = None
    actions: list[AskAction] | None = None
    approval_effect_id: str | None = None            # 05: ties the card to ln_external_effects
    outgoing_draft: OutgoingDraft | None = None       # 09 (message-sending tools)
    instruction_update: InstructionUpdate | None = None   # 06 update_agent undo
    settings_update: SettingsUpdate | None = None
    routine_update: RoutineUpdate | None = None       # 08
    input: Literal["text","secret"] | None = None
    purpose: str | None = None; credential: dict | None = None   # 09 secret_request
    one_time_code: dict | None = None; login_fields: list[str] | None = None
    site: str | None = None
    trade_order: TradeOrderFacts | None = None        # Lonora
    settle_operation: SettleOperation | None = None   # Lonora
    status: Literal["pending","answered"] | None = None
    answer: str | None = None; answer_message_id: str | None = None
    dismissed: Literal[True] | None = None; expired: Literal[True] | None = None
    remembered: Literal[False] | None = None
class ChoiceBlock, AppConnectBlock, ComputerBlock, VoiceCallBlock, CallRequestBlock, MetaBlock,
      FeedbackReceiptBlock, RoutineEventBlock, DeliveryBlock, ProgressBlock, StepsBlock,
      SubagentBlock, SkillDraftBlock, ChartBlock, McpApprovalBlock, ImageBlock, FileBlock,
      ToolQuestionBlock, HandoffBlock, ChannelMessageBlock, AgentMessageSentBlock,
      AgentMessageReceivedBlock: ...       # fields exactly as rakazo message-blocks.ts L141-484
class PageBlock(BaseModel):                  # rakazo message-blocks.ts L437-443
    kind: Literal["page"]; page_id: str; version: PositiveInt
    title: Annotated[str, StringConstraints(max_length=PAGE_TITLE_MAX_LENGTH)]
class AppBlock(BaseModel):                   # rakazo message-blocks.ts L405-418
    kind: Literal["app"]; artifact_id: str
    server: Annotated[str, StringConstraints(max_length=200)]
    tool: Annotated[str, StringConstraints(max_length=200)]
    tool_arguments: dict; tool_result: dict           # result as the agent got it, credentials redacted (09)
    csp: McpAppCsp | None = None; prefers_border: bool | None = None
class TradeReceiptBlock(BaseModel):
    kind: Literal["trade_receipt"]; operation_id: str; account_label: str; symbol: str
    action: str; volume: Decimal | None; price: Decimal | None; stop_loss: Decimal | None
    take_profit: Decimal | None; broker_ticket: str | None; executed_at: datetime
    simulation: bool = False       # exact field list owned by 10, UNRESOLVED(11#5)
class BillingNoticeBlock(BaseModel):         # Lonora extension (§3.5.2); never written by a model
    kind: Literal["billing_notice"]
    reason: Literal["balance", "subscription"]       # ln_credit_accounts.hold_reason at write time (07)
    stopped: Literal["message", "run", "approval"]   # what did not happen: a new message's run,
                                                     # a running run, or an allowed approval
    run_id: str | None = None                        # the run stopped or refused, when there is one

MessageBlock = Annotated[Union[TextBlock, CardBlock, AskBlock, ...], Field(discriminator="kind")]

MAX_TEXT = 100_000          # THREAD_MESSAGE_TEXT_MAX_LENGTH
MAX_CHART_ROWS = 5_000      # MAX_CHART_DATA_ROWS
MAX_APPROVAL_DETAIL = 4_000 # MAX_APPROVAL_DETAIL_LENGTH (approval-ask.ts)
MESSAGE_PAGE_SIZE = 100
PAGE_TITLE_MAX_LENGTH = 200   # rakazo packages/contracts/src/artifacts/pages.ts L6

def blocks_plain_text(blocks: list[MessageBlock]) -> str:
    """Derived plain text (port of messageBlocksText): text blocks joined by blank lines; ask ->
    text + detail; card -> 'k: v' lines; trade_receipt -> one fact line; image/file -> name;
    chart -> name; page -> title; app -> server name; billing_notice -> the English catalog
    sentence of §3.5.2; steps/progress/delivery/meta -> ''. Used for ln_messages.content
    (search, previews, push bodies, legacy projection). Never includes tool_history, an app's
    tool arguments/results, or a page's source."""

def split_tool_history(blocks: list[dict]) -> tuple[list[dict], ToolHistory | None]
```

**Message DTO** (`lonora_contracts.threads.ThreadMessage`): `{id, thread_id, seq, role: "user"|"agent"|"system", author_kind, author_agent_id?, author_user_id?, blocks, reply_to?, reply_quote?, run_id?, call_id?, automated, created_at, reactions}`. Role mapping from Rakazo: `bot` → `agent`. The DTO is built by one function `message_dto(row)` that **never reads `tool_history`**; a unit test asserts that `tool_history` cannot appear in any API response model (schema introspection of every route's response model).

**`lonora_db.messages.create_message_in_transaction`** (CHANGED; port of `createThreadMessageInTransaction`):

```python
async def create_message_in_transaction(
    session, *, thread: ThreadRow, role: str, author_kind: str, blocks: list[dict],
    author_agent_id=None, author_user_id=None, run_id=None, client_nonce=None, reply_to=None,
    call_id=None, automated=False, lease_fence=None,
) -> MessageRow:
    # 1. dedupe: existing row with (thread_id, client_nonce) or ln_pruned_message_nonces hit -> return it
    # 2. blocks, tool_history = split_tool_history(blocks); validate blocks (strict)
    # 3. redact run secrets from blocks (09 SecretScan) before write
    # 4. seq = UPDATE ln_threads SET next_seq = next_seq + 1 ... RETURNING
    # 5. INSERT ln_messages(blocks, content=blocks_plain_text(blocks),
    #        tool_history=cipher.seal(tool_history, aad=message_id) if tool_history else NULL, ...)
    # 6. unread marks in ln_thread_reads (§8.6)
    # 7. append_event(kind="thread.message.created", payload={message_id, role, author_kind,
    #        author_agent_id, blocks, reply_to, call_id, automated}, run_id, lease_fence)
```

**`tool_history` encryption.** `lonora_security.secrets.SecretCipher` switched to AES-256-GCM (09) with AAD = the message id; stored as BYTEA. Read only by `lonora_agent.runtime.history.to_history()` (03) when rebuilding model context. No route, export, search index, push or log line reads it. Blocks themselves are stored as plain JSONB (Rakazo seals blocks per space; Lonora relies on database-level encryption at rest; UNRESOLVED(11#2)).

#### 3.4.1 Trading information in native blocks (OWNER DECISION (2026-12-04), §C)

Trading information uses the ported kinds. No tool, prompt or renderer may introduce a trading widget vocabulary.

| Trading information | Carried by | Written by |
|---|---|---|
| Account information (balance, equity, margin, broker identity), positions, orders, history | `text` (Markdown, tables allowed) in the agent's reply, built from `trading` tool results (10) | the agent's final reply (§5) |
| A lasting dashboard of accounts, positions, performance or analytics | `page` (a page the agent saves with `save_page` and updates later) | `save_page` (09 §9) |
| Charts of prices, equity or performance | `chart` (`render_plot` spec + data) and `image` (chart snapshot artifact) | `render_plot` (09), `chart_snapshot` (10) |
| A trade waiting for the person | `ask` with `approval_effect_id` + `trade_order` facts | approval gate (05), `trading` card summary (10 §2.3) |
| A broker-confirmed execution result | `trade_receipt` | `post_receipt` (§3.5.1, 10) |
| An operation whose result is unknown | system `ask` with `settle_operation` | `raise_settle_operation_ask` (§6.5, P-3) |
| A financial tool's error or refusal (limits, broker rejection) | the agent's `text` reply, from the tool result | the agent (10 §7.4 texts) |

### 3.5 System-authored messages: `trade_receipt` and `billing_notice`

Both kinds are written only by server code in a `role="system"`, `author_kind="system"`, `automated=True` message; no tool, model output or API body can create them (`create_message_in_transaction` refuses them unless `author_kind == "system"`).

#### 3.5.1 `trade_receipt`

`lonora:packages/db/src/lonora_db/execution_receipts.py:L127-167` `post_receipt` stays the single place that posts a receipt for a confirmed operation (keyed by `operation_id`, `ON CONFLICT DO NOTHING`). In v2, in the same savepoint where it inserts `ln_execution_receipts`, it also calls `create_message_in_transaction(role="system", author_kind="system", blocks=[TradeReceiptBlock(...)], client_nonce=f"receipt:{operation_id}", automated=True)` in the thread it already chooses (`_posting_thread`, falling back to the agent named "Lonora"'s thread per 08, or none). A receipt has no actions. Broker facts only; "never reads as verified before the account state was read back" (Android `execution_receipt_card.dart` rule, kept).

#### 3.5.2 `billing_notice` (OWNER DECISION (2026-12-04), D.5)

Module `lonora_agent.notifications.billing_notice` (NEW). The hold itself (`hold_reason`, `hold_since`) is owned by 07; this module only writes the visible notice. No model is called.

```python
BILLING_NOTICE_TEXT = {   # (reason, stopped) -> (i18n key, English default); the app renders its own
                          # localized string by key; message keys and texts are 07 §4.11.6's
  ("balance", "message"):       ("billing.notice.balance", "Not started: your balance is too low. Top up to continue, then send your message again."),
  ("subscription", "message"):  ("billing.notice.subscription", "Not started: your subscription has ended. Renew it to continue, then send your message again."),
  ("balance", "run"):           ("billing.notice.balance.run", "Stopped: your balance is too low. What was already done stays done. Top up, then send your request again."),
  ("subscription", "run"):      ("billing.notice.subscription.run", "Stopped: your subscription has ended. What was already done stays done. Renew it, then send your request again."),
  ("balance", "approval"):      ("billing.notice.balance.approval", "Not done yet: your balance is too low. Top up, then tap Allow again."),
  ("subscription", "approval"): ("billing.notice.subscription.approval", "Not done yet: your subscription has ended. Renew it, then tap Allow again."),
}

async def post_billing_notice(session, *, thread: ThreadRow, reason: str, stopped: str,
                              run_id: str | None, hold_since: datetime) -> MessageRow:
    """One system message [BillingNoticeBlock(reason, stopped, run_id)] in `thread`.
    Idempotent by client_nonce:
      stopped == "message":  f"billing:{hold_since:%s%f}:message"      -> one per thread per hold
      stopped == "run":      f"billing:{run_id}:run"
      stopped == "approval": f"billing:{run_id}:approval:{hold_since:%s%f}"
    Unread: marked for 'run' and 'approval' (the user may not be looking); not for 'message'
    (the sender is in the chat). Never pushed per message: the hold pushes once (§8).
    Excluded from model context: 03's history builder skips system messages whose blocks are
    only billing_notice, so the notice is never replayed to a model after the hold."""
```

Call sites:

| Situation (D.5) | Caller | `stopped` |
|---|---|---|
| A user message arrives while `hold_reason` is set: the message is stored as usual, **no run is created** | `POST /threads/{id}/messages`, `/follow-up` (§10.1) and the voice send path (§12) | `message` |
| A running run's next reservation is refused with `billing_hold` (03 §3.6, 07) | 03 `fail_run` with `error_code='billing_hold'` | `run` |
| A run claimed during a hold (queued run that slipped past the hold job, or a paused run woken by a Deny or an expiry) | 07 `admit_run`, called by 03's executor after claim | `run` (person-triggered runs only) |
| A queued run not yet started is cancelled with `error_code='billing_hold'` | 07 `cancel_queued_runs`, called by the hold transition (`set_hold`, 07 §4.11.1; 08 §3.11) | `run` (only for runs started by a person, `trigger ∈ {user, follow_up, reaction}`; routine and background runs are recorded in their history, 08) |
| **Allow** or **Always allow** pressed on an approval card during a hold (and any other answer that would resume a run: question, choice, secret) | answer endpoint (§6.4, 05 §10.4) | `approval` |

The text the user sent is never lost: it stays as a normal user message, is not replayed when the hold ends, and the user sends again (D.5). Pages, conversations, approvals and everything else stay; a hold deletes nothing.

### 3.6 Data & migrations

| Step | Migration | SQL / action |
|---|---|---|
| Expand | `NNNN_messages_blocks_expand` | `ADD COLUMN blocks JSONB NULL`, `tool_history BYTEA NULL`, `run_id VARCHAR(36) NULL`, `author_kind VARCHAR(16) NULL`, `author_agent_id VARCHAR(36) NULL`, `author_user_id VARCHAR(36) NULL`, `automated BOOLEAN NOT NULL DEFAULT false`, `call_id VARCHAR(100) NULL`; relax `CHECK role` to `('user','assistant','agent','system','tool')`; create `ln_pruned_message_nonces(thread_id, client_nonce, pruned_at, PRIMARY KEY(thread_id, client_nonce))`; create `ln_thread_reads` (§8.6). |
| Backfill | `NNNN_messages_blocks_backfill` (batched by `id`, resumable, idempotent: rows with `blocks IS NOT NULL` are skipped) | Every non-`tool` row gets `blocks = legacy_blocks(row)` (§3.6.1); `assistant` → `role='agent'`, `author_kind='agent'`, `author_agent_id=agent_id`; `user` → `author_kind='user'`; `system` → `author_kind='system'`. `tool` rows: grouped by run into the next agent message's `tool_history.steps` as `{tool, calls:[{arguments, result}]}` and sealed; the tool rows are then marked for deletion. Messages whose `origin` is `ui_submit`/`ui_follow_up` become `author_kind='user'`, `automated=true`. Execution receipts with a thread get a `trade_receipt` message inserted at their `timeline_seq` position (seq kept by inserting with the receipt's recorded `timeline_seq` when free, else appended). `content` is rewritten to `blocks_plain_text(blocks)` only when the check of §3.6.2 passes for that row. |
| Switch | code | v2 reads/writes `blocks`; `content` becomes derived. No v2 code path reads `rich_content`, `ui_submit` or `ui_state`. |
| Contract | `# deferred` (Phase 9 + 1 release) | Before the drop, `rich_content`, `ui_submit`, `ui_state` of every row are written into the pre-contract deployment backup and into the account data export as `legacy_rich_content.jsonl` (`{message_id, thread_id, created_at, rich_content, ui_submit, ui_state}`; 14). Then drop `rich_content`, `ui_submit`, `ui_state`, `suggested_reply`, `origin`, `attachment_ids`; delete `role='tool'` rows; restore `CHECK role IN ('user','agent','system')`. |

#### 3.6.1 `legacy_blocks(row)` — converting historical messages (GenUI included)

Pure function in `lonora_db.migrations_support.legacy_blocks` (deleted with the contract release). It is the only code in v2 that reads the v1 GenUI/visual shapes, and it reads them as plain JSON (`dict`/`list`), never through the deleted contracts.

1. `rich_content IS NULL`: `[text(content)]` (omitted when `content` is blank) + one `image`/`file` block per `attachment_ids` entry (MIME and name from `ln_artifacts`; `audio/*` → `file`).
2. `rich_content` present: walk `rich_content.parts` in order and append:

| v1 part | v2 blocks |
|---|---|
| `{type:"text", text}` | `text` |
| `{type:"voice", artifact_id, …}` (owner voice note) | `file` block for the audio artifact; the transcript is the row's `content` and becomes a `text` block (step 3) |
| `{type:"call", direction, duration_seconds, missed}` (call log) | `meta`: `Missed call` / `Call, {m} min` (`incoming`/`outgoing` prefix `Incoming` / `Outgoing`) |
| `{type:"command", name, argument, skill_name}` | `text`: `/{name} {argument}` (`/skill {skill_name} {argument}` for skills) |
| `{type:"ui", document}` with `document.v == 2` (GenUI card) | `text` built from: `**{title}**`, `sub`, `fallback`, `why` (each on its own line when present) and one line per resolved fact `{key}: {value}` (+ ` ({source}, {observed_at})` when present); a `Slot` block naming a deleted record (`trade_approval`, `settle`, `mandate`, `secret`) adds the line `(card no longer available)`; interactive state (`state`, `calc`, `Delivery`) is dropped |
| `{type:"ui", document}` v1 `VisualDocument` | depth-first walk of `root`: `heading` → `## text`; `text` → text; `metric` → `{label}: {value}{unit}`; `badge` → `[{label}]`; `progress` → `{label}: {value} / {maximum}`; `table` → Markdown table (headers = `fields[].label`, ≤100 rows); `list` → `- ` lines of child texts; `timeline`/`diagram` → one line per vertex label and `a → b` per edge; `card`/`column`/`row`/`grid`/`container`/`disclosure` → recurse (`label` as `### label`); `tabs` → `### {option label}` then the matching child; `chart` with `chart_kind` `line`/`bar` → a `chart` block `{name: label or "Chart", spec: {"marks":[{"type": "lineY"|"barY", "x":"label", "y":"value"}]}, data: points}`; `chart` `pie` → Markdown table `label | value`; `image` → `image` block for `artifact_id`; `button`, `select`, `checkbox`, `slider`, `input`, `form`, `divider`, `icon` → nothing (controls carry no content). Facts in `document.facts` used by nodes are already resolved values (`visual_fact_unresolved` was rejected at write time). All produced text is concatenated into **one** `text` block per `ui` part, followed by its `chart`/`image` blocks. |
| unknown part type | `text` with its `text` field if any, else nothing |

3. If `content` (whitespace-normalized) is non-empty and is not contained in `blocks_plain_text(blocks)` (whitespace-normalized), prepend `text(content)`. This keeps every word the user ever saw in the v1 text view, including GenUI fallbacks the v1 server wrote into `content`.
4. Attachments (`attachment_ids`) not already referenced by an `image`/`file` block are appended as in step 1.
5. Result validated with the strict v2 union; a block that fails validation (for example a converted chart over 5,000 rows) is replaced by its Markdown text form.

#### 3.6.2 Customer data rule (P-8)

- For every non-`tool` row: `normalize(content_before) ⊆ normalize(blocks_plain_text(blocks))` — the backfill refuses to switch while any row fails, and reports the row ids (no content).
- Interactive GenUI state (`ui_state`, unsent form values) is not content and is not converted; it is kept in the export of §3.6 (contract step) only.
- The original `rich_content` JSON stays in its column until the contract release and is then preserved in the backup and the account export; nothing is dropped before that release.

### 3.7 GenUI removal (OWNER DECISION (2026-12-04), §C)

GenUI is removed completely. Rakazo Message Blocks (schemas, generation, rendering, interaction lifecycle, security boundaries) and Rakazo Pages are the authority for every structured thing the app shows.

**Deleted (code, data paths and tests):**

| Layer | Lonora paths (`lonora:` at the pinned commit) |
|---|---|
| Contracts | `packages/contracts/src/lonora_contracts/genui.py`, `genui_expr.py`, `genui_functions.py`, `genui_icons.py`, `genui_intents.py`, `visual_response.py`, `visual_values.py`; TS `packages/contracts/src/genui.ts`, `genui-catalog.ts`; `packages/core/src/genui/*` (`expr`, `functions`, `input`, `limits`, `markdown`, `spec`, `submit`) |
| Compiler, vocabulary, policy | `packages/agent-runtime/src/lonora_agent/genui_compile.py`, `genui_capabilities.py`, `genui_vocabulary.py`, `display_bindings.py`, `visual_response.py`, `skills/visual_policy.py`; `scripts/export_genui_catalog.py` and its line in `scripts/build.sh` |
| Prompts | `packages/agent-runtime/resources/prompts/genui_v2.md`, `genui_v2_teaching.md` (and every prompt line that teaches cards, see 04) |
| Persistence and submit | `packages/db/src/lonora_db/genui_slots.py`, `genui_submit.py`, `rich_response.py`; the `rich_content` write paths in `tool_loop.py`, `executor.py`, `collaboration/outcome_return.py`, `messages.py`, `streaming.py`, `call_log.py` |
| Streaming | `run.rich_partial` and the incremental visual stream |
| API | `/threads/{id}/messages/{mid}/ui-state/{part}/unlock` and every `ui_submit` / `ui_follow_up` origin (§10.2) |
| Android | `lib/features/rich/genui/*`, `lib/features/rich/visual/*`, `rich_content_view.dart`, `rich_actions.dart`, `rich_slider.dart`, `rich_parts.dart`, `rich_strings.dart` (strings still used by kept widgets move to `lib/l10n`) |
| Docs | `docs/genui.md`, `docs/owner-actions.md`: moved to `docs/archive/` with the superseded banner (historical only; 12 §9.16, 13 §3.2) |
| Tests and fixtures | `tests/test_genui_*.py`, `tests/test_visual_*.py`, `tests/test_native_visual_policy.py`, `tests/core/genui-*.test.ts`, `tests/fixtures/genui/*`, `tests/test_chart_visual_runtime.py`, `tests/check_chart_visual_observation.py`, `tests/check_genui_summary_migration.py`, `tests/test_incremental_visual_stream.py`, Android `test/features/rich/genui_*`, goldens `genui_form_*.png`, GenUI/visual cases of `rich_golden_test.dart` and their golden PNGs (complete list: 12 §9.16, §11.3) |

**Not recreated.** There is no successor under another name: no tool that emits a UI document, no block kind that carries a component tree, a layout, an expression language, bound state or form controls, no server-driven widget catalog, and no second renderer beside the block renderers and the Pages host. An agent produces visible output only through Rakazo's mechanisms: reply text (Markdown), `render_plot` → `chart`, `save_page` → `page`, MCP App resources → `app`, files and images → `image`/`file`, and the ask variants of §6. A guard test (`test_no_genui_left`) fails the build if any module, route, prompt file, Dart file or block kind named `genui`, `visual_response`, `rich_content` (outside `legacy_blocks` until the contract release) or `ui_submit` exists.

### 3.8 Acceptance tests

- `test_blocks_union_roundtrip`: every ported kind (including `page`, `app`, `billing_notice`, `trade_receipt`) validates and serializes; unknown kinds survive lenient parse.
- `test_system_kinds_not_writable`: a message body or tool result carrying `trade_receipt` or `billing_notice` is refused unless `author_kind="system"`.
- `test_tool_history_never_exposed`: run a fake turn with tool calls; assert no API response, WS frame, push payload or export contains any tool argument or result string.
- `test_backfill_preserves_text`: on a fixture DB, `normalize(content)` before ⊆ `normalize(blocks_plain_text(blocks))` after, for every non-tool message.
- `test_backfill_genui_v1_v2`: fixtures with a v2 card (title/sub/fallback/facts/slot), a v1 document (heading, metric, table, line chart, pie chart, image, form) and voice/call/command parts produce the blocks of §3.6.1; the line chart becomes a `chart` block, the pie chart a Markdown table, controls produce nothing.
- `test_receipt_message_idempotent`: `post_receipt` twice → one `trade_receipt` message.
- `test_billing_notice_once_per_hold`: three messages sent during one hold → three stored user messages, one `billing_notice(stopped="message")`; a new hold episode → a new notice.
- `test_no_genui_left` (§3.7).

---

## 4. Live progress, thinking and tool activity (P-10)

### 4.1 Rakazo source

- `rakazo:packages/adapters/src/runs/turn/run-turn.ts:L247-270` `streamText`: appends text deltas to `reply.pendingProgress` through `reply.redactor.push(...)` (`createStreamingRedactor`, holds back partial secret-looking spans) and calls `flushProgress` when ≥250 ms passed since the last flush.
- `rakazo:packages/adapters/src/runs/lifecycle/run-progress.ts:L268-295` `flushProgress`: returns without writing when the run is scripted, nothing is pending, `holdsTransientProgress(ctx)` or `progressHeldForSilence(ctx)`; otherwise appends `thread.progress` with `{text, streaming:true}` on the first flush and `{delta, streaming:true}` afterwards, plus `shown:true` in chat reply mode (`shownProgress`, L262-266).
- `holdsTransientProgress` (`run-progress.ts:L251-258`): true for triggers `routine`, `webhook`, any background trigger, and a silent-allowed `follow_up`. `progressHeldForSilence` (`L234-237`): text that may still become `NO_RESPONSE` is held.
- `streamProgress` (`run-turn.ts:L272-305`): tool status lines `{text, activity:true}` or `{reset:true, text, activity:true}`; returns early when progress is held (`L278`).
- Thinking: `thread.meta {activity:{thinking}}` (`run-turn.ts:L48-75` `publishThinking`), schema-restricted (§1.1).
- `agent.tool.called {name, executionId}` (`run-turn-tools.ts:L71-100`), `agent.tool.completed` (`tool-completion-audit.ts:L106-140`).
- Transient rows deleted by `finalizeRunOnce` and `pauseRunForInput` (`transientRunEventsWhere`, `events.ts:L110-118`).

### 4.2 Lonora today

`run.reply_started` / `run.delta` / `run.rich_partial` keyed by `(run, turn_id, fence, generation, sequence)`, partial text also stored on `ln_runs.model_metadata["reply_stream"]` (cap 60,000 chars; `lonora_agent/public_stream.py`, `stream_publication.py`); Android `lib/state/reply_stream.dart` (291 lines) heals gaps by rebasing on the durable snapshot.

### 4.3 Verdict

**REPLACED.** Delete `public_stream.py`, `stream_publication.py`, the `reply_stream` metadata key, the `run.delta`/`run.rich_partial`/`run.reply_started` kinds and Android `reply_stream.dart`.

### 4.4 Python specification: `lonora_agent.notifications.progress` (NEW)

```python
PROGRESS_FLUSH_SECONDS = 0.25

class StreamingRedactor:
    """Port of createStreamingRedactor: push(text) returns text safe to publish; keeps back a
    suffix that could be the start of a run secret or a secret-looking token (09 SecretScan
    patterns); flush() releases the remainder after redaction."""

class ProgressPublisher:
    def __init__(self, *, run, thread, agent, append, reply_mode: Literal["chat","messages"],
                 holds_transient: bool, may_be_silent: Callable[[str], bool]): ...
    async def on_text(self, delta: str) -> None      # RuntimeEvent "text"
    async def on_status(self, text: str, reset: bool = False) -> None   # RuntimeEvent "progress"
    async def on_thinking(self, active: bool) -> None # RuntimeEvent "thinking"; payload exactly
                                                      # {"activity":{"thinking":active}} (P-10)
    async def on_tool_called(self, name: str, execution_id: str) -> None
    async def on_tool_completed(self, name: str, execution_id: str, ok: bool) -> None
    async def flush(self) -> None
```

Rules (each is a test):

1. Every append uses `transient=True` and the run's `lease_fence`.
2. Nothing is appended when `holds_transient` is true (`holds_transient_progress(trigger, allow_silent_empty)`, §5).
3. Text that `may_be_silent` (prefix of `NO_RESPONSE`, or empty) is held until it can no longer become `NO_RESPONSE`.
4. In `messages` reply mode, text written while working is private: `on_text` publishes nothing; only status lines (`activity:true`) and `message_user` bubbles are visible (§5.3).
5. `thinking` content never leaves the engine: `RuntimeEvent.thinking` carries only `active` (03). `ThreadMetaPayload` is validated with `extra="forbid"`; any other key raises.
6. `agent.tool.*` payloads carry `name` and `execution_id` only.

Finalize and pause (03 executor) call `delete_transient_run_events(session, run_id)` in the same transaction that writes the final message (or the ask block) and the terminal/waiting event, so replaying a thread never shows stale progress.

### 4.5 Acceptance tests

- `test_progress_throttle_250ms`: 100 deltas over 1 s produce ≤5 `thread.progress` rows.
- `test_progress_deleted_at_finalize` and `test_progress_deleted_at_pause`.
- `test_routine_run_publishes_no_progress`.
- `test_thinking_payload_shape`: an attempt to append `thread.meta` with reasoning text raises.
- `test_redactor_holds_partial_secret`: a secret split across deltas never appears in any progress row.

---

## 5. Final reply, silence, reply modes and the automated label

### 5.1 Rakazo source

- `finalizeRun`/`finalizeRunOnce` (`rakazo:packages/db/src/threads/events.ts:L771-962`): one transaction — terminal run/attempt status; `splitToolHistory`; create the agent message (partial reply on failure with `partialReplyClientNonce(runId)`); append `thread.message.created`; append `run.completed|failed{error,retryable}|cancelled`; delete transient events; create a continuation run when steering arrived late.
- Background filter (`rakazo:packages/adapters/src/runs/assembly/run-messages.ts:L107-110`): background runs keep only `ask` and `computer` blocks; nothing else is published.
- `NO_RESPONSE` (`rakazo:packages/adapters/src/runs/assembly/silent-reply.ts:L4`, `isExactNoResponse`).
- `runAllowsSilentEmpty` (`run-replies.prompt.ts:L25-32`): `reaction`, `routine`, `webhook`, background → an exact `NO_RESPONSE` or empty reply produces no message, no unread, no push.
- `runPromotesMidTurnNarration` (`run-replies.prompt.ts:L40-47`): false for `routine`, `webhook`, `bot_message`, background.
- `runReplyMode` (`run-replies.prompt.ts:L57-70`): `messages` only when the agent's mode is `messages`, the run is conversational, the trigger is not `bot_message`/`helper`, the run does not allow silent-empty and `message_user` is enabled; otherwise `chat`.
- `completionMarksUnread` and `runSendsFinishNotification` (`run-notifications.ts:L287-330`, verified):

```ts
export function runSendsFinishNotification(trigger: string): boolean {
  return (
    trigger !== "created" &&
    trigger !== BACKGROUND_HELPER_TRIGGER &&
    !isBackgroundRunTrigger(trigger)
  );
}
export function completionMarksUnread(trigger, text, userFacingPeerReply = false): boolean {
  if (trigger === "bot_message") return userFacingPeerReply;
  if (isBackgroundRunTrigger(trigger)) return false;
  return (trigger !== "routine" && trigger !== "reaction" && trigger !== "webhook") || Boolean(text);
}
```

- Automated label: `rakazo:packages/adapters/src/messaging/automated-messages.prompt.ts:L8` `AUTOMATED_MESSAGE_LABEL = "[Automated message from Rakazo, not from the user]"`; Lonora text `[Automated message from Lonora, not from the user]` (02 §6.1; wording owned by 04).

### 5.2 Lonora today

Server-decided silence (`lonora_core.run_state.is_background`, `allow_empty` routing, fixed `BACKGROUND` sentence; `docs/proactivity.md` L112-136), routine output copied from a hidden work thread (`outcome_return.py`). Replaced by the rules below (08 owns routine threads).

### 5.3 Python specification: `lonora_agent.notifications.policy` (NEW, pure functions)

```python
NO_RESPONSE = "NO_RESPONSE"
PERSON_RUN_TRIGGERS = frozenset({"user", "follow_up", "reaction"})     # 03 owns the trigger list
BACKGROUND_RUN_TRIGGERS = frozenset({"tickets"})
HELPER_TRIGGER = "helper"

def is_exact_no_response(text: str) -> bool            # text.strip() == NO_RESPONSE
def run_allows_silent_empty(trigger: str) -> bool        # reaction|routine|webhook|background
def run_promotes_mid_turn_narration(trigger: str) -> bool
def run_reply_mode(trigger, agent_reply_mode, message_user_enabled) -> Literal["chat","messages"]
def holds_transient_progress(trigger: str, allow_silent_empty: bool) -> bool
def completion_marks_unread(trigger: str, text: str, user_facing_peer_reply=False) -> bool
def run_sends_finish_notification(trigger: str) -> bool
def filter_background_blocks(trigger: str, blocks: list[dict]) -> list[dict]   # ask|computer only
def forward_event(event: ClientEvent, thread_kind: str, run_trigger: str | None) -> bool  # §2.3
```

Each function is a line-for-line port with a table-driven test (one row per trigger). Lonora-specific triggers (`broker_event` for trading events, 10; `routine`, `webhook`, `bot_message`, `helper`, `created`, `follow_up`) are mapped by 03; this module only reads the names.

**Message assembly at finalize** (`lonora_agent.notifications.publish.assemble_final_blocks`, called by 03):

1. `text = engine final text`; if `run_allows_silent_empty(trigger)` and (`is_exact_no_response(text)` or `text.strip()==""`) and there is no pending ask → publish **nothing**: no message, no unread mark, no push. The run still completes.
2. Otherwise blocks = `[steps?]` (from the engine's tool steps, aligned with `tool_history.steps`) + `[text]` + collected artifact blocks (`image`/`file`/`chart`) produced by tools this run. Fallback text when nothing else exists: `"done."` (Rakazo `completionMessageSegments`).
3. `filter_background_blocks`; redact run secrets; `create_message_in_transaction(role="agent", run_id, lease_fence)`.

**Automated messages (UI side).** A message written into a thread by Lonora rather than typed by the user is stored with `automated=true`:

| Case | role | blocks | Android rendering |
|---|---|---|---|
| Routine prompt, webhook body, broker event prompt (the text that woke the agent) | `user` | `delivery` + `text` | hidden (Rakazo: "chats, previews and search leave the message out") |
| Agent message received from another agent (08) | `user` | `agent_message_received` | peer row |
| System ask (settle operation, §6.5) and `trade_receipt` | `system` | `ask` / `trade_receipt` | card |
| Continuations, partial-reply note, helper results, screenshot notes | not stored as messages | model-only, labelled `[Automated message from Lonora, not from the user]` by 04 | never shown |

`ln_messages.content` of a `delivery` message is excluded from inbox previews and the search index.

### 5.4 Acceptance tests

`test_routine_no_response_is_silent` (no message, no unread, no push), `test_background_publishes_only_asks`, `test_reply_mode_messages_hides_working_text`, `test_completion_marks_unread_table`, `test_delivery_messages_hidden_from_inbox_preview`.

---

## 6. Asks and answers

### 6.1 Rakazo source

- Ask lifecycle (`rakazo:packages/adapters/src/runs/turn/run-turn-pause.ts:L24-75` `pauseForAnswer`; tool gate `run-tool-gate.ts:L940-975`; `rakazo:packages/db/src/threads/thread-ask.ts:L873-982` `pauseRunForInput`): redact → checkpoint → run + attempt `waiting_input` → agent message with `ask{status:"pending", actions}` + `thread.message.created` → `run.waiting_input {userId}` → delete transient events → `notifyRun(kind:"help", title: "<bot> needs an answer" | "<bot> needs approval")`.
- Answer: `threads.answer` (`threads-rpc.ts:L35-49` `answerFields`: `runId, messageId, answer, clientNonce?, fields?, username?, remember?, dismiss?`) → `commitAnswerRunInput` (`thread-ask.ts:L236-621`): CONFLICT if the run is not waiting; only `run.userId` may answer; branches approval `allow|always|deny` (always saves a rule), secret (stored by the secret writer, never in a message), dismiss, choice (`"Selected choice <id>: <label>"`, checkpointed as `choice_ask_v1`, L94-123); ask → `status:"answered"`, `answer`, `answerMessageId`, `thread.message.updated`; run `waiting_input → queued`; task prompt := `resumePrompt` (L125-134); `wakeRun`.
- `resumePrompt` (verbatim):

```ts
  if (isConversationalRun(run.trigger)) return answer;
  return [run.task?.prompt.trim(), `${question.trim()}\nAnswer: ${answer}`]
    .filter(Boolean)
    .join("\n\n");
```

- `pendingAskIn` (L196); `isTextAnswerableAsk` (L211): a typed message can answer a pending question ask; `resolveAskChoice` (`core/src/asks/answerable-ask.ts`) matches by action id or label, case-insensitively; `APPROVAL_EXPIRED_RESULT` (L160).
- Approval card (`rakazo:packages/adapters/src/approvals/approval-ask.ts:L76-290` `buildApprovalAskBlock`): actions `allow` "Allow once", `always` "Always allow this tool" (or per-site/per-batch variant), `deny`; detail ≤4,000; `approvalEffectId`.
- `PRODUCT.md` "Conversation": "A pending question or approval card never blocks a chat: the user can always keep chatting and new work still runs, and the card stays answerable until someone replies." "Approvals": an unattended run's card expires after 30 minutes and the action is not done.
- `ask_user` tool (`rakazo:packages/adapters/src/tools/builtin-conversation.tool-definition.ts:L145-163`): `question` ≤240, `detail` ≤4,000, `options` 2–4 unique, each 1–80 chars. Description (port verbatim with mapping, owned by 04/09 tool modules):

> Ask the user one short multiple-choice question with tappable options, then wait for their selection. Use this instead of listing two to four choices in text; they can still type their own. Put the content the user is deciding about, such as a draft email, in `detail`.

### 6.2 Lonora today

`wait_for_input` + `Run.input_requests[]` rendered by Android `question_card.dart`; Trade Approval cards (`ln_trade_approvals`, `POST /trading/approvals/{id}/decision|renew`), owner-action cards (`POST /owner-actions/{id}/decision|renew|challenge|secret|chatgpt/*`, Mandate `POST /owner-actions/mandate`), system cards raised by `lonora_gateway/owner_cards.py:L32-57` (`settle_operation` on `trading.operation_updated` with status `ambiguous`), and `POST /runs/{id}/resume`.

### 6.3 Verdict

**REPLACED** by ask blocks + one answer endpoint. **DELETED**: `ln_owner_actions`, `ln_trade_approvals`, all `/owner-actions*`, `/trading/approvals*`, `/runs/{id}/resume`, `wait_for_input`, Android `trade_approval_card.dart`, `owner_action_card.dart`, `fixed_cards.dart`, `cards_actions.dart`, `mandate_section.dart`. The Settle card's behavior (P-3 owner attestation) is **KEPT** as a system ask.

### 6.4 Python specification

**Pause** (`lonora_agent.runs.pause.pause_for_answer`, 03 owns the run side; this section fixes the message side):

```python
async def pause_for_answer(session, run, *, block: AskBlock, notify_title: str) -> str:
    # block.status = "pending"; redact; checkpoint (03); run+attempt -> waiting_input
    # msg = create_message_in_transaction(role="agent", blocks=[block], run_id=run.id, ...)
    # append_event("run.waiting_input", {"user_id": run.user_id, "message_id": msg.id})
    # delete_transient_run_events(run.id)
    # after commit: notify_run(kind="help", title=notify_title)   # §8
    return msg.id
```

Titles (server text, localized through the Android-independent catalog `lonora_agent/notifications/push_text.py`, Arabic + English): `"<agent> needs an answer"` / `"<agent> needs approval"` (Rakazo wording; Arabic catalog strings added by the owner's translator, 04 owns wording).

**Answer endpoint** `POST /api/threads/{thread_id}/answer` (NEW):

```json
{"run_id": "...", "message_id": "...", "answer": "allow", "client_nonce": "call:...:uuid",
 "dismiss": true, "fields": [{"label": "...", "value": "..."}], "remember": false,
 "edits": null}
```

`lonora_agent.runs.pause.answer_run_input(session, user, body)` (port of `commitAnswerRunInput`):

1. `SELECT … FROM ln_runs WHERE id=:run_id FOR UPDATE`; 409 `run_not_waiting` unless `waiting_input`; 403 `answer_not_allowed` unless `user.id == run.user_id`; 404 unless the message is in the thread and holds a pending ask.
2. Branch on the ask:
   - **approval** (`approval_effect_id` set): `allow` → effect `approved` (source `person`); `always` → effect `approved` + `save_approval_rule(always_allow, match from the effect)` (05); `deny` → effect `denied`. Effect transitions, rules and `edits` on draft or instruction cards are 05's code (`commit_answer`, 05 §10.4); this endpoint only calls it.
   - **trade approval** (approval with `trade_order`): identical to approval; the door re-validates drift/stale target at execute time (D5, 10).
   - **secret** (`input == "secret"`): value handed to `lonora_agent.tools.secrets.store_from_answer` (09); `answer` stored on the block is `"[provided]"`; the value never enters a message, event, push or log. `dismiss` → `dismissed=true`.
   - **question/choice**: `resolve_ask_choice(block, answer)` by action id, else case-insensitive label, else free text; the resumed tool result is `"Selected choice <id>: <label>"` or the free text (checkpointed as `choice_ask_v1`, 03).
   - **settle operation** (§6.5).
3. Write a user message with the answer text (`author_kind="user"`, `client_nonce` from the body) unless the ask is a secret; set block `status="answered"`, `answer`, `answer_message_id`; `append_event("thread.message.updated")`.
4. Run `waiting_input → queued`; resume prompt = `resume_prompt(run, question, answer)` (verbatim port above); `start_after_commit(run.id)` (03).

**During a billing hold** (OWNER DECISION (2026-12-04), D.5; `current_billing_hold(session)` from 07 `billing/hold.py`, 07 §4.9.4, is not `None`). The check runs after step 1 and before step 2, inside the same transaction:

| Answer | Behavior during a hold |
|---|---|
| approval `deny` | **Always applied**, exactly as without a hold: effect `denied` (05), block `status="answered"`, `answer="deny"`, `thread.message.updated`, run `waiting_input → queued`. The run then reaches 07's `admit_run` after claim, which cancels it with `error_code="billing_hold"` and posts `billing_notice(stopped="run")` (03 §7.12); no model call is made. |
| approval `allow` / `always`, question, choice, secret | **Refused**: `409 billing_hold` with body `{"error": "billing_hold", "reason": "balance"|"subscription"}`; nothing is written to the ask or the effect, no secret is stored, no answer message is written; `post_billing_notice(stopped="approval", run_id=run.id)` posts once per (run, hold). The card **stays pending** and keeps its normal expiry: attended cards never expire, unattended ones expire 30 minutes after creation as above. After the hold clears (07 §4.11.1; `resume_after_hold`, 08 §3.11.2) the same card is answerable again. |
| `dismiss` on a secret ask | Refused like `allow` (dismissing resumes the run). |
| settle operation (§6.5) | **Always allowed.** It is an owner attestation, not a run resume, and uses no model. |

A typed message that would answer a question ask during a hold is not routed to `answer_run_input`; it follows the hold rule for new messages (§3.5.2, `stopped="message"`). The Android client shows the 409 as a snackbar with the notice text and leaves the card's buttons enabled (§11.5).

A typed message while an ask is pending: `POST /threads/{id}/messages` checks `pending_ask_in(thread)`; when `is_text_answerable_ask(block)` (question/choice asks only, never approvals or secrets) the message is routed to `answer_run_input`; otherwise it is a normal new message (the card stays pending and answerable; new work still runs).

**Expiry.** Approval asks created by runs nobody is watching (`routine`, `webhook`, `tickets`, `bot_message`) expire after 30 minutes (05 owns the timer job); expiry sets `expired=true`, appends `thread.message.updated`, resolves the tool call with `APPROVAL_EXPIRED_RESULT` and the action is not done.

### 6.5 System asks (no model involved)

`lonora_agent.notifications.system_asks` (NEW; replaces `lonora_gateway/owner_cards.py`):

```python
async def raise_settle_operation_ask(session, operation: TradingJournalRow) -> None:
    """Called by 10's operation-update hook when a journal row becomes 'ambiguous'.
    Idempotent: client_nonce = f"settle:{operation.operation_id}".
    Message role="system", automated=True, author_kind="system", in the owning agent's thread
    (or the thread of the agent named "Lonora" per 08 when the agent is gone).
    Block: AskBlock(text=<server text>, settle_operation=SettleOperation(...),
       actions=[AskAction(id="executed"), AskAction(id="not_executed"), AskAction(id="unknown")],
       status="pending").  Not tied to a run: no waiting_input, no resume."""

async def settle_superseded(session, operation_id: str) -> None:
    """When the row leaves the unresolved statuses without the owner, mark the ask answered with
    answer='settled_by_broker' and append thread.message.updated."""
```

Answering a settle ask (`run_id` absent, `message_id` present, `answer` ∈ `executed` / `not_executed` / `unknown` from the block's `settle_operation` actions) calls `lonora_trading.owner_controls.attest_operation(session, owner, operation_id, resolution(outcome), actor={"kind":"user","user_id":…,"via":"ask_block"})` (`lonora:packages/trading/src/lonora_trading/owner_controls.py:L20-50`): `executed`/`not_executed` clear the block; `unknown` is recorded and keeps the operation uncertain. It never resends (00 §3 rule 11). Push: `help` to the space owner. The same attestation is reachable without a thread from the account screen (`POST /api/trading/operations/{operation_id}/attest`, 10 §5.3, §11.6.4); when it settles an operation that has a settle ask, the ask is marked answered in the same transaction.

### 6.6 Acceptance tests

- `test_ask_pause_answer_resume` (question): pause → `run.waiting_input` → answer → `thread.message.updated` + run resumes with the choice as tool result.
- `test_answer_wrong_user_403`, `test_answer_not_waiting_409`.
- `test_typed_message_answers_question_not_approval`.
- `test_secret_answer_never_persisted` (grep all tables and events for the value).
- `test_approval_always_saves_rule` (with 05).
- `test_unattended_approval_expires_30m` (with 05).
- `test_settle_ask_attests_without_resend` (with 10): `unknown` keeps the row `ambiguous`; no broker call is made.
- `test_pending_card_does_not_block_new_message`.
- `test_hold_deny_applied_allow_refused`: with a hold set, `deny` applies the effect and the run is then cancelled with `billing_hold` by `admit_run`; `allow` returns 409 `billing_hold`, posts one `billing_notice(stopped="approval")`, leaves the ask `pending` and the effect untouched; a second `allow` posts no second notice; after `resume_after_hold` the same `allow` succeeds.
- `test_hold_unattended_card_still_expires_30m`; `test_hold_settle_ask_allowed`.

---

## 7. `message_user` and interim messages

### 7.1 Rakazo source

- Tool definition (`rakazo:packages/adapters/src/tools/builtin-conversation.tool-definition.ts:L164-185`), description port verbatim (cap interpolated):

> Post a short progress update to the user in this chat immediately. Does not end your turn. Use sparingly during long work for high-signal beats (what you are checking, then a result). Do not dump tool logs, thinking, or a play-by-play of every call. HARD LIMIT: cut off silently at ${messageUserMaxLength()} characters, so never put your final answer, a report, or any long-form content here — it will arrive mangled and the user will never see the rest. Always write your complete final answer in your normal reply, not here.

  Parameter `message`: `maxLength = messageUserMaxLength()`, description "Short user-visible update, not the final answer — longer text is silently truncated."
- `rakazo:packages/adapters/src/runs/lifecycle/user-progress.ts:L8` `USER_PROGRESS_MESSAGE_MAX_LENGTH = 500`; env override (L43-50) when a positive integer. Lonora env name: `LONORA_MESSAGE_USER_MAX_CHARS`.
- Executor `rakazo:packages/adapters/src/runs/tools/run-tools-messaging.ts:L287-330`; `publishInterimMessage` (`run-progress.ts:L160-182`): durable agent message, `clientNonce = "user-progress:<runId>:<n>"`.
- Mid-turn narration promotion limits: `MID_TURN_PROGRESS_MIN_TURN_AGE_MS = 60000`, `MID_TURN_PROGRESS_MAX_PER_RUN = 3`, `STEERING_RESETS_MAX = 3` (60 s gap), `NARRATION_STATUS_MAX_LENGTH = 60`.
- Reply guidance prompts (`run-replies.prompt.ts:L10-16`, `messagesModeReplyGuidance`, `longWorkProgressGuidance`) are ported by 04.

### 7.2 Lonora today

`owner_notify` tool, Codex-branch `reply_to_owner` (00 D19 folds its semantics into `message_user`).

### 7.3 Python specification (`lonora_agent.notifications.message_user`, NEW)

```python
USER_PROGRESS_MESSAGE_MAX_LENGTH = 500
MID_TURN_PROGRESS_MIN_TURN_AGE_SECONDS = 60
MID_TURN_PROGRESS_MAX_PER_RUN = 3
NARRATION_STATUS_MAX_LENGTH = 60

def message_user_max_length() -> int:   # LONORA_MESSAGE_USER_MAX_CHARS if positive int else 500

async def execute_message_user(ctx: ToolContext, message: str) -> ToolResult:
    """Truncate to the cap (silently, as Rakazo), redact run secrets, write an agent message
    [TextBlock] with client_nonce f"user-progress:{run.id}:{n}" (n = per-run counter kept in the
    checkpoint, so a resumed attempt does not duplicate), append thread.message.created.
    Not counted as the final reply. Returns {"ok": true}. Not exposed to helper runs (08)."""

async def promote_mid_turn_narration(ctx, text: str) -> bool:
    """Only when run_promotes_mid_turn_narration(trigger), the turn is >= 60 s old, fewer than 3
    promotions this run, and the text fits the cap; otherwise the text becomes a <=60-char
    status line (thread.progress activity) and stays out of the reply."""
```

`message_user` is a non-consequential tool (no approval), category `conversation` (05, 09). Interim messages mark unread and do not push (only completion/failure/help/takeover push).

### 7.4 Acceptance tests

`test_message_user_truncates_500`, `test_message_user_idempotent_on_resume`, `test_mid_turn_narration_limits`, `test_message_user_not_in_helper_tools`.

---

## 8. Notifications

### 8.1 Rakazo source

- Call sites (`notifyRun`): `completion` "`<bot> finished`", body = 180-char plain-text preview (`run-complete.ts:L237-249`, gate: `runSendsFinishNotification(trigger) && marksUnread && notifyBody && !continuationRunId`); `failure` (`run-fail.ts:L280`); `help` "needs an answer" (`run-turn-pause.ts:L68`), "needs approval" (`run-tool-gate.ts:L952`), secret ask (`run-tools-secrets.ts:L434`, generic title, redacted body), tool question (`run-tool-questions.ts:L63`); `takeover` (`run-turn-pause.ts:L146`).
- `notifyRun` (`rakazo:packages/adapters/src/runs/lifecycle/run-notifications.ts:L64-118`, verified): background runs notify only `help`/`takeover`; a background helper's notice is re-targeted to the thread of its source card; enabled = routine `notify` for routine failures, else `thread.groupId || bot.notifyOnFinish` (`runNotice`, L29-62); recipients: `completion` (trigger ≠ `bot_message`) → all space members, other kinds → `run.userId` only.
- `deliverChatNotice` (L185-262): snooze filter for completions; `publishChatAlert` for open apps; `notifications.send` with badge = number of unread inbox chats, 5 recipients at a time.
- `NotificationPreference` (`schema.prisma:L2655-2666`): per `(spaceId, userId)` booleans `finish`, `help`, `takeover`, default true.
- Push payload `expoPushData` (`rakazo:packages/adapters/src/notifications/expo-push.ts:L40-66`): `{kind, sender?, botId, threadId, runId?, deliveryId, spaceId?, groupId?}`; provider limits title ≤100, body ≤180, payload ≤3,300 bytes, `collapseId`/`tag` = threadId, high priority for urgent kinds; Android presentation `android_sender` = data-only push rendered natively as a messaging-style notification (L375-401).
- Registration: `PushRegistration` (`schema.prisma:L189-202`: `userId`, `tokenDigest` unique, `sessionId`, `ciphertext`, `presentation`); RPC `notifications.registerPush{token, presentation}`, `unregisterPush`.
- Tap: `rakazo:apps/mobile/lib/notifications/open-notification.ts` dedupes by `deliveryId` and resets the stack to `[inbox, thread]`.

### 8.2 Lonora today

`lonora:packages/gateway/src/lonora_gateway/push.py` (459 lines): Expo transport; `PUSH_CODES` (L67-77) = `approval_required, operation_uncertain, secret_requested, mandate_proposed, *BROKER_HEALTH_CODES, gateway_stopped, model_access_failed`; driven by the attention projection (`lonora_gateway/attention.py`, 727 lines) with catalog text `lonora_bus/attention_messages.json`; retries `MAX_ATTEMPTS=5`, `RETRY_BASE_SECONDS=30`, receipts after 15 min. `ln_push_devices` (`schema.py:L66-87`) bound to the session (`session_hash` FK cascade), token encrypted + SHA-256 unique. **The Android app never registers** (no `/push/devices` call; `platform/background/poll_logic.dart:L5`); it polls `GET /threads/inbox` and `GET /attention` with WorkManager every ≥15 min (`background_sync.dart:L1-L8, L71-L75`) — this violates "clients never poll".

### 8.3 Verdict

**REPLACED.** Delete the attention projection (`ln_attention`, `ln_app_opens`, `lonora_gateway/attention.py`, `lonora_db/attention.py`, `lonora_bus/attention.py`, `attention_messages.json`, `lonora_contracts/attention.py`, routes `attention.py`, `app_opens.py`), Expo transport, `PUSH_CODES`, `ln_agent_delivery_rules` and its routes (02 §4.2), Android WorkManager polling. **INTRODUCE** FCM. Mapping of Lonora's old codes:

| Old code | v2 |
|---|---|
| `approval_required` | `help` from the approval ask (§6) |
| `secret_requested` | `help` from the secret ask |
| `operation_uncertain` | `help` from the settle system ask (§6.5) |
| `mandate_proposed` | deleted (D5: the one-time "Let agents trade without asking" card is an ask block → `help`) |
| broker health codes | 10 decides; default: the trading event wakes the owning agent (`broker_event` trigger, person-visible) and its reply produces `completion`; UNRESOLVED(11#7) |
| `gateway_stopped` | deleted (operator monitoring, not a user push) |
| `model_access_failed` | split: a hold → the one `billing` push per transition below, and **no** `failure` push for runs cancelled or failed with `billing_hold` (07 §4.11.3); any other model error (`model_unpriced`, `model_unavailable`, `model_not_configured`) → run `failure` push |

### 8.4 Python specification (`lonora_agent.notifications.push`, NEW)

```python
COMPLETION_NOTIFICATION_MAX_CHARS = 180
TITLE_MAX = 100
SEND_BATCH = 5
MAX_ATTEMPTS = 5; RETRY_BASE_SECONDS = 30      # Lonora retry policy kept (30, 60, 120, 240 s)

class NotificationMessage(BaseModel):
    kind: Literal["completion","failure","help","takeover","incoming_call","billing"]
    title: str; body: str; agent_id: str | None; thread_id: str | None; run_id: str | None
    space_id: str; group_id: str | None; delivery_id: str  # uuid4 per notice
    # agent_id/thread_id are required for every kind except "billing" (model validator)

async def notify_run(deps, run, message: NotificationMessage) -> None:
    """Port of notifyRun (rules in §8.1). Enabled check:
       routine failure -> ln_routines.notify (UNRESOLVED(11#4));
       else thread is a group thread or ln_agents.settings['notify_on_finish'] (default true).
       Per-recipient filter: ln_notification_prefs (finish covers completion+failure, help, takeover)
       and ln_thread_prefs.muted (muted thread: completion and failure suppressed; help/takeover
       still sent) and ln_thread_reads.snoozed_until (completions only).
       A failure with error_code 'billing_hold' is never pushed (the owner got the one `billing`
       push of the hold; the thread shows the billing_notice)."""

async def deliver_chat_notice(deps, *, recipients, message) -> None:
    """1. publish_chat_alert(user_id, alert) -> transient in-process topic f"alerts:{user_id}"
          (bounded deque of 20) read by open WebSockets (§2.3);
       2. for each recipient's registrations: enqueue a push job (worker) with idempotency key
          f"push:{delivery_id}:{token_digest}" in ln_effect_receipts (KEPT table, 02 §4.3);
       3. badge = count of ln_thread_reads rows with unread for that user."""

async def notify_owner(deps, *, kind: Literal["billing"], key: str) -> None:
    """The `billing` push kind (OWNER DECISION (2026-12-04), D.5). Called by 07 (`billing/hold.py`)
    once per hold transition with key "billing.hold.balance" | "billing.hold.subscription", and by
    resume_after_hold with key "billing.resumed" (07 §4.11.2 owns the keys and their English
    defaults; push_text.py carries the Arabic and English strings by key). Recipient: the
    installation owner only. No thread, no run, no agent. Always sent: not filtered by
    ln_notification_prefs, mute or snooze (it is the only way the owner learns that nothing runs).
    Idempotency key f"billing:{key}:{hold_since.isoformat()}" (hold_since read from
    ln_credit_accounts), so a transition produces one push however often billing_sync runs.
    Also writes the in-app notification (an alert frame to open apps) and publishes the change
    frame "billing" (§2.3). The per-thread billing_notice blocks (§3.5.2) never push.
    Payment status changes (submitted -> verified | rejected) are not pushed: billing_sync
    publishes the change frame "billing" and the Billing screen shows the status (§11.6.3)."""

class PushProvider(Protocol):
    async def send(self, registration: PushRegistration, message: NotificationMessage, badge: int) -> PushOutcome

class FcmPushProvider:
    """FCM HTTP v1: POST https://fcm.googleapis.com/v1/projects/{project}/messages:send with an
    OAuth2 access token from the service account (google-auth). Message:
      {"message": {"token": <token>, "data": {kind, title, body, agent_id?, agent_name?,
         thread_id?, run_id?, space_id, group_id?, delivery_id, badge},       # strings only
       "android": {"priority": "HIGH" if kind in {"help","takeover","incoming_call","billing"} else "NORMAL",
                   "collapse_key": thread_id or "billing", "ttl": "86400s"}}}
    Data-only (presentation 'android_sender'): the app renders it. Body cut at 180 chars after
    markdown stripping and secret redaction; title at 100. Total data <= 4,000 bytes.
    Errors: UNREGISTERED / INVALID_ARGUMENT(token) -> delete the registration; 429/5xx -> retry
    per MAX_ATTEMPTS; anything else -> log and drop."""
```

Settings (`lonora_api.env`, prefix `LONORA_`): `FCM_PROJECT_ID`, `FCM_SERVICE_ACCOUNT_FILE` (mounted secret path, never in the image). Unset → push disabled; alerts still flow to open apps.

Which run kinds push (the rules, consolidated from note H §9):

| Trigger | completion | failure | help / takeover |
|---|---|---|---|
| `user`, `follow_up`, `reaction` (with text), `broker_event` | yes, when text and `completion_marks_unread` | yes | yes |
| `routine`, `webhook` | only when the reply is not silent | yes (routine `notify`) | yes |
| `bot_message` | only to the run user, when user-facing | yes | yes |
| `helper` | no (parent announces) | no | re-targeted to the parent thread |
| `tickets` (background) | no | no | yes |
| `created` | no | yes | yes |

### 8.5 Registration

`PUT /api/push/devices/{device_id}` (KEPT path, CHANGED body) `{"provider":"fcm","token":"…","platform":"android","presentation":"android_sender","app_version":"x.y.z"}`; `DELETE /api/push/devices/{device_id}`. Rows stay bound to the session (sign-out deletes them). `ln_push_devices` CHANGE: add `user_id`, `provider` (`expo`|`fcm`, default `expo` for existing rows), `presentation`, `app_version`; at cut-over delete `provider='expo'` rows (the shipped app never registered, so none are live).

### 8.6 Preferences and unread

- `ln_notification_prefs` (NEW, Rakazo `NotificationPreference`): `space_id`, `user_id`, `finish` bool default true, `help` bool default true, `takeover` bool default true, PK `(space_id, user_id)`; created with the space membership (08). API `GET/PUT /api/notifications/preferences?space_id=`.
- `ln_thread_reads` (NEW, 02 §4.2, Rakazo `ThreadRead`): `thread_id`, `user_id`, `space_id`, `unread` bool default false, `last_read_seq` int default -1 (message seq), `snoozed_until` timestamptz null, PK `(thread_id, user_id)`. Backfill from `ln_thread_prefs` (`last_read_seq`, `marked_unread → unread`, user = the migrated owner user). `ln_thread_prefs.last_read_seq`/`marked_unread` are dropped in Phase 9 (deferred); `muted`, `archived`, `favourite`, `pinned_order`, `hidden_before_seq` stay.
- Marks (in `create_message_in_transaction`): agent/system messages → `unread=true` for every member except when `completion_marks_unread` is false for that run; user messages → other members; the author's own `last_read_seq` advances. `POST /api/threads/{id}/read {seq}` (max-wins), `POST /api/threads/{id}/unread`, `POST /api/threads/{id}/snooze {until|null}`.

### 8.7 Acceptance tests

`test_notify_kinds_by_trigger` (table above), `test_completion_goes_to_all_members_help_to_run_user`, `test_muted_thread_suppresses_completion_not_help`, `test_prefs_disable_finish`, `test_fcm_payload_limits_and_collapse_key` (fake transport), `test_unregistered_token_deleted`, `test_push_idempotent_per_delivery`, `test_secret_ask_push_body_redacted`, `test_no_reasoning_in_push_body` (P-10), `test_billing_push_once_per_transition` (two `billing_sync` passes with the same `hold_since` → one push to the owner only, none to members; a switch from `balance` to `subscription` → a second push; sent even with `finish/help/takeover` all false), `test_billing_push_resumed_once`, `test_billing_push_has_no_thread` (payload carries no `thread_id`, `collapse_key="billing"`).

---

## 9. Attachments and files

Rakazo (`rakazo:packages/contracts/src/threads/attachments.ts`): ≤10 MB per attachment, ≤4 per message, images downscaled on the client to a 1,600 px longest edge at quality 0.7, MIME allow-lists; upload `artifacts.create` → artifact id; `threads.send({text, artifactIds, clientNonce, …})`; server turns each artifact into an `image` or `file` block; agent-produced files arrive as `image`/`file` blocks plus `thread.artifact`.

Lonora v2: keep `POST /api/artifacts/upload` (multipart) and `GET /api/artifacts/{id}/file` (09 owns `ln_artifacts`); `POST /api/threads/{id}/messages` accepts `artifact_ids` (≤4) and the server writes `image`/`file` blocks. Constants in `lonora_contracts.attachments`: `ATTACHMENT_MAX_BYTES = 10 * 1024 * 1024`, `ATTACHMENT_MAX_COUNT = 4`, `IMAGE_MAX_EDGE = 1600`, `IMAGE_QUALITY = 0.7`. Voice notes stay attachments with `audio/*` MIME and are transcribed before the run (§12.4). Tests: `test_send_with_artifacts_creates_blocks`, `test_attachment_limits`.

---

## 10. API endpoint plan

### 10.1 New or changed (protocol 2; prefix `/api`)

| Method & path | Body / query | Response | Rakazo counterpart |
|---|---|---|---|
| `GET /threads/inbox` | — | `[{thread, agent, last_message:{seq, preview, role, created_at}, unread, pending_ask, active_run, prefs}]` | `threads.head`/inbox |
| `GET /threads/{id}` | — | snapshot `{cursor, seq, messages(last 100), older_seq, run, active_runs, computer, members}`; live events of active runs merged (port of `messagesWithLiveEvents`, `thread-snapshot.ts` ~L100-146) | `threads.get` |
| `GET /threads/{id}/messages` | `before=<seq>` or `around=<seq>`, `limit≤100` | `{messages, older_seq}` | `threads.messages` |
| `GET /threads/{id}/events` | `after=<cursor>`, `limit≤200` | `{events, cursor}` | replay of `subscribe` |
| `POST /threads/{id}/messages` | `{text, artifact_ids?, client_nonce, reply_to?, mentions?, call_id?}`; legacy `content` accepted as alias of `text` | 202 `{message_id, run_id, seq, cursor}`; during a billing hold the message is stored and the answer is 202 `{message_id, run_id: null, billing_hold: "balance"\|"subscription", seq, cursor}` (07 §4.11.3) | `threads.send` |
| `POST /threads/{id}/follow-up` | `{text, client_nonce}` | 202 `{message_id, run_id}` (steering, 03) | `threads.followUp` |
| `POST /threads/{id}/answer` | §6.4 | 202 `{run_id?}` | `threads.answer` |
| `POST /threads/{id}/stop` | — | `{ok}` (cancel active runs, 03) | `threads.stop` |
| `POST /threads/{id}/retry` | `{run_id}` | `{run_id}` | `threads.retry` |
| `POST /threads/{id}/read`, `/unread`, `/snooze` | §8.6 | `{ok}` | `markRead`/`markUnread`/`snooze` |
| `PUT /threads/{id}/messages/{mid}/reactions/{emoji}`, `DELETE …/reactions` | — | kept | `threads.react` |
| `POST /threads/{id}/clear` | — | kept; emits `thread.cleared` | `threads.clear` |
| `PUT /push/devices/{device_id}`, `DELETE …` | §8.5 | kept path | `registerPush`/`unregisterPush` |
| `GET/PUT /notifications/preferences` | §8.6 | NEW | `NotificationPreference` |
| `POST /voice/transcribe`, `POST /voice/speak` | §12 | NEW | `/api/voice/*` |
| `POST /calls/{call_id}/answer`, `/confirm`, `/release`, `/decline`, `/end` | §12 | NEW | `answerCall`/`confirmCallAnswer`/`releaseCallAnswer`/`declineCall`/`endCall` |
| `GET /billing` | — | `{subscription:{status, current_period_end, price_usd}, balance:{available_usd, held_usd, hold_reason, hold_since}, model:{display_name}, topups:[{id, price_usd, credit_usd}], payment:{wallet, network} \| null, payments:[{id, kind, option_id, price_usd, credit_usd, tx, status, reason, submitted_at, decided_at}], config_version, last_sync_at}`; members other than the owner get `payment: null`, `payments: []` (07 §4.15 owns it; D.7) | none (OWNER DECISION (2026-12-04): the upstream payment flow is not ported) |
| `POST /billing/payments` | `{kind:"subscription"\|"balance", option_id?, tx}` (installation owner only) | `201 {payment}`; `403 billing_owner_only`, `400 tx`, `400 option`, `409 tx_used`, `409 no_wallet`, `409 no_config`, `429 rate_limited`, `503 billing_site_unavailable` (07 §4.10.4; site `payment_submit`, D.2) | — |
| `POST /billing/refresh` | — | runs `billing_sync` (≤10 s) and returns the `GET /billing` body; `503 billing_site_unavailable` still carries the last known state (07) | — |
| `GET /usage`, `GET /usage/export.csv` | `from`, `to`, `agent_id?`, `user_id?`, `operation_kind?` | grouped by day, agent and operation kind, charged USD only (07) | `usage` |
| `GET /pages` | `agent_id?`, `group_id?`, `limit ≤60`, `cursor` | pinned first, then `updated_at`, then id (09 §9.4.7) | `pages.list` |
| `GET /pages/{id}` | — | `PageDetail{code, images, abilities, owner, share_url, app_url, reader_state, version, title, icon, icon_color, visibility, pinned_at}` (09 §9.4.7); the app builds the viewer document from it (§11.5.1) | `pages.get` |
| `PATCH /pages/{id}`, `PUT /pages/{id}/visibility`, `PUT /pages/{id}/pin`, `DELETE /pages/{id}` | 09 §9.4.7 | 09 | `pages.rename`/`setVisibility`/`pin`/`remove` |
| `POST /pages/{id}/ask` | `{text ≤2000, client_nonce}` | NDJSON stream `working` … `answer` \| `failed` (09 §9.4.5); during a hold the message is stored, no run starts, and the stream ends `failed` with the billing notice text | `pages.ask` |
| `PUT /pages/{id}/state`, `GET /pages/{id}/images/{hash}` | 09 §9.4.4 | 09 | `pageReviews.saveState`/`image` |
| `GET /pages/shared`, `GET/POST/DELETE /pages/{id}/grants`, `GET/POST /pages/{id}/comments`, `POST /pages/comments/{cid}/resolve`, `POST /pages/comments/{cid}/revision`, `GET /pages/revisions/{rid}`, `POST /pages/revisions/{rid}/publish` | 09 §9.4.6–9.4.7 | 09; `…/revision` answers `409 billing_hold` during a hold | `pageReviews.list/grants/grant/revoke/comments/comment/resolve/askRevision/draft/publish` |
| `POST /pages/{id}/app`, `DELETE /pages/apps/{app_id}` | `{abilities}` | 09 §9.5.4 (home-screen page app) | `pageApps.install`/`remove` |
| `GET /assets/page-runtime.js` | `If-None-Match` | the page runtime, `ETag: page-runtime-<sha256[:22]>` (09) | `PAGE_RUNTIME_PATH` |
| `POST /trading/accounts/{account_id}/positions/{position_id}/close` | `{client_nonce}` (the UUID the app holds until the outcome settles) | `TradeResult` (10 §3.8) | none (Lonora trading) |
| `POST /trading/accounts/{account_id}/positions/close-all` | `{client_nonce, symbol \| null}` | `{set_id, results: [TradeResult]}` (10 §3.8) | none |
| `GET /trading/journal?account_id=…` | — | journal rows; the app filters `reserved`/`submitted`/`ambiguous` for the unresolved list (10 §5.3) | none |
| `POST /trading/operations/{operation_id}/attest` | `{outcome: "executed" \| "not_executed" \| "unknown"}` (space owner) | attestation result (10 §5.3) | none |
| `GET /routines/{id}/history` | — | the routine's `ln_runs` rows, newest first, each with `status`, `error_code`, `started_at`, `finished_at`, `thread_id`, plus the routine's `missed_at` (08 §3.11.1) | `routines.history` |
| `GET /version` | — | `{version, min_client_version, events_protocol: 2}` | — |
| `WS /ws/events` | protocol 2 | §2 | `threads.subscribe` + `notifications.subscribe` |

Approval rules, trading limits, routines, agents, memory, skills, computers and MCP endpoints are specified in 05–10; the trading and routine-history rows above restate 10 §3.8, §5.3 and 08 §3.11 for the app's contract, and those documents own them. The owner close, close-all and attest routes use no model and work during a hold (10 §1.7). The billing and usage rows above are listed so the app's contract is complete; 07 owns their handlers. The page rows restate the app's use of 09 §9.4.7, which owns paths, bodies and handlers (`apps/api/src/lonora_api/routes/pages.py`). Viewing a page, its list, grants, comments, publishing a ready draft and page apps use no model and work during a hold (09 §9.8); a page ask and a revision request follow the hold (D.5).

### 10.2 Deleted (v2 server returns 410 `endpoint_retired` until the shim is removed, then 404)

| Path(s) | Replaced by |
|---|---|
| `/owner-actions`, `/owner-actions/mandate` (GET/POST), `/owner-actions/{id}/challenge|decision|renew|secret|chatgpt/start|chatgpt/finish`, `/providers/openai_chatgpt/sign-out` | ask blocks + `/threads/{id}/answer`; D8 deletes subscription sign-in |
| `/trading/approvals`, `/trading/approvals/{id}/decision|renew` | approval asks (05) |
| `/attention`, `/attention/view`, `/attention/seen`, `/attention/policy`, `/app-opens` | notifications + inbox `pending_ask` |
| `/threads/{id}/messages/{mid}/ui-state/{part}/unlock` (GenUI) | — |
| `/runs/{id}/resume` | `/threads/{id}/answer` |
| `/events/stream` (SSE) | `/ws/events` |
| `/voice/sessions*`, `/voice/cancel-initialization`, `/voice/status`, `/voice/incoming*`, `WS /ws/voice` | §12 |
| `/agents/notifications`, `/agents/{id}/notifications` (delivery rules) | `ln_agents.settings.notify_on_finish`, preferences |
| `/chat-lists*` | dropped (02 §4.2) |
| `/agent-goals`, `/tasks*`, `/watches*`, `/agents/{id}/account-authorities*`, morning brief | 08, 05, 10 |

### 10.3 Kept for the shipped APK until cut-over (`compat-shim(after v0.3.0)`)

Read-only legacy shapes rendered from v2 data: `GET /threads/inbox`, `GET /threads`, `GET /threads/{id}`, `GET /threads/{id}/messages` (legacy DTO: `role` `assistant` for agent, `content` = `blocks_plain_text`, `rich_content: null`, asks rendered as text plus the line "(حدّث التطبيق للرد · Update the app to answer.)" — the Rakazo chat-app pattern `chatAppAskText`, `rakazo:packages/core/src/asks/chat-app-asks.ts:L15-25`), `GET /runs`, `GET /runs/{id}`, `POST /runs/{id}/cancel`, `POST /threads/{id}/messages` (legacy body), `/threads/{id}/read`, auth, agents list. `GET /attention` and `GET /owner-actions` return `[]` instead of 410 so the old app's home screens load. All other retired writes return 410.

### 10.4 Release and compatibility

1. Phase 8 server release: v2 endpoints + protocol 2 + shim; `infra/release/compatibility.json` unchanged.
2. Cut-over per deployment (00 §6.2). Old APKs keep working through the shim (read, send, cancel; cards show as text).
3. Publish the new APK (protocol 2 only). It reads `GET /api/version`; if `events_protocol < 2` it shows the "server updating" state and retries on foreground; if `min_client_version` > its own version it opens the existing update flow (`platform/updates/*`).
4. Next server release: set `compatibility.json` `"min_client_version"` to the new APK version, delete the shim and the 410 table (`compat-shim(after v0.3.0)`), deferred drops.

---

## 11. Android client (`apps/android`, Flutter)

### 11.1 Lonora today (relevant parts)

Stack: Flutter ≥3.47, `async_redux`, `go_router`, `dio`, `forui`, `flutter_local_notifications`, `workmanager`, `flutter_webrtc`, `record`, `just_audio`; **no `firebase_messaging`** (note L3 §11.1). Realtime: `lib/core/realtime/event_stream.dart` (220 lines; hello `{token,cursor,live}`, `ready`, 15 s ping, 45 s idle, close 1008, backoff from 1.5 s), `lonora_event.dart` (envelope), `lib/state/realtime.dart` (446), `reply_stream.dart` (291). Conversation: `features/conversation/conversation_screen.dart` (1,997), `conversation_timeline.dart` (566), `message_widgets.dart` (735), `run_rows.dart` (392), `question_card.dart`, `safety_pill.dart` (605). Cards: `features/cards/*` (9 files). Rich/GenUI: `features/rich/genui/*` (6 files, `ui_card.dart` 1,812), `rich/visual/*`, `rich_content_view.dart` (463). Attention tab: `features/attention/*`. Background polling: `platform/background/*`. Voice: `features/voice/*` (8 files; WebRTC `voice_transport.dart`). Tests: 153 `*_test.dart`, 456 golden PNGs. Codex branch `87394fe1` changes `conversation_screen.dart`, `conversation_timeline.dart`, `thread_cards.dart`, `peer_card.dart` (`privatePeerMessage()`), `conversation_header.dart` and tests — re-base onto them only for files this section keeps (peer rows are re-done from `agent_message_*` blocks anyway).

### 11.2 File-level verdicts

| Path (under `lib/`) | Verdict | Replacement |
|---|---|---|
| `core/realtime/event_stream.dart` | CHANGE | hello `protocol:2`; frame types `ready/event/alert/ping`; close 1013 handling |
| `core/realtime/lonora_event.dart` | CHANGE | add `id`, `seq`, `spaceId`; parse `event` frame |
| `core/models/models.dart` | CHANGE | `Message` gets `blocks`, `role` (`user/agent/system`), `authorKind`, `automated`, `runId`, `callId`; remove `InputRequest`, `InputChoice`, rich fields |
| `core/models/blocks.dart` | NEW | sealed `MessageBlock` (§11.3) |
| `state/reply_stream.dart` | DELETE | `state/live_rows.dart` (NEW) |
| `state/realtime.dart` | REWRITE | port of `reduceThreadSnapshot` (§11.4) |
| `state/app_state.dart` | CHANGE | `ThreadState.streams` → `liveRows: Map<runId, LiveRow>`; remove `attention`, `attentionView`, `attentionUnseen`, `toolActivity` |
| `features/rich/genui/*`, `features/rich/visual/*`, `rich_content_view.dart`, `rich_actions.dart`, `rich_slider.dart`, `rich_parts.dart`, `rich_strings.dart` | DELETE | block renderers (strings still used by kept widgets move to `lib/l10n`; §3.7) |
| `features/rich/markdown_view.dart`, `markdown_parse.dart`, `code_block.dart`, `artifact_image.dart`, `voice_note.dart` | KEEP | used by text/image/file blocks |
| `features/conversation/blocks/` | NEW | one widget per ported kind (§11.5) |
| `features/conversation/question_card.dart` | REPLACE | `blocks/ask_card.dart` |
| `features/conversation/run_rows.dart` | REWRITE | live row: "thinking…" / status line / streamed text (only `shown`), no tool lists (Rakazo mobile hides tool activity) |
| `features/conversation/safety_pill.dart` | KEEP read-only if 10 keeps the readiness read; else DELETE (10 decides) |
| `features/cards/trade_approval_card.dart`, `owner_action_card.dart`, `fixed_cards.dart`, `cards_actions.dart` | DELETE | `ask_card.dart`, `approval_card.dart`, `settle_card.dart` |
| `features/cards/execution_receipt_card.dart` | KEEP | renders `trade_receipt` |
| `features/cards/peer_card.dart`, `thread_cards.dart`, `card_parts.dart` | CHANGE | peer rows from `agent_message_*`; shared parts kept |
| `features/agents/settings/mandate_section.dart` | DELETE | approval settings screen (05) |
| `features/attention/*` | DELETE | chats list filter "يحتاج ردك / Needs you" (threads with `pending_ask`), Rakazo PRODUCT "Activity" view |
| `features/tasks/*` | DELETE (08) | board (08) |
| `platform/background/*` (WorkManager) | DELETE | FCM |
| `platform/notifications/local_notifications.dart` | CHANGE | renders FCM data messages (messaging style), channels below |
| `platform/notifications/notification_payload.dart` | REWRITE | Rakazo data dict |
| `platform/push/push_registration.dart` | NEW | §11.7 |
| `platform/heads_up/*` | CHANGE | fed by WS `alert` frames instead of attention |
| `features/voice/voice_transport.dart`, `incoming_call.dart` | DELETE | `voice/call_session.dart`, `blocks/call_request_card.dart` |
| `features/voice/call_overlay.dart`, `call_transcript*.dart`, `voice_note_button.dart`, `voice_note_machine.dart` | CHANGE/KEEP | §12.5 |
| `features/voice/voice_api.dart` | REWRITE | `/voice/transcribe`, `/voice/speak`, `/calls/*` |
| `features/pages/sandboxed_web_view.dart` (`LnSandboxedWebView`) | NEW | the one host for agent-authored HTML (pages, page previews, MCP apps), port of `rakazo:apps/mobile/components/media/sandboxed-html-preview.tsx` on the `WebViewChartSurface` pattern of `features/charts/kline_chart.dart`; lock-down contract in 09 §9.5.1 (§11.5.1) |
| `features/pages/` (`pages_screen.dart`, `page_screen.dart`, `page_share_screen.dart`, `shared_pages_screen.dart`, `page_review_screen.dart`, `page_card.dart`, `page_bridge.dart`, `page_viewer_document.dart`, `page_runtime_cache.dart`, `page_app_shortcut.dart`, `pages_api.dart`, `pages_strings.dart`) | NEW | §11.6.2 |
| `features/conversation/blocks/app_card.dart` | NEW | MCP app block (§11.5.1) |
| `features/billing/` (`billing_screen.dart`, `billing_api.dart`, `hold_banner.dart`, `payment_sheet.dart`, `billing_strings.dart`) | NEW | §11.6.3 |
| `features/settings/models_screen.dart`, `features/settings/models/*` | DELETE | no model picker (D.6); the model's display name is shown read-only on the Billing screen |
| `features/trading/trade_flows.dart`, `trade_rules.dart`, `trades_data.dart` | CHANGE | `confirmClose` sends the new owner close route with the held UUID as `client_nonce` instead of `close_position` through `/trading/execute`; `OrderDesk` keeps the hold-until-settled rule; open/modify/cancel orders keep `/trading/execute` (10 §3.8, §11.6.4) |
| `features/trading/trades_screen.dart`, `trade_sheets.dart`, `trading_strings.dart` | CHANGE | «إغلاق كل الصفقات / Close all positions» (optionally per symbol) behind the review sheet; «عمليات غير محسومة / Unresolved operations» list with attest (§11.6.4) |
| `features/routines/routine_board.dart`, `routines_data.dart`, `routines_strings.dart` | CHANGE | history rows show `skipped: billing_hold` and `missed` (§11.6.4) |
| `features/settings/usage_screen.dart`, `features/settings/usage/*` | CHANGE | reads `GET /api/usage` (day / agent / operation kind, charge in USD); becomes the Usage tab of the Billing screen; `Routes.usage` kept as a deep link to it |
| `features/charts/kline_chart.dart`, `chart_bridge.dart` | KEEP | the market chart (Lonora's own trusted bundled HTML, not agent-authored); not routed through the sandboxed host |

`pubspec.yaml`: remove `workmanager`, `flutter_webrtc`; add `firebase_core`, `firebase_messaging`; keep `flutter_local_notifications`, `record`, `just_audio`, `webview_flutter` (already a dependency, 4.14.1, used by the market chart), `share_plus`, `url_launcher`, `fl_chart`. Add `android/app/google-services.json` from operator config at build time (not committed; build define like `LONORA_CLOUD_URL`).

### 11.3 Dart models (`lib/core/models/blocks.dart`)

```dart
sealed class MessageBlock {
  const MessageBlock();
  String get kind;
  static MessageBlock fromJson(Json j) => switch (asString(j['kind'])) {
        'text' => TextBlock(asString(j['text']) ?? ''),
        'card' => CardBlock([for (final l in asList(j['lines'])) (k: asString(l['k'])!, v: asString(l['v'])!)]),
        'ask' => AskBlock.fromJson(j),
        'choice' => ChoiceBlock.fromJson(j),
        'image' => ImageBlock(artifactId: asString(j['artifact_id'])!, name: asString(j['name']) ?? '', mimeType: asString(j['mime_type']) ?? ''),
        'file' => FileBlock.fromJson(j),
        'chart' => ChartBlock.fromJson(j),
        'trade_receipt' => TradeReceiptBlock.fromJson(j),
        'computer' => ComputerBlock.fromJson(j),
        'voice_call' => VoiceCallBlock.fromJson(j),
        'call_request' => CallRequestBlock.fromJson(j),
        'subagent' => SubagentBlock.fromJson(j),
        'routine_event' => RoutineEventBlock.fromJson(j),
        'agent_message_sent' || 'agent_message_received' => AgentMessageBlock.fromJson(j),
        'handoff' => HandoffBlock.fromJson(j),
        'channel_message' => ChannelMessageBlock.fromJson(j),
        'meta' => MetaBlock(asString(j['text']) ?? ''),
        'page' => PageBlock(pageId: asString(j['page_id'])!, version: asInt(j['version'])!, title: asString(j['title']) ?? ''),
        'app' => AppBlock.fromJson(j),        // artifact_id, server, tool, tool_arguments, tool_result, csp?, prefers_border?
        'billing_notice' => BillingNoticeBlock(reason: asString(j['reason'])!, stopped: asString(j['stopped'])!, runId: asString(j['run_id'])),
        'app_connect' || 'mcp_approval' || 'tool_question' || 'skill_draft' || 'feedback_receipt'
            => GenericCardBlock.fromJson(j),
        'delivery' || 'steps' || 'progress' => HiddenBlock(asString(j['kind'])!),
        _ => UnknownBlock(j),          // forward compatible: renders nothing
      };
}

enum AskType { question, approval, tradeApproval, secret, settle, other }

final class AskBlock extends MessageBlock {
  // text, detail, detailFormat, actions[(id,label)], approvalEffectId, tradeOrder, settleOperation,
  // input ('text'|'secret'), status ('pending'|'answered'), answer, dismissed, expired
  AskType get type => settleOperation != null ? AskType.settle
      : tradeOrder != null ? AskType.tradeApproval
      : approvalEffectId != null ? AskType.approval
      : input == 'secret' ? AskType.secret
      : AskType.question;
  bool get pending => status != 'answered' && expired != true && dismissed != true;
}
```

`Message.fromJson` reads `blocks` (list) and derives `previewText` with the same rules as `blocks_plain_text`. A message whose blocks contain `delivery` is never rendered or previewed.

### 11.4 State and realtime reducer (`lib/state/realtime.dart`, `lib/state/live_rows.dart`)

Port of `rakazo:packages/core/src/threads/thread-subscription.ts:L21-244` (phases snapshot → replay → live) and `thread-snapshot-events.ts:L94-414` (`reduceThreadSnapshot`):

- Connection: one socket per signed-in app in foreground (closed in background; FCM covers background). On `ready`: refetch the inbox and every loaded thread snapshot, then apply events with `cursor > lastCursor`; drop duplicates (`cursor <= last`).
- `thread.message.created|updated`: upsert by `payload.message_id` (seq order); remove the live row of that `run_id`; replace the optimistic outbox bubble with the same `client_nonce`.
- `thread.progress`: live row `progress:<runId>` — `text` replaces, `delta` appends (only when `shown`), `activity` sets the status line, `reset` clears.
- `thread.meta {activity:{thinking}}`: live row shows the "thinking" state (no text, P-10).
- `agent.tool.called|completed`: live row status only (spinner), never names on mobile.
- `run.started`: add to `activeRuns`; `run.waiting_input` and `run.completed|failed|cancelled`: remove the live row and **refetch the thread snapshot** (`needsThreadSnapshotAfterEvent`); `run.completed` → light haptic and `markRead` if the thread is open.
- `thread.cleared`: hide messages with `seq <= through_seq`.
- `thread.message.reaction`, `agent.*`, `routine.*`, `computer.*`: update the respective slices.
- `change` frames (§2): `pages` → invalidate the pages list and any open page (the page screen reloads the latest version); `billing` → refetch `GET /api/billing` into `BillingState` (drives the hold banner everywhere); `routines`, `memory`, `preferences`, `artifacts` → invalidate the respective cached lists. On every `ready` the app also refetches `GET /api/billing` (a change frame missed while disconnected is not replayed).
- Unknown kinds: debounced snapshot refetch (behaviour kept).
- Idle 45 s → reconnect with backoff 250 ms doubling to 5 s (Rakazo `thread-live.ts:L40-333`); close 1008 → sign-in expired flow (kept).

### 11.5 Rendering

All widgets use `lib/design` tokens and follow `DESIGN.md` (Arabic first, RTL, light/dark); no raw ids, tool names or JSON in views.

| Block | Widget | Behavior |
|---|---|---|
| `text` | `TextBlockView` (markdown_view) | agent text bubble |
| `card` | `FactsCard` | key/value rows |
| `ask` question/choice | `AskCard` | question text, optional detail (code style when `detail_format=code`), one button per action; answered state shows the choice; free typing still allowed (composer stays enabled) |
| `ask` approval | `ApprovalCard` | text + detail; buttons `allow` («اسمح مرة / Allow once»), `always` («اسمح دائماً / Always allow»), `deny` («ارفض / Deny»); expired → «انتهت المهلة ولم يُنفّذ / Expired, not done» |
| `ask` with `trade_order` | `ApprovalCard` + `TradeOrderFacts` header | symbol, side, volume, entry, SL, TP, account, simulation badge; same three actions; server text only, the agent's words appear only in `detail` labelled as the agent's |
| `ask` secret | `SecretAskSheet` | masked field; value posted to `/answer` and cleared from memory; dismiss action |
| `ask` settle | `SettleCard` | three actions `executed`, `not_executed`, `unknown`; never looks like success |
| `trade_receipt` | `ExecutionReceiptCard` (kept) | broker facts only, no buttons |
| `image`, `file` | `ArtifactImage`, `FileRow` (kept) | |
| `chart` | `PlotChart` (NEW, renders the Observable-Plot subset `render_plot` produces with `fl_chart`; unsupported marks → static image artifact fallback from 09) | UNRESOLVED(11#8) |
| `call_request`, `voice_call` | `CallRequestCard`, `CallSummaryRow` | §12 |
| `page` | `PageCard` (port of `rakazo:apps/mobile/lib/pages/page-card.tsx`) | the page's top drawn live in the sandboxed host at desktop width and scaled into the card (scale 0.6, aspect 630/1200), title, sharing label; tap opens the page screen (§11.6.2) at the latest version; an older card of the same page in the thread (not the newest `message_id:version`, port of `pageCardSuperseded`, `rakazo:packages/core/src/messages/page-links.ts:L179-186`) shows the title row only; a deleted page shows «حُذفت هذه الصفحة / This page was deleted» |
| `app` | `AppCard` (port of `components/thread/mcp-app-card.tsx`) | §11.5.1 |
| `billing_notice` | `BillingNoticeRow` | system row in `lib/design` warning style: the catalog sentence for (`reason`, `stopped`) (§3.5.2, Arabic + English) and one button «اشحن الرصيد / Top up» (reason `balance`) or «جدّد الاشتراك / Renew» (reason `subscription`) opening the Billing screen; no other action |
| `subagent`, `computer`, `routine_event`, `handoff`, `channel_message`, `agent_message_*`, `meta` | small rows | |
| `delivery`, `steps`, `progress`, unknown | nothing | |

An answer tap calls `POST /threads/{id}/answer` and shows the button as pending until `thread.message.updated` arrives; answers are never queued offline (existing outbox rule kept: only plain text is queued). A `409 billing_hold` answer (§6.4) returns the button to its normal state, shows a snackbar with the notice sentence and a «اشحن / Top up» or «جدّد / Renew» action, and leaves the card pending; «ارفض / Deny» always works.

#### 11.5.1 Sandboxed HTML host (`features/pages/sandboxed_web_view.dart`)

The only place agent-authored HTML runs in the app (page cards, the page screen, MCP app cards). Port of `rakazo:apps/mobile/components/media/sandboxed-html-preview.tsx:L1-L100` onto `webview_flutter`, implementing 09's lock-down and bridge contract (09 §9.5.1–9.5.2):

- **Document.** For a page the app builds the viewer document itself with `page_viewer_document.dart`, the Dart mirror of 09's `page_viewer_document` (09 §9.4.8): CSP meta tag `SANDBOXED_PAGE_CSP` = Rakazo `SANDBOXED_ARTIFACT_CSP` verbatim (`rakazo:packages/core/src/computers/artifact-sandbox.ts:L13-L30`: `default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; media-src data: blob:; font-src data:; form-action 'none'; base-uri 'none'`), the inlined page runtime (fetched from `GET /api/assets/page-runtime.js` with ETag revalidation and cached on disk, `page_runtime_cache.dart`), the version's `code`, images fetched by Dart from `GET /pages/{id}/images/{hash}` and inlined as `data:` URIs, `theme` from the app's brightness, `lang`, reader state, `touch=true`, the `reply`/`ask` flags, and the bottom inset. A golden test keeps the Dart and Python documents byte-identical for 09's fixtures. Page code has no network (no `connect-src`).
- **WebView.** A fresh `WebViewController` per open page; JavaScript on; `loadHtmlString(document, baseUrl: null)` (origin `about:blank`); file and content access off; zoom off; no multiple windows; every permission request (camera, microphone, geolocation, notifications) denied; never given app cookies; cache and local storage cleared on dispose; the app's session token never enters the WebView (every API call is made by Dart). `NavigationDelegate.onNavigationRequest` prevents every request except the initial document, and in app-shell mode `about:srcdoc`. Renderer gone or load error → «تعذّر عرض هذه الصفحة / This page couldn't be shown» with Retry.
- **Bridge.** JavaScript channel `LonoraPageBridge`; an injected script forwards the kit's `window.parent.postMessage(data)` to it as JSON (port of `FORWARD_WINDOW_MESSAGES`); answers go back with `runJavaScript("window.postMessage(<json>, '*')")` where `<json>` is `jsonEncode(message)` (a JSON literal cannot break out of the call). Dart parses each message with a 32 KiB cap (64 KiB + 4 KiB for `state`) using the Dart mirrors of 09's bridge parsers; unknown types are dropped. Message types are Rakazo's with the prefix `rakazo-page:` mapped to `lonora-page:` (09 §9.4.1):

| Message | Host action |
|---|---|
| `height`, `sections` | preview sizing; review anchors |
| `state` (≤ `PAGE_STATE_MAX_BYTES` 64 KB, ≤100 keys) | debounced `PUT /pages/{id}/state`, retried on app resume; needs no tap |
| `ask` (≤2,000) | tap-gated (below), only with the `ask` ability, the owner as viewer and a chat; `POST /pages/{id}/ask`; the answer or failure is posted back as `answer` (null when refused) |
| `reply` (≤300) | tap-gated; puts the text into the page's chat composer and opens that chat; never sends |
| `copy` (≤20,000) | tap-gated; clipboard, then `copied` |
| `open-link` (http, https, mailto; ≤4,096) | tap-gated; confirmation dialog showing the full URL, then `url_launcher` in the external browser |
| `notify` | only in page-app mode (§11.6.2): a local notification (≤120 / ≤400 chars) |
| `gesture`, `scroll-preview`, `paste`, `other` | as Rakazo `apps/mobile/app/page.tsx` for scrolling and paste; no network effect |

- **Tap gating** (Rakazo "one tap, one action", `rakazo:apps/mobile/app/page.tsx:L103-L170`): a Flutter `Listener` over the WebView records a single-pointer down/up that moved ≤ `PAGE_TAP_SLOP` 10 logical px; `ask`, `reply`, `copy` and `open-link` are honoured only within `PAGE_ACTION_WINDOW_MS` 1,000 ms after such a tap, and each tap allows one action. The gate reads Flutter's own pointer events, so a page cannot fake a tap. A reload clears a pending tap.
- **No trading verb** exists in the bridge (09 §9.6 item 5, P-7): a page can only put text in the composer or send an owner-tapped ask.

**MCP app card** (`blocks/app_card.dart`): the host loads the MCP app shell document (09 §9.4.9 `mcp_app.py`, port of `mcpAppShellDocument(mcpAppDocument(html, csp, excludeHosts))` with `SHELL_CSP` and the block's CSP domains; the app HTML is the block's `artifact_id`, fetched by Dart; the Dart mirror is golden-tested against the Python output like the page viewer), which runs the app one frame down with `sandbox="allow-scripts allow-forms"`; height clamps to `MIN_HEIGHT` 80…`MAX_HEIGHT` 560; `START_TIMEOUT_MS` 15,000 without `ui/initialize` → the card renders nothing (Rakazo `if (failed) return null`). The host (port of `createMcpAppHost`, `rakazo:apps/mobile/components/thread/mcp-app-card.tsx:L75-L103`) gives the app the block's `tool_arguments` and `tool_result` and a host context (`theme`, `displayMode: "inline"`, `containerDimensions.maxHeight` 560, `locale`, `timeZone`, `platform: "mobile"`, touch), and answers only 09's host methods (09 §9.4.9): `ui/initialize`, `ping`, `ui/request-display-mode` (inline only), `ui/open-link` (tap-gated, same confirmation dialog) and `ui/message` (≤2,000 chars into the chat composer, never sent automatically), plus height reports. There is no `tools/call`: an app calls no Lonora tool and starts no run. The server name is shown above the frame; `prefers_border == false` drops the border.

### 11.6 Screens

- Chats home: inbox rows show unread, a "needs you" dot when `pending_ask`, snooze; filter chip «يحتاج ردك» replaces the Attention tab (shell branches become Chats, Market, Me).
- Conversation: composer `POST /threads/{id}/messages` with `client_nonce`; while a run is active, sending uses `/follow-up` (steering); stop button → `/threads/{id}/stop` (a run stop, not a trading stop).
- Agent settings: approval mode and rules (05), trading limits (05/10), notify-on-finish switch; Mandate section removed.
- Settings → Notifications: three switches per space (finish, help, takeover) → `/notifications/preferences`.
- Settings → «الاشتراك والرصيد / Billing» (replaces Settings → Models; `Routes.billing = '/settings/billing'`, `Routes.models` removed, `Routes.usage` opens the Billing screen's Usage tab); Me screen keeps its usage row, now pointing to the same tab.
- Hold banner: while `BillingState.hold != null`, a persistent banner (`features/billing/hold_banner.dart`) sits under the app bar of Chats, the conversation screen and the agent screens (§11.6.3). It is not dismissible.

All new screens use `lib/design` (`tokens.dart`, `theme.dart`, `components/`) and the rules of `lonora:DESIGN.md` (Arabic first, RTL, light/dark, Lonora's palette and type); Rakazo's screens are the reference for behavior and structure only, never for look. Strings go into the feature's `*_strings.dart` with Arabic and English.

#### 11.6.1 Navigation additions (`lib/app/routes.dart`, `router.dart`)

| Route | Screen | Rakazo counterpart |
|---|---|---|
| `/agents/:agentId/pages`, `/groups/:groupId/pages` | `PagesScreen` | `app/pages.tsx` (`botId` / `groupId`) |
| `/pages/:pageId` | `PageScreen` (full screen, no bottom bar) | `app/page.tsx` |
| `/pages/:pageId/share` | `PageShareScreen` (owner) | `app/page-share.tsx` |
| `/pages/shared` (declared before `/pages/:pageId`) | `SharedPagesScreen` | `app/shared-pages.tsx` |
| `/pages/:pageId/review` | `PageReviewScreen` | `app/page-review.tsx` |
| `/settings/billing` (tabs `overview`, `usage`, `payments`) | `BillingScreen` | none (OWNER DECISION (2026-12-04), D.6) |

Entry points: agent profile and group info get a «الصفحات / Pages» row (`GET /pages?agent_id=` / `?group_id=`); Me gets «صفحات مشتركة معك / Pages shared with you»; a `page` card in a chat opens `/pages/:pageId`. A deep link `lonora://pages/<pageId>` opens the page screen (existing `deep_links.dart`).

#### 11.6.2 Pages screens (`features/pages/`)

- **List** (`PagesScreen`, port of `app/pages.tsx`): the agent's (or group's) pages, «مثبّتة / Pinned» group first, then by `updated_at` descending, paged with «عرض المزيد / Show more». Each row: page icon, title, sharing label (`private` «أنت فقط / Only you», `people` «أشخاص محددون / Specific people», `link` «أي شخص لديه الرابط / Anyone with the link»), relative update time. Tap → page screen. Long-press menu: Open, Rename (≤ `PAGE_TITLE_MAX_LENGTH` 200), Share (→ share screen), Copy link (only `link` visibility), Pin/Unpin, Delete (destructive confirm «حذف <title>؟»). A failed change re-reads the list (it may have been made with only the answer lost, as in Rakazo). Empty state: «الصفحات التي يبنيها هذا الوكيل لك تظهر هنا / Pages this agent builds for you appear here.» Refreshes on the `pages` change frame and on pull-to-refresh.
- **Page** (`PageScreen`, port of `app/page.tsx`): the latest version, read with `GET /pages/{id}` and rendered in the sandboxed host (§11.5.1), full screen under Lonora's header circles (09 §9.5.3): close (start side) and, at the end side, review/comments and share (share only for the owner). **Following a page**: the screen always shows the newest version and reloads when it regains focus, when the `pages` change frame arrives for it, and on pull-to-refresh; a reload clears any pending tap and aborts unanswered `ask` requests (Rakazo behavior). A deleted or revoked page shows «هذه الصفحة لم تعد متاحة / This page isn't available». The last opened version stays readable offline (09 §9.5.3). Viewing uses no model and works during a billing hold; an `ask` during a hold gets the stream's `failed` with the notice text, which the app also shows as the hold snackbar.
- **Share** (`PageShareScreen`, owner only, port of `app/page-share.tsx`): three radio rows «أنت فقط / Only you», «أشخاص محددون / Specific people», «أي شخص لديه الرابط / Anyone with the link» → `PUT /pages/{id}/visibility`; Specific people lists grants by email with remove, and an add field (email) → grants endpoints (09); Anyone with the link shows the share URL (`/p/<slug>-<token>`, served by the installation, 09) with Copy and the system share sheet (`share_plus`). Changing a shared page later goes through the shared-page approval rule (05 §6).
- **Shared with you** (`SharedPagesScreen`, port of `app/shared-pages.tsx`): pages other people of this installation shared with the user (`GET /pages/shared`), paged; empty state «لا توجد صفحات مشتركة معك بعد / No pages shared with you yet.»; tap → review screen.
- **Review** (`PageReviewScreen`, port of `app/page-review.tsx`): the page (sandboxed host) with a «التعليقات / Comments» toggle; comments list with add and resolve; «اطلب تعديلاً / Ask for a revision» (a revision request is a run of the page's agent, billed, refused during a hold); a draft revision shows «مراجعة مسودة / Draft revision» with «نشر المراجعة / Publish revision» for the owner; «العودة إلى الأحدث / Back to latest».
- **Page card in chat**: §11.5 table.
- **Page app on the home screen** (09 §9.5.4, Lonora's adaptation of Rakazo's desktop and web-app install): the page screen's menu offers «أضف إلى الشاشة الرئيسية / Add to home screen» (owner only) → `POST /pages/{id}/app {abilities}`; the returned `lnpa_` token goes to Android secure storage; `ShortcutManager.requestPinShortcut` pins a shortcut that opens the page screen in **app mode**, the only mode in which `notify` posts a local notification; removing the app calls `DELETE /pages/apps/{app_id}`.

#### 11.6.3 Billing screen (`features/billing/`)

OWNER DECISION (2026-12-04), D.6. One screen, three tabs, fed by `GET /api/billing` and `GET /api/usage` into `BillingState`; pull-to-refresh calls `POST /api/billing/refresh` then re-reads; the `billing` change frame re-reads.

- **Overview**: subscription card (status «فعّال / Active», «منتهٍ / Expired», «ملغى / Cancelled», «غير معروف / Unknown»; end date in the user's time zone; monthly price `subscription.price_usd`; «جدّد / Renew» opens the payment sheet with `kind="subscription"`); balance card (available and on hold in USD, two decimals; «اشحن / Top up»); top-up options as rows «ادفع <price_usd> USDT ← رصيد <credit_usd> USD» from the current config; the model's display name, read-only («النموذج / Model»), with no picker.
- **Usage**: totals and a bar chart by day (`fl_chart`), lists by agent and by operation kind (`answer`, `subagent`, `compaction`, `setup`, `review`, `voice`, … as 07 defines), each in USD charged; date range picker; «تصدير CSV / Export CSV» downloads `GET /api/usage/export.csv` and opens the share sheet.
- **Payments**: submitted payments, newest first: kind, option, amount, transfer id shortened (first 8 … last 6, full on long-press copy), status chip «قيد المراجعة / Submitted» (neutral), «مؤكَّد / Verified» (positive), «مرفوض / Rejected» (negative, with the staff `reason`), dates.
- **Payment sheet** (`payment_sheet.dart`, owner only; members see the screen read-only and no Renew/Top up buttons): step 1 shows what is being paid (subscription one month, or the chosen top-up option: price and balance credited); step 2 shows the wallet address with Copy and a QR code, and the network label exactly «TRON (TRC-20)», with the line «أرسل USDT على شبكة TRON (TRC-20) فقط / Send USDT on the TRON (TRC-20) network only»; step 3 a transfer id field: trimmed, lower-cased, must match `^[0-9a-f]{64}$` before Submit is enabled → `POST /api/billing/payments`. Responses: `201 {payment}` → the Payments tab with the new row «قيد المراجعة»; `400 tx`, `400 option`, `409 tx_used` «استُخدم معرّف التحويل هذا من قبل / This transfer id was already used», `409 no_wallet`, `409 no_config`, `429 rate_limited`, `503 billing_site_unavailable` → inline error in the sheet (07 §4.10.4). The app never shows a wallet that is not the `payment.wallet` of `GET /api/billing` and validates its shape (`^T[1-9A-HJ-NP-Za-km-z]{33}$`) before showing it; an invalid or missing wallet hides step 2 and shows «الدفع غير متاح الآن / Payment is not available right now». The transfer id is the only payment input the app takes.
- **Hold banner** (`hold_banner.dart`): reason `balance` «توقّف لونورا: نفد الرصيد المدفوع مسبقاً / Lonora is paused: your prepaid balance is used up» + «اشحن / Top up»; reason `subscription` «توقّف لونورا: انتهى الاشتراك الشهري / Lonora is paused: your monthly subscription has ended» + «جدّد / Renew»; both add «لا يُحذف شيء، وتبقى المحادثات والصفحات والحسابات كما هي / Nothing is deleted.» Viewing chats, pages, accounts and positions, denying approvals, owner trading controls and billing stay usable (D.5).

#### 11.6.4 Owner trading controls and routine history (`features/trading/`, `features/routines/`)

OWNER DECISION (2026-12-04), D.5 and 10 §3.8, §5.3. These screens use no model and work during a billing hold; the hold banner stays visible above them.

- **Close a position** (`TradesScreen` → position sheet → review sheet → `confirmClose`): the app keeps today's rule of one client-generated UUID v4 per ticket action, held with its exact body until the outcome settles (`lonora:apps/android/lib/features/trading/trades_data.dart:L1-L12`). The confirmed review sends `POST /api/trading/accounts/{account_id}/positions/{position_id}/close {"client_nonce": <held uuid>}`. A retry or «تحقق من النتيجة / Check result» resends the same nonce; the server answers from the journal and never sends twice. `ambiguous` is shown as «قيد التحقق / Checking», never as success.
- **Close all** (account section of `TradesScreen`): «إغلاق كل الصفقات / Close all positions», optionally filtered to one symbol, opens the same review sheet listing the positions to close; confirm sends `POST /api/trading/accounts/{account_id}/positions/close-all {"client_nonce": <held uuid>, "symbol": <symbol> | null}` and shows one row per `TradeResult` of the returned `{set_id, results}`. A repeat with the same nonce returns the same frozen set.
- **Unresolved operations** (account section): rows from `GET /api/trading/journal?account_id=…` whose status is `reserved`, `submitted` or `ambiguous` (`trade_rules.dart:L41-L49`), each with account label, action, volume, symbol, sent time and last observation, and for `ambiguous` rows the three answers «نُفّذ / Executed», «لم يُنفّذ / Not executed», «لا أعرف / I don't know» → `POST /api/trading/operations/{operation_id}/attest {"outcome": "executed" | "not_executed" | "unknown"}` (owner only; members see the list read-only). This is the only place to settle owner-originated operations (`origin = "owner_manual"`, no thread); agent-originated ones also have the settle ask in their thread (§6.5), and answering either settles both.
- **Single sender.** These three routes are called only from the owner's confirmed review sheet or the unresolved-operations list, never from message blocks, Pages, notifications, deep links or background work (10 §3.8; the page bridge has no trading route, 09 §9.5.2).
- **Routine history** (`routine_board.dart` `_RoutineDetail._history`, `GET /routines/{id}/history`): a row with `status='cancelled'`, `error_code='billing_hold'` and no `started_at` reads «تخطّي: الرصيد أو الاشتراك / Skipped: billing hold» (`skipped: billing_hold`, one row per hold episode) and opens nothing; a one-shot routine with `missed_at` set shows «فائت / Missed» with the time, and «جدولة مرة أخرى / Schedule again» opens the routine editor (`schedule_update` re-arms it, 08 §3.4). Other rows keep today's behaviour (each run opens its conversation).

### 11.7 Push on Android

- `platform/push/push_registration.dart`: after sign-in and on `FirebaseMessaging.onTokenRefresh`, `PUT /api/push/devices/{deviceId}` (device id = UUID stored in secure storage). On sign-out: `DELETE` then `FirebaseMessaging.deleteToken()`. Android 13+: request `POST_NOTIFICATIONS` at the first completed reply (not at launch).
- Background handler (`@pragma('vm:entry-point')`): parse data dict; dedupe `delivery_id` (keep the last 200 ids); render with `flutter_local_notifications` as a messaging-style notification titled with the agent name; `tag = thread_id` (one notification per chat, replaced). Channels: `messages` (completion, default importance), `needs_you` (help, takeover; high), `failures` (failure; default), `calls` (incoming_call; max importance, full-screen intent, 45 s timeout).
- Foreground: data messages are not shown as system notifications; the WS `alert` frame drives the in-app heads-up (existing `heads_up_controller` rules: other conversations only, quiet hours, mute).
- Channel `billing` (kind `billing`; high importance, no full-screen intent), tag `billing` (one notification, replaced).
- Tap: route to `/chats/thread/<thread_id>` with the stack `[chats, thread]`; a `billing` push opens `/settings/billing` with the stack `[me, billing]`.

### 11.8 Android tests and goldens

- Delete tests and goldens of deleted code: `test/features/settings/models*` (model picker), `test/features/rich/genui_*`, `rich_golden_test.dart` cases for GenUI/visual, `test/features/cards/*` for approval/owner-action cards (keep receipt), `test/features/attention/*`, `test/platform/background_check_test.dart`, `test/core/reply_stream_test.dart`, `test/state/realtime_fallback_poll_test.dart`, voice WebRTC tests (`voice_transport_test.dart`).
- New unit tests: `blocks_test.dart` (every kind parses; unknown → `UnknownBlock`), `realtime_reducer_test.dart` (each event kind, duplicate and gap handling, snapshot refetch triggers), `ask_card_taps_test.dart` (answer body), `push_payload_test.dart`, `event_stream_protocol2_test.dart`.
- Goldens (light/dark × LTR/RTL per DESIGN.md): `TextBlockView`, `FactsCard`, `AskCard` pending/answered, `ApprovalCard` pending/expired/answered, trade approval, `SettleCard`, `SecretAskSheet`, `ExecutionReceiptCard`, live row thinking/status/streaming, `CallRequestCard`, inbox row with needs-you dot.
- Pages and billing unit tests: `sandboxed_web_view_test.dart` (navigation to anything but the initial document prevented; permissions denied; no cookie or token in the WebView; CSP present), `page_viewer_document_golden_test.dart` (byte-identical to 09's Python fixtures), `page_bridge_test.dart` (each `lonora-page:*` message honoured only inside the 1,000 ms window after a ≤10 px tap, one action per tap; oversize messages and non-http(s)/mailto links dropped; `state` without a tap), `page_card_superseded_test.dart`, `billing_state_test.dart` (hold banner on/off from `GET /api/billing` and the `billing` change frame), `payment_sheet_test.dart` (tx validation, wallet validation, each 07 error code shown inline, members see no submit), `answer_hold_409_test.dart`.
- Goldens add: `PageCard` ready/superseded/deleted, pages list with pinned group, page share screen, `AppCard` frame, `BillingNoticeRow` (both reasons), hold banner (both reasons), Billing overview/usage/payments, payment sheet steps.
- Integration (`test/integration`, local backend per `docs/android/analysis/lonora-local-runtime.md`): send → live row → final reply; approval ask → answer → resume; FCM fake delivery tap opens the thread; agent builds a page → card in chat → page screen → share by link; hold set by the backend → banner + `billing_notice` row + Deny works + Allow shows the snackbar → payment submitted → staff verify (fake site) → banner gone.

---

## 12. Voice

### 12.1 Rakazo source

- HTTP routes (`rakazo:apps/api/src/calls/voice.ts:L918-995` `mountVoiceHttpRoutes`, verified at L932 and L968): `POST /api/voice/speak` → audio bytes + `x-voice-id` header; `POST /api/voice/transcribe` `{audioBase64, mimeType, language, callId}` → `{text}`. Costs in `SpeechCost`.
- No realtime audio to the model. `callTurn` (`rakazo:packages/core/src/calls/call-session.ts:L81-93`) chooses: `enter_code` (one-time-code ask pending), `approve_on_screen` (approval cannot be spoken), `answer` (text-answerable ask → `threads.answer`), `follow_up` (run active → steering), `send` (new turn). `clientNonce = call:<callId>:<uuid>`; the server tags the message with `callId`. TTS queue renders one clip ahead (`speech-feed.ts`); `CALL_FAREWELL_TIMEOUT_MS = 20000`.
- Voice instruction (`rakazo:packages/adapters/src/runs/assembly/run-instructions.prompt.ts:L9-18`, verified), added to the turn data when the message carries a `callId` (04 ports verbatim):

> You are on a live voice call. Reply in one to three short spoken sentences. No markdown, lists, links, or option cards; do not use ask_user unless you truly cannot proceed. Answer directly from what you already know when you can; use tools or subagents only when the answer requires them. If the user asks to end the call or hang up, or the conversation is finished, call end_call with a short title and a one-sentence farewell instead of saying goodbye in text, then do any remaining work as a normal chat reply.

- Tools (`rakazo:packages/adapters/src/tools/builtin-work.tool-definition.ts:L422-460`, verified; port verbatim with mapping):
  - `end_call` — "End the current voice call. Call this when the user asks to hang up or end the call, or the conversation is clearly finished. Your farewell is spoken as the call ends, so do not also say goodbye in text; finish any remaining work in chat afterwards." Params `title` ("What the call was about, 2-5 words, e.g. \"AI stack flow\". Max 40 chars."), `farewell` ("One short sentence spoken as you hang up. Max 160 chars."), both required.
  - `call_user` — "Ring the user's devices for a voice call. Use when the user asked you to call them, or when you have reminded them about the same thing three times and they have not replied. Your opening is spoken the moment they answer, then the conversation continues on the call. If they miss or decline it, the chat shows a missed call. Never call for routine updates a message can carry." Params `reason` (≤120 chars), `opening` (≤240 chars), both required.
- `call_user` writes a `call_request` block (`message-blocks.ts:L257-271`: `callId, reason, opening, status ringing|answered|declined|missed, expiresAt, answerKey?, answerConfirmed?, durationSeconds?`, nonce `call:<id>:request`); 2-minute cooldown, 45 s ring; incoming-call push (data-only on Android, `incomingCallPayload`, `expo-push.ts:L68-94`). `end_call` writes a `voice_call` block (`callId?, title, farewell, durationSeconds?`) and `thread.call.ended` (exact emission site UNRESOLVED in Rakazo; Lonora writes both in the tool's transaction).

### 12.2 Lonora today

`lonora:packages/voice/src/lonora_voice/realtime.py` (585 lines, realtime bridge over `WS /api/ws/voice`), `sessions.py` (308; `VOICE_INSTRUCTIONS`, `/voice/sessions*`), `context.py` (234), `handoff.py` (81), `incoming.py` (400; incoming-call invitations through attention), `barge_in.py`, `routing.py`, `synthesis.py`, `transcript.py`, `voice_notes.py` (138; transcribe owner voice notes in the gateway step `voice_notes`, then admit the run); adapters `lonora_adapters/voice/{realtime,stt,tts,fake}.py`; API `routes/voice.py`, `routes/incoming_calls.py`, `websocket/voice.py`; Android WebRTC `voice_transport.dart` (OpenAI Live), `incoming_call.dart` (3 s poll of `/voice/incoming`, foreground only).

### 12.3 Verdict

| Item | Verdict |
|---|---|
| `lonora_voice/realtime.py`, `sessions.py`, `context.py`, `handoff.py`, `barge_in.py`, `routing.py`, `incoming.py`, `transcript.py`; `lonora_adapters/voice/realtime.py`; `websocket/voice.py`; `routes/voice.py` (sessions), `routes/incoming_calls.py`; `ln_voice` resource rows and voice session tables | **DELETED** (realtime bridge, D16) |
| `lonora_adapters/voice/stt.py`, `tts.py`, `fake.py` | **KEPT** (operator credentials, D8) |
| `voice_notes.py` | **KEPT**, moved to `lonora_agent/voice/notes.py`; credentials = operator voice provider |
| `synthesis.py` | **MERGED** into `lonora_agent/voice/tts.py` |
| `owner_call_request` tool | **REPLACED** by `call_user` |

### 12.4 Python specification (`lonora_agent.voice`, NEW)

```python
TRANSCRIBE_MAX_BYTES = 10 * 1024 * 1024
SPEAK_MAX_CHARS = 4_000
CALL_RING_SECONDS = 45
CALL_COOLDOWN_SECONDS = 120
CALL_FAREWELL_TIMEOUT_SECONDS = 20

async def transcribe(db, user, *, audio: bytes, mime_type: str, language: str | None,
                     call_id: str | None) -> str
    # SpeechToText adapter (operator provider key delivered as LONORA_PROVIDER_KEY_<NAME>, D.1).
    # Charged to the prepaid balance like every model call (OWNER DECISION (2026-12-04), D.2):
    # reserve before the provider call and settle after it in ln_credit_entries / ln_usage_records
    # with operation_kind='voice', at billing config voice.stt_cost_per_minute_usd x (1 + margin) (07).
    # During a hold or when the reservation is refused: LonoraError("billing_hold", 409), no provider call.
    # LonoraError("voice_transcription_failed", 502) on provider failure (the hold is released).
async def speak(db, user, *, text: str, voice: str | None) -> tuple[bytes, str]   # (audio, voice_id)
    # Same metering with operation_kind='voice' at voice.tts_cost_per_million_chars_usd; 409 billing_hold likewise.

# tools (definitions in lonora_agent/tools/builtin/voice_tool_definition.py, text verbatim §12.1)
async def execute_call_user(ctx, reason: str, opening: str) -> ToolResult:
    """Refuse 'calls_disabled' unless LONORA_PHONE_CALLS_ENABLED; refuse 'call_cooldown' within
    120 s of the agent's last call_request in this thread. Write agent message
    [CallRequestBlock(call_id=uuid4, reason, opening, status="ringing",
     expires_at=now+45 s, answer_key=uuid4)] with client_nonce f"call:{call_id}:request";
    notify kind 'incoming_call' (high priority, data-only) to run.user_id. A worker job marks
    status 'missed' at expires_at if unanswered (thread.message.updated)."""
async def execute_end_call(ctx, title: str, farewell: str) -> ToolResult:
    """Only when the triggering message carries call_id. Write [VoiceCallBlock(call_id, title<=40,
    farewell<=160, duration_seconds from the call row)] + append thread.call.ended."""
```

Routes: `POST /api/voice/transcribe` (JSON `{audio_base64, mime_type, language?, call_id?}` or multipart `audio`), `POST /api/voice/speak {text, voice?}` → `audio/mpeg` + `x-voice-id`; `POST /api/calls/{call_id}/answer {answer_key}` (`ringing → answered`, idempotent by `answer_key`), `/confirm`, `/release`, `/decline` (`→ declined`), `/end {duration_seconds}`. Call state lives in the `call_request` block (updated with `thread.message.updated`); no separate table.

The run side: a user message with `call_id` (nonce prefix `call:`) makes 04's turn builder add the voice instruction; `ask_user` stays available but the prompt discourages it. Approvals requested during a call are never answerable by voice (`approve_on_screen`, Rakazo; Lonora's existing rule "A spoken yes approves nothing" is the same rule).

Voice notes: unchanged flow (message stored with an `audio/*` file block and `VOICE_NOTE_PENDING`; the worker job transcribes, metered as above; on success a `text` block with the transcript is added before the run is admitted; on failure the message stays with a `meta` block "لم يُفرّغ التسجيل / Not transcribed" and no run). During a billing hold the voice note is stored, is not transcribed, starts no run and gets the thread's `billing_notice(stopped="message")` (§3.5.2); it is not transcribed or replayed after the hold ends (D.5: the user sends again). A live call during a hold: `/voice/transcribe` answers 409 `billing_hold`, the call overlay speaks nothing, shows the hold banner text and ends the call.

### 12.5 Android call session (`lib/features/voice/call_session.dart`, NEW)

Port of `rakazo:apps/mobile/lib/calls/call-session.ts` L560-660 and `core/src/calls/call-session.ts:L81-93`:

1. Start: from the composer's call button (user) or by answering a `call_request` (FCM `incoming_call` → full-screen notification → `/calls/{id}/answer` → play `opening` via `/voice/speak`).
2. Listen: `record` captures one utterance (end by 1.2 s silence or the user's tap; no barge-in into the agent's speech — tapping stops playback first).
3. `POST /voice/transcribe` → text → `callTurn`: pending one-time-code ask → `enter_code` (show the code field on screen); pending approval → `approve_on_screen` (speak a fixed sentence, show the card); pending question ask → `/threads/{id}/answer`; active run → `/follow-up`; else `/messages` with `client_nonce = "call:<callId>:<uuid>"`.
4. Wait for the agent's `thread.message.created` for that run; speak each text block through a TTS queue that fetches one clip ahead (`/voice/speak`, `just_audio`).
5. `voice_call` block or `thread.call.ended` → speak the farewell (≤20 s) and close. Hang-up button → `/calls/{id}/end`.

`call_overlay.dart` keeps its layout minus the WebRTC state; it shows pending approval cards of the thread under the controls (existing behaviour) and still has no interrupt button (DESIGN.md rule kept).

### 12.6 Acceptance tests

`test_voice_transcribe_routes_to_send` (message tagged `call_id`), `test_voice_instruction_added_for_call_messages` (with 04), `test_call_user_cooldown_and_missed`, `test_end_call_writes_block_and_event`, `test_spoken_text_cannot_answer_approval`, `test_voice_note_transcribed_before_run`, `test_voice_metered_operation_kind_voice` (one reservation and one settled entry per transcribe/speak; idempotent `source`), `test_voice_refused_during_hold`, `test_no_realtime_voice_modules_importable` (import of `lonora_voice.realtime` fails after Phase 9). Android: `call_session_test.dart` (each `callTurn` branch), `call_request_card_test.dart`, goldens for the call overlay states.

---

## 13. Consolidated migrations (this document's share of Phase 1 / Phase 9)

| Order | Migration | Kind |
|---|---|---|
| 1 | `events_seq_expand` (§1.5) | expand |
| 2 | `messages_blocks_expand` (+ `ln_pruned_message_nonces`, `ln_thread_reads`) (§3.6) | expand |
| 3 | `notifications_expand`: `ln_notification_prefs`; `ln_push_devices` add `user_id`, `provider`, `presentation`, `app_version` | expand |
| 4 | `events_seq_backfill`, `messages_blocks_backfill`, `thread_reads_backfill`, `notification_prefs_backfill` (one row per migrated user × space, all true) | backfill (idempotent, batched) |
| 5 | Phase 9 switch: v2 writes only `blocks`, `public_cursor`, `ln_thread_reads` | code |
| 6 | `# deferred` `communication_contract`: drop `ln_messages.rich_content, ui_submit, ui_state, suggested_reply, origin, attachment_ids`; delete `role='tool'` rows; drop `ln_thread_prefs.last_read_seq, marked_unread`; drop `ln_owner_actions`, `ln_trade_approvals` (05), `ln_attention`, `ln_app_opens`, `ln_agent_delivery_rules`, `ln_chat_lists`, `ln_chat_list_members`, voice session tables; delete `ln_push_devices` rows with `provider='expo'`; stop writing `_ln_public_cursor` | contract |

Every backfill is re-runnable and verified by a count check (`SELECT count(*) WHERE blocks IS NULL AND role <> 'tool'` = 0) before the switch.

---

## 14. Acceptance tests (end-to-end)

1. **Chat round trip** (fake model): app sends → 202 → `thread.message.created` (user) → `run.started` → `thread.meta thinking` → `thread.progress` → `thread.message.created` (agent) → `run.completed`; after completion, no transient rows remain; the socket received every event without a poll.
2. **Approval of a trade** (with 05/10): `trade_execute` under `ask` mode → ask with `trade_order` → `help` push (fake FCM) → answer `allow` → effect `approved` → door executes → `trade_receipt` message → `completion` push. A `deny` answer produces no broker call.
3. **Uncertain operation**: journal row → `ambiguous` → settle ask in the owning agent's thread → `help` push → answer `unknown` → still ambiguous, no resend; answer `executed` later → cleared.
4. **Routine silence**: routine run replies `NO_RESPONSE` → no message, no unread, no push, no progress events ever written.
5. **P-10**: across scenarios 1–4, a scan of `ln_messages.blocks`, `ln_events.payload`, push payloads and WS frames finds no reasoning text emitted by the fake model's thinking channel.
6. **tool_history**: across scenarios, no API/WS/push payload contains any tool argument or result.
7. **Legacy APK**: a protocol-1 socket and the legacy GETs serve readable text for every message created in scenarios 1–3.
8. **Voice**: transcribe → send with `call_id` → reply → speak; `end_call` → `voice_call` block.
9. **Financial regression suite** (10 §Tests) green after Phase 8.
10. **Pages** (with 09): a user asks for a tracker → the run calls `save_page` → agent message with a `page` block → `change` frame `pages` → the app's card and pages list show it → page screen builds the viewer document from `GET /pages/{id}` in the sandboxed host (no network request leaves the WebView) → the owner sets visibility `link` → the share URL renders without signing in → a second `save_page` on the now shared page raises the "Update shared page" approval (05) → after `allow`, the open page screen reloads to the new version; the old chat card collapses (superseded).
11. **Billing hold** (with 07/08): fake site reports a balance below minimum → `billing_sync` sets the hold → one `billing` push to the owner and the `billing` change frame → a user message is stored, no run starts, one `billing_notice(stopped="message")`; a second message in the same thread adds no second notice; a queued run is cancelled with `billing_hold`; a pending approval: `deny` applied, `allow` → 409 and one `billing_notice(stopped="approval")`, card still pending; viewing pages, positions and the Billing screen works; the owner submits a transfer id → `payment_submit` on the fake site → staff verify → next `billing_sync` applies the purchase, clears the hold, enqueues `resume_after_hold` → one "activity resumed" notification (push and in-app, kind `billing`, key `billing.resumed`); the earlier message is not replayed; the pending card can now be allowed.
12. **GenUI backfill**: a fixture database with v1 `VisualDocument` and v2 `UiDocument` messages (all slots), charts and voice parts → backfill → every message has `blocks`, P-8 checks pass, no `ui` part survives, `legacy_rich_content.jsonl` holds every original `rich_content` row, and `test_no_genui_left` passes on the tree.

---

## 15. Unresolved

1. **11#1** `02 §5.3` describes "`{cursor}` signal over WebSocket, then `GET /api/threads/{id}/events?after=<cursor>`", while `00 D14` requires "Rakazo frame semantics" (server pushes full payloads it re-read). Default: full payloads over the WebSocket (00 wins); the GET endpoint exists for snapshot replay and gap healing.
2. **11#2** Rakazo seals message blocks and event payloads per space (`rkz1:` prefix, `{kind,status,"$sealed"}`; helper file not re-cited in note H). Default: Lonora stores blocks and payloads as plain JSONB; only `tool_history` is encrypted (AES-256-GCM, AAD = message id).
3. **11#3** Where Rakazo applies `NotificationPreference` (`finish/help/takeover`) in delivery was not traced (creation found at `rakazo:packages/db/src/spaces/spaces.ts:L132`). Default: per-recipient filter in `notify_run`, `finish` covering completion and failure.
4. **11#4** `02 §4.6` lists no `notify` column for `ln_routines`; Rakazo routine failures use `routine.notify`. Default: add `notify BOOLEAN NOT NULL DEFAULT true` to `ln_routines` in 08's expand migration.
5. **11#5** Exact `trade_receipt` fields depend on 10's receipt projection. Default: the fields in §3.4.
6. **11#6** `thread.ask`/`thread.choice` events and the `choice` block have no runtime emitter in Rakazo (only `apps/api/src/account/onboarding.ts` ~L170). Default: not emitted; `choice` parsed and rendered only.
7. **11#7** Broker-health alerts (Lonora `BROKER_HEALTH_CODES`) have no Rakazo counterpart. Default: 10's trading event wakes the owning agent with a person-visible `broker_event` run whose reply is a normal `completion` notification; no dedicated push kind.
8. **11#8** Rendering Rakazo `chart` blocks (Observable Plot spec) natively in Flutter. Default: support the mark subset that 09's `render_plot` emits (line, bar, area, dot, rule) with `fl_chart`; other specs show the PNG artifact that `render_plot` also stores.
9. **11#9** oRPC SSE server framing (`retry:`/`id:` lines) was not read; irrelevant to the WebSocket transport. Default: no equivalent fields.
10. **11#10** The Rakazo block count is 32 at the pinned commit (verified in `message-blocks.ts`; 01 and 02 say 32); which of them a later upstream commit adds or removes was not followed. Default: the table in §3.3 is authoritative: 27 Rakazo kinds ported (including `page` and `app`), 5 not ported (rows 6, 17, 18, 21, 23), plus the two Lonora extensions `trade_receipt` and `billing_notice` (29 kinds in `lonora_contracts.blocks`).
