// Lonora · Tasks UI — what the task snapshot already carries but TaskView drops.
//
// The server's task snapshot (packages/db/src/lonora_db/tasks.py `snapshot()`) sends
// `steps[]`, `phase`, `waiting_reason`, `runs[]`, `failure`, `last_checkpoint_at` and
// `plan_revision`. TaskView keeps them only in `raw`; these getters read them from there so
// tasks_data.dart stays untouched.
//
// SERVER GAPS (not invented here, see CLAUDE_CODE_PROMPT.md):
//   • no `updated_at` / `created_at` on a task → [TaskExtras.lastUpdate] falls back to the
//     newest run's `updated_at`, then `last_checkpoint_at`;
//   • outputs → [TaskExtras.outputs] reads `outputs` (or `artifacts`); a board ticket's
//     snapshot (`GET /board/tickets/{ref}`) sends them, the board list does not;
//   • timeline → [TaskExtras.timeline] reads the snapshot's `timeline`, else builds one from
//     runs + waiting + failure.

import '../../../core/json.dart';
import '../tasks_data.dart';

/// One step of the task's plan.
class TaskStep {
  const TaskStep({required this.id, required this.title, required this.state});

  factory TaskStep.fromJson(Json j) => TaskStep(
    id: asString(j['id']) ?? '',
    title: asString(j['title']) ?? '',
    state: asString(j['state']) ?? 'pending',
  );

  final String id;
  final String title;

  /// pending · running · completed · skipped · failed
  final String state;

  bool get done => state == 'completed' || state == 'skipped';
  bool get running => state == 'running';
  bool get failed => state == 'failed';
}

/// One run of the task's agent.
class TaskRun {
  const TaskRun({
    required this.id,
    required this.status,
    this.errorCode,
    this.updatedAt,
  });

  factory TaskRun.fromJson(Json j) => TaskRun(
    id: asString(j['id']) ?? '',
    status: asString(j['status']) ?? '',
    errorCode: asString(j['error_code']),
    updatedAt: asDate(j['updated_at']),
  );

  final String id;
  final String status;
  final String? errorCode;
  final DateTime? updatedAt;
}

/// Something the task made (a report, a chart, a file), from the snapshot's
/// `outputs` (or `artifacts`).
class TaskOutput {
  const TaskOutput({
    required this.id,
    required this.title,
    required this.kind,
    this.preview = '',
    this.updatedAt,
    this.messageId,
  });

  factory TaskOutput.fromJson(Json j) => TaskOutput(
    id: asString(j['id']) ?? '',
    title: asString(j['title']) ?? asString(j['name']) ?? '',
    kind: asString(j['kind']) ?? asString(j['type']) ?? 'page',
    preview: asString(j['preview']) ?? asString(j['summary']) ?? '',
    updatedAt: asDate(j['updated_at']),
    messageId: asString(j['message_id']),
  );

  final String id;
  final String title;

  /// page · file · chart (anything else draws as a page)
  final String kind;
  final String preview;
  final DateTime? updatedAt;

  /// The message that carries it, so a tap can land on it in the work thread.
  final String? messageId;

  bool get isFile => kind == 'file';
}

/// A line of the details sheet's «what was decided» timeline.
class TaskEvent {
  const TaskEvent({required this.at, required this.key, this.detail});
  final DateTime? at;

  /// A tasks_ui_strings key.
  final String key;
  final String? detail;
}

/// The server timeline's kinds (`ticket_story`) as tasks_ui_strings keys.
const _eventKeys = {
  'comment': 'tku_evComment',
  'run_started': 'tku_evRunStarted',
  'run_done': 'tku_evRunDone',
  'run_failed': 'tku_evRunFailed',
  'run_stopped': 'tku_evRunStopped',
  'retry': 'tku_evRetry',
  'approval_asked': 'tku_evApprovalAsked',
  'approval_approved': 'tku_evApproved',
  'approval_denied': 'tku_evDenied',
};

extension TaskExtras on TaskView {
  List<TaskStep> get steps =>
      asJsonList(raw['steps']).map(TaskStep.fromJson).toList();

  List<TaskRun> get runs =>
      asJsonList(raw['runs']).map(TaskRun.fromJson).toList();

  String? get phase => asString(raw['phase']);
  String? get waitingReason => asString(raw['waiting_reason']);
  String? get failureText {
    final f = raw['failure'];
    if (f is String) return f;
    if (f is Map) return asString(f['message']) ?? asString(f['code']);
    return null;
  }

  DateTime? get lastCheckpointAt => asDate(raw['last_checkpoint_at']);

  /// The newest thing that happened to the task: its `updated_at`, or a newer run or checkpoint.
  DateTime? get lastUpdate {
    DateTime? best = asDate(raw['updated_at']);
    for (final r in runs) {
      final at = r.updatedAt;
      if (at != null && (best == null || at.isAfter(best))) best = at;
    }
    final cp = lastCheckpointAt;
    if (cp != null && (best == null || cp.isAfter(best))) best = cp;
    return best;
  }

  /// The step running now, else the first one not done.
  TaskStep? get currentStep {
    final all = steps;
    return all.where((s) => s.running).firstOrNull ??
        all.where((s) => !s.done).firstOrNull;
  }

  /// «الخطوة الجاية» under the title: the waiting reason wins, then the current step.
  String? get nextStep => waitingReason ?? currentStep?.title;

  ({int done, int total}) get progress {
    final all = steps;
    return (done: all.where((s) => s.done).length, total: all.length);
  }

  List<TaskOutput> get outputs => [
    ...asJsonList(raw['outputs']).map(TaskOutput.fromJson),
    ...asJsonList(raw['artifacts']).map(TaskOutput.fromJson),
  ];

  /// The server's timeline (newest first) when the snapshot carries one, else built from
  /// what the snapshot has.
  List<TaskEvent> get timeline {
    final sent = raw['timeline'];
    if (sent is List) {
      return [
        for (final e in asJsonList(sent))
          if (_eventKeys[asString(e['kind'])] case final key?)
            TaskEvent(
              at: asDate(e['at']),
              key: key,
              detail: asString(e['detail']),
            ),
      ];
    }
    final out = <TaskEvent>[];
    for (final r in runs) {
      out.add(
        TaskEvent(
          at: r.updatedAt,
          key: switch (r.status) {
            'completed' || 'succeeded' => 'tku_evRunDone',
            'failed' || 'error' => 'tku_evRunFailed',
            'cancelled' => 'tku_evRunStopped',
            _ => 'tku_evRunStarted',
          },
          detail: r.errorCode,
        ),
      );
    }
    final w = waitingReason;
    if (w != null) {
      out.add(TaskEvent(at: lastUpdate, key: 'tku_evWaiting', detail: w));
    }
    final f = failureText;
    if (f != null) {
      out.add(TaskEvent(at: lastUpdate, key: 'tku_evFailed', detail: f));
    }
    out.sort((a, b) {
      final x = a.at, y = b.at;
      if (x == null || y == null) return 0;
      return y.compareTo(x);
    });
    return out;
  }

  /// «اليوم»: still open, or touched since midnight.
  bool isToday(DateTime now) {
    if (!terminal) return true;
    final at = lastUpdate;
    if (at == null) return false;
    final l = at.toLocal();
    return l.year == now.year && l.month == now.month && l.day == now.day;
  }
}
