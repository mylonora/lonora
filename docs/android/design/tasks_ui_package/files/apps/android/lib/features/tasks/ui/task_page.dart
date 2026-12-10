// Lonora · Tasks UI — the task's own page.
//
//   ‹   Track gold until it crosses 2,400  ⌄          ⋮
//       ◌ Working 2/4 · checking the price feed
//   ─────────────────────────────────────────────────
//   [ results: pinned first ]
//   [ the task's work conversation ]
//   ─────────────── its own reply box ───────────────
//
// Opened with openTaskPage() so it grows out of the strip/row and predictive back collapses it
// into the same place. The title (and ⋮) open the details sheet. ~480 ms of bubble skeleton
// plays while the work conversation loads.

import 'dart:async';

import 'package:async_redux/async_redux.dart';
import 'package:flutter/material.dart' show Scaffold;
import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;
import 'package:go_router/go_router.dart';

import '../../../app/routes.dart';
import '../../../core/models/models.dart' show Message;
import '../../../design/components/agent_words.dart';
import '../../../design/design.dart';
import '../../../l10n/l10n.dart';
import '../../../state/actions/base.dart';
import '../../../state/actions/thread_actions.dart' show LoadThreadAction;
import '../../../state/app_state.dart';
import '../../agents/profile/agent_page.dart' show pageBottomPadding;
import '../../conversation/conversation_composer.dart';
import '../../conversation/message_widgets.dart' show MessageTile;
import '../tasks_data.dart';
import 'task_details_sheet.dart';
import 'task_extras.dart';
import 'task_motion.dart';
import 'task_results.dart';
import 'task_row.dart' show taskStateWord;
import 'task_skeleton.dart';
import '../tasks_strings.dart';
import 'tasks_cache.dart';
import 'tasks_ui_strings.dart';

class TaskPage extends StatefulWidget {
  const TaskPage({super.key, required this.taskId, this.initial});

  final String taskId;

  /// What the strip/row already knows, so the header draws on the first frame.
  final TaskView? initial;

  @override
  State<TaskPage> createState() => _TaskPageState();
}

class _TaskPageState extends State<TaskPage> {
  TaskView? _task;
  bool _fresh = false;

  @override
  void initState() {
    super.initState();
    registerTasksStrings();
    registerTasksUiStrings();
    _task = widget.initial ?? TasksCache.instance.byId(widget.taskId);
    unawaited(_reload());
  }

  Future<void> _reload() async {
    try {
      final t = await fetchTask(widget.taskId);
      TasksCache.instance.put(t);
      if (!mounted) return;
      setState(() {
        _task = t;
        _fresh = true;
      });
      final thread = t.workThreadId ?? t.thread;
      if (thread != null) context.dispatch(LoadThreadAction(thread));
    } on Object {
      if (mounted) setState(() => _fresh = true);
    }
  }

  Future<void> _details() async {
    final t = _task;
    if (t == null) return;
    final changed = await showTaskDetails(context, t, onRefresh: _reload);
    if (changed != null && mounted) setState(() => _task = changed);
  }

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    final t = _task;
    final thread = t?.workThreadId ?? t?.thread;
    final messages = context.select(
      (AppState s) => thread == null
          ? const <Message>[]
          : s.threads[thread]?.messages ?? const <Message>[],
    );
    final loaded = context.select(
      (AppState s) => thread != null && (s.threads[thread]?.loaded ?? false),
    );

    return Scaffold(
      backgroundColor: c.bg,
      resizeToAvoidBottomInset: true,
      body: Stack(
        children: [
          Column(
            children: [
              ScreenHeader(
                leading: CircleIconButton(
                  // Lucide chevrons mirror themselves in RTL.
                  icon: const Icon(FIcons.chevronLeft),
                  semanticLabel: context.t('back'),
                  onTap: () => Navigator.of(context).maybePop(),
                ),
                center: t == null ? null : _Title(task: t, onTap: _details),
                trailing: CircleIconButton(
                  icon: const Icon(FIcons.ellipsisVertical),
                  semanticLabel: context.t('tku_details'),
                  onTap: _details,
                ),
              ),
              Expanded(
                child: SkeletonSwitch(
                  ready: _fresh && (thread == null || loaded),
                  skeleton: BubblesSkeleton(label: context.t('tku_loading')),
                  child: _Body(
                    task: t,
                    thread: thread,
                    messages: messages,
                  ),
                ),
              ),
            ],
          ),
          // The reply box with its shade running from its top edge to the screen's bottom.
          if (thread != null && t != null && !t.terminal)
            Positioned(
              left: 0,
              right: 0,
              bottom: 0,
              child: Stack(
                children: [
                  const Positioned.fill(child: _ComposerShade()),
                  ConversationComposer(threadId: thread),
                ],
              ),
            ),
        ],
      ),
    );
  }
}

