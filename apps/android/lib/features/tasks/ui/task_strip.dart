// Lonora · Tasks UI — the strip under an agent's reply that started a task.
//
//   ┌──────────────────────────────────────────────┐
//   │ ◌  Track gold until it crosses 2,400       ›  │
//   │    Working 2/4 · checking the price feed      │
//   └──────────────────────────────────────────────┘
//
// Tapping grows the task page out of the strip (task_page_route.dart). It sits under the
// message bubble, inside the same agent turn, so the one-face-per-message rule is untouched:
// the strip has no avatar of its own.
//
// conversation_screen.dart mounts it under the message [stripAnchors] picks.

import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;

import '../../../core/models/models.dart' show Message;
import '../../../design/design.dart';
import '../tasks_data.dart';
import 'task_extras.dart';
import 'task_motion.dart';
import 'task_page.dart';
import 'task_page_route.dart';
import 'task_row.dart' show taskInk, taskStateWord;
import 'tasks_cache.dart';
import 'tasks_ui_strings.dart';

class TaskStrip extends StatefulWidget {
  const TaskStrip({super.key, required this.task});
  final TaskView task;

  @override
  State<TaskStrip> createState() => _TaskStripState();
}

class _TaskStripState extends State<TaskStrip> {
  final _origin = GlobalKey();

  @override
  void initState() {
    super.initState();
    registerTasksUiStrings();
  }

  Future<void> _open() async {
    await openTaskPage<void>(
      context,
      originKey: _origin,
      page: (_) => TaskPage(taskId: widget.task.id, initial: widget.task),
    );
    await TasksCache.instance.refresh();
  }

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    final t = widget.task;
    final p = t.progress;
    final next = t.nextStep;
    return Padding(
      padding: const EdgeInsetsDirectional.only(top: 8, end: 48),
      child: LnTappable(
        onTap: _open,
        semanticLabel: '${t.title}, ${taskStateWord(context, t)}',
        excludeChildSemantics: true,
        child: Container(
          key: _origin,
          padding: const EdgeInsetsDirectional.fromSTEB(12, 10, 8, 10),
          decoration: BoxDecoration(
            color: c.agentBubble,
            borderRadius: const BorderRadius.all(Radius.circular(16)),
            border: Border.all(color: c.border),
          ),
          child: Row(
            children: [
              TaskStatusRing(status: t.status, size: 20),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Text(
                      t.title,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: ln.text.footnoteStrong.copyWith(
                        color: c.onAgentBubble,
                      ),
                    ),
                    const SizedBox(height: 2),
                    Text.rich(
                      TextSpan(
                        children: [
                          TextSpan(
                            text: taskStateWord(context, t),
                            style: TextStyle(color: taskTone(c, t.status)),
                          ),
                          if (p.total > 0 && !t.terminal)
                            TextSpan(text: ' ${p.done}/${p.total}'),
                          // The agent's own words: its voice, its mark (agent_words.dart).
                          if (next != null && !t.terminal) ...[
                            const TextSpan(text: '  '),
                            agentWordsSpan(
                              context,
                              next,
                              height: 10,
                              ink: taskInk(context, t),
                            ),
                          ],
                        ],
                      ),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: ln.text.small.copyWith(color: c.fgMuted),
                    ),
                  ],
                ),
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
      ),
    );
  }
}

/// Which agent message each of [tasks] sits under: the last reply of the run that added it,
/// or the conversation's last agent reply when that run's reply is not loaded.
Map<String, List<TaskView>> stripAnchors(
  List<TaskView> tasks,
  List<Message> messages,
) {
  final replies = messages.where((m) => m.fromAgent).toList();
  if (tasks.isEmpty || replies.isEmpty) return const {};
  final lastOfRun = <String, String>{
    for (final m in replies)
      if (m.runId != null) m.runId!: m.id,
  };
  final out = <String, List<TaskView>>{};
  for (final t in tasks) {
    final anchor = lastOfRun[t.originRunId] ?? replies.last.id;
    (out[anchor] ??= []).add(t);
  }
  return out;
}
