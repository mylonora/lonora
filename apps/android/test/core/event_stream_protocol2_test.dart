// The event feed against a local socket server: protocol 2 frames (ready, event, change) and
// the token rejection (close 1008).
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/core/realtime/event_stream.dart';
import 'package:lonora/core/realtime/lonora_event.dart';

typedef Handler = void Function(WebSocket socket, Map<String, Object?> hello);

class _Server {
  _Server(this._server, this.hellos);
  final HttpServer _server;
  final List<Map<String, Object?>> hellos;

  Uri get uri => Uri.parse('ws://127.0.0.1:${_server.port}/api/ws/events');

  static Future<_Server> start(Handler handler) async {
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    final hellos = <Map<String, Object?>>[];
    server.listen((request) async {
      final socket = await WebSocketTransformer.upgrade(request);
      var first = true;
      socket.listen((frame) {
        if (!first) return;
        first = false;
        final hello = (jsonDecode(frame as String) as Map)
            .cast<String, Object?>();
        hellos.add(hello);
        handler(socket, hello);
      });
    });
    return _Server(server, hellos);
  }

  Future<void> close() => _server.close(force: true);
}

Future<void> _until(bool Function() done) async {
  for (var i = 0; i < 200 && !done(); i++) {
    await Future<void>.delayed(const Duration(milliseconds: 10));
  }
  expect(done(), isTrue);
}

void main() {
  test(
    'protocol 2: ready, change and event frames; duplicates dropped',
    () async {
      final server = await _Server.start((socket, hello) {
        socket.add(jsonEncode({'type': 'ready', 'cursor': 5, 'protocol': 2}));
        socket.add(jsonEncode({'type': 'change', 'change': 'pages'}));
        final event = {
          'type': 'event',
          'event': {
            'cursor': 6,
            'seq': 3,
            'space_id': 'space-1',
            'thread_id': 'thread-1',
            'kind': 'thread.message.created',
            'payload': {'message_id': 'm-1'},
          },
        };
        socket.add(jsonEncode(event));
        socket.add(jsonEncode(event));
        socket.add(jsonEncode({'type': 'ping'}));
        socket.add(jsonEncode({'type': 'alert', 'alert': {}}));
      });
      final events = <LonoraEvent>[];
      final changes = <String>[];
      var readies = 0;
      final stream = EventStream(
        onEvent: events.add,
        onReady: () => readies++,
        onChange: changes.add,
      );
      stream.start(server.uri, 'token');
      await _until(() => events.isNotEmpty && changes.isNotEmpty);
      await Future<void>.delayed(const Duration(milliseconds: 50));

      expect(server.hellos.single, {
        'token': 'token',
        'cursor': 0,
        'protocol': 2,
        'live': true,
      });
      expect(readies, 1);
      expect(changes, ['pages']);
      expect(events, hasLength(1));
      final e = events.single;
      expect(e.kind, 'thread.message.created');
      expect(e.seq, 3);
      expect(e.spaceId, 'space-1');
      expect(e.threadId, 'thread-1');
      expect(e.payload['message_id'], 'm-1');
      expect(stream.cursor, 6);
      expect(stream.status.value, StreamStatus.connected);
      stream.dispose();
      await server.close();
    },
  );

  test('1008 rejects the token once and leaves the feed offline', () async {
    final server = await _Server.start((socket, hello) {
      unawaited(socket.close(1008));
    });
    var rejected = 0;
    final stream = EventStream(
      onEvent: (_) {},
      onReady: () {},
      onRejected: () => rejected++,
    );
    stream.start(server.uri, 'token');
    await _until(() => rejected == 1);

    expect(server.hellos, hasLength(1));
    expect(stream.status.value, StreamStatus.offline);
    stream.dispose();
    await server.close();
  });
}
