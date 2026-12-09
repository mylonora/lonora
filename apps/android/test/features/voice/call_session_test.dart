// A protocol 2 call's turns (11 §12.5): where an utterance goes, what is spoken back, and the
// agent's farewell closing the call.
import 'dart:async';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/core/models/models.dart';
import 'package:lonora/core/realtime/lonora_event.dart';
import 'package:lonora/features/voice/call_session.dart';
import 'package:lonora/l10n/l10n.dart';
import 'package:lonora/state/app_state.dart';

import 'voice_fakes.dart';

Message _ask(Map<String, Object?> block, {String status = 'pending'}) =>
    Message.fromJson({
      'id': 'm-ask',
      'thread_id': 't1',
      'role': 'agent',
      'run_id': 'r-ask',
      'blocks': [
        {'kind': 'ask', 'text': 'Which one?', 'status': status, ...block},
      ],
    });

ThreadState _thread({
  List<Message> messages = const [],
  bool running = false,
}) => ThreadState(
  threadId: 't1',
  messages: messages,
  runs: {
    if (running)
      'r-live': const Run(
        id: 'r-live',
        threadId: 't1',
        agentId: 'a1',
        status: 'running',
      ),
  },
);

class _Mic implements CallMicrophone {
  _Mic(this.utterances);

  /// The level samples of each utterance in turn; after the last, silence forever.
  final List<List<double>> utterances;
  var _turn = 0;
  String? _path;

  @override
  Future<void> start(String path) async => _path = path;

  @override
  Stream<double> levels() {
    final turn = _turn++;
    if (turn >= utterances.length) return const Stream.empty();
    return Stream.fromIterable(utterances[turn]);
  }

  @override
  Future<String?> stop() async {
    final path = _path;
    if (path != null) await File(path).writeAsBytes(const [0, 1, 2, 3]);
    return path;
  }

  @override
  Future<void> dispose() async {}
}

class _Speaker implements CallSpeaker {
  int played = 0;
  @override
  Future<void> play(Uint8List audio) async => played++;
  @override
  Future<void> stop() async {}
  @override
  Future<void> dispose() async {}
}

