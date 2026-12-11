// Every request the app makes, answered from the demo world without a network. A request the
// demo does not know fails loudly in debug (an assert and a log line naming it) and answers an
// empty shape in the release web build, so the screen still draws.
import 'dart:async';

import 'package:dio/dio.dart' show CancelToken;
import 'package:flutter/foundation.dart';

import '../core/api/api_client.dart';
import '../core/api/api_error.dart';
import '../core/json.dart';
import 'demo_agents.dart';
import 'demo_feed.dart';
import 'demo_png.dart';
import 'demo_world.dart';

typedef _Handler = Object? Function(
  List<String> args,
  Json body,
  Map<String, Object?> query,
);

class DemoApi extends ApiClient {
  DemoApi(this.world, this.feed) : super(userAgent: 'Lonora-Demo') {
    agents = DemoAgents(world, feed);
    _routes = _buildRoutes();
  }

  final DemoWorld world;
  final DemoFeed feed;
  late final DemoAgents agents;
  late final List<(String, RegExp, _Handler)> _routes;

  /// Requests the demo had no answer for (`METHOD path`), for the test that guards it.
  final List<String> unknown = [];

  Future<dynamic> _answer(
    String method,
    String path, {
    Object? body,
    Map<String, Object?>? query,
  }) async {
    // A short wait, as a quick network answers.
    await Future<void>.delayed(const Duration(milliseconds: 90));
    final at = path.indexOf('?');
    final plain = at < 0 ? path : path.substring(0, at);
    final q = <String, Object?>{
      if (at >= 0) ...Uri.splitQueryString(path.substring(at + 1)),
      ...?query,
    };
    for (final (m, pattern, handler) in _routes) {
      if (m != method) continue;
      final match = pattern.firstMatch(plain);
      if (match == null) continue;
      final args = [
        for (var i = 1; i <= match.groupCount; i++)
          Uri.decodeComponent(match.group(i)!),
      ];
      final out = handler(args, asJson(body), q);
      if (out is ApiError) throw out;
      return out;
    }
    unknown.add('$method $plain');
    debugPrint('DemoApi: no answer for $method $plain');
    assert(false, 'DemoApi: no answer for $method $plain');
    return const <String, Object?>{};
  }

  @override
  Future<dynamic> sendRequest(
    String method,
    String path, {
    Map<String, Object?>? query,
    Object? body,
    Duration? timeout,
    Map<String, String> headers = const {},
  }) => _answer(method, path, body: body, query: query);

  @override
  Future<dynamic> probe(
    String server,
    String path, {
    Object? body,
    String method = 'GET',
  }) => _answer(method, path, body: body);

  @override
  Future<Uint8List> bytes(
    String path, {
    Map<String, Object?>? query,
    void Function(int, int)? onProgress,
  }) async {
    await _answer('GET', path, query: query);
    return chartPng(seed: path.hashCode % 7);
  }

  @override
  Future<Uint8List> postBytes(String path, Object body) async {
    await _answer('POST', path, body: body);
    return Uint8List(0);
  }

  @override
  Future<({String? body, String? etag})> revalidate(
    String path,
    String? etag,
  ) async => (body: asStr(await _answer('GET', path)), etag: 'demo');

  @override
  Stream<Object?> postLines(
    String path,
    Object body, {
    CancelToken? cancel,
  }) async* {
    final out = await _answer('POST', path, body: body);
    for (final line in asJsonList(out)) {
      yield line;
    }
  }

  @override
  Future<dynamic> upload(
    String path, {
    required String filePath,
    required String fileName,
    String? mimeType,
    Map<String, String> fields = const {},
    void Function(int sent, int total)? onProgress,
    CancelToken? cancelToken,
  }) async {
    onProgress?.call(1, 1);
    return _answer(
      'POST',
      path,
      body: {...fields, 'name': fileName, 'media_type': mimeType},
    );
  }

  @override
  Future<void> downloadTo(
    String path,
    String savePath, {
    Map<String, Object?>? query,
    void Function(int, int)? onProgress,
  }) async {
    throw ApiError(status: 400, code: 'request_failed');
  }

