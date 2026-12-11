import 'dart:async';

import 'package:async_redux/async_redux.dart';
import 'package:flutter/material.dart';
import 'package:forui/forui.dart' show FIcons;
import 'package:go_router/go_router.dart';

import '../design/design.dart';
import '../features/chats/chat_drawer.dart';
import '../features/chats/chats_home.dart';
import '../features/chats/chats_strings.dart';
import '../features/chats/face_flight.dart' show FaceFlight;
import '../features/me/me_data.dart';
import '../features/me/me_screen.dart' show OwnerInitialAvatar;
import '../features/tasks/ui/tasks_cache.dart';
import 'app_strings.dart' show registerAppStrings;
import '../features/tasks/ui/tasks_ui_strings.dart';
import '../l10n/l10n.dart';
import '../state/actions/base.dart';
import '../state/actions/shell_actions.dart';
import '../state/app_state.dart';
import 'open_chat.dart';
import 'routes.dart';

/// The tab shell: content behind the floating translucent tab bar (Chats · Tasks · Market) with
/// the separate circle, the owner's profile (the Me page). A swipe moves between the four.
///
/// The bar hides while the keyboard is open (the composer then sits on the keyboard).
///
/// System Back on the root of another tab returns to Chats, as Android apps with a tab bar do;
/// on the Chats tab's root it leaves the app.
///
/// With the last-conversation home ([HomeMode.lastChat]) the whole shell, its tab bar included,
/// is the page of an [LnDrawerScaffold] whose drawer is the chat list ([ChatDrawer]): the
/// conversation at the Chats tab's root opens it with its ☰ button or an edge drag. It closes
/// when the location or the tab changes (a chat opened from it, a notification, a link).
class HomeShell extends StatefulWidget {
  const HomeShell({super.key, required this.shell, this.location = ''});

  final StatefulNavigationShell shell;

  /// The current location; a conversation draws its own fade under its composer.
  final String location;

  @override
  State<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends State<HomeShell> {
  static const _profileBranch = 3;

  final _drawer = LnDrawerController();
  final _companion = GlassCompanionController();
  Timer? _snooze;
  DateTime? _nextSnooze;

  void _wakeAt(DateTime? at) {
    if (at == _nextSnooze) return;
    _nextSnooze = at;
    _snooze?.cancel();
    _snooze = at == null
        ? null
        : Timer(at.difference(DateTime.now()), () {
            _nextSnooze = null;
            if (mounted) context.dispatch(ExpireSnoozesAction());
          });
  }

  StatefulNavigationShell get shell => widget.shell;

  @override
  void initState() {
    super.initState();
    registerTasksUiStrings();
    _drawer.progress.addListener(_drawerMoved);
    TasksCache.instance.follow();
    unawaited(TasksCache.instance.refresh());
  }

  @override
  void didUpdateWidget(HomeShell old) {
    super.didUpdateWidget(old);
    if (old.location != widget.location ||
        old.shell.currentIndex != widget.shell.currentIndex) {
      // Closed after this frame: the drawer's own state rebuilds as it starts closing.
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted && _drawer.isOpen) unawaited(_drawer.close());
      });
    }
  }

  /// The companion is away while the drawer shows; closed without a pick, it comes back (a
  /// picked chat's face lands first, then docks it: face_flight.dart).
  void _drawerMoved() {
    final open = _drawer.progress.value > 0;
    if (open && _companion.dock != 'none') {
      _companion.dockTo('none');
    } else if (!open && _companion.dock == 'none' && !FaceFlight.inFlight) {
      _companion.back();
    }
  }

  @override
  void dispose() {
    _snooze?.cancel();
    _drawer.progress.removeListener(_drawerMoved);
    _companion.dispose();
    _drawer.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final unread = context.select((AppState s) => s.shell.unreadTotal);
    _wakeAt(
      context.select((AppState s) {
        DateTime? earliest;
        final now = DateTime.now();
        for (final entry in s.shell.inbox) {
          final until = entry.snoozedUntil;
          if (until != null &&
              until.isAfter(now) &&
              (earliest == null || until.isBefore(earliest))) {
            earliest = until;
          }
        }
        return earliest;
      }),
    );
    final owner = context.select((AppState s) => s.session.owner);
    final drawerMode = context.select(
      (AppState s) => s.prefs.homeMode == HomeMode.lastChat,
    );
    final keyboard = MediaQuery.viewInsetsOf(context).bottom > 0;
    final index = shell.currentIndex;
    final uri = Uri.tryParse(widget.location) ?? Uri();
    // The conversation at the Chats tab's root in the last-conversation home.
    final onHome = drawerMode && index == 0 && uri.path == Routes.chats;
    final requested = uri.queryParameters['thread'];
    final homeThread = context.select(
      (AppState s) => onHome ? homeThreadId(s, requested: requested) : null,
    );
    final inConversation =
        uri.path.startsWith('${Routes.chats}/thread/') || homeThread != null;

    final page = PopScope(
      canPop: index == 0,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop) shell.goBranch(0);
      },
      child: Scaffold(
        backgroundColor: ln.colors.bg,
        resizeToAvoidBottomInset: false,
        body: Stack(
          children: [
            Positioned.fill(child: shell),
            if (!keyboard && !inConversation)
              const Positioned(
                left: 0,
                right: 0,
                bottom: 0,
                child: IgnorePointer(child: BottomChromeFade()),
              ),
            Positioned(
              left: 0,
              right: 0,
              bottom: 0,
              child: AnimatedSlide(
                offset: keyboard ? const Offset(0, 1.4) : Offset.zero,
                duration: LnMotion.medium,
                curve: LnMotion.emphasized,
                child: ListenableBuilder(
                  listenable: Listenable.merge([
                    TasksCache.instance,
                    OpenChat.instance,
                  ]),
                  builder: (context, _) {
                    final tasks = TasksCache.instance.badgeCountFor(
                      _taskScope(context),
                    );
                    return AppTabBar(
                      index: index == _profileBranch ? -1 : index,
                      onSelect: _go,
                      chatsBadge: unread,
                      tasksBadge: tasks,
                      ownerName: owner == null
                          ? ''
                          : ownerDisplayName(null, owner),
                      onProfile: () => _go(_profileBranch),
                    );
                  },
                ),
              ),
            ),
          ],
        ),
      ),
    );
    if (!drawerMode) {
      return GlassCompanionLayer(controller: _companion, child: page);
    }
    registerChatsStrings();
    final drawer = ChatDrawerScope(
      controller: _drawer,
      // The drawer's surface also shows beyond the card's rounded corners.
      child: ColoredBox(
        color: ln.colors.drawerSurface,
        child: LnDrawerScaffold(
          controller: _drawer,
          drawerLabel: context.t('chats_drawer'),
          closeLabel: context.t('chats_closeDrawer'),
          enableEdgeDrag: homeThread != null && !keyboard,
          // Built only while it shows: closed, the drawer costs nothing.
          drawer: ValueListenableBuilder<double>(
            valueListenable: _drawer.progress,
            builder: (context, p, _) =>
                p > 0 ? const ChatDrawer() : const SizedBox.shrink(),
          ),
          child: page,
        ),
      ),
    );
    return GlassCompanionLayer(controller: _companion, child: drawer);
  }

  /// The Tasks tab's scope: an open chat with an agent other than the main one (the first in
  /// the owner's order) shows only that agent's tasks; anything else shows everyone's.
  String? _taskScope(BuildContext context) {
    final shell = context.read().shell;
    final open = OpenChat.instance.value;
    final main = shell.orderedAgents.firstOrNull?.id;
    return open == null || open == main || !shell.agents.containsKey(open)
        ? null
        : open;
  }

  void _go(int branch) =>
      shell.goBranch(branch, initialLocation: branch == shell.currentIndex);
}

