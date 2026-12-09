// The owner's event feed without a server: the app's own EventStream reads protocol 2 frames
// (ready, event, change, ping) from a socket this file writes in memory.
import 'dart:async';
import 'dart:convert';
import 'dart:io' show WebSocket;

import '../core/json.dart';

class DemoFeed {
  int _cursor = 0;
  final Set<_DemoSocket> _open = {};

  /// Hands the app a socket ([SocketConnect]).
  Future<WebSocket> connect(String url) async => _DemoSocket(this);

  /// One durable event, as the server's `{type: event, event: <envelope>}`.
  void event(
    String kind, {
    String? threadId,
    String? agentId,
    String? runId,
    Json payload = const {},
  }) => _send({
    'type': 'event',
    'event': {
      'cursor': ++_cursor,
      'kind': kind,
      'thread_id': threadId,
      'agent_id': agentId,
      'run_id': runId,
      'payload': payload,
      'created_at': DateTime.now().toUtc().toIso8601String(),
    },
  });

  /// A content-free signal: the screens showing [kind] read it again.
  void change(String kind) => _send({'type': 'change', 'change': kind});

  void _send(Json frame) {
    for (final socket in [..._open]) {
      socket._frame(frame);
    }
  }
}

class _DemoSocket extends Stream<dynamic> implements WebSocket {
  _DemoSocket(this._feed);

  final DemoFeed _feed;
  final StreamController<dynamic> _frames = StreamController();
  Timer? _ping;
  int? _closeCode;

  @override
  StreamSubscription<dynamic> listen(
    void Function(dynamic event)? onData, {
    Function? onError,
    void Function()? onDone,
    bool? cancelOnError,
  }) => _frames.stream.listen(
    onData,
    onError: onError,
    onDone: onDone,
    cancelOnError: cancelOnError,
  );

  /// The app's hello: answered with `ready` at the feed's cursor, then a ping every 15 s as
  /// the server sends (the app replaces a socket that stays silent for 45 s).
  @override
  void add(dynamic data) {
    if (_frames.isClosed || _feed._open.contains(this)) return;
    _feed._open.add(this);
    _frame({'type': 'ready', 'cursor': _feed._cursor, 'protocol': 2});
    _ping = Timer.periodic(
      const Duration(seconds: 15),
      (_) => _frame({'type': 'ping'}),
    );
  }

  void _frame(Json frame) {
    if (!_frames.isClosed) _frames.add(jsonEncode(frame));
  }

  @override
  Future<void> close([int? code, String? reason]) async {
    _closeCode ??= code;
    _ping?.cancel();
    _feed._open.remove(this);
    if (!_frames.isClosed) await _frames.close();
  }

  @override
  int? get closeCode => _closeCode;
  @override
  String? get closeReason => null;
  @override
  String get extensions => '';
  @override
  String? get protocol => null;
  @override
  int get readyState => _frames.isClosed ? WebSocket.closed : WebSocket.open;
  @override
  Duration? pingInterval;
  @override
  void addError(Object error, [StackTrace? stackTrace]) {}
  @override
  Future<void> addStream(Stream<dynamic> stream) => stream.forEach(add);
  @override
  void addUtf8Text(List<int> bytes) => add(utf8.decode(bytes));
  @override
  Future<void> get done => _frames.done;
}