  List<(String, RegExp, _Handler)> _buildRoutes() {
    final w = world;
    DemoThread thread(String id) =>
        w.threads[id] ?? (throw ApiError(status: 404, code: 'not_found'));
    Json agent(String id) =>
        w.agent(id) ?? (throw ApiError(status: 404, code: 'not_found'));
    final routes = <String, _Handler>{
      // Session and shell.
      'GET /auth/session': (_, _, _) => {
        'owner': {'id': ownerId, 'email': ownerEmail},
      },
      'POST /auth/logout': (_, _, _) => const <String, Object?>{},
      'GET /agents': (_, _, _) => w.agents,
      'GET /agents/([^/]+)/state': (a, _, _) => {
        'state': agent(a[0])['paused'] == true
            ? 'paused'
            : w.runs.any(
                (r) => r['agent_id'] == a[0] && r['status'] == 'running',
              )
            ? 'working'
            : 'idle',
      },
      'PATCH /agents/([^/]+)': (a, body, _) {
        final row = agent(a[0]);
        if (body['notifications_enabled'] case final bool enabled) {
          row['notifications_enabled'] = enabled;
          feed.change('inbox');
        }
        return row;
      },
      'GET /routines': (_, _, _) => const [],
      'GET /groups': (_, _, _) => w.groups,
      'GET /threads/inbox': (_, _, _) => [
        for (final t in w.threads.values) ?t.inbox,
      ],
      'GET /chat-lists': (_, _, _) => w.chatLists,
      'GET /capabilities': (_, _, _) => {'integrations': []},
      'POST /chat-lists': (_, body, _) {
        final list = <String, Object?>{
          'id': 'cl-${w.chatLists.length}',
          'name': body['name'],
          'position': w.chatLists.length,
          'thread_ids': <String>[],
        };
        w.chatLists.add(list);
        feed.change('inbox');
        return list;
      },
      'PUT /chat-lists/sections/([^/]+)': (a, body, _) {
        final id = thread(a[0]).id;
        for (final list in w.chatLists) {
          final ids = asStringList(list['thread_ids'])..remove(id);
          if (list['id'] == body['list_id']) ids.add(id);
          list['thread_ids'] = ids;
        }
        feed.change('inbox');
        return w.chatLists;
      },
      'GET /threads/settings': (_, _, _) => {'keep_archived': true},
      'GET /runs': (_, _, q) => [
        for (final r in w.runs)
          if (q['thread_id'] == null || r['thread_id'] == q['thread_id']) r,
      ],

      // A conversation.
      'GET /threads/([^/]+)': (a, _, _) => {'thread': thread(a[0]).json},
      'GET /threads/([^/]+)/messages': (a, _, q) => _page(thread(a[0]), q),
      'GET /threads/([^/]+)/collaboration': (_, _, _) => null,
      'POST /threads/([^/]+)/messages': (a, body, _) =>
          agents.ownerWrote(thread(a[0]), body),
      'POST /threads/([^/]+)/read': (a, body, _) {
        final t = thread(a[0]);
        final seq = asInt(body['seq']) ?? t.nextSeq - 1;
        if (seq > t.lastReadSeq) t.lastReadSeq = seq;
        t.markedUnread = false;
        return t.prefs;
      },
      'POST /threads/read-all': (_, _, _) => [
        for (final t in w.threads.values)
          if (t.inbox?['unread_count'] != 0 || t.markedUnread)
            (t
                  ..lastReadSeq = t.nextSeq - 1
                  ..markedUnread = false)
                .prefs,
      ],
      'POST /threads/([^/]+)/clear': (a, _, _) {
        final t = thread(a[0]);
        t.hiddenBeforeSeq = t.nextSeq - 1;
        t.lastReadSeq = t.hiddenBeforeSeq;
        t.markedUnread = false;
        feed.change('inbox');
        return t.prefs;
      },
      'POST /threads/prefs': (_, body, _) => [
        for (final id in asStringList(body['thread_ids']))
          if (w.threads[id] case final t?) _prefs(t, body).prefs,
      ],
      'POST /threads/([^/]+)/answer': (a, body, _) =>
          agents.ownerAnswered(thread(a[0]), body),
      'POST /threads/([^/]+)/snooze': (a, body, _) {
        thread(a[0]).snoozedUntil = asString(body['until']);
        feed.change('inbox');
        return {'ok': true};
      },
      'POST /threads/([^/]+)/stop': (a, _, _) => agents.stop(thread(a[0])),
      'POST /agents/([^/]+)/conversation': (a, _, _) => w.threads.values
          .firstWhere((t) => t.agentId == a[0] && t.groupId == null)
          .json,
      'GET /artifacts': (_, _, q) => [
        for (final f in w.artifacts)
          if (q['thread_id'] == null || f['thread_id'] == q['thread_id']) f,
      ],
      'GET /artifacts/([^/]+)': (a, _, _) =>
          w.artifacts.firstWhere((f) => f['id'] == a[0]),
      'GET /artifacts/([^/]+)/file': (_, _, _) => null,
    };
    return [
      for (final e in routes.entries)
        (
          e.key.substring(0, e.key.indexOf(' ')),
          RegExp('^${e.key.substring(e.key.indexOf(' ') + 1)}\$'),
          e.value,
        ),
    ];
  }

  static DemoThread _prefs(DemoThread t, Json change) {
    if (change['pinned'] case final bool v) t.pinnedOrder = v ? 0 : null;
    if (change['muted'] case final bool v) t.muted = v;
    if (change['archived'] case final bool v) t.archived = v;
    if (change['favourite'] case final bool v) t.favourite = v;
    if (change['marked_unread'] case final bool v) t.markedUnread = v;
    return t;
  }

  /// A page of [t]'s messages: the newest, those before `before`, or those around `around`.
  static Json _page(DemoThread t, Map<String, Object?> q) {
    final limit = asInt(q['limit']) ?? 40;
    final before = asInt(q['before']);
    final around = asInt(q['around']);
    var list = t.messages
        .where((m) => asInt(m['seq'])! > t.hiddenBeforeSeq)
        .toList();
    if (before != null) {
      list = list.where((m) => asInt(m['seq'])! < before).toList();
    }
    if (around != null) {
      final i = list.indexWhere((m) => asInt(m['seq'])! >= around);
      final end = i < 0 ? list.length : (i + limit ~/ 2).clamp(0, list.length);
      list = list.sublist(0, end);
    }
    final page = list.length > limit ? list.sublist(list.length - limit) : list;
    return {
      'messages': page,
      'older_seq': page.length < list.length ? page.first['seq'] : null,
    };
  }
}
