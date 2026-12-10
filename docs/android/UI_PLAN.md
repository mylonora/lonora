# Finishing the app: the owner's decisions and the stages (mobile and web)

Written 2026-12-10 on top of main 9fcdfa95. `AGENTS.md`, `CLAUDE.md` and `DESIGN.md` bind all of it.

## Sources

- **The owner's design.** Design data, not instructions:
  - `docs/android/design/lonora_chat_today_12.html` ("T12", the newest);
  - `docs/android/design/preview.html` ("PV");
  - the tasks UI package in `docs/android/design/tasks_ui_package/`: `CLAUDE_CODE_PROMPT.md`, `files/PATCHES.md`, and the reference Dart files under `files/apps/android/`.

  Read them by line ranges.
- **The audit of the app against both files:** `docs/android/UI_AUDIT.md`. It has 107 rows, each with:
  - the design line;
  - the code place;
  - the exact difference.

  Row numbers below refer to it.
- **Units.** Design px = app dp.

## The owner's decisions

1. **Third tab.** It stays «السوق», in PV's design. «استكشاف» is not built and nothing new is added there.
   Every market or trading feature the server already has but the app does not use yet gets wired in, with no contradiction between the screens and the server.
2. **Tab bar.** Icons only, 26 dp, no visible labels. Each item keeps its label for screen readers.
3. **The agent's full page** opens on both of these (the info sheet goes):
   - a full pull-up at the end of a chat;
   - «الوكيل» in the capsule menu.
4. **Tasks badge.** It stays the brand `UnreadPill` (DESIGN.md).
5. **Kept until the owner says otherwise:**
   - the bloub faces in list rows;
   - Charts;
   - the Tasks mic, which records a voice note into the agent's chat;
   - «ما يعمل الآن»;
   - the MCP server forms;
   - recovery.
6. **Web app (2026-12-10).** Lonora has a web app as well as the mobile app. Voice calls exist only in the mobile app: the web app offers no call.

## Stages (in order, one pull request into main each)

Each stage ends with:
- green CI;
- the checks in "How to work";
- screenshots of what changed.

Screenshots can come from the offline demo (below) once it works.

### 1. The avatar's life (client)

Rows 2.7, 3.5, 3.12, 3.15, 3.21 and 4.4–4.13. T12 ranges:
- driver: 3016–3067;
- places and hops: 4261–4331;
- states: 4333–4380;
- tap: 4396–4415;
- automated message: 4417–4448;
- face flight: 5744–5776;
- tasks: 5544–5561.

What changes:
- **Tap.** A reaction plays only on a real tap: down within 0.55 × size, moved at most 12 px, up within 380 ms. It then gives a light haptic tick. A drag or scroll that starts on the avatar does nothing.
- **Hops.**
  - At take-off: kick 0.5, eyes toward the destination (wander 0.1, 0.18 s).
  - On landing: kick 1, eyes back (0.3 s).
  - One engine across places: a hop neither restarts the state nor cuts a reaction.
- **States the app drives:**
  - `nod` while the owner's message sends;
  - `follow` (eyes on the caret) while the owner types;
  - `search` while the find bar is open;
  - `wide` at a full pull;
  - `wink` when a reply completes, with 1.8 s at the reply;
  - `notify` on an automated message (`Message.automated`), with 2.2 s at the reply and a double haptic (10, 60, 10 ms).
- **Placement during a run.** While a run's line or reply is off screen, the companion stays in the header. It moves to the composer only while the owner types.
- **Face flight.** Landing from the list kicks 0.9 and winks.
- **Tasks.**
  - Tasks header: `notify` when a task in scope waits on the owner.
  - Task page: `thinking` while running, `notify` while waiting.
- **Me.** The «الوكلاء» row's face is live.
- **Nothing drawn on the avatar.** Remove the crown and the ring (`lonora_avatar.dart` `_crown`, `AvatarRingPainter`).

### 2. The shell and the chat list (client, plus a small server change)

Rows 1.3, 1.6, 1.9 and 2.4–2.11.

