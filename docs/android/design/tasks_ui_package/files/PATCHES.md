# Edits to existing Lonora files

The new code lives in `apps/android/lib/features/tasks/ui/`, `apps/android/lib/app/tab_slide.dart`, `apps/android/lib/app/open_chat.dart`, `apps/android/lib/features/market/market_redesign.dart`, `apps/android/lib/design/components/snap_sheet.dart` and `apps/android/lib/features/chats/face_flight.dart`.
Only these existing files change. Paths are relative to `apps/android/lib/`.

## 1. `app/routes.dart`: the Tasks tab's path

```dart
  /// The Tasks tab (second in the bar). The old page at [tasks] stays for the scheduled board.
  static const tasksTab = '/my-tasks';
```

## 2. `app/router.dart`: the Tasks branch, and moving between sections

The branches follow the bar's order, so a swipe goes to the tab next to it: **0 Chats · 1 Tasks (new) · 2 Market (was 1) · 3 Profile (the Me page, was 2; now the circle beside the bar)**. The Attention branch is removed (Ahmed, 2 Dec: «needs attention» isn't needed any more; the profile takes its place).

Replace `StatefulShellRoute.indexedStack(` with `StatefulShellRoute(` and add the container builder:

```dart
      StatefulShellRoute(
        builder: (context, state, shell) =>
            HomeShell(shell: shell, location: state.uri.toString()),
        navigatorContainerBuilder: (context, shell, children) => TabSlideStack(
          index: shell.currentIndex,
          swipeableCount: 4, // Chats, Tasks, Market, then the profile (the circle's page)
          track: TabTrack.main, // the bar's highlight follows the pages
          onSwipe: shell.goBranch,
          children: children,
        ),
        branches: [
          // 0 Chats (unchanged)
          ...
          // 1 Tasks (new)
          StatefulShellBranch(
            preload: true,
            routes: [
              GoRoute(
                path: Routes.tasksTab,
                builder: (_, _) => const TasksTabScreen(),
              ),
            ],
          ),
          // 2 Market · 3 Profile = the Me page (unchanged, moved one place along)
          ...
          // (the Attention branch is gone)
        ],
      ),
```

Imports: `import 'tab_slide.dart';`, `import '../features/tasks/ui/tasks_tab_screen.dart';`, and `TabTrack` from `design/components/floating_tab_bar.dart` (or the design barrel).

**Every branch index moves.** Search for `goBranch(`, `currentIndex ==`, `currentIndex !=`, `_attentionBranch` and any `case 1:`/`case 2:` on the shell index, and update each one: Market 1 → 2, Me 2 → 3.

**Attention goes away from the shell.** Remove its branch and the `AttentionScreen` import from router.dart, `Routes.attention` from routes.dart, and the `attentionUnseen` read in home_shell. `notification_payload.dart` sends a notification with no thread to `Routes.attention`: send it to `Routes.chats` instead. Keep `features/attention/attention_strings.dart` (market_kit.dart and app_strings.dart import it); delete `attention_screen.dart`, `attention_actions.dart` and their test only if nothing else imports them, and leave `ShellState.attentionUnseen` alone unless it becomes unused. Tests that pass `LnGlyphs.attention` to the bar's `actionIcon` only use it as an icon; they can stay.

**`preload: true`** on the four tab branches (go_router 14.3+) builds each page before it is first opened, so the neighbour is already there when a swipe starts to show it. On an older go_router, leave it out: the first swipe into a section that was never opened shows the plain background until the finger lets go.

## 3. `app/home_shell.dart`: the tab with its count badge

```dart
  static const _profileBranch = 3; // the circle beside the bar (was _attentionBranch = 3)
```

The bar holds **Chats · Tasks · Market**; the Me tab leaves the bar and becomes the circle, named «الملف الشخصي» (new key in `app/app_strings.dart`: `'android_profile': ['الملف الشخصي', 'Profile']`; `android_attention` can go once nothing reads it). The circle shows the owner's own letter avatar (`OwnerInitialAvatar` from me_screen.dart, size 40; move it to the design barrel or import it), with no dot. Chosen, it gets the tab highlight's fill and thin outline (already in the bar file).

```dart
FloatingTabBar(
  selectedIndex: index == _profileBranch ? -1 : index,
  ...
  actionIcon: OwnerInitialAvatar(name: ownerName, size: 40), // ownerName: the owner's name, else their email
  actionLabel: context.t('android_profile'),
  actionSelected: index == _profileBranch,
  onAction: () => _go(_profileBranch),
)
```

Swiping past Market brings the profile page in, and the bar's highlight fades out as it goes (the bar reads `TabTrack.main` one step past its last tab); swiping back from the profile fades it in on Market. The Me page's own title, where it shows one, reads «الملف الشخصي».

In `items:` add a `LnTabItem` for Tasks **second, between Chats and Market** (the bar's order is the branches' order). Its badge comes from `TasksCache`. Pass `track: TabTrack.main` so the highlight follows a swipe. Wrap the `FloatingTabBar` in a `ValueListenableBuilder`:

