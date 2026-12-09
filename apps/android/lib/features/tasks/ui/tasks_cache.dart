// Lonora · Tasks UI — one in-memory list of the owner's tasks, shared by the Tasks tab, its
// badge, and the strips under agent messages.
//
// Kept outside AppState on purpose: it is a read cache of GET /board/tickets, re-read on the
// board's `tickets` signal, on reconnect, on pull to refresh and when a task page closes.

import 'dart:async';

import 'package:flutter/foundation.dart';

import '../../../app/services.dart';
import '../../../core/realtime/lonora_event.dart' show StreamStatus;
import '../../../state/realtime.dart';
import '../tasks_data.dart';

class TasksCache extends ValueNotifier<List<TaskView>> {
  TasksCache._() : super(const []);

  static final TasksCache instance = TasksCache._();

  bool loaded = false;
  Object? error;
  Future<void>? _inFlight;

  StreamSubscription<String>? _changes;
  // Kept for the app's life, like the cache.
  // ignore: unused_field
  StreamSubscription<Object?>? _connection;

  /// Re-reads the list whenever the server says the board changed (v2 `tickets` frames) and
  /// when the stream reconnects (the catch-up).
  void follow() {
    if (_changes != null) return;
    try {
      _changes = realtime.changes.listen((kind) {
        if (kind == 'tickets') unawaited(refresh());
      });
      var connected = appStore.state.connection == StreamStatus.connected;
      _connection = appStore.onChange.listen((s) {
        final now = s.connection == StreamStatus.connected;
        if (now && !connected) unawaited(refresh());
        connected = now;
      });
    } catch (_) {
      // No realtime controller or store (previews and tests).
    }
  }

  Future<void> refresh() =>
      _inFlight ??= _load().whenComplete(() => _inFlight = null);

  Future<void> _load() async {
    try {
      value = await fetchTasks();
      error = null;
    } on Object catch (e) {
      error = e;
      notifyListeners();
    } finally {
      loaded = true;
    }
  }

  /// Replace one task after a control call, a refresh of its page, etc.
  void put(TaskView task) {
    final list = [...value];
    final i = list.indexWhere((t) => t.id == task.id);
    if (i < 0) {
      list.insert(0, task);
    } else {
      list[i] = task;
    }
    value = list;
  }

  void remove(String id) => value = value.where((t) => t.id != id).toList();

  /// The badge on the Tasks tab: tasks being worked on or waiting on the owner.
  int get badgeCount => badgeCountFor(null);

  /// [badgeCount] for one agent's tasks ([agentId] null: everyone's). The tab bar passes the
  /// same scope as the Tasks tab (PATCHES §11b).
  int badgeCountFor(String? agentId) => value
      .where(
        (t) =>
            (agentId == null || t.agentId == agentId) &&
            (t.status == 'running' ||
                t.status == 'queued' ||
                t.status == 'waiting'),
      )
      .length;

  /// Open tasks (anything not completed, cancelled or failed).
  int get openCount => value.where((t) => !t.terminal).length;

  /// Tasks born in this conversation, newest first; [stripAnchors] puts each under the reply
  /// of the run that added it.
  List<TaskView> forThread(String threadId) =>
      value.where((t) => t.originThreadId == threadId).toList();

  TaskView? byId(String id) => value.where((t) => t.id == id).firstOrNull;
}
