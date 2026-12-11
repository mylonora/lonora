// Lonora · Tasks UI — the Tasks tab (second in the floating bar).
//
//   🗓                                              🔍      ← no title: the bar under says «المهام»
//   Today 3   All
//   ~~~~~~~                       ← brush underline, slides 220 ms
//   ◌ Track gold until it crosses 2,400          14:05
//     Working 2/4 · checking the price feed
//   ● Weekly EUR report                          Mon
//     Done
//     └─▢ eur-weekly.pdf
//   ───────────────────────────────────────────────
//   [ Add a task…                             🎙 ]
//
// • Today / All: Today = open tasks + anything touched since midnight. A tap slides the list
//   sideways (220 ms) while the underline travels. A sideways swipe belongs to the app's
//   sections (TabSlideStack), so it never switches Today/All.
// • Pull down: the agent's face drops in (face_refresh.dart).
// • First load: ~480 ms of row skeletons.
// • Search filters both tabs. 🗓 opens the existing Tasks screen (Routes.tasks) for the
//   Scheduled / routine board, which stays as it is.
// • Follows the open conversation (app/open_chat.dart): from an agent's chat, only that agent's
//   tasks, and «أضف مهمة إلى {name}…» creates for it (the mic records into its conversation).
//   From the main agent's chat (the first in the owner's order), a group or no open chat: every
//   agent's tasks, each row with its agent's name, and «أضف مهمة…» creates for the main agent.
// • A row grows into its task page (task_page_route.dart).

import 'dart:async';

import 'package:flutter/material.dart' show Scaffold;
import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;
import 'package:go_router/go_router.dart';

import '../../../app/open_chat.dart';
import '../../../app/routes.dart';
import '../../../avatar/avatar.dart' show LonoraAvatarState;
import '../../../design/design.dart';
import '../../../l10n/l10n.dart';
import '../../../state/actions/base.dart';
import '../../../state/app_state.dart';
import '../../agents/profile/agent_page.dart' show pageBottomPadding;
import '../../conversation/companion_face.dart';
import '../../settings/settings_common.dart' show showErrorToast, LoadFailure;
import '../../voice/voice_note_button.dart';
import '../tasks_data.dart';
import '../tasks_screen.dart' show TaskSearchField;
import '../tasks_strings.dart';
import 'face_refresh.dart';
import 'task_extras.dart';
import 'task_motion.dart';
import 'task_page.dart';
import 'task_page_route.dart';
import 'task_row.dart';
import 'task_skeleton.dart';
import 'tasks_cache.dart';
import 'tasks_ui_strings.dart';

class TasksTabScreen extends StatefulWidget {
  const TasksTabScreen({super.key, this.agentId});

  final String? agentId;

  @override
  State<TasksTabScreen> createState() => _TasksTabScreenState();
}

class _TasksTabScreenState extends State<TasksTabScreen> {
  final _cache = TasksCache.instance;
  final _pages = PageController();
  final _add = TextEditingController();
  final _search = TextEditingController();
  final Map<String, GlobalKey> _rowKeys = {};
  int _tab = 0;
  bool _searching = false;
  String _query = '';
  bool _adding = false;

  VoiceNoteController? _voice;
  String? _voiceAgent;

  /// Resolved once per screen (not per build): the agent's direct conversation.
  Future<VoiceNoteController?>? _voiceFuture;

