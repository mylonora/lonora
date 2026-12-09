// Lonora · Tasks UI — what a task made: result cards (preview · updated time · pin · ›) and a
// file card.
//
// The cards read [TaskExtras.outputs] (the ticket snapshot's `outputs`). Pins live on the
// ticket (`pinned_outputs`, PUT /board/tickets/{ref}/pins).

import 'dart:async';

import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;
import 'package:shared_preferences/shared_preferences.dart';

import '../../../core/json.dart';
import '../../../design/design.dart';
import '../../../l10n/l10n.dart';
import '../../chats/chat_text.dart' show listTime;
import '../tasks_data.dart';
import 'task_extras.dart';
import 'task_motion.dart';
import 'tasks_cache.dart';

/// The owner's pins, `taskId/outputId`, read from the cached tickets.
class TaskPins extends ValueNotifier<Set<String>> {
  TaskPins._() : super(const {}) {
    TasksCache.instance.addListener(_read);
    _read();
  }
  static final TaskPins instance = TaskPins._();

  /// Where this app kept pins on the device before the server had them.
  static const _deviceKey = 'task_pins';
  bool _moving = false;

  static List<String> _of(TaskView task) => [
    ...asStringList(task.raw['pinned_outputs']),
  ];

  void _read() {
    value = {
      for (final task in TasksCache.instance.value)
        for (final id in _of(task)) '${task.id}/$id',
    };
    if (TasksCache.instance.loaded) unawaited(_moveDevicePins());
  }

  bool has(String taskId, String outputId) =>
      value.contains('$taskId/$outputId');

  Future<void> toggle(String taskId, String outputId) async {
    final task = TasksCache.instance.byId(taskId);
    if (task == null) return;
    final pins = _of(task);
    if (!pins.remove(outputId)) pins.add(outputId);
    value = {
      ...value.where((p) => !p.startsWith('$taskId/')),
      for (final id in pins) '$taskId/$id',
    };
    try {
      TasksCache.instance.put(await pinTaskOutputs(taskId, pins));
    } on Object {
      _read();
    }
  }

  /// Moves the device's old pins onto their tickets once; a failure retries at the next start.
  Future<void> _moveDevicePins() async {
    if (_moving) return;
    _moving = true;
    final prefs = await SharedPreferences.getInstance();
    final old = prefs.getStringList(_deviceKey);
    if (old == null) return;
    final byTask = <String, Set<String>>{};
    for (final pin in old) {
      final i = pin.indexOf('/');
      if (i > 0) {
        byTask
            .putIfAbsent(pin.substring(0, i), () => {})
            .add(pin.substring(i + 1));
      }
    }
    try {
      for (final MapEntry(key: id, value: ids) in byTask.entries) {
        final task = TasksCache.instance.byId(id);
        if (task == null) continue;
        TasksCache.instance.put(
          await pinTaskOutputs(id, {..._of(task), ...ids}.toList()),
        );
      }
      await prefs.remove(_deviceKey);
    } on Object {
      return;
    }
  }
}

/// Pinned first, then newest.
List<TaskOutput> sortOutputs(String taskId, List<TaskOutput> list) {
  final pins = TaskPins.instance;
  final out = [...list];
  out.sort((a, b) {
    final pa = pins.has(taskId, a.id), pb = pins.has(taskId, b.id);
    if (pa != pb) return pa ? -1 : 1;
    final x = a.updatedAt, y = b.updatedAt;
    if (x == null || y == null) return 0;
    return y.compareTo(x);
  });
  return out;
}

class TaskResultCard extends StatelessWidget {
  const TaskResultCard({
    super.key,
    required this.taskId,
    required this.output,
    required this.onOpen,
  });

  final String taskId;
  final TaskOutput output;
  final VoidCallback onOpen;