/// The app's bar: Chats · Tasks · Market, and the owner's profile circle beside it ([index] -1).
/// Tests draw this same bar, so every screenshot shows the app's own.
class AppTabBar extends StatelessWidget {
  const AppTabBar({
    super.key,
    required this.index,
    required this.ownerName,
    this.onSelect,
    this.onProfile,
    this.chatsBadge = 0,
    this.tasksBadge = 0,
  });

  final int index;
  final String ownerName;
  final ValueChanged<int>? onSelect;
  final VoidCallback? onProfile;
  final int chatsBadge;
  final int tasksBadge;

  @override
  Widget build(BuildContext context) {
    // Its words, wherever it is drawn (the shell and the screens' tests alike).
    if (!context.l10n.has('android_market')) registerAppStrings();
    registerTasksUiStrings(context.l10n);
    return FloatingTabBar(
      selectedIndex: index,
      onSelect: onSelect ?? (_) {},
      track: TabTrack.main,
      items: [
        LnTabItem(
          icon: const LnGlyph(LnGlyphs.chats),
          selectedIcon: const LnGlyph(LnGlyphs.chatsFilled),
          label: context.t('sh_chats'),
          badgeCount: chatsBadge > 0 ? chatsBadge : null,
        ),
        LnTabItem(
          icon: const Icon(FIcons.listTodo),
          selectedIcon: const Icon(FIcons.listTodo),
          label: context.t('tku_tab'),
          badgeCount: tasksBadge > 0 ? tasksBadge : null,
        ),
        LnTabItem(
          icon: const LnGlyph(LnGlyphs.market),
          selectedIcon: const LnGlyph(LnGlyphs.marketFilled),
          label: context.t('android_market'),
        ),
      ],
      actionIcon: OwnerInitialAvatar(
        name: ownerName,
        size: LnSize.headerCircle,
        onBar: true,
      ),
      actionLabel: context.t('android_profile'),
      actionSelected: index == -1,
      onAction: onProfile ?? () {},
    );
  }
}