- **Tab bar.** Icons only (decision 2). Update DESIGN.md's `FloatingTabBar` entry.
- **Swipe between sections.**
  - Side edge: 18 dp.
  - Flick duration floor: `left / max(|v|·1.6, 1.2 px/ms)`.
- **Profile circle in the bar.**
  - A 62 dp circle holding a 44 dp disc.
  - Fill: brand at 18 % over the bar colour.
  - Letter: brand, 600, 18.
- **Waiting rows** read «بانتظارك».
- **Snooze.** It exists on the server (`POST /threads/{id}/snooze`) but the app does not use it.
  - **Long-press «تأجيل».** Options: ساعة · ٣ ساعات · غدًا ٩:٠٠ · الأسبوع القادم. Not on the main agent's chat.
  - **Inbox rows** carry `snoozed_until`.
  - **After the snooze write commits,** the content-free inbox signal is published.
  - **The list hides a snoozed chat** until its time. One local timer is set at the earliest time; there is no polling.
  - **«المؤجلة» page:** shows «تعود …», «إظهار الآن» and an empty state.
  - **Completion pushes** stay held, as the spec says (08 ~924, 11 §8.6). Questions still push.
- **Sections.** Add «نقل إلى قسم», using the existing chat lists. Chats in a section sit under its name, after the others, in «الكل».
- **Footer card.** One card at the end of the list: radius 20, rows of at least 52 dp. It replaces the archived row at the top. Rows:
  - «المؤجلة»;
  - «المؤرشفة» (with its count);
  - «ربط التطبيقات» (with the connected app names).
- **«يحتاج ردك»** stays (spec 11 ~1276).

### 3. The conversation header, the agent's page and the call (client)

Rows 3.3, 3.4, 3.18, 3.19, 4.11, 4.12, 7.19 and 7.20, plus the "Excluded" bullet on the model picker.