```dart
child: ValueListenableBuilder<List<TaskView>>(
  valueListenable: TasksCache.instance,
  builder: (context, _, _) {
    final tasks = TasksCache.instance.badgeCount;
    return FloatingTabBar(
      ...
      track: TabTrack.main,
      items: [
        ...chats (unchanged)...,
        LnTabItem(
          icon: const Icon(FIcons.listTodo),
          selectedIcon: const Icon(FIcons.listTodo), // or draw an LnGlyphs.tasks / tasksFilled pair (preview: ✓ — / ○ —, filled when chosen)
          label: context.t('tku_tab'),
          badgeCount: tasks > 0 ? tasks : null,
        ),
        ...market (unchanged); the Me item is removed (it's the circle now)...
      ],
      ...
    );
  },
),
```

Call `registerTasksUiStrings()` once in `initState`, and `unawaited(TasksCache.instance.refresh())` so the badge fills before the tab is opened.

Optional, to match the preview: give `LnTabItem.badgeCount` a pop when it changes. Use `AnimatedScale` with `LnMotion.popCurve` over 260 ms in `_TabButton`, keyed on the count.

## 4a. `design/components/floating_tab_bar.dart`: a label under each icon

Replace the file with `files/apps/android/lib/design/components/floating_tab_bar.dart`. It is the same file with these changes:

- Each tab shows its icon with its name under it in small type (11 dp, `micro`). The label is the `LnTabItem.label` that already exists, so the tab names come from the same strings.
- The chosen tab only brightens: a filled icon and a stronger label. Nothing grows or scales.
- The highlight is exactly the tab's width (the 6 dp outset is gone). It is a lighter stadium with a thin outline (dark: fg 10 % fill, fg 42 % 1.5 dp border; light: `tabHighlight` fill, fg 18 % border).
- Unselected icons and labels use `fgMuted`.
- The count badge sits at the icon's top-end corner.
- **Press the bar and drag:** the highlight rides under the finger. It resists past the first and last tab, leans a little toward the nearest tab, and gives a light tick (`HapticFeedback.selectionClick`) as it crosses one. The tab under it brightens live. On release the tab changes and the pages slide; let go over the tab it started on and it springs back with a small overshoot. A short tap still just taps.
- **`track:`** a `TabTrack` (defined in this file). When given, the highlight sits wherever the pager puts it, so during a page swipe it moves with the finger and lands with the pages. `TabTrack.main` is the one the shell shares.

