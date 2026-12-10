# Audit: the Android app against the owner's design files (main 9fcdfa95, 2026-12-09)

The plan built on this audit, with the owner's decisions, is `docs/android/UI_PLAN.md`.

**Counts (107 items): DONE 45 · PARTIAL 48 · MISSING 14.** By area (DONE/PARTIAL/MISSING): shell 6/5/0 · chats 5/6/2 · conversation 9/7/5 · avatar 5/8/1 · tasks 9/1/0 · market 3/1/0 · Me and settings 3/12/5 · sign-in, states and toasts 4/3/1 · Arabic 1/5/0. Eight owner decisions (D1–D8) come first; 18 features have no code yet (N1–N18).

## Sources and how they relate

- **T12** = `docs/android/design/lonora_chat_today_12.html` (8625 lines). It contains everything in **PV** (every function in
  PV also exists in T12) plus later layers: v22–v27 (2–3 Dec) add Rakazo-derived pages, then delete or trim
  many of them (8313–8469). T12 is the newer file. Line numbers below are T12 unless marked PV.
- **PV** = `docs/android/design/preview.html` (2 Dec) with the package in `docs/android/design/tasks_ui_package/`
  (`CLAUDE_CODE_PROMPT.md`, `files/PATCHES.md`, reference Dart files under `files/apps/android/`). The app follows PV/package where the two differ.
- "Final T12" means after its own deletions: v25 deletes `models, providers, addprov, modelconn, modelpick,
  modelset, chatmodel, orgmodels, server, usagedetail`; v26 deletes `meetings, meetcal, labs, board, activity,
  recovery, servers, mcpserver, addcustom, aishare` and trims Settings; v27 deletes `charts, chart, newssrc,
  org, orgmembers, space, spacemembers` and three capsule-menu items.
- Earlier audits re-checked: every stream J "missing/server-gap" item and every stream M PARTIAL item is now
  on main (status line gone, details sheet without ✕, task page re-reads, `taskInk`, result card `around:`,
  dead paused branches gone, scope test). They are not repeated as gaps.

## Where the two files disagree (the owner decided these: see UI_PLAN.md)

| # | Question | PV / package / app today | T12 (newer) |
|---|----------|--------------------------|-------------|
| D1 | Third tab | «السوق» (redesign + desk) | «استكشاف» hub; trading moves to a page «التداول» (1347, 7521–7556, 7648) |
| D2 | Tab labels | icon + 11 px name | icons only, 26 px (CSS 1130–1133, "3 Dec") |
| D3 | Pull-up / capsule «الوكيل» opens | agent info sheet (PV 3742) | the agent's page (4079 `push("bot")`) |
| D4 | Tasks badge | DESIGN.md: `UnreadPill` brand | attention orange, 18 px, ring, pop (CSS 425–426) |
| D5 | List row faces | bloub avatar (app) | small SVG faces with CSS states (CSS 291–306) |
| D6 | Charts | app has a Charts feature | v27 deletes Charts everywhere (8465) |
| D7 | Tasks mic | voice note into the agent's chat (app) | «إملاء مهمة»: speech becomes a new task (7781) |
| D8 | Extra app items T12 removed as "technical" | «ما يعمل الآن», MCP server forms, recovery | deleted in v26 |

## 1. App shell

