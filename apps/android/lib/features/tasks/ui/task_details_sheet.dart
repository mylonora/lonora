// Lonora · Tasks UI — the details sheet, opened from the task page's title or ⋮.
//
//   Track gold until it crosses 2,400          ↻   ⋮   ✕
//   ◌ Working · 2 of 4 steps
//   ── Steps ───────────────────────────────────────
//   ● Read the price feed            ✓
//   ◌ Compare with yesterday's close …
//   ○ Write the summary
//   ── What happened ───────────────────────────────
//   14:05  Started a run
//   13:40  Waiting for you: confirm the threshold
//
// ⋮ pops a small menu from its corner in 100 ms: Rename · What it made · Stop (Stop asks
// inline, inside the menu, not in a second dialog; Rename edits the title in place).

import 'dart:async';

import 'package:flutter/services.dart' show TextInputAction;
import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;

import '../../../design/design.dart';
import '../../../l10n/l10n.dart';
import '../../chats/chat_text.dart' show listTime;
import '../../settings/settings_common.dart' show showErrorToast;
import '../tasks_data.dart';
import 'task_extras.dart';
import 'task_motion.dart';
import 'task_row.dart' show taskStateWord;
import 'tasks_cache.dart';

/// Returns the task as it stands when the sheet closes (null if nothing changed).
Future<TaskView?> showTaskDetails(
  BuildContext context,
  TaskView task, {
  required Future<void> Function() onRefresh,
}) => showLnSnapSheet<TaskView>(
  // Follows the finger: up to almost full height, down to close (snap_sheet.dart).
  context,
  rest: 0.62,
  builder: (_, scroll) =>
      _DetailsSheet(task: task, onRefresh: onRefresh, scroll: scroll),
);

class _DetailsSheet extends StatefulWidget {
  const _DetailsSheet({
    required this.task,
    required this.onRefresh,
    required this.scroll,
  });
  final TaskView task;
  final Future<void> Function() onRefresh;

  /// The sheet's own controller: the list scrolls once the sheet is at full height.
  final ScrollController scroll;

  @override
  State<_DetailsSheet> createState() => _DetailsSheetState();
}