/// Waits for [done]: a turn reads and writes real files, so a fixed number of event-loop
/// turns is not enough on a loaded machine.
Future<void> _until(bool Function() done) async {
  final deadline = DateTime.now().add(const Duration(seconds: 10));
  while (!done()) {
    if (DateTime.now().isAfter(deadline)) fail('timed out');
    await Future<void>.delayed(const Duration(milliseconds: 5));
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('callTurn', () {
    test('an idle chat gets a new message, a working run a follow-up', () {
      expect(callTurn(_thread()), CallTurn.send);
      expect(callTurn(_thread(running: true)), CallTurn.followUp);
    });

    test('a pending question is answered by voice', () {
      expect(callTurn(_thread(messages: [_ask({})])), CallTurn.answer);
      expect(
        callTurn(_thread(messages: [_ask({}, status: 'answered')])),
        CallTurn.send,
      );
    });

    test('an approval and a code are left to the screen', () {
      final approval = _ask({'approval_effect_id': 'e1'});
      final secret = _ask({'input': 'secret'});
      expect(callTurn(_thread(messages: [approval])), CallTurn.approveOnScreen);
      expect(callTurn(_thread(messages: [secret])), CallTurn.enterCode);
    });

    test('a settle ask, which has no run, is left to the screen', () {
      final settle = Message.fromJson({
        'id': 'm-settle',
        'thread_id': 't1',
        'role': 'system',
        'blocks': [
          {
            'kind': 'ask',
            'text': 'Did this order go through?',
            'status': 'pending',
            'settle_operation': {'operation_id': 'op-1'},
          },
        ],
      });
      expect(pendingAsk(_thread(messages: [settle]))?.message.id, 'm-settle');
      expect(callTurn(_thread(messages: [settle])), CallTurn.approveOnScreen);
    });
  });

  group('a turn', () {
    late FakeApi api;
    late StreamController<LonoraEvent> feed;
    late _Speaker speaker;
    late List<String> said;
    late int screen;
    late Completer<void> closed;

    CallSession session(ThreadState thread, List<List<double>> utterances) {
      api = FakeApi()
        ..on('POST /voice/transcribe', (_) => {'text': ' how are my trades '})
        ..on('POST /threads/t1/messages', (_) => {'run_id': 'r1'});
      feed = StreamController.broadcast();
      addTearDown(feed.close);
      speaker = _Speaker();
      said = [];
      screen = 0;
      closed = Completer();
      return CallSession(
        VoiceTransportCallbacks(
          onConnected: () {},
          onError: (_) {},
          onActivity: (_) {},
          onClosed: () {
            if (!closed.isCompleted) closed.complete();
          },
          onFragment: (channel, f) => said.add('$channel:${f['delta']}'),
          onScreen: () => screen++,
        ),
        api,
        state: () => const AppState().withThread(thread),
        events: () => feed.stream,
        microphone: () => _Mic(utterances),
        speaker: () => speaker,
        recordings: () async => Directory.systemTemp.path,
        id: () => 'call-1',
        silence: Duration.zero,
      );
    }

    LonoraEvent event(String kind, Map<String, Object?> payload) => LonoraEvent(
      cursor: 1,
      kind: kind,
      threadId: 't1',
      runId: 'r1',
      payload: payload,
    );

    setUp(() async {
      L10n.instance = await L10n.load();
    });

    test(
      'words are sent with the call nonce and the run\'s answer is spoken',
      () async {
        final call = session(_thread(), [
          [0.5, 0.0],
        ]);
        await call.connect(agentId: 'a1', threadId: 't1');
        await _until(
          () => api.calls.any((c) => c.path == '/threads/t1/messages'),
        );
        final sent = api.calls.singleWhere(
          (c) => c.path == '/threads/t1/messages',
        );
        expect((sent.body! as Map)['content'], 'how are my trades');
        expect(
          (sent.body! as Map)['client_nonce'] as String,
          startsWith('call:call-1:'),
        );
        feed.add(
          event('thread.message.created', {
            'role': 'agent',
            'blocks': [
              {'kind': 'text', 'text': 'Two are open.'},
            ],
          }),
        );
        feed.add(event('run.completed', const {}));
        await _until(() => speaker.played == 1);
        expect(speaker.played, 1);
        expect(said, ['input:how are my trades', 'output:Two are open.']);
        expect(
          api.calls.where((c) => c.path == '/voice/speak').single.body,
          containsPair('text', 'Two are open.'),
        );
        await call.close();
        // An owner-started call has no call_request to end.
        expect(api.calls.where((c) => c.path.startsWith('/calls/')), isEmpty);
      },
    );

    test('an approval waiting in the chat is not answered by voice', () async {
      final call = session(
        _thread(
          messages: [
            _ask({'approval_effect_id': 'e1'}),
          ],
        ),
        [
          [0.5, 0.0],
        ],
      );
      await call.connect(agentId: 'a1', threadId: 't1');
      await _until(() => screen == 1 && said.isNotEmpty);
      expect(screen, 1);
      expect(api.calls.where((c) => c.path.startsWith('/threads/')), isEmpty);
      expect(said.last, startsWith('output:'));
      await call.close();
    });

    test(
      'the agent\'s farewell is spoken, then the answered call ends',
      () async {
        final call = session(_thread(), const []);
        await call.connect(agentId: 'a1', threadId: 't1', incomingCallId: 'c9');
        feed.add(
          LonoraEvent(
            cursor: 2,
            kind: 'thread.call.ended',
            threadId: 't1',
            payload: const {'call_id': 'c9', 'farewell': 'Talk soon.'},
          ),
        );
        await closed.future.timeout(const Duration(seconds: 5));
        expect(said, ['output:Talk soon.']);
        expect(speaker.played, 1);
        final end = api.calls.singleWhere((c) => c.path == '/calls/c9/end');
        expect((end.body! as Map)['duration_seconds'], isA<int>());
      },
    );
  });
}