| # | Item | Design reference | State | Where in code | What differs, precisely | Size | Server work? |
|---|------|------------------|-------|---------------|-------------------------|------|--------------|
| 1.1 | Bar: Chats · Tasks · third tab, profile circle beside it | 1333–1356; PV 1007–1024 | DONE | app/home_shell.dart `AppTabBar` | Third tab: see 1.2 | – | none |
| 1.2 | Third tab content | 1317–1325, 7521–7556 | PARTIAL | home_shell.dart `android_market`, features/market/* | App = PV Market. T12 shows «استكشاف»: header capsule «ابحث في استكشاف», sections اقتراحات · التطبيقات · المهارات · [القوالب: excluded] · الأخبار · الأعمال · «المزيد» (التداول, التقويم الاقتصادي, الإضافات). Decision D1; no Explore code exists | L | yes, if chosen (suggestions) |
| 1.3 | Tab labels | PV CSS 173–176; T12 CSS 1130–1133 | PARTIAL | floating_tab_bar.dart 501–512 | App draws 11 px 500/600 labels and `LnSize.chromeIcon` icons. T12: labels hidden, gap 0, icons 26 px. Decision D2 | S | none |
| 1.4 | Chosen tab: lighter outlined pill as wide as the tab, nothing grows | CSS 170, 420–421 | DONE | floating_tab_bar.dart 376–400 | – | – | none |
| 1.5 | Bar drag: highlight under the finger, lean 0.22, resist 0.25 past ends, tick per tab, land 240 ms cubic(.3,1.25,.5,1) | 5053–5094 | DONE | floating_tab_bar.dart 241–283 | – | – | none |
| 1.6 | Swipe between sections | 4861–4976 | PARTIAL | app/tab_slide.dart 61–76, 241–283 | Same 220 ms cubic(.2,0,0,1), fling cubic(.18,.72,.26,1), commit 0.32, flick 0.42 px/ms, rubber 14 %, 150–300 ms. Differs: side edge 20 dp (design 18 px); flick duration lacks the design's floor (`left / max(abs(v)·1.6, 1.2 px/ms)`), so slow flicks settle slower | S | none |
| 1.7 | Highlight fades past Market (1 − past·1.6); profile circle takes fill + outline | 4803–4814, CSS 180–182 | DONE | floating_tab_bar.dart 351–355, 559–575 | – | – | none |
| 1.8 | Tasks badge | CSS 425–426 | PARTIAL | floating_tab_bar.dart 487–491; badges.dart `UnreadPill` | Design: `--attention` #FF6438 (dark #FF7A52), 18×18, radius 9, 600 11/18 px, 2 px ring in bar colour, top 1 / start 50 %+4, pops 260 ms scale .4→1 cubic(.45,1.45,.8,1) when it changes. App: brand fill, 20×20, no ring, no pop, top −6 / start 14. Decision D4 | S | none |
| 1.9 | Profile circle | CSS 177–182; 1353 | PARTIAL | me_screen.dart `OwnerInitialAvatar` (used at home_shell.dart 258) | Design: 62 px circle holding a 44 px disc, fill brand 18 % over the bar colour, letter in brand 600 18 px. App: 40 dp solid brand disc, white letter 16.8 px | S | none |
| 1.10 | Haptic tick on tab tap, swipe commit, bar crossing | 4851 vibrate(6), 5077 vibrate(4) | DONE | tappable.dart (haptic), tab_slide.dart 270, floating_tab_bar.dart 280 | – | – | none |
| 1.11 | RTL: next tab on the left, drawer from the start edge | 4798–4800 | DONE | tab_slide.dart, drawer_scaffold.dart | – | – | none |

## 2. Chats

| # | Item | Design reference | State | Where in code | What differs, precisely | Size | Server work? |
|---|------|------------------|-------|---------------|-------------------------|------|--------------|
| 2.1 | Chats tab opens on the last chat; Chats again returns from the list | 5563, 4843 | DONE | chats_home.dart (stream J) | – | – | none |
| 2.2 | ≡ drawer push-reveal | 5645–5729, CSS 620–641 | DONE | design/components/drawer_scaffold.dart 89–153 | peek 82, max 360, corners 64·p, veil 0.6·p, edge 20, fling 365 px/s all match | – | none |
| 2.3 | Drawer: find, +, pinned first, rows, «كل المحادثات» | 1180–1196, 5615–5623 | DONE | chat_drawer.dart (stream J) | – | – | none |
| 2.4 | «كل المحادثات» page and filters | 646–667, 5624–5644 | PARTIAL | chats_screen.dart 537, chat_rows.dart 17 | Design chips: الكل · غير مقروءة · المفضلة · الوكلاء · المجموعات. App adds «يحتاج ردك» (`needsYou`) | S | none |
| 2.5 | Waiting row: preview replaced by «بانتظارك» | 5634–5640 | MISSING | chat_list_row.dart `ChatPreviewKind` (no waiting kind) | App shows the last message; only working rows get the brand-coloured preview | S | none |
| 2.6 | Row faces show state with the eyes only, no badge | CSS 291–306, 5591–5602 | PARTIAL | chats/chat_widgets.dart 40–75 | App: bloub avatar in `thinking` / `notify` / `sleep`, animated only while working or waiting. Design list faces: working bobs 2.5 px each 1.1 s with a breathing halo and eyes scanning ±2.6 px over 1.6 s; waiting eyes lowered (scaleY .82) blinking every 3.4 s; sleeping 50 % opacity, eyes scaleY .16. Group rows: all members' faces side by side (21 px drawer, 28 px list); app shows two overlapping. Decision D5 | M | none |
| 2.7 | Tap a row: face flies into the header | 5744–5776 | PARTIAL | chats/face_flight.dart 45–47, 152 | Path, 540 ms, cubic(.33,.8,.25,1), ×1.18 peak match (fade 216 vs 220 ms). On landing the design kicks the head (0.9) and plays `wink` on the companion; app only ticks | S | none |
| 2.8 | Long-press menu (480 ms, 8 px slop, tick) | 7701–7743 | PARTIAL | chats_actions.dart, list_sheets.dart | App: read/unread, pin (max 3), mute, favourite, add to list, archive, clear, delete. Missing «تأجيل» (ساعة · ٣ ساعات · غدًا ٩:٠٠ · الأسبوع القادم; not on the main agent) and «نقل إلى قسم» | M | yes: snooze must hide the chat until a time; `POST /threads/{id}/snooze` today only holds pushes |
| 2.9 | Sections: chats moved into a section sit under its name after the others in «الكل» | 7676–7681 | PARTIAL | chat_lists (lists as filter chips) | App lists are chips/filters; no headed sections in «الكل» | M | none (chat_lists.py) |
| 2.10 | List footer card: «المؤجلة» (if any), «المؤرشفة» (count), «ربط التطبيقات» (connected app names) | 7682–7693, CSS 965–969 | PARTIAL | chats_screen.dart 293 `ArchivedRow` | App: one archived row at the top of the list. Design: one grouped card (radius 20, rows ≥52) at the end with three rows | S | none |
| 2.11 | «المؤجلة» page («تعود …», «إظهار الآن», empty state) | 7697–7699 | MISSING | – | No code | S | with 2.8 |
| 2.12 | + menu: وكيل جديد · مجموعة جديدة · إدارة الوكلاء | 5797–5830, 7744–7755 | DONE | chat_drawer.dart | «من قالب» excluded (templates) | – | none |
| 2.13 | Search in drawer and list | 5737–5743 | DONE | search_screen.dart (stream J) | – | – | none |

## 3. Conversation

| # | Item | Design reference | State | Where in code | What differs, precisely | Size | Server work? |
|---|------|------------------|-------|---------------|-------------------------|------|--------------|
| 3.1 | Header: ≡ and call circles 44 on 48, fade 172.5, name pill 31 at 39.5 | CSS 115–128 | DONE | conversation_header.dart, title_capsule.dart | – | – | none |
| 3.2 | Name pill rises 33 px (360 ms cubic(.2,0,0,1)) while the avatar is at working/reply/composer/empty | 4296–4305, CSS 605–608 | DONE | conversation_header.dart 236–238; title_capsule.dart 33/39.5/360 ms | – | – | none |
| 3.3 | Capsule menu | 3913; v27 8466–8469 | PARTIAL | conversation_header.dart 270–320 | Final T12: «البحث في المحادثة», «الوكيل» (opens the agent page), «المهام المجدولة», «الملفات». App also has «الرسوم البيانية», «تجربة المحادثة», «إعدادات الوكيل», and names the second item «ملف الوكيل» | S | none |
| 3.4 | Pull up at the list's bottom: ring 60, arc r27 stroke 3 accent, «معلومات الوكيل», full at 120, ×0.85 | 1227–1233, 4128–4188 | PARTIAL | agent_info_sheet.dart (`AgentInfoPull`, 120), conversation_screen.dart 1143–1180 | Pull matches. Release: T12 opens the agent page (D3), app opens the sheet. The companion does not turn `wide` when full | S | none |
| 3.5 | Where the companion sits in the chat | 4261–4292 | PARTIAL | conversation_screen.dart 1099–1118 | Sizes match (header 48, composer 36, working 32, reply 28, empty 72, pull 36) except the group header (design 34). Rules differ: (a) running with the working line/reply off screen: design stays in the header (composer only while typing), app goes to the composer; (b) a finished reply keeps it at the reply 1.8 s with `wink` (`afterGlow`), app returns at once; (c) no `react` place (3.13) | S | none |
| 3.6 | Bubbles, new-messages divider, folded steps, permission card (allow once / always / deny / expired), helper card, find bar | CSS 324–383, 3392–3460 | DONE | message_widgets.dart, finished_steps.dart, blocks/ask_card.dart, blocks/helper_card.dart, chat_find.dart | Owner's rule: keep as is | – | none |
| 3.7 | Folded steps row variants | 3351–3391 | PARTIAL | finished_steps.dart | App: «تم · N خطوات · M ث», «+N خطوات سابقة». Missing: stopped («توقف», square), run started by a routine (clock, «من تلقاء نفسه · {routine}»), «كل التفاصيل والتفكير» opening a steps sheet (thoughts and tool steps on a rail: 30 px indent, 9 px dots, 1.5 px line, tool chip mono 13/18) | M | maybe: routine title and thoughts on the run |
| 3.8 | «الذاكرة: حُفظ N» under a reply → memory sheet (success-coloured rows, radius 24) | 3276–3282, CSS 263–268 | MISSING | – | No code | M | yes: memories saved by the run on the message |
| 3.9 | Swipe to reply 64/80, quote above the composer, quote tap flashes | 4977–5052 | DONE | design/components/message_bubble.dart 254–257 | – | – | none |
| 3.10 | Task strip under the reply that made the task | 3270 | DONE | task_strip.dart (stream M) | – | – | none |
| 3.11 | Agents' discussion row and read-only page | 3311–3327, 5406–5542 | DONE | agent_discussion.dart (stream J/M) | – | – | none |
| 3.12 | Companion shows `search` while the find bar is open | 4347 | MISSING | conversation_screen.dart `_avatarState` 1184–1209 | No find check | S | none |
| 3.13 | Agent's emoji reaction on the owner's message (👍 ❤️ 🎉 🫂 😂; pill 26 high at the bubble's bottom start; reactPop 420 ms cubic(.3,1.6,.5,1)); companion hops to it (30 px) and plays wink / burst / spin | 3663–3679, CSS 278–283, 4266–4273 | MISSING | – | No code. The design's regex is a prototype; the server must decide (AGENTS.md: no keyword rules) | M | yes |
| 3.14 | Composer: pill 48/24, 46 buttons, field ≤144, send disc 36, mic↔send 120 ms, shade | CSS 148–166 | DONE | conversation_composer.dart (stream J) | – | – | none |
| 3.15 | At the composer the companion's eyes follow the caret (`follow`) | 4342, 4352–4380 | MISSING | avatar_motion.dart `avatarShows` (no follow), conversation_screen.dart | Engine has `BloubState.follow`; no app state reaches it and `aim` takes only a touch point | S | none |
| 3.16 | «+» sheet: Camera · Photos · Files tiles, web-search row and switch; web chip above the composer | CSS 228–249, 7764–7780 | DONE | conversation_composer.dart 917–963, 1174 | T12 Files tile picks from the owner's Lonora files: unclear whether the app's Files tile offers Lonora files or the device picker | – | none |
| 3.17 | Jump to newest (36 disc, scale .82) | CSS 135–139 | DONE | jump_to_latest.dart | – | – | none |
| 3.18 | Call | 4189–4246, CSS 207–227 | PARTIAL | voice/call_overlay.dart 345–384, 903–904 | Rings 119/163 (10 %/4 %), avatar 80, circle reveal from the avatar match. Differs: opens 300 ms (design 550 ms easeOutCubic); closes 180 ms right away (design shows «جارٍ إنهاء المكالمة» 520 ms, then closes 500 ms easeInOutCubic); while dialling the avatar loops `orbit` (design `thinking`); the call face is a separate avatar, not the companion | S | none |
| 3.19 | Group header: three live 34 px faces at −42 / 0 / +42 px, each in its own state (working member's phase, `thinking` consulted, `listen` waiting, `follow` while you type, `sleep` paused) | CSS 287–292, 3553–3626 | PARTIAL | conversation_header.dart 106–118; avatar/src/group_avatar.dart | App: one static 48 dp overlapped cluster, every member idle | M | none |
| 3.20 | Cards agents post in a chat (rkCard) | 7783–7850 | PARTIAL | core/models/blocks.dart; conversation/blocks/* | App renders file, page, app, ask (question/approval/secret), call request, card, trade receipt, steps. No renderer for: email draft, connect-an-app, computer sign-in, setup checklist, «حُدّثت التعليمات» with عرض/تراجع, routine created, peer-chat row («٣ رسائل مع وكيل سارة»), call summary. Weekly-usage card excluded (plans) | L | yes: the engine emits each kind |
| 3.21 | Message from a routine/watch: companion plays `notify`, stays at the reply 2.2 s, double tick | 4417–4448 | MISSING | `Message.automated` (core/models/models.dart 400) is read nowhere | No code | S | maybe: routine title on the run |

## 4. The avatar

| # | Item | Design reference | State | Where in code | What differs, precisely | Size | Server work? |
|---|------|------------------|-------|---------------|-------------------------|------|--------------|
| 4.1 | Engine: 21 states (durations, morphs, poses), blink (loop 900, 0.21 s), visor/eyes (14.48, .163, .34, .422, .265, .047), look morph .24 | 1601–2410 | DONE | avatar/src/bloub_engine.dart | Expression catalogue, face marks, screen glyphs and the notification dot are not ported; the design's driver never shows them (`toScreen` clears marks and notif, 4449–4452) | – | none |
| 4.2 | Glass rendering and colour per agent (shell paint, visor rim #414480/.52…, eye stops, halo σ 3.5 α .23, arcs, dots, glow, `makeTheme`) | 2426–2860 | DONE | avatar_painter.dart, avatar_colors.dart | Box 1.68× = 336/200 ✓. Ground shadow removed on purpose (see Excluded) | – | none |
| 4.3 | Driver: head spring (amp .28, freq 1.6, ζ .38, squash 1.7, lean 1.5, pop 1.4, 240 Hz substeps), idle glances (8 steps, rate 1.8), reaction cycle (9) | 3016–3067 | DONE | avatar_motion.dart 62–146, 242–258 | – | – | none |
| 4.4 | Tap on the avatar | 4396–4415, 3067 | PARTIAL | lonora_avatar.dart 226–233 | App plays the next reaction on pointer-down, so a scroll or drag starting on it also fires, and gives no haptic. Design: only a real tap (≤12 px, <380 ms, within 0.55×size), then an 8 ms tick | S | none |
| 4.5 | Moving between places (hop) | 4306–4331 | PARTIAL | design/components/glass_companion.dart 189–264 | Path matches (0.34–0.7 s by distance, easeInOutCubic, lift min(70, 18+0.18·d), size lerp). Missing: at take-off kick 0.5 and eyes toward the destination (wander .1, 0.18 s); on landing kick 1 and eyes back (0.3 s). The flying face is a copy and the landing anchor builds a fresh engine, so the state restarts without its blend and a running reaction is cut (design: one engine for the whole screen) | M | none |
| 4.6 | State from what the app does | 4333–4350, 3851–3856, 5555–5561 | PARTIAL | conversation_screen.dart 1184–1209; avatar_motion.dart `avatarShows` | Run phase → thinking / search / write etc. and paused → sleep match. Missing: `nod` while the owner's message is sending; `follow` (3.15); `search` (3.12); `wide` at full pull; `wink` + 1.8 s after-glow when a reply completes; `notify` on an automated message (3.21); call dial `thinking` (3.18) | M | none |
| 4.7 | Tasks header companion (44): `notify` when a task in scope waits on you | 5553, 5559 | PARTIAL | conversation/companion_face.dart 45–52 (used by tasks_tab_screen.dart 298) | Always idle (sleeping when paused) | S | none |
| 4.8 | Task page companion (44 × page scale): running `thinking`, waiting `notify` | 5544, 5556 | PARTIAL | tasks/ui/task_page.dart 207–228 `_Face` | Waiting shows idle | S | none |
| 4.9 | Market (44) and Profile «الوكلاء» row (26) | 5545–5546 | PARTIAL | market_screen.dart 933; me_screen.dart 104 | Profile face is a still poster (`animate: false`); design keeps the live travelling avatar | S | none |
| 4.10 | Tasks pull-to-refresh face | 4720–4786 | DONE | tasks/ui/face_refresh.dart (identical to the package) | T12 instead moves the companion itself (12→38 px, y = 0.275·pull, tick + kick at 90, `spin` on release, `search` while loading). Package kept | – | none |
| 4.11 | Agent page: the companion flies into the 96 px hero and back; fades under other pages | 8551–8572 | MISSING | agents/profile/agent_hub.dart 87 draws its own avatar | No `hero` place | S | none |
| 4.12 | Agent info sheet slot 88 (PV) | 4263, CSS 188–206 | PARTIAL | agent_info_sheet.dart 61–67 | Own 88 dp avatar; the companion does not fly in (T12 replaces the sheet with the agent page, D3) | S | none |
| 4.13 | Nothing drawn on or around the avatar | CLAUDE_CODE_PROMPT hard rules; no crown in T12 | PARTIAL | lonora_avatar.dart 202–215 `_crown`, `AvatarRingPainter` | App draws a gold crown and a ring when `trades_on_its_own` | S | none |
| 4.14 | Reduced motion poster, ≤30 fps, pause off screen and in background | – | DONE | lonora_avatar.dart | – | – | none |

## 5. Tasks (stream M re-checked: all fixes on main)

| # | Item | Design reference | State | Where in code | What differs, precisely | Size | Server work? |
|---|------|------------------|-------|---------------|-------------------------|------|--------------|
| 5.1 | Tab: no title, «اليوم · الكل» 16 dp, brush underline 220 ms, search, companion 44 | 1286–1315, 4616–4690 | DONE | tasks/ui/tasks_tab_screen.dart, task_motion.dart | Companion state: 4.7 | – | none |
| 5.2 | Badge = running + waiting in the open chat's scope | 4651–4658 | DONE | tasks_cache.dart, home_shell.dart | Colour: 1.8 | – | none |
| 5.3 | Rows: ring 20 (spin 1100 ms), state word, AgentWords bar, next step, time, thumbnail | CSS 429–475, 4620–4632 | DONE | task_row.dart | – | – | none |
| 5.4 | First-open skeletons ~480 ms | 4824–4826, CSS 507–514 | DONE | task_skeleton.dart | – | – | none |
| 5.5 | «أضف مهمة…» / «أضف مهمة إلى {name}…» | 5577–5583, 4697–4719 | DONE | tasks_tab_screen.dart | – | – | none |
| 5.6 | Tasks mic | 4695, 7781 | PARTIAL | tasks_tab_screen.dart (VoiceNoteController) | App records a voice note into the agent's chat (package). T12: «إملاء مهمة» sheet («تحدّث، ويُكتب كلامك هنا», «يُضاف ما تقوله مهمةً جديدة.», «إضافة»). Decision D7 | M | maybe: transcription |
| 5.7 | Strip, page grows 220 ms, predictive back .86/28/35 %/200 ms, own composer + shade, «تحديد كمكتملة» | 4602–4615, 5095–5305 | DONE | task_strip.dart, task_page.dart, task_page_route.dart | – | – | none |
| 5.8 | Details sheet (follows the finger), ⋮ menu: rename, results, cancel inline; no ✕ | 5305–5405 | DONE | task_details_sheet.dart | Pause/resume excluded | – | none |
| 5.9 | Results: pinned first, pins on the server; card lands on its message | 5107–5164 | DONE | task_results.dart, task_page.dart 361 | – | – | none |
| 5.10 | Pull-down face | 4720–4786 | DONE | face_refresh.dart | See 4.10 | – | none |

## 6. Market (PV / PATCHES §13, §17)

| # | Item | Design reference | State | Where in code | What differs, precisely | Size | Server work? |
|---|------|------------------|-------|---------------|-------------------------|------|--------------|
| 6.1 | No title; account chip top start, companion top end | PV 990–1000 | DONE | market_screen.dart 900–940 | – | – | none |
| 6.2 | Brand account card, three shortcuts, followed markets in two columns | PV, PATCHES §13 | DONE | market_redesign.dart (15 lines differ from the package) | – | – | none |
| 6.3 | Desk: four pages, pill follows the drag, height glides, edge swipe moves sections, «على بُعد» only when loaded | 5975–6163, PATCHES §17 | DONE | market_desk.dart (56 lines differ from the package) | – | – | none |
| 6.4 | T12 trading pages: «التداول» (open P/L card, الصفقات · الأوامر · المراقبات, «أمر جديد») and «التقويم الاقتصادي» (by day, ●○ importance, per-event reminder «سننبهك قبله بربع ساعة», «إضافة إلى تقويم Google») | 7648–7667 | PARTIAL | market_screen.dart (calendar sheet) | Only relevant with D1 = Explore. Per-event reminders and the Google Calendar push have no code | M | yes: reminders |

## 7. Profile / Me and settings (final T12)

| # | Item | Design reference | State | Where in code | What differs, precisely | Size | Server work? |
|---|------|------------------|-------|---------------|-------------------------|------|--------------|
| 7.1 | Owner row (initial, name, email → account) | 8339 | DONE | me_screen.dart 212 | – | – | none |
| 7.2 | Me rows and order | 8338–8352 | PARTIAL | me_screen.dart 100–170 | Design: [الوكلاء (live face 26), المهام المجدولة, الملفات, الأعمال] [التطبيقات, الموافقات والقواعد (badge = waiting), الخزنة, الحواسيب, ما أعرفه عنك, المراسلة (badge)] [حسابات التداول] [الإعدادات, الدعم, قيّم لونورا, حول لونورا] [تسجيل الخروج, centred red] + caption «Lonora {version}». App: الوكلاء, المهام المجدولة, المهام, الملفات, الرسوم البيانية, صفحات مشتركة معك, ما أعرفه, التكاملات, ما يعمل الآن, الإعدادات, sign-out. Extra: المهام (the tab exists), الرسوم البيانية (D6), ما يعمل الآن (D8), صفحات مشتركة (T12 puts it inside الأعمال). Missing rows: 7.4–7.10 | M | none for the layout |
| 7.3 | Balance on Me | plan + wallet cards 8340–8343 (excluded) | DONE | me_screen.dart 356–410 | Kept as the metering surface (stream J) | – | none |
| 7.4 | «الأعمال» (أعمالي · مشتركة معي · المعرض, cards, share to «أنت فقط / أي شخص لديه الرابط», «المراجعات») | 7556–7640, 8266–8303, 8456–8458 | PARTIAL | features/pages/* | App has Pages, shared pages, share sheet. Missing «المعرض» gallery and revisions page; title «الصفحات» vs «الأعمال» | M | yes: gallery; revisions unclear |
| 7.5 | «التطبيقات» page (chips موصى بها · الأسواق · البريد والتقويم · المراسلة …, search, ⊕ add / ✓ connected, «التطبيقات المضافة») | 8471–8536 | PARTIAL | settings/integrations_screen.dart | App «التكاملات»: connection list; no categories, recommended set or add buttons; name differs | M | maybe: catalogue categories |
| 7.6 | «الموافقات والقواعد» (per-tool allow · ask · blocked, written rules, trusted sites) | 6913–6929, 8183–8204, 8443–8446 | MISSING | – | No page | L | partly: `GET /agents/{id}/permissions`, `/trusted-sources` exist; rule writes need endpoints on `lonora_agent.approvals` |
| 7.7 | «الخزنة» (logins, cards, contacts; «عنصر جديد» menu) | 8205–8220, 8449–8453 | MISSING | – | No page | L | partly: `GET/DELETE /secrets` exist; owner-side create/edit by kind is new |
| 7.8 | «الحواسيب» and the agent's «الحاسوب» page (state, screen, keys) | 7990–8008, 7934–7968 | MISSING | – | No page | L | yes |
| 7.9 | «المراسلة» (requests from other agents, chat apps, agent conversations) | 8009–8048 | MISSING | – | No page | M | partly: `/peer-messages`, `/telegram-account` exist |
| 7.10 | «الدعم», «قيّم لونورا», «حول لونورا», version caption on Me | 8154–8157, 8349–8351 | PARTIAL | settings_screen.dart (about, version) | Support and rate have no code; about/version sit in Settings | S | none |
| 7.11 | Settings rows | 6866–6882, 8424–8426 | PARTIAL | settings_screen.dart | Design: [الإشعارات والتواصل] [اللغة, المظهر, تجربة الاستخدام, الصوت] [الأمان: قفل التطبيق, القفل بعد (فورًا · دقيقة · ٥ دقائق · ١٥ دقيقة)] [البيانات والخصوصية]. App also shows الشاشة الرئيسية as its own row (design: inside «تجربة الاستخدام», options المحادثات · المهام · استكشاف), مسح الذاكرة المؤقتة, balance, recovery, حول, إصدار التطبيق (removed from Settings in v26); «تجربة المحادثة» should read «تجربة الاستخدام» | S | none |
| 7.12 | Notifications | 6883–6892, 8447–8448 | PARTIAL | notifications_screen.dart | App: phone/in-app, preview, quiet hours, urgent always, per agent. Missing «السماح بالإشعارات» master switch and «ما يصلك» switches (ينهي عمله · يحتاج قرارك · تنفيذ الصفقات والأوامر · تنبيهات المراقبات · المهام المجدولة; «الأخبار العاجلة» needs news, see Excluded); «البريد» digest (بلا · يوميًا ٢٠:٠٠) | M | yes: per-event prefs (notification_prefs.py: unclear coverage), email digest |
| 7.13 | Appearance | 6893–6900 | PARTIAL | appearance_screen.dart | Theme ✓. Missing «أيقونة التطبيق» and «حجم النص» (صغير · متوسط · كبير = 0.94 / 1 / 1.08) | S | none |
| 7.14 | Chat/usage experience | 6901–6904, 8427–8428 | PARTIAL | chat prefs sheet (conversation_header.dart 331, settings_screen.dart 202) | App sheet has three switches (commit 26160ecb). Design: إرسال بزر الإدخال, معاينة الروابط, إظهار خطوات العمل, اهتزاز عند الرد, البحث في الويب افتراضيًا, «حجم الخط في المحادثة»; which of the five the app has: unclear | S | maybe |
| 7.15 | Voice | 6905–6911 | PARTIAL | voice_settings_screen.dart | App: call hint and microphone only. Design: voices هادئ · دافئ · واضح · سريع, speed ٠٫٨× · ١× · ١٫٢× · ١٫٥×, read replies aloud, dictation, end-of-speech detection | M | yes: voice and speed prefs |
| 7.16 | «البيانات والخصوصية» + delete account | 8431–8436, flow 6786+ | MISSING | – | Switches (تحسين لونورا بمحادثاتي, حفظ سجل المحادثات, تقارير الأعطال المجهولة), «تنزيل نسخة من بياناتي», «حذف الحساب» flow (download, type «حذف») | M | yes |
| 7.17 | Account page | 7016–7057, 8441–8442 | PARTIAL | account_screen.dart, sign_in_ways_page.dart | Name, email, time zone, sign-in ways, password, passkeys ✓. App also shows «معرّف المستخدم» and the server address (T12 removes the id row and deletes the server page) | S | none |
| 7.18 | Agents list | 7086–7095 | DONE | agents/agents_screen.dart | – | – | none |
| 7.19 | Agent page | 7862–7895 | PARTIAL | agents/agent_profile_screen.dart, profile/agent_hub.dart | Missing: state chip «يعمل / نائم / موقوف», role line («· الوكيل الرئيسي»), «تعديل» button, «المهام» action beside مراسلة/اتصال, rows الحاسوب and الأعمال, notifications switch with «يُنبّهك حين ينهي … عملًا أو يحتاج ردك.», «البريد» section, ⋮ نسخ الوكيل · مسح المحادثة · أرشفة; hero flight 4.11. App extras the design dropped: charts row | M | partly: duplicate/archive agent unclear |
| 7.20 | Agent settings page | 7899–7933, 8460–8462 | PARTIAL | agent_settings_screen.dart + settings/* | Missing: role, per-agent voice (read aloud, device voice), «إعادة التشغيل تلقائيًا عند التعطل», instructions export, clear chat. App has `ModelSection` (see Excluded: model picker) | M | yes: auto-restart, per-agent voice |

## 8. Sign-in, onboarding, flows, toasts, empty states, skeletons, errors, offline

| # | Item | Design reference | State | Where in code | What differs, precisely | Size | Server work? |
|---|------|------------------|-------|---------------|-------------------------|------|--------------|
| 8.1 | Sign-in: «مرحبًا بك في لونورا»; Google, email, passkey; email + password; code check; choose account | 6786–6800 | PARTIAL | auth/sign_in_screen.dart | App: Google, Telegram, email + password. No passkey sign-in, no emailed-code step | M | maybe |
| 8.2 | First-run questions (كيف ستستخدم لونورا · ما حجم فريقك · ما أكثر ما تريد … · كيف سمعت عنا, «ابدأ») | 6801–6812 | MISSING | – | No code | M | yes: store answers |
| 8.3 | New agent / new group flows (name, 6 colours, scope عام · سوق افتراضي · سوق ثابت, «إنشاء», greeting in its chat) | 6813–6864 | PARTIAL | agents/create_agent_sheet.dart, groups/* | Flows exist; step-by-step match not verified (unclear); template step excluded | S | none |
| 8.4 | Toasts: top pill, inverse surface | CSS toast, 4086 | DONE | design/components/toast.dart | – | – | none |
| 8.5 | Empty chat: avatar 72 + name + «لا توجد رسائل بعد. ابدأ المحادثة.» | 1205–1211 | DONE | conversation_screen.dart 1861; ar.json `waitingMessage` | – | – | none |
| 8.6 | Skeletons | CSS 507–514 | DONE | task_skeleton.dart | – | – | none |
| 8.7 | Failed send: «لم تُرسل «…». انقر للخيارات» | 7800–7816 | PARTIAL | chat_list_row (failed preview); conversation | Row exists; the in-chat tap-for-options card: unclear | S | none |
| 8.8 | Offline | not shown in the design | DONE | `NetworkStrip` (conversation_screen.dart 879–890) | – | – | none |

## 9. Arabic system text (scan of 807 ar.json keys, every `*_strings.dart`, core tables and Dart literals)

| # | Item | Design reference | State | Where in code | What differs, precisely | Size | Server work? |
|---|------|------------------|-------|---------------|-------------------------|------|--------------|
| 9.1 | Dialect | CLAUDE_CODE_PROMPT §2b | PARTIAL | auth/auth_strings.dart 35 | «ما عندك حساب؟» → «ليس لديك حساب؟» | S | none |
| 9.2 | Colloquial phrasing | §2b | PARTIAL | auth_strings.dart 38–41 `auth_cloudHint` | «ادخل بالحساب الذي أنشأته…» → «سجّل الدخول بالحساب الذي أنشأته على موقع Lonora.» | S | none |
| 9.3 | «عندك / من عندك فقط» (borderline) | §2b | PARTIAL | ar.json `clearChatAgent`, `clearChatGroup`, `sh_confClear`, `sh_confGroup1`, `sh_confGroupN`, `sh_confMixed`, `sh_confAgents` | Prefer «لديك فقط» | S | none |
| 9.4 | «رجع إلى إصدار سابق» (borderline) | §2b | PARTIAL | l10n/core/core_tables.g.dart 326 `restoredVersion` | → «عاد إلى إصدار سابق» | S | none |
| 9.5 | Long-winded (>120 chars) | §2b | PARTIAL | ar.json `broker_login_not_established` (182), `brokerVerificationPending` (140), `nativeCallHint` (138), `broker_market_data_billing_required` (125), `skillsBlockWarning` (124), `model_lacks_vision` (121), `broker_login_rejected` (121) | Shorten; `model_lacks_vision` also sends the owner to model settings (a model picker, banned) | S | none |
| 9.6 | No other dialect words found (شو, هيك, بدك, مش, عشان, اللي, رح, كمان …) | – | DONE | – | – | – | none |

## Excluded (not gaps)

- «يحتاج انتباهك» section: removed by the owner (2 Dec; PV 1023). App: gone from screens; heads-up plumbing and `routes/attention.py` remain (stream J).
- Status line under the agent's name: dropped by the owner; removed in stream M (ae166255).
- GenUI, owner-action cards: not in the design.
- Model picker, providers, BYOK: T12 v25 deletes them (8313–8314); AGENTS.md bans them; removal map row 649 deletes the Android model picker (phase 8). **The app still has them**: `features/settings/integrations_screen.dart` 372 → `features/settings/integrations/providers_page.dart` (`ProvidersPage`, `ProviderKeyPage`), and `features/agents/agent_settings_screen.dart` 424 → `features/agents/settings/model_section.dart` (`ModelSection`: the owner's choice among the connected providers' models). `model_lacks_vision` points there. Remove them (AGENTS.md; no design decision needed).
- Plans, tiers, wallet, invoices, spending limit, «ترقية»: T12 v25 Me cards (8340–8343) and pages «الخطط» (yearly toggle), «الخطة والاشتراك», «المحفظة», «حد الإنفاق», «الاستخدام» (what is left of the plan), «فاتورة» (6930–6960, 7060, 8245, 8358–8400), and the «بلغت حد الاستخدام الأسبوعي» chat card. The owner's 2026-12-04 decision (removal map line 656) replaced them with one fixed monthly subscription plus a prepaid balance paid on the Lonora Cloud site. The app's balance card (with «الاشتراك الشهري», me_screen.dart 410), billing screen and the «انتهى الاشتراك» approval notice (blocks_strings.dart 76) follow that decision and are not gaps.
- Trading modes and mandates: «التفويض» (`MANDATES` يستأذن / ينفّذ) on the agent page (7880).
- Morning brief («ملخص الصباح», 3080, 7202), weekly report («التقرير الأسبوعي», 4583), weekly email digest («أسبوعيًا الجمعة», 6891).
- Task pause/resume (5332–5357 «إيقاف مؤقت / استئناف», LOGW «أُوقفت مؤقتًا»): no server paused state.
- Templates («من قالب» 7745, hub «القوالب», new-agent «ابدأ من قالب؟»): banned.
- «ادعُ صديقًا»: referrals banned.
- Goals («الذاكرة والأهداف»), «إدارة الوكلاء الآخرين» (lead agents/supervision), organisations and spaces («مؤسستك» share target, «التواصل مع وكلاء المساحات الأخرى»): banned or deleted in v27.
- Deleted by T12 itself as technical or unwanted (v26–v27): meetings, labs, board, activity, recovery, MCP servers, charts, news sources. The app still has «ما يعمل الآن», MCP server forms, recovery and Charts (D6, D8).
- «الأخبار العاجلة» notification and news cards in Explore: need a news system T12 itself removed (v27 `newssrc`).
- «العمل المفتوح» on agent settings: duplicates Tasks; owner to confirm.
- Ground shadow under the ball (2831–2860): removed on purpose in commit 42b58262.

## No code yet (proposed architecture; AGENTS.md: one engine, clients never poll, signals after commit)

| # | Feature | Client (new files) | Server |
|---|---------|--------------------|--------|
| N1 | Explore tab (only if D1 = Explore) | `features/explore/explore_screen.dart` (sections from existing data: integrations catalogue, `/skills`, `/pages`; «المزيد» pushes the existing Market screen as «التداول» and the calendar as a page), `explore_search.dart` (filters the same lists) | `GET /suggestions` + content-free `suggestions` signal; plugins (skill/app bundles) new or dropped; no templates, no news |
| N2 | Agent reaction on the owner's message | render in `message_widgets.dart`; `react` place (30 dp) in `glass_companion.dart` | the engine's turn may set one reaction (same metered turn, model decision), stored as an agent reaction, signal after commit |
| N3 | Steps sheet «كل التفاصيل والتفكير» | `features/conversation/run_details_sheet.dart` on `showLnSnapSheet` (expand) | none if thoughts are in run events; else thoughts on the run |
| N4 | Memory line + memory sheet | `features/conversation/memory_saved_sheet.dart`; line in `finished_steps.dart` | `memories_saved` (key, text) on the run or message |
| N5 | Snooze + «المؤجلة» | long-press item; `features/chats/snoozed_screen.dart` | inbox rows carry `snoozed_until` and hide until then; at `until` a durable wake publishes the inbox signal (sweep as safety net) |
| N6 | «الموافقات والقواعد» | `features/settings/approvals_rules_screen.dart` | per-tool rule writes through `lonora_agent.approvals` (`plan_action_gate`); broker tools only via `ExecutionService.execute`; trusted sites via `/trusted-sources` |
| N7 | «الخزنة» | `features/settings/vault_screen.dart`, item page | owner-side `POST/PUT /secrets` by kind; values write-only, never returned or logged |
| N8 | «المراسلة» | `features/settings/messaging_screen.dart` | reuse `/peer-messages`, `/telegram-account` |
| N9 | «البيانات والخصوصية» + delete account | `features/settings/privacy_screen.dart`, delete flow | data export (ready signal, no polling), account deletion with re-auth, stored consent flag |
| N10 | «الحواسيب» + agent computer page | `features/settings/computers_screen.dart`, `features/agents/computer_page.dart` | computer state per agent and screen view (beyond today's device connector) |
| N11 | Agent email | rows on the agent page, `features/agents/agent_mail_page.dart` | mailbox per agent (new integration) |
| N12 | First-run questions | `features/auth/first_run_flow.dart` | store answers on the owner profile |
| N13 | Support, rate | rows on Me | none |
| N14 | App icon, text size | appearance rows; activity-alias icons; `MediaQuery` text scale 0.94 / 1 / 1.08 in prefs | none |
| N15 | Routine-run label + companion `notify` | `finished_steps.dart`, conversation reads `Message.automated` | routine title on the run if missing |
| N16 | Task dictation (only if D7 = T12) | dictation sheet in `tasks_tab_screen.dart` | transcription (reuse voice-note transcription if present) |
| N17 | New in-chat card kinds (3.20) | renderers in `features/conversation/blocks/` | engine emits each block from its tool |
| N18 | Works gallery and revisions; file versions and «اسأل عنه» | `features/pages/*`, `features/files/*` | gallery, versions: unclear |

## Suggested stages (by what the owner notices first; files do not overlap unless noted)

1. **Avatar life** (client): tap only on a real tap + tick (4.4); hop kicks, look-ahead and one engine across places (4.5); states `follow`, `search`, `wide`, `nod`, `wink` + after-glow, `notify` on automated messages (3.12, 3.15, 3.21, 4.6); stay in the header while the run is off screen (3.5); wink on flight landing (2.7); Tasks header and task page `notify` (4.7, 4.8); no crown (4.13); add the `hero` and `react` place ids. Files: `avatar/src/avatar_motion.dart`, `avatar/src/avatar_state.dart`, `avatar/src/lonora_avatar.dart`, `design/components/glass_companion.dart`, `features/chats/face_flight.dart`, `features/conversation/companion_face.dart`, `features/conversation/conversation_screen.dart`, `features/tasks/ui/task_page.dart`, `features/tasks/ui/tasks_tab_screen.dart`.
2. **Shell and chat list** (client + one server change): labels and badge per D2/D4 (1.3, 1.8), tab-slide edge and flick floor (1.6), «بانتظارك» preview (2.5), row faces per D5 (2.6), drop «يحتاج ردك» if the owner agrees (2.4), snooze, sections, footer card, «المؤجلة» (2.8–2.11, N5). Files: `design/components/floating_tab_bar.dart`, `design/components/badges.dart`, `design/components/chat_list_row.dart`, `app/tab_slide.dart`, `app/home_shell.dart`, `app/routes.dart`, `app/router.dart`, `features/chats/*` (except `face_flight.dart`); server `routes/threads.py` inbox and snooze.
3. **Conversation header, agent page and call** (client): capsule menu (3.3), release/«الوكيل» → agent page per D3 (3.4, 4.12) done inside `showAgentInfoSheet`, live group cluster (3.19), hero flight (4.11), agent page rows (7.19), call timings and dial state (3.18), remove `ModelSection` (Excluded). Files: `features/conversation/conversation_header.dart`, `design/components/title_capsule.dart`, `features/conversation/agent_info_sheet.dart`, `avatar/src/group_avatar.dart`, `features/agents/agent_profile_screen.dart`, `features/agents/profile/*`, `features/agents/agent_settings_screen.dart`, `features/agents/settings/model_section.dart`, `features/voice/call_overlay.dart`.
4. **Reply details** (client + server): steps variants and steps sheet (3.7, N3), memory line and sheet (3.8, N4), agent reactions (3.13, N2). Files: `features/conversation/finished_steps.dart`, `message_widgets.dart`, new `run_details_sheet.dart`, `memory_saved_sheet.dart`, `conversation_strings.dart`; server run/message fields and the reaction write. Shares `conversation_screen.dart` (`react` place choice) with stage 1: run after it.
5. **Me and Settings to the final T12** (client): Me rows and order, support/rate/about/version, live «الوكلاء» face, profile circle style (7.2, 7.10, 4.9, 1.9), Settings rows and «تجربة الاستخدام» (7.11), appearance text size (7.13), chat experience (7.14), account rows (7.17), Arabic fixes (9.1–9.5), and the Me/Settings entry points of Charts, «ما يعمل الآن» and recovery if the owner agrees (D6, D8). Files: `features/me/*`, `features/settings/settings_screen.dart`, `features/settings/settings_core_*`, `features/settings/appearance_screen.dart`, `features/settings/account_screen.dart`, `features/auth/auth_strings.dart`, `assets/l10n/ar.json`, `l10n/core/core_tables.g.dart`.
6. **Owner pages on existing routes** (client + small server): «التطبيقات» page (7.5), «المراسلة» (7.9, N8), «الموافقات والقواعد» (7.6, N6), notification switches (7.12), voice settings (7.15), remove the provider-key pages and MCP server forms (Excluded, D8). Files: `features/settings/integrations_screen.dart`, `features/settings/integrations/*`, `features/settings/notifications_screen.dart`, `features/settings/voice_settings_screen.dart`, new `features/settings/messaging_screen.dart`, `features/settings/approvals_rules_screen.dart`; server permission writes, notification and voice prefs. Its two Me rows go into `features/me/me_screen.dart` after stage 5 merges (the one shared file).
7. **New server-backed pages** (client + server): «البيانات والخصوصية» and delete account (7.16, N9), «الخزنة» (7.7, N7), first-run questions (8.2, N12), passkey sign-in (8.1); Explore (N1) only after D1, then it also touches `app/home_shell.dart` (after stage 2). Files: new `features/settings/privacy_screen.dart`, `features/settings/vault_screen.dart`, `features/auth/first_run_flow.dart`, `features/auth/sign_in_screen.dart`, `features/explore/*`; the «الخزنة» Me row and the «البيانات والخصوصية» Settings row after stage 5 merges.

Left after stage 7 (large or waiting on decisions): deleting the Charts feature itself once D6 is decided (stages 3 and 5 only drop its entry points), computers (N10), agent email (N11), new in-chat card kinds (N17), works gallery and revisions, file versions and «اسأل عنه» (N18), task dictation (N16), calendar reminders (6.4), agent duplicate/archive, auto-restart, per-agent voice (7.19, 7.20).
