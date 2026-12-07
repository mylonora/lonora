// Lonora's Task system (lonora-api-contract §10; apps/web/src/shell/domain/TasksPages.tsx and
// api.ts `TaskView`): the owner's latest tasks, their controls and their creation.
import 'package:flutter/foundation.dart';

import '../../app/services.dart';
import '../../core/api/api_client.dart' show eventsProtocol;
import '../../core/json.dart';

String _enc(String value) => Uri.encodeComponent(value);

/// A task as `GET /tasks` projects it (the ticket's task state plus run facts).
@immutable
class TaskView {
  const TaskView({
    required this.id,
    required this.agentId,
    required this.title,
    required this.status,
    required this.version,
    this.description = '',
    this.originThreadId,
    this.originRunId,
    this.workThreadId,
    this.dueAt,
    this.completionCriteria = '',
    this.controlRequested,
    this.canPause = false,
    this.canResume = false,
    this.canCancel = false,
    this.raw = const {},
  });

  factory TaskView.fromJson(Json j) => TaskView(
    id: asStr(j['id']),
    agentId: asStr(j['agent_id']),
    title: asStr(j['title']),
    status: asStr(j['status'], 'queued'),
    version: asInt(j['version']) ?? 1,
    description: asStr(j['description']),
    originThreadId: asString(j['origin_thread_id']),
    workThreadId: asString(j['work_thread_id']),
    dueAt: asDate(j['due_at']),
    completionCriteria: asStr(j['completion_criteria']),
    controlRequested: asString(j['control_requested']),
    canPause: asBool(j['can_pause']),
    canResume: asBool(j['can_resume']),
    canCancel: asBool(j['can_cancel']),
    raw: j,
  );

  /// A board ticket (v2, `GET /board/tickets`) in the same shape: its ref is the id the
  /// routes take, and the board's statuses map onto the task words.
  factory TaskView.fromTicket(Json j) {
    final status = switch (asStr(j['status'])) {
      'doing' => 'running',
      'review' || 'blocked' => 'waiting',
      'done' => 'completed',
      'closed' => 'cancelled',
      _ => 'queued',
    };
    return TaskView(
      id: asStr(j['ref']),
      agentId: asStr(j['agent_id']),
      title: asStr(j['title']),
      status: status,
      version: asInt(j['version']) ?? 1,
      description: asStr(j['description']),
      originThreadId: asString(j['origin_thread_id']),
      originRunId: asString(j['origin_run_id']),
      canCancel: !_terminal.contains(status),
      raw: j,
    );
  }

  final String id;
  final String agentId;
  final String title;

  /// queued · running · waiting · paused · completed · failed · cancelled.
  final String status;
  final int version;
  final String description;
  final String? originThreadId;

  /// The run whose reply added the task (board tickets): its strip sits under that reply.
  final String? originRunId;
  final String? workThreadId;
  final DateTime? dueAt;
  final String completionCriteria;
  final String? controlRequested;
  final bool canPause;
  final bool canResume;
  final bool canCancel;
  final Json raw;

  static const _terminal = {'completed', 'cancelled', 'failed'};

  /// Completed or cancelled: the «مكتملة» tab.
  bool get done => status == 'completed' || status == 'cancelled';
  bool get terminal => _terminal.contains(status);

  /// The conversation the task reports to.
  String? get thread => originThreadId ?? workThreadId;
}

/// TasksPages.tsx's four task words for the server's statuses (`taskStatus`).
String taskStatusKey(String status) => switch (status) {
  'completed' => 'tk_completed',
  'cancelled' => 'tk_cancelled',
  'paused' => 'tk_paused',
  'failed' || 'waiting' => 'tk_awaitingReview',
  _ => 'tk_inProgress',
};

/// «موعد الإنجاز» is a time of day: today at that time, or tomorrow once it has passed
/// (TasksPages.tsx `dueFromTime`).
DateTime dueFromTime(int hour, int minute, DateTime now) {
  var due = DateTime(now.year, now.month, now.day, hour, minute);
  if (!due.isAfter(now)) due = due.add(const Duration(days: 1));
  return due;
}

const _board = eventsProtocol == 2;

Future<List<TaskView>> fetchTasks() async {
  if (!_board) {
    return asJsonList(await api.get('/tasks')).map(TaskView.fromJson).toList();
  }
  final out = <TaskView>[];
  String? cursor;
  do {
    final page = asJson(
      await api.get(
        '/board/tickets${cursor == null ? '' : '?cursor=${_enc(cursor)}'}',
      ),
    );
    out.addAll(asJsonList(page['tickets']).map(TaskView.fromTicket));
    cursor = asString(page['cursor']);
  } while (cursor != null);
  return out;
}

Future<TaskView> fetchTask(String id) async => _board
    ? TaskView.fromTicket(asJson(await api.get('/board/tickets/${_enc(id)}')))
    : TaskView.fromJson(asJson(await api.get('/tasks/${_enc(id)}')));

Future<TaskView> _changeTicket(String id, Json change) async =>
    TaskView.fromTicket(
      asJson(await api.patch('/board/tickets/${_enc(id)}', change)),
    );

/// `POST /tasks/control {task_id, action: pause|resume|cancel, expected_version}`; on the
/// board only cancel exists, as closing the ticket.
Future<TaskView> controlTask(TaskView task, String action) async {
  if (_board) return _changeTicket(task.id, {'status': 'closed'});
  return TaskView.fromJson(
    asJson(
      await api.post('/tasks/control', {
        'task_id': task.id,
        'action': action,
        'expected_version': task.version,
      }),
    ),
  );
}

/// «تحديد كمكتملة»: the work stops; nothing is approved or executed.
Future<TaskView> completeTask(TaskView task) async {
  if (_board) return _changeTicket(task.id, {'status': 'done'});
  return TaskView.fromJson(
    asJson(
      await api.post('/tasks/${_enc(task.id)}/complete', {
        'expected_version': task.version,
      }),
    ),
  );
}

/// A finished task's record (the web's delete: `DELETE /tickets/{id}`; the board archives it).
Future<void> deleteTask(String id) async {
  if (_board) {
    await _changeTicket(id, {'archived': true});
  } else {
    await api.delete('/tickets/${_enc(id)}');
  }
}

/// A new task for [agentId]: on the board a ticket assigned to it (which wakes it; the board
/// has no due time, so the criteria join the description); before, a task in the agent's own
/// conversation (`POST /agents/{id}/conversation`, then `POST /tasks?agent_id=&thread_id=`).
Future<TaskView> createTask(
  String agentId, {
  required String title,
  required String description,
  required DateTime? dueAt,
  required String criteria,
}) async {
  if (_board) {
    return TaskView.fromTicket(
      asJson(
        await api.post('/board/tickets', {
          'title': title,
          'description': [
            description,
            criteria,
          ].where((part) => part.trim().isNotEmpty).join('\n\n'),
          'agent_id': agentId,
        }),
      ),
    );
  }
  final thread = asJson(
    await api.post('/agents/${_enc(agentId)}/conversation'),
  );
  return TaskView.fromJson(
    asJson(
      await api.post(
        '/tasks?agent_id=${_enc(agentId)}&thread_id=${_enc(asStr(thread['id']))}',
        {
          'title': title,
          'description': description,
          'due_at': dueAt?.toUtc().toIso8601String(),
          'completion_criteria': criteria,
        },
      ),
    ),
  );
}