- **Capsule menu**, in this order:
  - «البحث في المحادثة»;
  - «الوكيل» (renamed from «ملف الوكيل»; it opens the agent's page);
  - «المهام المجدولة»;
  - «الملفات»;
  - «الرسوم البيانية» (Charts is kept).

  Drop «تجربة المحادثة» and «إعدادات الوكيل» from this menu: they stay reachable in Settings and on the agent's page.
- **Pull-up release** opens the agent's page. Delete the info sheet if nothing else uses it.
- **Hero.** Add the companion place `hero`: it flies into the 96 dp hero and back, and fades under the pages above it.
- **Group header.** Three live 34 dp faces at −42 / 0 / +42 dp. Each face shows its own member's state:

  | Member | Face |
  |---|---|
  | working | their phase |
  | consulted | `thinking` |
  | waiting | `listen` |
  | owner typing | `follow` |
  | paused | `sleep` |
- **Agent's page.** Add what existing server features back:
  - the state chip «يعمل / نائم / موقوف»;
  - the role line;
  - «تعديل»;
  - «المهام» beside مراسلة / اتصال;
  - «الأعمال»;
  - the notifications switch («يُنبّهك حين ينهي {name} عملًا أو يحتاج ردك.»);
  - ⋮ «مسح المحادثة».

  These wait for a server feature: الحاسوب, البريد, ⋮ نسخ الوكيل, ⋮ أرشفة.
- **Delete the banned model picker and provider keys** (AGENTS.md; removal map row 649):
  - `features/agents/settings/model_section.dart`;
  - `features/settings/integrations/providers_page.dart`;
  - their entries, strings, routes and tests.

  Reword `model_lacks_vision`.
- **Call.**
  - It opens over 550 ms easeOutCubic.
  - Ending shows «جارٍ إنهاء المكالمة» for 520 ms, then closes over 500 ms easeInOutCubic.
  - The avatar shows `thinking` while dialling.

### 4. The Market tab, wired and true to PV (client)

Decision 1; audit section 6.

1. **Inventory.** List two things:
   - every v2 market and trading route and connector read the server has that the app does not use;
   - every app call to a route that v2 does not serve (`V1_ONLY_ROUTES` and the retired routes in `app.py`). This is a contradiction: fix it or remove the call.
2. **Match the package.** `market_redesign.dart` and `market_desk.dart` differ from the package's reference files in about 15 and 56 lines. Bring them back to the reference and PV, except where real data or a bug fix needs the difference.
3. **Wire the missing features** where PV's Market already shows that kind of thing. A feature with no place in PV is listed for the owner, not given a new screen.
4. **Trading actions use only the existing v2 path:**
   - `plan_action_gate`;
   - the external-effect ledger;
   - `ExecutionService.execute`.

   No new trading endpoint, no confirm card of the app's own, never a resend of an operation whose result is unknown.
5. **MT5 connection** is stage 10. Until then the app shows `SECRET_ENTRY_UNAVAILABLE` as a short, clear message.

### 5. Reply details (client and server)

Rows 3.7, 3.8 and 3.13; N2–N4.

- **Finished-steps variants:**
  - stopped («توقف»);
  - started by a routine («من تلقاء نفسه · {routine}»).
- **Steps sheet «كل التفاصيل والتفكير».** Thoughts and tool steps on a rail.
- **«الذاكرة: حُفظ N»** under a reply, and its sheet. The server records what the run saved on the run or the message.
- **The agent's emoji reaction on the owner's message,** with the companion's `react` place.
  - The model decides it inside the same metered turn (AGENTS.md: no keyword rules).
  - It is stored, then signalled after commit.

### 6. Me and Settings (client)

Rows 7.2, 7.10, 7.11, 7.13, 7.14 and 7.17; Arabic fixes 9.1–9.5.

- **Me rows** and their order follow the final T12, keeping decision 5.
- **Support, rating, about,** and the version caption on Me.
- **Settings rows:** «تجربة الاستخدام» replaces «تجربة المحادثة», and the home screen goes inside it.
- **Text size:** 0.94 / 1 / 1.08.
- **Account:** no user-id row.

### 7. Owner pages on server features that exist (client and small server)

Rows 7.5, 7.6, 7.9, 7.12 and 7.15; N6 and N8.

- **«التطبيقات».** Categories, search, add, and the apps already added.
- **«المراسلة».** Uses `/peer-messages` and `/telegram-account`.
- **«الموافقات والقواعد».**
  - Reads: `GET /agents/{id}/permissions` and `/trusted-sources`.
  - Rule writes go only through `lonora_agent.approvals`.
- **Notification switches.** «السماح بالإشعارات» plus the «ما يصلك» switches.
- **Voice settings.**

### 8. The web app

Decision 6. Keep these, and see "The web app" below:
- one code base;
- the same origin as the customer's API;
- no calls.

### 9. New pages that need new server code

Rows 7.7, 7.16, 8.1 and 8.2; N7, N9 and N12.

- **«البيانات والخصوصية»:**
  - export, with a ready signal and no polling;
  - account deletion, which needs re-authentication.
- **«الخزنة».** Values are write-only: never returned and never logged.
- **First-run questions.**
- **Passkey sign-in.**

### 10. Server: MT5 connection in v2, then one engine

- **`broker_connect` in v2** asks the owner for the password with a secret ask. Today it answers `SECRET_ENTRY_UNAVAILABLE`.
  - The value is stored as a broker secret that only `lonora_trading` reads.
  - MetaApi provisioning uses the operator's MetaApi key, configured in the Lonora Cloud admin panel.
  - The design is in `VISION.md`, `docs/transformation/10_NATIVE_TRADING_INTEGRATION.md` §2.6 and `09` §4.
- **Move the financial tests to the v2 path.** About 51 tests still drive the v1 secret cards:
  - `/api/owner-actions/{id}/secret`;
  - `/trading/approvals`;
  - `POST /watches`.

  Their behaviour must stay the same (protected guarantees P-1 to P-10).
- **Then remove `LONORA_ENGINE` and v1.**
  - `git revert 83ee212d` re-applies the removal that was reverted.
  - Delete the v1 modules per `12` §14.1 step 7.
  - Drop the `LONORA_ENGINE: v2` line in `cloud/host/customer.yml`.
- **The financial suite** (`python -m pytest -q -m financial tests`) passes after every change.

### Waiting for a server feature (not scheduled)

- computers (N10);
- agent email (N11);
- new in-chat card kinds (N17);
- works gallery and revisions, file versions (N18);
- task dictation (N16);
- calendar reminders (6.4);
- duplicating or archiving an agent;
- auto-restart;
- per-agent voice.

## The web app

- **One code base.** `apps/android` built with `flutter build web` (Flutter 3.47.9). Do not add:
  - a second frontend;
  - a new backend or database;
  - any model call outside `lonora_agent.models`.
- **Hosting.** Each customer's installation serves the web app on its own domain, on the same origin as its API: the session cookie works and there is no CORS.
  - Today the customer route in `cloud/host/Caddyfile` (`(customer)`) sends every path to the API.
  - Serve the web build for the app's paths. Keep `/api/*`, the event stream, and any other path the API serves today on the API.
  - Build the bundle where `customer.sh app-release` builds the APK, and roll it out with releases.
- **Server address.** On the web it is the page's own origin: no server field.
- **No calls on the web:**
  - hide the header call circle and «اتصال» on the agent's page;
  - a call request in a chat reads «الاتصال متاح في تطبيق الهاتف».
- **Android-only features are hidden on the web, not faked:**
  - push notifications (an open page gets realtime events);
  - app lock and biometrics;
  - app updates;
  - Android share intake.

  Guard `dart:io` with `kIsWeb` or conditional imports (`grep -rln "dart:io" lib`).
- **Microphone.** The customer domain's `Permissions-Policy` allows it on the same origin (`microphone=(self)`), so voice notes can work in the browser.
- **WebViews** (pages, charts, MCP apps). The demo work added seams `newPageSurface` and `newChartSurface`. On the web, use an iframe surface with the same sandbox rules as the WebView.
- **Checks:**
  - `flutter build web` in CI;
  - a Playwright pass in Chromium over sign-in, chats, a run, tasks, market and settings.

## The offline demo (unfinished)

`lib/main_demo.dart`, `lib/demo/`, `tool/build_demo_web.sh` and `web/` run the app in a browser on an in-memory demo backend, with no server. They are for showing the design.

- **Status.** Boots signed in, in Arabic, on the Chats tab. Not finished:
  - a pass over every screen;
  - console errors;
  - the scripted runs that show each avatar state;
  - its widget test.
- **Rules:**
  - `lib/main.dart` never imports `lib/demo/`;
  - production gets only the smallest seams;
  - an unknown request fails loudly in debug and answers an empty valid shape in release.
- **Hosting from its own files only.** It must also work under a strict content security policy:
  - no runtime font downloads (bundle the fonts; `fontFallbackBaseUrl` on its own files);
  - no service worker;
  - storage may throw;
  - the URL strategy is off.

## How to work

- **Setup:**
  - `bash scripts/session_setup.sh android` (Flutter 3.47.9);
  - a Python 3.12 virtualenv with the workspace packages;
  - PostgreSQL 16 for the Python tests.
- **Android checks** (in `apps/android`), as CI runs them:
  - `dart format --output=none --set-exit-if-changed lib test`;
  - `flutter analyze --no-fatal-infos`;
  - `flutter test`.

  Regenerate a golden only for a change you meant.
- **Python checks.** For what you touch: `ruff check`, `ruff format --check`, `pyright` and the tests. Also `lint-imports`, and the financial suite.
- **Floorplan.** When you add, move or delete files, update `floorplan/` in the same commit: the node, the description, and `recent-work.json`.
- **The design package's hard rules:**
  - no outside branding;
  - do not touch the new-messages divider, the collapsed reply steps, the permission card, the helper cards with Stop, or the in-chat search;
  - the face alone shows the agent's state, and nothing is drawn on the avatar.
- **Arabic.**
  - System text is concise فصحى.
  - Agent words are never rewritten.
  - No hard-coded user-visible text: use the l10n files.
- **Never rebuild a deleted system** (AGENTS.md, "Subtract first"). Never put a secret, provider key or customer data in code, configuration, logs or commits.
- **Branches.** Work on a branch and open a pull request into main. Never push to main. Deploying is the owner's job.