The round action circle stays where it is (in RTL, the left of the bar) and is now the owner's profile. Chosen, it wears the highlight's fill and thin outline. When `track:` runs one step past the last tab (the circle's page), the highlight stops at the bar's end and fades out; coming back, it fades in.

`LnSize.tabIndicatorOutset` is no longer used; delete it from tokens.dart if nothing else reads it.

## 4. `design/tokens.dart`: the highlight lands with the slide

```dart
  static const tabIndicator = Duration(milliseconds: 220); // was 180
```

With `track:` the pager animates the highlight itself (220 ms, `Cubic(0.2, 0, 0, 1)`). This value is only used by a bar without a track.

## 5. Conversation: the task strip under the agent's reply

In `features/conversation/conversation_screen.dart`, where an agent turn's last bubble is built (`MessageTile` rows), add the strip after the **last agent message of the conversation**:

```dart
ValueListenableBuilder<List<TaskView>>(
  valueListenable: TasksCache.instance,
  builder: (context, _, _) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      for (final t in TasksCache.instance.forThread(threadId))
        TaskStrip(key: ValueKey('task-${t.id}'), task: t),
    ],
  ),
),
```

It belongs to the same agent turn and draws no avatar, so the one-face-per-message rule holds. Refresh the cache when the conversation opens and on `tasks.*` stream events, if the stream sends them.

**Server gap:** a message carries no task id. Until the server adds `task_id` on the agent message (or `origin_message_id` on the task), the strips sit under the last agent reply. With the field, put each strip under its own message.

## 6. Me → Tasks

The old entry on the Me page can stay. It now leads to the scheduled board (`Routes.tasks`). Or remove it, since the tab replaces it. The Tasks tab's 🗓 button opens the same page.

## 7. The agents' discussion opens as its own page

Ahmed's request (2 Dec): tapping the folded «نقاش بين علي ونور» row no longer opens the exchange in place. It pushes `features/conversation/agent_discussion_page.dart` (new file in this bundle), which grows out of the row and goes back into it with the task page's motion (`openTaskPage` / `TaskPageRoute`, predictive back included). The page is read-only and live.

This edits the discussion files that came with the Rakazo changes (`agent_discussion.dart`, `conversation_screen.dart`, `conversation_strings.dart`). Apply those first if they aren't in the repo yet. Keep everything else they do.

### 7a. `features/conversation/agent_discussion.dart`

- `AgentDiscussionRow` becomes a `StatelessWidget` with no open/closed state. Remove `initiallyOpen`, `_open`, the `Semantics(expanded:…)`, and the in-place `_Exchange` (the page draws the exchange now).
- New parameters: `final GlobalKey originKey;` and `final VoidCallback onOpen;`.
- Wrap the `InlineEventRow` in `KeyedSubtree(key: originKey, …)`. Keep `showChevron: true` with the chevron pointing toward the inline end (a page opens), not down.
- `onTap: onOpen`. `Semantics(onTapHint: l10n.t('conv_discussionOpen'), button: true, …)`.
- Detail line: while `item.answering != null` (extension in the new file) show `conv_discussionLive`, otherwise `'$count · ${l10n.t('conv_viewOnly')}'`.

### 7b. `features/conversation/conversation_screen.dart`

```dart
// Discussions whose page is open, fed from the timeline so they stay live.
final Map<String, ValueNotifier<DiscussionItem>> _discussionFeeds = {};
final Map<String, GlobalKey> _discussionKeys = {};

GlobalKey _discussionKey(String key) => _discussionKeys.putIfAbsent(key, GlobalKey.new);

Future<void> _openDiscussion(DiscussionItem item, Map<String, Agent> agents, {String? focus}) async {
  final feed = _discussionFeeds.putIfAbsent(item.key, () => ValueNotifier(item));
  await openAgentDiscussion(
    context,
    originKey: _discussionKey(item.key),
    feed: feed,
    agents: agents,
    focusMessageId: focus,
  );
  _discussionFeeds.remove(item.key)?.dispose();
}
```

- Right after `_memoItems` is recomputed, push the new fold to any open page:
  `for (final i in _memoItems.whereType<DiscussionItem>()) _discussionFeeds[i.key]?.value = i;`
  (the key is the first message's id, so it stays the same while the discussion grows). Do it in a post-frame callback, not during build.
- The row: `DiscussionItem() => AgentDiscussionRow(item: item, agents: view.agents, originKey: _discussionKey(item.key), onOpen: () => _openDiscussion(item, view.agents))`.
- `_jumpTo` (chat search and jumps to a message): when the message is inside a discussion, scroll to and flash the row as now, then call `_openDiscussion(item, agents, focus: id)` after the scroll settles, so the page opens resting on that message. Remove `_openDiscussions`.
- Dispose any feeds left in `dispose()`.

### 7c. `features/conversation/conversation_strings.dart`

Replace the discussion strings with these (concise فصحى, as every system string):

```dart
'conv_discussion': ['نقاش بين {0} و{1}', 'Discussion between {0} and {1}'],
'conv_viewOnly': ['للاطّلاع فقط', 'View only'],
'conv_discussionLive': ['يتناقشون', 'Talking'],
'conv_discussionWriting': ['يكتب إلى {0}…', 'Writing to {0}…'],
'conv_discussionOpen': ['فتح النقاش', 'Open the discussion'],
'conv_discussionNote': [
  'نقاش بين الوكلاء للاطّلاع فقط، ولا يمكن الرد فيه.',
  'A discussion between the agents. You can read it, but not reply.',
],
```

Remove `conv_discussionShow` and `conv_discussionHide`.

### 7d. Tests

Update `test/features/conversation/agent_discussion_test.dart`: tapping the row pushes `AgentDiscussionPage` (no inline exchange), the page has no composer, a new message added to the feed appears on the open page, and back returns to the chat. In `rakazo_five_test.dart`, a search hit inside a discussion opens the page with the hit visible.

## 8. The agent's own words keep its voice, and look like it

Ahmed (2 Dec): where the agent's own writing sits in places that look like the app's chrome, it read as if the app said it. It keeps the agent's voice, untouched, and gets one mark: a thin bar in the agent's colour at the start, and the words in warm ink (`c.fgWarm`). The app's own words (فصحى, `tasks_ui_strings.dart` and the l10n files) never get the mark.

### 8a. `design/design.dart`

Add `export 'components/agent_words.dart';` with the other components (new file, copied in step 1). It gives `AgentWords` (a block) and `agentWordsSpan` (inline, after the app's state word, with two spaces before it and no « · »).

### 8b. The agent's colour

Pass `ink:` the same colour the agent's face and name use (`SenderRow.inkFor(agent, c.fg)` from the Rakazo files). In a one-agent chat, or where the agent isn't known, leave it null and it falls back to the brand colour. In the task files the bar uses the fallback today; if the task model carries its agent's id, pass that agent's ink.

### 8c. Already done in the copied task files

- `task_row.dart`, `task_strip.dart`, `task_page.dart` (`_Title`): the next step after the state word is `agentWordsSpan`.
- `task_details_sheet.dart`: the description is `AgentWords`; a step's title is warm ink (its state stays the ring); an activity line's `event.detail` is `AgentWords` (the event's own label stays system text).
- `task_results.dart`: a result's title is warm ink.

### 8d. The Rakazo files (mark only the agent's text, change nothing else)

- `helper_cards`: the job the helper was given and its result → `AgentWords` with the helper's ink.
- `peer_card` (handoff): the brief → `AgentWords` with the sender's ink.
- `tool_approval_card`: «يطلب:» stays system text; the action the agent describes is warm ink, and its reason is `AgentWords`.
- `finished_steps` (the collapsed reply steps): thoughts and what the agent said → `AgentWords`; a step's result line → `agentWordsSpan`. A tool step shows the tool's فصحى label only, not its raw arguments.
- Memory lines (what the agent saved) → `AgentWords`.

Leave task titles and routine names plain: they're names, not lines the agent is saying.

### 8e. Tests

A widget test that `AgentWords` paints the bar and uses `fgWarm`, and that a task row with a next step contains a `WidgetSpan` bar while a finished task's row doesn't.

## 9. Swipe a message to reply, polished

The app already quotes a message when its bubble is dragged sideways (`MessageBubble.onSwipeReply` → `_SwipeToReply` in `design/components/message_bubble.dart`, then `ConversationComposerState.reply`). Ahmed (2 Dec) wants it kept and smoother. Two problems today: the drag claims **both** directions, so a swipe that starts on a bubble can't change tabs any more (the tab swipe from §2 loses the arena), and the motion is plain. Keep `threshold` 64 and `limit` 80.

### 9a. `design/components/message_bubble.dart`: replace `_SwipeToReplyState`

Only a drag toward the **end** replies (RTL: the finger moves left). A drag toward the start is rejected at once, so the page swipe gets it. The reply mark sits in the gap the bubble leaves: a 32 dp circle that grows in with the drag, fills with the brand colour and pops (with a light haptic) at the threshold, and fades back if you pull back. Past the threshold the bubble resists (×0.3) and stops at 80. On release it springs back with a small overshoot and, if armed, replies.

```dart
class _SwipeToReplyState extends State<_SwipeToReply>
    with TickerProviderStateMixin {
  late final AnimationController _offset = AnimationController(
    vsync: this,
    upperBound: _SwipeToReply.limit,
    duration: const Duration(milliseconds: 300),
  );
  /// The mark's pop as it arms.
  late final AnimationController _pop = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 260),
  );
  bool _armed = false;

  /// Springs back past zero a touch, like the bar's highlight landing.
  static const _back = Cubic(0.3, 1.25, 0.5, 1);

  @override
  void dispose() {
    _offset.dispose();
    _pop.dispose();
    super.dispose();
  }

  bool get _rtl => Directionality.of(context) == TextDirection.rtl;

  void _start(DragStartDetails _) {
    _offset.stop();
    _armed = false;
  }

  void _update(DragUpdateDetails details) {
    final delta = (details.primaryDelta ?? 0) * (_rtl ? -1 : 1);
    final past = _offset.value >= _SwipeToReply.threshold && delta > 0;
    _offset.value = (_offset.value + (past ? delta * 0.3 : delta)).clamp(
      0,
      _SwipeToReply.limit,
    );
    final armed = _offset.value >= _SwipeToReply.threshold;
    if (armed != _armed) {
      _armed = armed;
      if (armed) {
        HapticFeedback.lightImpact();
        _pop.forward(from: 0);
      }
      setState(() {});
    }
  }

  void _release() {
    if (_armed) widget.onReply();
    _armed = false;
    _offset.animateBack(0, curve: _back);
    setState(() {});
  }

  @override
  Widget build(BuildContext context) {
    final c = context.ln.colors;
    final rtl = _rtl;
    return RawGestureDetector(
      behavior: HitTestBehavior.translucent,
      gestures: {
        _TowardEndDrag: GestureRecognizerFactoryWithHandlers<_TowardEndDrag>(
          () => _TowardEndDrag(rtl: () => _rtl, debugOwner: this),
          (r) => r
            ..onStart = _start
            ..onUpdate = _update
            ..onEnd = (_) => _release()
            ..onCancel = _release,
        ),
      },
      child: AnimatedBuilder(
        animation: Listenable.merge([_offset, _pop]),
        child: widget.child,
        builder: (context, child) {
          final x = _offset.value;
          final shown = (x / _SwipeToReply.threshold).clamp(0.0, 1.0);
          // 1 → 1.18 → 1 as it arms.
          final pop = 1 + 0.18 * math.sin(_pop.value * math.pi);
          return Stack(
            clipBehavior: Clip.none,
            children: [
              if (x > 0)
                PositionedDirectional(
                  // In the middle of the gap the bubble leaves, never under its edge.
                  start: math.max(4, x / 2 - 16),
                  top: 0,
                  bottom: 0,
                  child: ExcludeSemantics(
                    child: Center(
                      child: Opacity(
                        opacity: shown,
                        child: Transform.scale(
                          scale: (0.6 + 0.4 * shown) * pop,
                          child: AnimatedContainer(
                            duration: const Duration(milliseconds: 140),
                            width: 32,
                            height: 32,
                            decoration: BoxDecoration(
                              shape: BoxShape.circle,
                              color: _armed
                                  ? c.brand
                                  : c.fg.withValues(alpha: 0.07),
                            ),
                            alignment: Alignment.center,
                            child: Icon(
                              LnIcons.reply,
                              size: 17,
                              color: _armed ? c.onAccent : c.fgMuted,
                            ),
                          ),
                        ),
                      ),
                    ),
                  ),
                ),
              Transform.translate(
                offset: Offset(rtl ? -x : x, 0),
                child: child,
              ),
            ],
          );
        },
      ),
    );
  }
}

/// A horizontal drag that only ever moves toward the end. Toward the start it steps aside at
/// once, so the tab swipe (or the system back edge) gets the gesture.
class _TowardEndDrag extends HorizontalDragGestureRecognizer {
  _TowardEndDrag({required this.rtl, super.debugOwner});

  final bool Function() rtl;
  double _dx = 0;
  bool _decided = false;

  @override
  void addAllowedPointer(PointerDownEvent event) {
    _dx = 0;
    _decided = false;
    super.addAllowedPointer(event);
  }

  @override
  void handleEvent(PointerEvent event) {
    if (!_decided && event is PointerMoveEvent) {
      _dx += event.delta.dx * (rtl() ? -1 : 1);
      if (_dx < -2) {
        _decided = true;
        resolve(GestureDisposition.rejected);
        return;
      }
      if (_dx > 2) _decided = true;
    }
    super.handleEvent(event);
  }
}
```

Imports in message_bubble.dart: `dart:math as math` and `package:flutter/gestures.dart` if they aren't there.

### 9b. `design/components/composer.dart`: the reply bar rises in

Where `replyBar` is stacked above the pill (around `if (widget.replyBar == null) return pill;`), wrap it so it rises in and drops out instead of appearing:

```dart
Column(
  mainAxisSize: MainAxisSize.min,
  children: [
    AnimatedSwitcher(
      duration: const Duration(milliseconds: 220),
      reverseDuration: const Duration(milliseconds: 160),
      switchInCurve: LnMotion.emphasized,
      switchOutCurve: Curves.easeIn,
      transitionBuilder: (child, a) => FadeTransition(
        opacity: a,
        child: SlideTransition(
          position: Tween(begin: const Offset(0, 0.25), end: Offset.zero).animate(a),
          child: ScaleTransition(
            scale: Tween(begin: 0.98, end: 1.0).animate(a),
            alignment: Alignment.bottomCenter,
            child: child,
          ),
        ),
      ),
      layoutBuilder: (current, previous) => Stack(
        alignment: Alignment.bottomCenter,
        children: [...previous, ?current],
      ),
      child: widget.replyBar == null
          ? const SizedBox.shrink()
          : Padding(
              key: ValueKey(widget.replyBar.hashCode),
              padding: const EdgeInsets.only(bottom: Composer.replyGap),
              child: widget.replyBar,
            ),
    ),
    pill,
  ],
)
```

Keep the reply bar's own look, and give the reply its title line, as in the preview: in `conversation_composer.dart`, the reply's `ComposerReplyBar` gets `icon: LnIcons.reply` and `title:` «الرد على {0}» with `_replyAuthor` (new key `conv_replyTo`: «الرد على {0}» / «Replying to {0}»), or «الرد على رسالتك» when the quoted message is the owner's own (`conv_replyToYou`: «الرد على رسالتك» / «Replying to yourself»). Check `cancelReply` reads «إلغاء الرد».

### 9c. Landing on the quoted message

Tapping the quote in a sent reply already calls `_jumpTo` and `_flash` (conversation_screen.dart). Leave it; it matches the preview.

### 9d. Tests

In `message_bubble` tests: a drag toward the end past 64 calls `onSwipeReply` once; one under 64 doesn't; a drag toward the start doesn't call it and the gesture reaches an outer horizontal drag recognizer.

## 10. The name rises into the avatar's empty place

When the companion avatar leaves the header (`GlassCompanionController.dock != 'top'`, from the `lonora-avatar` task: it drops onto the composer while the owner types or the agent works), the name pill no longer sits under an empty 48 dp hole: it slides up into the avatar's place (360 ms, `LnMotion.emphasized`), and slides back down the moment the avatar returns. Groups and screens without the companion keep the pill where it is.

### 10a. `design/components/title_capsule.dart`

Add a field and animate the pill's `top`; the avatar box itself stays put, so the companion's `top` anchor is measured at the same spot either way.

```dart
  const TitleCapsule({
    ...
    this.showChevron = true,
    this.lifted = false,
  });

  /// The avatar has left the header: the pill rises into its place.
  final bool lifted;

  /// How far the pill rises (it stops just under the status bar's gap).
  static const double liftBy = 33;
```

In `build`, replace `Positioned(top: pillOffset, child: …)` with:

```dart
            AnimatedPositioned(
              duration: const Duration(milliseconds: 360),
              curve: LnMotion.emphasized,
              top: lifted ? pillOffset - liftBy : pillOffset,
              child: … // the same Container
            ),
```

### 10b. `features/conversation/conversation_header.dart`

Pass `lifted` from the companion. Where `ConversationHeader` is built inside `GlassCompanionLayer`, give it the controller (new optional field `final GlassCompanionController? companion;`) and build the capsule through a `ListenableBuilder`:

```dart
              center: Builder(
                builder: (capsule) => ListenableBuilder(
                  listenable: companion ?? const AlwaysStoppedAnimation(0),
                  builder: (_, _) => TitleCapsule(
                    avatar: avatar,
                    title: title,
                    lifted: companion != null && companion!.dock != 'top',
                    semanticHint: _actionsLabel(l10n),
                    onTap: () => _actions(capsule),
                  ),
                ),
              ),
```

The popover in `_actions` hangs from the pill: subtract `TitleCapsule.liftBy` from the anchor's `top` when lifted, so the menu opens right under the pill (preview: `.header.lifted ~ .menu`).

## 11. Tasks follow the open conversation

The app has no «main agent» field. The main agent is the first in the owner's order (`shell.orderedAgents.first`), which is already who «أضف مهمة…» created for.

- From an agent's chat (not the main one) → the Tasks tab shows **only that agent's tasks**, the field reads «أضف مهمة إلى {name}…», and a task typed there (or a voice note) goes **to that agent**. Rows drop the agent's name (it is the same on every row).
- From the main agent's chat, a group chat, or with no conversation open → **every agent's tasks**, each row with its agent's name, and new tasks go to the main agent.
- The count on the Tasks tab follows the same scope (§3's badge: count with the same `agentId` filter as the list).

Files: `app/open_chat.dart` (new) and `features/tasks/ui/tasks_tab_screen.dart` (copied, updated). One edit to an existing file:

### 11a. `features/conversation/conversation_screen.dart`

Register the open agent where `agentId` is worked out in `build` (around line 813, next to `_syncSafety(...)`), and leave on dispose:

```dart
import '../../app/open_chat.dart';
...
    // The Tasks tab follows this conversation (null for a group).
    OpenChat.instance.show(this, agentId);
...
  @override
  void dispose() {
    OpenChat.instance.hide(this);
    ...
```

`show` is cheap and publishes after the frame, so calling it on every build is fine.

### 11b. `app/home_shell.dart`: the badge

In §3's builder, listen to `OpenChat.instance` too and pass the same scope as the list:

```dart
child: ListenableBuilder(
  listenable: Listenable.merge([TasksCache.instance, OpenChat.instance]),
  builder: (context, _) {
    final shell = context.read().shell;
    final open = OpenChat.instance.value;
    final main = shell.orderedAgents.firstOrNull?.id;
    final scope = open == null || open == main || !shell.agents.containsKey(open) ? null : open;
    final tasks = TasksCache.instance.badgeCountFor(scope);
    ...
```

## 12. No titles over Tasks and Market, smaller «اليوم · الكل»

The floating bar already names the section, so the large «المهام» and «السوق» titles go.

- Tasks: done in the copied `tasks_tab_screen.dart` (the `ScreenHeader` keeps 🗓 and 🔍, no center). `tku_title` stays registered for the bar's semantics.
- «اليوم · الكل» (`TaskTabs` in `task_motion.dart`, copied): 16/24 labels (`ln.text.title`), tighter padding, and a thinner brush underline (8 dp tall, 5 dp stroke).
- Market: §13.

## 13. Market, redesigned

New file `features/market/market_redesign.dart`: `MarketAccountChip`, `MarketHeroCard`, `MarketLinkRow`, `MarketWatchGrid`. They only show what `MarketScreen` already loads (no new requests, no made-up numbers).

In `features/market/market_screen.dart`, `_content`:

1. Replace `header` (the `LargeTitleHeader` with the trailing selector, and the `TextPainter` that measured the title) with a row: `MarketAccountChip(label: _accountLabel(connection), onTap: _pickAccount)` at the start and, at the end, the companion's anchor once the avatar task lands (`GlassAnchor(id: 'market', size: 44)`, the same spot as on Tasks). Pad it like `ScreenHeader` (status bar + 10, 16 dp gutters). Without a connection, the row holds only the anchor.
2. Replace `strip` (the sideways `SingleChildScrollView`) with a padded column:
   - `MarketHeroCard(label:, simulation:, snapshot:, error:, onTap: _pickAccount)` when there is a connection; the existing «ربط حساب» `ExploreTile.wide` otherwise;
   - `MarketLinkRow` with the same three links and taps (charts → `Routes.charts()`, watches → `_reveal(_watchesKey)`, calendar → `_reveal(_calendarKey)`);
   - when `account != null`: a `SectionHeader` «الأسواق المتابَعة» (new key `mk_followed`: «الأسواق المتابَعة» / «Followed markets») and `MarketWatchGrid(symbols: _symbols, quotes: _quotes, changes: _changes, onOpen: _openSymbol)`, or the existing «لا رموز متابَعة» tile when `_symbols` is empty.
3. The loading and error states: drop `LargeTitleHeader(title: android_market)` there too (keep the 64/80 dp gaps).
4. Under it, positions, the order log and the confirm footnote stay as they are. Pending orders, opportunities, watches and the calendar no longer stack: they share one card, the Market desk (§17).

The only sideways drag left on this screen is the desk's, and it hands over at its ends: past its first or last page, the same swipe moves between the app's sections.

## 14. The avatar on Profile

Profile has no title: the owner's card leads (`me_screen.dart`, unchanged). The companion's face doesn't sit at the top there, so it doesn't compete with the owner's letter. It sits on the «الوكلاء» row as that row's leading icon: when the avatar task lands, replace that row's icon with `GlassAnchor(id: 'me', size: 26)` (or a `LonoraAvatar` of the main agent at 26 dp until then). Nothing else on Profile changes.

## 15. Sheets follow the finger

New file `design/components/snap_sheet.dart`: `showLnSnapSheet`. Drag up and the sheet grows with the finger to almost full height (94 %), then its list scrolls; drag down and it shrinks to its resting height, then slides away and closes; on release it settles on the nearest stop (closed, resting, full), a flick carries it one further, and a light tick marks full height. The scrim fades with the sheet. It is Flutter's `DraggableScrollableSheet`, so moving the sheet and scrolling its list hand over to each other on their own.

- Already used by `showTaskDetails` (copied `task_details_sheet.dart`, rest 62 %).
- Move the other sheets that hold a list to it: the run's steps and thoughts («كل التفاصيل والتفكير», the Rakazo reply steps when opened as a sheet), memory changes (`memory_changes_row.dart`), and any other `showLnSheet` whose body scrolls. The body takes the given `ScrollController` (`ListView(controller: scroll)` or `SingleChildScrollView(controller: scroll)`); a title row goes in `header:` so it drags the sheet too.
- Short sheets (attach «+», confirmations, menus) stay on `showLnSheet`: forui already lets a downward drag follow the finger and close them.
- A sheet that drags carries no back arrow or close button in its title row (Ahmed, 2 Dec: «ازل السهم، لا داعي له»): the handle and a drag down close it, and the system back closes it too. The title row is the title alone, in `header:`.

## 16. Moving between chats: the side drawer, the full list and the face

What Ahmed approved on 2 Dec. Most of the structure is already in the app (the last-conversation home, `ChatDrawer`, `/chats/all` inside the Chats branch); these are the changes.

1. **The Chats tab always opens on the last chat.** `HomeMode.lastChat` stays the default (`state/app_state.dart`); keep it. Tapping Chats again from «كل المحادثات» already returns to the chat (`HomeShell._go` → `goBranch(0, initialLocation: true)`).
2. **The side drawer (≡) stays exactly as the app has it.** Don't touch `chat_drawer.dart`'s layout or `drawer_scaffold.dart`'s push-reveal motion: the page slides aside, rounds its start corners and dims; search sits at the start and + at the end; compact rows with the pinned row first, the current row tinted and a pin at its end; «كل المحادثات» at the bottom. No captions and no subtitles get added. The only change inside it is the face each row draws (item 4) and the flight on tap (item 6).
3. **«كل المحادثات» uses the app's own bar.** `ChatsScreen(pushed: true)` already sits inside the Chats branch, so it is drawn under `HomeShell`'s `FloatingTabBar`; it must not draw a bar of its own. With §2's bar it shows Chats · Tasks · Market and the profile circle; the old bell (Attention) is gone with that branch.
4. **Every row's face shows its agent's state, with the face alone.** In `ChatRowAvatar` (`features/chats/chat_widgets.dart`), pick the state from the agent's live state instead of `working ? working : idle`:
   ```dart
   state: row.paused
       ? LonoraAvatarState.sleeping
       : avatarStateFor(working: working, waiting: needsOwner),
   animate: working || needsOwner,
   ```
   where `needsOwner` is true when the agent waits on the owner (an approval or a question in its thread, or one of its tasks with status `'waiting'` in the tasks cache: `TasksCache.instance.value.any((t) => t.agentId == agent.id && t.status == 'waiting')`). `avatarStateFor` gives `reviewing` for that. Remove `_PausedMark` from the avatar: the sleeping eyes already say it. A group row keeps the members' faces side by side (`LonoraGroupAvatar.pair`), each in its own state.
5. **The moving companion is not shown on the lists.** While the drawer is open or `/chats/all` is on screen, dock the companion nowhere: `companion.dockTo('none')` (no anchor has that id, so the layer fades it out). On closing the drawer without picking, dock it back to `'top'`.
6. **The tapped face flies into the header.** New file `features/chats/face_flight.dart`. In the header (`ConversationHeader`), wrap the companion's `GlassAnchor('top', …)` in `KeyedSubtree(key: FaceFlight.headerSlot, child: …)`. In the drawer's `_open` and in the full list's row tap, before opening the chat:
   ```dart
   final from = FaceFlight.rectOf(rowContext); // the row's avatar box
   if (from != null) {
     FaceFlight.fly(
       context,
       from: from,
       face: ChatRowAvatar(row: row, agents: shell.agents, working: working, size: from.width),
       onLand: () => companion.dockTo('top'),
     );
   }
   ```
   Give the avatar its own `Builder` so `rowContext` is the avatar's box, not the whole row. The face grows on a short arc (540 ms, `Cubic(0.33, 0.8, 0.25, 1)`), lands where the companion sits, a light tick marks the landing, and the companion takes over as the face fades. With animations off it simply opens the chat.
7. **Tasks follow the picked chat** through §11 (`OpenChat`), whichever list it was picked from.

## 17. The Market desk: orders, opportunities, watches and the calendar in one card

New file `features/market/market_desk.dart` (not compiled here: build it and run the app before relying on it). Pending orders, opportunities, watches and the economic calendar stop being four lists one under the other. They become the four pages of one card:

- a segmented bar on top, «الأوامر ٢ | الفرص ٢ | المراقبات ٢ | التقويم», whose pill follows the card as it moves (it rides between names mid-drag, not jumps);
- one page shows at a time; drag it sideways or tap a name. The page leaving shrinks to 96 % and fades to 55 %, the card's height glides between the pages' own heights, and a light tick marks each new page;
- past the first or last page the desk refuses the drag (`_DeskDrag` resolves it as rejected), so TabSlideStack's section swipe (`app/tab_slide.dart`) takes the same finger to Tasks or Profile. At the first page a drag toward the next page is still the desk's, and the other way round at the last.

### 17a. What each page holds

Only what `MarketScreen` already loads; no new request, no made-up number.

- **الأوامر** (`DeskOrderRow`): symbol, the order's kind in its side's colour (`tradeActionText(lang)[o.side]`, falling back to `mk_sell`/`mk_buy`), volume, the order's price; under it a thin bar and «على بُعد 0.57%», how far `_quotes[o.symbol]`'s mid is from the order's price (`awayPercent(o.price, _quotes[o.symbol])`). The bar fills on a 2 % scale (`closeness`). With no quote or no readable price, the row shows neither the bar nor the line. A held cancel keeps its `outcomeLines` under the row, as today.
- **الفرص** (`DeskOpportunityGrid` of `DeskOpportunityTile`): only live ones, as today (`o.live`). Two to a row: symbol and timeframe, the status (`mk_opp_${o.status}`) with its dot (green confirmed, brand forming and breathing, warning degraded), the agent's face (`LonoraAvatar(agentId: o.agentId, size: 18, animate: false)`) and `agentName(o.agentId)`.
- **المراقبات** (`DeskWatchRow`): `watchCondition(w.summary, lang)`, the bar and «على بُعد» from the watch's `level` against the quote (same helper), the agent's face and name, and `watchUntil(w.summary, lang, now)`; a paused watch is greyed and says «متوقف مؤقتًا» (`live_paused`) in place of the distance.
- **التقويم** (`DeskCalendar(events: _upcoming(), timeOf: _eventTime, onShowAll: more ? _showCalendar : null)`): «الحدث التالي» with «عرض الكل» when there are more events than shown, the next event large (time, impact dot, currency, name, its actual, or «المتوقع» and the forecast), then the next three as lines. No count on this tab.

### 17b. `features/market/market_screen.dart`, `_content`

1. Add `final _desk = MarketDeskController();` and a `GlobalKey _deskKey` (it replaces `_watchesKey` and `_calendarKey`); dispose the controller.
2. Remove the four blocks that add the «الأوامر المعلقة», «الفرص», «المراقبات» and «التقويم الاقتصادي» sections (header, cards, empty footnotes) and add in their place, keyed `_deskKey` and padded like the other cards (`LnSpace.pageGutter`):
   ```dart
   MarketDesk(
     controller: _desk,
     pages: [
       MarketDeskPage(label: context.t('mk_deskOrders'), count: _orders.length, child: orders),
       MarketDeskPage(label: context.t('mk_deskOpportunities'), count: live.length, child: opps),
       MarketDeskPage(label: context.t('mk_deskWatches'), count: watches.length, child: watchList),
       MarketDeskPage(label: context.t('mk_deskCalendar'), child: calendar),
     ],
   )
   ```
   Each child is the rows above, or the empty state the section shows today: `Footnote(context.t('nothingKnown'))` for an empty list, `Footnote(context.t('mk_calendarEmpty'))` for no events, and the existing error footnote (`errorMessage(...) ?? marketDataUnavailable`) when the calendar failed to load. Use the same variables the old blocks read (`_orders`, the live opportunities, the watches list), so the counts match what showed before.
3. **The taps stay the app's own:** an order row → `_orderMenu(o)` («إلغاء الأمر», «عرض السوق»); an opportunity → `_openThread(o.threadId)`; a watch → `_watchMenu(w)` (open the conversation, pause or resume, extend two hours, cancel with its `showLnConfirm`); «عرض الكل» → `_showCalendar`.
4. **The shortcuts:** `MarketLinkRow`'s watches link → `_reveal(_deskKey); _desk.show(2);`, its calendar link → `_reveal(_deskKey); _desk.show(3);`. The page turns as the screen scrolls to it.
5. Keep the section swipe as it is (`TabSlideStack`); the desk's recognizer steps aside at its ends by itself.

### 17c. New strings (`features/market/market_strings.dart`, `_marketStrings`, as `[ar, en]` pairs)

| key | ar | en |
|---|---|---|
| `mk_deskOrders` | الأوامر | Orders |
| `mk_deskOpportunities` | الفرص | Opportunities |
| `mk_deskWatches` | المراقبات | Watches |
| `mk_deskCalendar` | التقويم | Calendar |
| `mk_nextEvent` | الحدث التالي | Next event |
| `mk_showAll` | عرض الكل | Show all |
| `mk_away` | على بُعد {p} | {p} away |
| `mk_expected` | المتوقع | Expected |

Other languages fall back to English, as the other Market keys do. `{p}` is the percentage, wrapped in `ltr()`. Counts on the bar go through `dateDigits` so they follow the interface's digits.

### 17d. Tests

- `test/features/market/market_desk_test.dart`: four pages build; tapping «المراقبات» lands on page 2 and the pill sits under it; a drag of 40 % width toward the next page moves on, 20 % springs back, a fast flick of 20 % moves on; at page 3 a drag toward the next page is rejected by the desk (wrap it in a horizontal `GestureDetector` and check that one received it); the card's height follows the page.
- `awayPercent`: `null` without a quote or price; `(mid − target).abs() / mid * 100` otherwise; commas in the price are read.
- `MarketScreen`: tapping a watch row still opens `_watchMenu`; the calendar's «عرض الكل» shows only when there are more events than shown.