class _Title extends StatelessWidget {
  const _Title({required this.task, required this.onTap});
  final TaskView task;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    final next = task.nextStep;
    return LnTappable(
      onTap: onTap,
      semanticHint: context.t('tku_details'),
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 56),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Flexible(
                  child: Text(
                    task.title,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: ln.text.title.copyWith(color: c.fg),
                  ),
                ),
                const SizedBox(width: 2),
                Icon(FIcons.chevronDown, size: 16, color: c.fgSubtle),
              ],
            ),
            Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                TaskStatusRing(status: task.status, size: 12),
                const SizedBox(width: 6),
                Flexible(
                  child: Text.rich(
                    TextSpan(
                      children: [
                        TextSpan(
                          text: taskStateWord(context, task),
                          style: TextStyle(color: taskTone(c, task.status)),
                        ),
                        // The agent's own words: its voice, its mark (agent_words.dart).
                        if (next != null && !task.terminal) ...[
                          const TextSpan(text: '  '),
                          agentWordsSpan(context, next, height: 10),
                        ],
                      ],
                    ),
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: ln.text.small,
                  ),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _Body extends StatelessWidget {
  const _Body({
    required this.task,
    required this.thread,
    required this.messages,
  });

  final TaskView? task;
  final String? thread;
  final List<Message> messages;

  @override
  Widget build(BuildContext context) {
    final t = task;
    final ln = context.ln;
    return ValueListenableBuilder(
      // Re-sort when a pin changes.
      valueListenable: TaskPins.instance,
      builder: (context, _, _) {
        final outputs = t == null
            ? const <TaskOutput>[]
            : sortOutputs(t.id, t.outputs);
        return ListView(
        padding: EdgeInsets.fromLTRB(
          0,
          8,
          0,
          pageBottomPadding(context) + 96,
        ),
        children: [
          if (outputs.isNotEmpty) ...[
            Padding(
              padding: const EdgeInsetsDirectional.fromSTEB(20, 4, 20, 8),
              child: Text(
                context.t('tku_made'),
                style: ln.text.footnoteStrong.copyWith(
                  color: ln.colors.fgSubtle,
                ),
              ),
            ),
            for (final o in outputs)
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 0, 16, 10),
                child: TaskResultCard(
                  taskId: t!.id,
                  output: o,
                  // Lands on the work conversation; with `message_id` on the output (server
                  // gap) pass `around:` so the conversation scrolls to it.
                  onOpen: () {
                    final th = thread;
                    if (th == null) return;
                    final router = GoRouter.of(context);
                    Navigator.of(context).pop();
                    router.go(Routes.thread(th));
                  },
                ),
              ),
            const SizedBox(height: 8),
          ],
          if (thread != null)
            for (final m in messages)
              MessageTile(key: ValueKey(m.id), message: m, threadId: thread!),
        ],
        );
      },
    );
  }
}

/// bg at 0 % on the composer's top edge → bg at 100 % at the bottom of the screen.
class _ComposerShade extends StatelessWidget {
  const _ComposerShade();

  @override
  Widget build(BuildContext context) {
    final bg = context.ln.colors.bg;
    return IgnorePointer(
      child: DecoratedBox(
        decoration: BoxDecoration(
          gradient: LinearGradient(
            begin: Alignment.topCenter,
            end: Alignment.bottomCenter,
            colors: [bg.withValues(alpha: 0), bg.withValues(alpha: 0.92), bg],
            stops: const [0, 0.45, 1],
          ),
        ),
      ),
    );
  }
}
