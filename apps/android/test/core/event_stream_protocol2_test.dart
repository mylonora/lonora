// The event feed against a local socket server: protocol 2 frames (ready, event, change),
// protocol 1 by default and from a server that does not serve 2, and the fall back to
// protocol 1 when a server refuses protocol 2 with 1008.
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
        protocol: 2,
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
      expect(e.protocol, 2);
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

  test('protocol 1 stays the default hello and envelope', () async {
    final server = await _Server.start((socket, hello) {
      socket.add(jsonEncode({'type': 'ready', 'cursor': 2}));
      socket.add(jsonEncode({'cursor': 3, 'kind': 'message.created'}));
    });
    final events = <LonoraEvent>[];
    final stream = EventStream(onEvent: events.add, onReady: () {});
    stream.start(server.uri, 'token');
    await _until(() => events.isNotEmpty);

    expect(server.hellos.single.containsKey('protocol'), isFalse);
    expect(events.single.protocol, 1);
    expect(events.single.kind, 'message.created');
    expect(stream.cursor, 3);
    stream.dispose();
    await server.close();
  });

  test(
    'a server that answers protocol 1 to a protocol 2 hello is read as 1',
    () async {
      final server = await _Server.start((socket, hello) {
        socket.add(jsonEncode({'type': 'ready', 'cursor': 2}));
        socket.add(jsonEncode({'cursor': 3, 'kind': 'message.created'}));
      });
      final events = <LonoraEvent>[];
      final stream = EventStream(
        protocol: 2,
        onEvent: events.add,
        onReady: () {},
      );
      stream.start(server.uri, 'token');
      await _until(() => events.isNotEmpty);

      expect(server.hellos.single['protocol'], 2);
      expect(events.single.protocol, 1);
      expect(stream.cursor, 3);
      stream.dispose();
      await server.close();
    },
  );

  test(
    '1008 to protocol 2 retries protocol 1; only its 1008 rejects',
    () async {
      final server = await _Server.start((socket, hello) {
        unawaited(socket.close(1008));
      });
      var rejected = 0;
      final stream = EventStream(
        protocol: 2,
        onEvent: (_) {},
        onReady: () {},
        onRejected: () => rejected++,
      );
      stream.start(server.uri, 'token');
      await _until(() => rejected == 1);

      expect(server.hellos.map((h) => h['protocol']), [2, null]);
      expect(stream.status.value, StreamStatus.offline);
      stream.dispose();
      await server.close();
    },
  );

  test(
    'a protocol 2 server that only refuses the protocol keeps the feed on 1',
    () async {
      final server = await _Server.start((socket, hello) {
        if (hello['protocol'] == 2) {
          unawaited(socket.close(1008));
          return;
        }
        socket.add(jsonEncode({'type': 'ready', 'cursor': 9}));
      });
      var readies = 0;
      final stream = EventStream(
        protocol: 2,
        onEvent: (_) {},
        onReady: () => readies++,
      );
      stream.start(server.uri, 'token');
      await _until(() => readies == 1);

      expect(server.hellos.map((h) => h['protocol']), [2, null]);
      expect(server.hellos.last['live'], isTrue);
      expect(stream.cursor, 9);
      stream.dispose();
      await server.close();
    },
  );
}