  @override
  void initState() {
    super.initState();
    registerTasksStrings();
    registerTasksUiStrings();
    OpenChat.instance.addListener(_scopeChanged);
    unawaited(_cache.refresh());
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      setState(() {
        _voiceFuture = _voiceController();
      });
    });
  }

  @override
  void dispose() {
    OpenChat.instance.removeListener(_scopeChanged);
    _pages.dispose();
    _add.dispose();
    _search.dispose();
    _voice?.dispose();
    super.dispose();
  }

  void _select(int i) {
    if (i == _tab) return;
    setState(() => _tab = i);
    _pages.animateToPage(
      i,
      duration: TaskMotion.tabSlide,
      curve: TaskMotion.curve,
    );
  }

  /// The main agent: the first in the owner's order (the app has no other notion of «main»).
  String? get _mainId => context.read().shell.orderedAgents.firstOrNull?.id;

  /// The agent whose chat is open, unless it is the main one: then the list shows everyone.
  String? get _scope {
    final open = OpenChat.instance.value;
    final agents = context.read().shell.agents;
    final explicit = widget.agentId;
    if (explicit != null && agents.containsKey(explicit)) return explicit;
    final everyone =
        open == null || open == _mainId || !agents.containsKey(open);
    return everyone ? null : open;
  }

  /// Who «Add a task…» and the mic go to.
  String? get _agentId => _scope ?? _mainId;

  void _scopeChanged() {
    if (!mounted) return;
    setState(() {
      _voiceFuture = _voiceController();
    });
  }

  Future<void> _create(String text) async {
    final title = text.trim();
    final agentId = _agentId;
    if (title.isEmpty || agentId == null || _adding) return;
    setState(() => _adding = true);
    try {
      final task = await createTask(
        agentId,
        title: title,
        description: '',
        dueAt: null,
        criteria: context.t('tk_criterionDefault'),
      );
      _add.clear();
      _cache.put(task);
      _select(0);
    } on Object catch (e) {
      if (mounted) showErrorToast(context, e);
    } finally {
      if (mounted) setState(() => _adding = false);
    }
  }

  /// The voice note goes to the agent's own conversation, once it has one (the screen is built
  /// before it is opened, so it creates nothing; until then typing still works).
  Future<VoiceNoteController?> _voiceController() async {
    final agentId = _agentId;
    if (agentId == null) return null;
    if (_voice != null && _voiceAgent == agentId) return _voice;
    final threadId = context
        .read()
        .shell
        .inbox
        .where((e) => e.agentId == agentId && e.groupId == null)
        .firstOrNull
        ?.threadId;
    if (threadId == null) return null;
    _voice?.dispose();
    _voiceAgent = agentId;
    return _voice = VoiceNoteController(threadId: threadId);
  }

  List<TaskView> _filter(List<TaskView> all, {required bool today}) {
    final now = DateTime.now();
    final q = _query.trim().toLowerCase();
    final scope = _scope;
    return [
      for (final t in all)
        if ((scope == null || t.agentId == scope) &&
            (!today || t.isToday(now)) &&
            (q.isEmpty ||
                t.title.toLowerCase().contains(q) ||
                t.description.toLowerCase().contains(q)))
          t,
    ]..sort((a, b) {
      // Waiting on you first, then running, then the rest by last update.
      int rank(TaskView t) => switch (t.status) {
        'waiting' => 0,
        'running' || 'queued' => 1,
        _ => 2,
      };
      final r = rank(a).compareTo(rank(b));
      if (r != 0) return r;
      final x = a.lastUpdate, y = b.lastUpdate;
      if (x == null || y == null) return 0;
      return y.compareTo(x);
    });
  }

  Future<void> _open(TaskView t) async {
    final key = _rowKeys.putIfAbsent(t.id, GlobalKey.new);
    await openTaskPage<void>(
      context,
      originKey: key,
      page: (_) => TaskPage(taskId: t.id, initial: t),
    );
    await _cache.refresh();
  }

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    final agents = context.select((AppState s) => s.shell.agents);
    final main = context.select(
      (AppState s) => s.shell.orderedAgents.firstOrNull,
    );
    final scope = _scope;
    final target = scope == null ? main : agents[scope];

    return Scaffold(
      backgroundColor: c.bg,
      resizeToAvoidBottomInset: true,
      body: ValueListenableBuilder<List<TaskView>>(
        valueListenable: _cache,
        builder: (context, all, _) {
          final today = _filter(all, today: true);
          final every = _filter(all, today: false);
          Widget list(List<TaskView> items) {
            if (!_cache.loaded) {
              return TaskRowsSkeleton(label: context.t('tku_loading'));
            }
            if (_cache.error != null && all.isEmpty) {
              return LoadFailure(error: _cache.error!, onRetry: _cache.refresh);
            }
            return FaceRefresh(
              onRefresh: _cache.refresh,
              agentId: target?.id ?? 'lonora',
              child: items.isEmpty
                  ? ListView(
                      children: [
                        Padding(
                          padding: const EdgeInsets.only(top: 80),
                          child: Center(
                            child: Text(
                              context.t(
                                _query.isEmpty ? 'tk_none' : 'tku_noMatch',
                              ),
                              style: ln.text.body.copyWith(color: c.fgSubtle),
                            ),
                          ),
                        ),
                      ],
                    )
                  : ListView.builder(
                      padding: EdgeInsets.only(
                        top: 4,
                        bottom: pageBottomPadding(context) + 72,
                      ),
                      itemCount: items.length,
                      itemBuilder: (context, i) {
                        final t = items[i];
                        return KeyedSubtree(
                          key: _rowKeys.putIfAbsent(t.id, GlobalKey.new),
                          child: TaskRow(
                            task: t,
                            // Inside one agent's tasks the name says nothing new.
                            agentName: scope == null
                                ? agents[t.agentId]?.name
                                : null,
                            onTap: () => _open(t),
                          ),
                        );
                      },
                    ),
            );
          }

          return Stack(
            children: [
              Column(
                children: [
                  // No title: the tab bar already says «المهام».
                  ScreenHeader(
                    leading: CircleIconButton(
                      icon: const Icon(FIcons.calendarClock),
                      semanticLabel: context.t('tk_scheduled'),
                      onTap: () => context.push(Routes.tasks),
                    ),
                    // The companion's place on Tasks (glass_companion.dart).
                    // It calls for the owner while a task in scope waits on them.
                    trailing: CompanionFace(
                      anchor: 'tasks',
                      size: 44,
                      fallback: const SizedBox.shrink(),
                      state:
                          all.any(
                            (t) =>
                                t.status == 'waiting' &&
                                (scope == null || t.agentId == scope),
                          )
                          ? LonoraAvatarState.reviewing
                          : null,
                    ),
                  ),
                  AnimatedSize(
                    duration: LnMotion.medium,
                    curve: LnMotion.emphasized,
                    child: _searching
                        ? Padding(
                            padding: const EdgeInsets.fromLTRB(16, 4, 16, 6),
                            child: TaskSearchField(
                              controller: _search,
                              hint: context.t('tk_searchPh'),
                              onChanged: (v) => setState(() => _query = v),
                            ),
                          )
                        : const SizedBox(width: double.infinity),
                  ),
                  Padding(
                    padding: const EdgeInsetsDirectional.fromSTEB(20, 2, 20, 4),
                    child: Row(
                      children: [
                        Expanded(
                          child: Align(
                            alignment: AlignmentDirectional.centerStart,
                            child: TaskTabs(
                              labels: [
                                context.t('tku_today'),
                                context.t('tku_all'),
                              ],
                              counts: [
                                today.where((t) => !t.terminal).length,
                                null,
                              ],
                              index: _tab,
                              onSelect: _select,
                            ),
                          ),
                        ),
                        // A plain icon beside the tabs, as in the design.
                        LnTappable(
                          semanticLabel: context.t('tk_searchPh'),
                          onTap: () => setState(() {
                            _searching = !_searching;
                            if (!_searching) {
                              _search.clear();
                              _query = '';
                            }
                          }),
                          child: SizedBox.square(
                            dimension: LnSize.minTouch,
                            child: Icon(
                              _searching ? FIcons.x : FIcons.search,
                              size: 22,
                              color: c.fg,
                            ),
                          ),
                        ),
                      ],
                    ),
                  ),
                  Expanded(
                    child: PageView(
                      controller: _pages,
                      // A sideways swipe here moves between the app's sections (TabSlideStack), so
                      // Today/All change only from their tabs above.
                      physics: const NeverScrollableScrollPhysics(),
                      onPageChanged: (i) => setState(() => _tab = i),
                      children: [list(today), list(every)],
                    ),
                  ),
                ],
              ),
              // «Add a task…» above the floating tab bar, with the shade under it.
              Positioned(
                left: 0,
                right: 0,
                bottom: pageBottomPadding(context) - 8,
                child: Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 12),
                  child: FutureBuilder<VoiceNoteController?>(
                    future: _voiceFuture,
                    builder: (context, snap) => Composer(
                      controller: _add,
                      placeholder: scope == null || target == null
                          ? context.t('tku_addPh')
                          : context.t('tku_addPhTo', [target.name]),
                      enabled: !_adding && target != null,
                      onSend: _create,
                      micLabel: context.t('tku_addVoice'),
                      micButton: snap.data == null
                          ? null
                          : VoiceNoteButton(controller: snap.data!),
                    ),
                  ),
                ),
              ),
            ],
          );
        },
      ),
    );
  }
}