  @override
  Widget build(BuildContext context) {
    if (output.isFile) {
      return TaskFileCard(taskId: taskId, output: output, onOpen: onOpen);
    }
    final ln = context.ln;
    final c = ln.colors;
    return ValueListenableBuilder(
      valueListenable: TaskPins.instance,
      builder: (context, _, _) {
        final pinned = TaskPins.instance.has(taskId, output.id);
        return LnTappable(
          onTap: onOpen,
          child: Container(
            decoration: BoxDecoration(
              color: c.surface,
              borderRadius: const BorderRadius.all(Radius.circular(18)),
              border: Border.all(color: c.border),
            ),
            clipBehavior: Clip.antiAlias,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                // Preview: the first lines of what it made, faded at the bottom.
                if (output.preview.isNotEmpty)
                  Container(
                    height: 96,
                    color: c.fill3,
                    padding: const EdgeInsets.fromLTRB(14, 12, 14, 0),
                    child: ShaderMask(
                      shaderCallback: (r) => LinearGradient(
                        begin: Alignment.topCenter,
                        end: Alignment.bottomCenter,
                        colors: [c.fg, c.fg.withValues(alpha: 0)],
                        stops: const [0.55, 1],
                      ).createShader(r),
                      blendMode: BlendMode.dstIn,
                      child: Text(
                        output.preview,
                        style: ln.text.small.copyWith(color: c.fgMuted),
                      ),
                    ),
                  ),
                Padding(
                  padding: const EdgeInsetsDirectional.fromSTEB(14, 10, 6, 10),
                  child: Row(
                    children: [
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            // The title the agent gave its result: warm ink.
                            Text(
                              output.title,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: ln.text.footnoteStrong.copyWith(
                                color: c.fgWarm,
                              ),
                            ),
                            if (output.updatedAt != null)
                              Text(
                                context.t('tku_updated', const [], {
                                  'time': listTime(
                                    output.updatedAt!,
                                    context.l10n.lang,
                                  ),
                                }),
                                style: ln.text.small.copyWith(
                                  color: c.fgSubtle,
                                ),
                              ),
                          ],
                        ),
                      ),
                      _PinButton(
                        pinned: pinned,
                        onTap: () =>
                            TaskPins.instance.toggle(taskId, output.id),
                      ),
                      Icon(
                        // Lucide chevrons mirror themselves in RTL.
                        FIcons.chevronRight,
                        size: 18,
                        color: c.chevron,
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
        );
      },
    );
  }
}

class TaskFileCard extends StatelessWidget {
  const TaskFileCard({
    super.key,
    required this.taskId,
    required this.output,
    required this.onOpen,
  });

  final String taskId;
  final TaskOutput output;
  final VoidCallback onOpen;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    final ext = output.title.contains('.')
        ? output.title.split('.').last.toUpperCase()
        : output.kind.toUpperCase();
    return ValueListenableBuilder(
      valueListenable: TaskPins.instance,
      builder: (context, _, _) => LnTappable(
        onTap: onOpen,
        child: Container(
          padding: const EdgeInsetsDirectional.fromSTEB(10, 10, 6, 10),
          decoration: BoxDecoration(
            color: c.surface,
            borderRadius: const BorderRadius.all(Radius.circular(16)),
            border: Border.all(color: c.border),
          ),
          child: Row(
            children: [
              Container(
                width: 38,
                height: 46,
                alignment: Alignment.bottomCenter,
                padding: const EdgeInsets.only(bottom: 6),
                decoration: BoxDecoration(
                  color: c.fill3,
                  borderRadius: const BorderRadius.all(Radius.circular(8)),
                ),
                child: Text(
                  ext,
                  style: ln.text.micro.copyWith(color: c.fgMuted),
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      output.title,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: ln.text.footnoteStrong.copyWith(color: c.fg),
                    ),
                    if (output.updatedAt != null)
                      Text(
                        context.t('tku_updated', const [], {
                          'time': listTime(
                            output.updatedAt!,
                            context.l10n.lang,
                          ),
                        }),
                        style: ln.text.small.copyWith(color: c.fgSubtle),
                      ),
                  ],
                ),
              ),
              _PinButton(
                pinned: TaskPins.instance.has(taskId, output.id),
                onTap: () => TaskPins.instance.toggle(taskId, output.id),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _PinButton extends StatelessWidget {
  const _PinButton({required this.pinned, required this.onTap});
  final bool pinned;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final c = context.ln.colors;
    return LnTappable(
      onTap: onTap,
      haptic: true,
      pressScale: LnMotion.popScale,
      selected: pinned,
      semanticLabel: context.t(pinned ? 'tku_unpin' : 'tku_pin'),
      child: SizedBox.square(
        dimension: 40,
        child: Center(
          child: AnimatedSwitcher(
            duration: TaskMotion.menuPop,
            transitionBuilder: (child, a) => ScaleTransition(
              scale: CurvedAnimation(parent: a, curve: LnMotion.popCurve),
              child: child,
            ),
            child: Icon(
              FIcons.pin,
              key: ValueKey(pinned),
              size: 18,
              color: pinned ? c.fg : c.fgSubtle,
            ),
          ),
        ),
      ),
    );
  }
}