class _DetailsSheetState extends State<_DetailsSheet>
    with SingleTickerProviderStateMixin {
  late TaskView _task = widget.task;
  bool _changed = false;
  bool _menu = false;
  bool _confirmStop = false;
  bool _busy = false;
  bool _renaming = false;
  final _madeKey = GlobalKey();
  final _title = TextEditingController();

  late final AnimationController _spin = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 700),
  );

  @override
  void dispose() {
    _spin.dispose();
    _title.dispose();
    super.dispose();
  }

  void _close() => Navigator.of(context).pop(_changed ? _task : null);

  Future<void> _refresh() async {
    unawaited(_spin.repeat());
    try {
      await widget.onRefresh();
      final fresh = await fetchTask(_task.id);
      if (mounted) setState(() => (_task = fresh, _changed = true));
    } on Object catch (e) {
      if (mounted) showErrorToast(context, e);
    } finally {
      if (mounted) {
        _spin
          ..stop()
          ..value = 0;
      }
    }
  }

  Future<void> _control(String action, String toastKey) async {
    setState(() => (_busy = true, _menu = false, _confirmStop = false));
    try {
      final next = await controlTask(_task, action);
      TasksCache.instance.put(next);
      if (!mounted) return;
      setState(() => (_task = next, _changed = true));
      LnToast.show(context, context.t(toastKey), kind: LnToastKind.positive);
    } on Object catch (e) {
      if (mounted) showErrorToast(context, e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _startRename() {
    _title.text = _task.title;
    setState(() => (_renaming = true, _menu = false));
  }

  Future<void> _rename() async {
    final title = _title.text.trim();
    if (title.isEmpty || title == _task.title) {
      setState(() => _renaming = false);
      return;
    }
    setState(() => _busy = true);
    try {
      final next = await renameTask(_task, title);
      TasksCache.instance.put(next);
      if (!mounted) return;
      setState(() => (_task = next, _changed = true, _renaming = false));
    } on Object catch (e) {
      if (mounted) showErrorToast(context, e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _showMade() {
    setState(() => _menu = false);
    final ctx = _madeKey.currentContext;
    if (ctx != null) {
      Scrollable.ensureVisible(
        ctx,
        duration: LnMotion.slow,
        curve: LnMotion.emphasized,
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    final t = _task;
    final steps = t.steps;
    final events = t.timeline;
    final outputs = t.outputs;
    final p = t.progress;

    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop) _close();
      },
      child: Stack(
        children: [
          SingleChildScrollView(
            controller: widget.scroll,
            padding: const EdgeInsetsDirectional.fromSTEB(20, 4, 20, 28),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                // Header: title · refresh · ⋮ · ✕
                Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Expanded(
                      child: Padding(
                        padding: const EdgeInsets.only(top: 8),
                        child: _renaming
                            ? LnTextField(
                                controller: _title,
                                autofocus: true,
                                enabled: !_busy,
                                maxLength: 200,
                                textInputAction: TextInputAction.done,
                                onSubmitted: (_) => _rename(),
                              )
                            : Text(
                                t.title,
                                style: ln.text.headline.copyWith(color: c.fg),
                              ),
                      ),
                    ),
                    _HeaderButton(
                      label: context.t('tku_refresh'),
                      onTap: _busy ? null : _refresh,
                      child: RotationTransition(
                        turns: _spin,
                        child: const Icon(FIcons.rotateCw, size: 18),
                      ),
                    ),
                    _HeaderButton(
                      label: context.t('tku_more'),
                      onTap: () => setState(() {
                        _menu = !_menu;
                        _confirmStop = false;
                      }),
                      child: const Icon(FIcons.ellipsisVertical, size: 18),
                    ),
                    _HeaderButton(
                      label: context.t('close'),
                      onTap: _close,
                      child: const Icon(FIcons.x, size: 18),
                    ),
                  ],
                ),
                if (_renaming)
                  Padding(
                    padding: const EdgeInsets.only(top: 10),
                    child: Row(
                      children: [
                        LnTappable(
                          onTap: _busy ? null : _rename,
                          enabled: !_busy,
                          child: Text(
                            context.t('save'),
                            style: ln.text.button.copyWith(color: c.fgStrong),
                          ),
                        ),
                        const SizedBox(width: 18),
                        LnTappable(
                          onTap: () => setState(() => _renaming = false),
                          child: Text(
                            context.t('cancel'),
                            style: ln.text.button.copyWith(color: c.fgMuted),
                          ),
                        ),
                      ],
                    ),
                  ),
                const SizedBox(height: 6),
                Row(
                  children: [
                    TaskStatusRing(status: t.status, size: 14),
                    const SizedBox(width: 8),
                    Text(
                      [
                        taskStateWord(context, t),
                        if (p.total > 0)
                          context.t('tku_stepsOf', const [], {
                            'done': p.done,
                            'total': p.total,
                          }),
                      ].join(' · '),
                      style: ln.text.footnote.copyWith(
                        color: taskTone(c, t.status),
                      ),
                    ),
                  ],
                ),
                if (t.description.isNotEmpty) ...[
                  const SizedBox(height: 12),
                  // The agent's description of its task, in its voice.
                  AgentWords(t.description, style: ln.text.body),
                ],

                if (steps.isNotEmpty) ...[
                  _SectionLabel(context.t('tku_steps')),
                  for (final s in steps) _StepLine(step: s),
                ],

                if (events.isNotEmpty) ...[
                  _SectionLabel(context.t('tku_happened')),
                  for (var i = 0; i < events.length; i++)
                    _EventLine(event: events[i], last: i == events.length - 1),
                ],

                if (outputs.isNotEmpty) ...[
                  KeyedSubtree(
                    key: _madeKey,
                    child: _SectionLabel(context.t('tku_made')),
                  ),
                  for (final o in outputs)
                    Padding(
                      padding: const EdgeInsets.only(bottom: 6),
                      child: Text(
                        '• ${o.title}',
                        style: ln.text.footnote.copyWith(color: c.fg),
                      ),
                    ),
                ],
              ],
            ),
          ),

          // ⋮ menu, popping from its corner.
          PositionedDirectional(
            top: 44,
            end: 52,
            child: IgnorePointer(
              ignoring: !_menu,
              child: AnimatedScale(
                scale: _menu ? 1 : 0.6,
                alignment: AlignmentDirectional.topEnd.resolve(
                  Directionality.of(context),
                ),
                duration: TaskMotion.menuPop,
                curve: LnMotion.emphasized,
                child: AnimatedOpacity(
                  opacity: _menu ? 1 : 0,
                  duration: TaskMotion.menuPop,
                  child: _Menu(
                    task: t,
                    confirmStop: _confirmStop,
                    hasOutputs: outputs.isNotEmpty,
                    onRename: t.terminal ? null : _startRename,
                    onPause: () => _control('pause', 'tk_paused_toast'),
                    onResume: () => _control('resume', 'tk_resumed'),
                    onMade: _showMade,
                    onStop: () => setState(() => _confirmStop = true),
                    onStopYes: () => _control('cancel', 'tk_cancelledToast'),
                    onStopNo: () => setState(() => _confirmStop = false),
                  ),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _HeaderButton extends StatelessWidget {
  const _HeaderButton({
    required this.label,
    required this.onTap,
    required this.child,
  });
  final String label;
  final VoidCallback? onTap;
  final Widget child;

  @override
  Widget build(BuildContext context) => LnTappable(
    onTap: onTap,
    enabled: onTap != null,
    semanticLabel: label,
    child: SizedBox.square(
      dimension: 40,
      child: Center(
        child: IconTheme.merge(
          data: IconThemeData(color: context.ln.colors.fgMuted),
          child: child,
        ),
      ),
    ),
  );
}

class _SectionLabel extends StatelessWidget {
  const _SectionLabel(this.text);
  final String text;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    return Padding(
      padding: const EdgeInsets.only(top: 22, bottom: 10),
      child: Text(
        text,
        style: ln.text.footnoteStrong.copyWith(color: ln.colors.fgSubtle),
      ),
    );
  }
}

class _StepLine extends StatelessWidget {
  const _StepLine({required this.step});
  final TaskStep step;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    final status = switch (step.state) {
      'completed' => 'completed',
      'running' => 'running',
      'failed' => 'failed',
      'skipped' => 'cancelled',
      _ => 'queued',
    };
    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Padding(
            padding: const EdgeInsets.only(top: 2),
            child: TaskStatusRing(status: status, size: 16),
          ),
          const SizedBox(width: 12),
          Expanded(
            // The step as the agent wrote it: warm ink (agent_words.dart); its state is the ring.
            child: Text(
              step.title,
              style: ln.text.body.copyWith(
                color: step.done ? c.fgSubtle : c.fgWarm,
                decoration: step.state == 'skipped'
                    ? TextDecoration.lineThrough
                    : null,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _EventLine extends StatelessWidget {
  const _EventLine({required this.event, required this.last});
  final TaskEvent event;
  final bool last;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    final at = event.at;
    return IntrinsicHeight(
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          SizedBox(
            width: 16,
            child: Column(
              children: [
                const SizedBox(height: 6),
                Container(
                  width: 7,
                  height: 7,
                  decoration: BoxDecoration(
                    color: c.fgSubtle,
                    shape: BoxShape.circle,
                  ),
                ),
                if (!last)
                  Expanded(
                    child: Center(child: Container(width: 1.5, color: c.fill3)),
                  ),
              ],
            ),
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Padding(
              padding: const EdgeInsets.only(bottom: 14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    context.t(event.key),
                    style: ln.text.footnote.copyWith(color: c.fg),
                  ),
                  // What the agent said about it (a failure, why it waits): its words, its mark.
                  if (event.detail != null)
                    Padding(
                      padding: const EdgeInsets.only(top: 3),
                      child: AgentWords(event.detail!, style: ln.text.small),
                    ),
                ],
              ),
            ),
          ),
          if (at != null)
            Text(
              listTime(at, context.l10n.lang),
              style: ln.text.small.copyWith(color: c.fgSubtle),
            ),
        ],
      ),
    );
  }
}

class _Menu extends StatelessWidget {
  const _Menu({
    required this.task,
    required this.confirmStop,
    required this.hasOutputs,
    required this.onRename,
    required this.onPause,
    required this.onResume,
    required this.onMade,
    required this.onStop,
    required this.onStopYes,
    required this.onStopNo,
  });

  final TaskView task;
  final bool confirmStop;
  final bool hasOutputs;
  final VoidCallback? onRename;
  final VoidCallback onPause;
  final VoidCallback onResume;
  final VoidCallback onMade;
  final VoidCallback onStop;
  final VoidCallback onStopYes;
  final VoidCallback onStopNo;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    Widget item(
      IconData icon,
      String key,
      VoidCallback? onTap, {
      bool danger = false,
    }) => LnTappable(
      onTap: onTap,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 11),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(icon, size: 18, color: danger ? c.error : c.fgMuted),
            const SizedBox(width: 12),
            Text(
              context.t(key),
              style: ln.text.body.copyWith(color: danger ? c.error : c.fg),
            ),
          ],
        ),
      ),
    );

    return Container(
      width: 220,
      decoration: BoxDecoration(
        color: c.menuSurface,
        borderRadius: const BorderRadius.all(Radius.circular(16)),
        border: Border.all(color: c.menuBorder),
        boxShadow: context.ln.chromeShadow,
      ),
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: AnimatedSize(
        duration: LnMotion.fast,
        curve: LnMotion.emphasized,
        child: confirmStop
            ? Padding(
                padding: const EdgeInsets.fromLTRB(14, 8, 14, 6),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Text(
                      context.t('tk_cancelQ'),
                      style: ln.text.footnoteStrong.copyWith(color: c.fg),
                    ),
                    const SizedBox(height: 10),
                    Row(
                      children: [
                        LnTappable(
                          onTap: onStopYes,
                          child: Text(
                            context.t('tku_stopYes'),
                            style: ln.text.button.copyWith(color: c.error),
                          ),
                        ),
                        const SizedBox(width: 18),
                        LnTappable(
                          onTap: onStopNo,
                          child: Text(
                            context.t('tk_keep'),
                            style: ln.text.button.copyWith(color: c.fgMuted),
                          ),
                        ),
                      ],
                    ),
                  ],
                ),
              )
            : Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                mainAxisSize: MainAxisSize.min,
                children: [
                  if (onRename != null)
                    item(FIcons.pencil, 'tku_rename', onRename),
                  if (task.canPause) item(FIcons.pause, 'tku_pause', onPause),
                  if (task.canResume) item(FIcons.play, 'tku_resume', onResume),
                  if (hasOutputs) item(FIcons.squareCheck, 'tku_made', onMade),
                  if (task.canCancel)
                    item(FIcons.circleX, 'tku_stop', onStop, danger: true),
                ],
              ),
      ),
    );
  }
}
