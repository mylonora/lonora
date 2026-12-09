// Lonora · Tasks UI — one row of the Tasks tab.
//
//   ◌  Title that may wrap                                    14:05
//   │  on two lines
//   │  Working · checking the gold price feed
//   └──▢ thumbnail of what it made (only when the task has an output)
//
// The row's key is a GlobalKey owned by the caller, so the task page can grow out of the row's
// exact rect (see task_page_route.dart).

import 'package:flutter/widgets.dart';

import '../../../design/design.dart';
import '../../../l10n/l10n.dart';
import '../../../state/actions/base.dart';
import '../../../state/app_state.dart';
import '../../chats/chat_text.dart' show listTime;
import '../../conversation/message_widgets.dart' show agentInk;
import '../tasks_data.dart';
import 'task_extras.dart';
import 'task_motion.dart';

/// The colour of the mark on the task's agent's words (PATCHES §8b): its face's colour.
Color? taskInk(BuildContext context, TaskView t) =>
    agentInk(context.select((AppState s) => s.shell.agents[t.agentId]));

/// The coloured state word: «شغّال», «ناطرك», «خلصت»…
String taskStateWord(BuildContext context, TaskView t) =>
    context.t(switch (t.status) {
      'running' => 'tku_running',
      'queued' => 'tku_queued',
      'waiting' => 'tku_waiting',
      'completed' => 'tku_done',
      'failed' => 'tku_failed',
      'cancelled' => 'tku_stopped',
      _ => 'tku_running',
    });

class TaskRow extends StatelessWidget {
  const TaskRow({
    super.key,
    required this.task,
    required this.onTap,
    this.agentName,
  });

  final TaskView task;
  final VoidCallback onTap;
  final String? agentName;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    final tone = taskTone(c, task.status);
    final next = task.nextStep;
    final at = task.lastUpdate ?? task.dueAt;
    final thumb = task.outputs.firstOrNull;
    final p = task.progress;

    return LnTappable(
      onTap: onTap,
      semanticLabel: '${task.title}, ${taskStateWord(context, task)}',
      excludeChildSemantics: true,
      child: Padding(
        padding: const EdgeInsetsDirectional.fromSTEB(20, 12, 20, 12),
        child: IntrinsicHeight(
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              // Ring, then the connector line down to the thumbnail.
              SizedBox(
                width: 22,
                child: Column(
                  children: [
                    const SizedBox(height: 1),
                    TaskStatusRing(status: task.status),
                    if (thumb != null)
                      Expanded(
                        child: Padding(
                          padding: const EdgeInsets.only(top: 6),
                          child: CustomPaint(
                            painter: _ConnectorPainter(
                              c.fill3,
                              rtl:
                                  Directionality.of(context) ==
                                  TextDirection.rtl,
                            ),
                            size: const Size(22, double.infinity),
                          ),
                        ),
                      ),
                  ],
                ),
              ),
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Expanded(
                          child: Text(
                            task.title,
                            maxLines: 2,
                            overflow: TextOverflow.ellipsis,
                            style: ln.text.body.copyWith(
                              color: task.terminal ? c.fgMuted : c.fg,
                            ),
                          ),
                        ),
                        if (at != null) ...[
                          const SizedBox(width: 10),
                          Text(
                            listTime(at, context.l10n.lang),
                            style: ln.text.footnote.copyWith(color: c.fgSubtle),
                          ),
                        ],
                      ],
                    ),
                    const SizedBox(height: 3),
                    Text.rich(
                      TextSpan(
                        children: [
                          TextSpan(
                            text: taskStateWord(context, task),
                            style: ln.text.footnoteStrong.copyWith(color: tone),
                          ),
                          if (p.total > 0 && !task.terminal)
                            TextSpan(text: '  ${p.done}/${p.total}'),
                          // The agent's own words: its voice, its mark (agent_words.dart).
                          if (next != null && !task.terminal) ...[
                            const TextSpan(text: '  '),
                            agentWordsSpan(
                              context,
                              next,
                              ink: taskInk(context, task),
                            ),
                          ],
                          if (agentName != null && task.terminal)
                            TextSpan(text: ' · $agentName'),
                        ],
                      ),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: ln.text.footnote.copyWith(color: c.fgMuted),
                    ),
                    if (thumb != null) ...[
                      const SizedBox(height: 10),
                      _Thumb(output: thumb),
                    ],
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _Thumb extends StatelessWidget {
  const _Thumb({required this.output});
  final TaskOutput output;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    return Container(
      height: 44,
      padding: const EdgeInsetsDirectional.symmetric(horizontal: 10),
      decoration: BoxDecoration(
        color: c.fill3,
        borderRadius: const BorderRadius.all(Radius.circular(12)),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Container(
            width: 26,
            height: 30,
            decoration: BoxDecoration(
              color: c.surface,
              borderRadius: const BorderRadius.all(Radius.circular(5)),
              border: Border.all(color: c.border),
            ),
            alignment: Alignment.center,
            child: Text(
              output.isFile ? (output.kind.toUpperCase()) : '',
              style: ln.text.micro.copyWith(color: c.fgSubtle),
            ),
          ),
          const SizedBox(width: 10),
          Flexible(
            child: Text(
              output.title,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: ln.text.footnote.copyWith(color: c.fg),
            ),
          ),
        ],
      ),
    );
  }
}

/// A thin line from under the ring that bends toward the thumbnail (the text side, which is
/// the left in RTL).
class _ConnectorPainter extends CustomPainter {
  _ConnectorPainter(this.color, {required this.rtl});
  final Color color;
  final bool rtl;

  @override
  void paint(Canvas canvas, Size size) {
    final x = size.width / 2;
    final bottom = size.height - 22;
    if (bottom <= 0) return;
    final sign = rtl ? -1.0 : 1.0;
    final p = Path()
      ..moveTo(x, 0)
      ..lineTo(x, bottom)
      ..quadraticBezierTo(x, bottom + 12, x + sign * 12, bottom + 12)
      ..lineTo(x + sign * 14, bottom + 12);
    canvas.drawPath(
      p,
      Paint()
        ..color = color
        ..style = PaintingStyle.stroke
        ..strokeWidth = 1.5
        ..strokeCap = StrokeCap.round,
    );
  }

  @override
  bool shouldRepaint(_ConnectorPainter old) =>
      old.color != color || old.rtl != rtl;
}
