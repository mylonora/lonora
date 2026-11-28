import 'dart:async';

import 'package:async_redux/async_redux.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/core/api/api_error.dart';
import 'package:lonora/core/realtime/lonora_event.dart';
import 'package:lonora/features/cards/cards_actions.dart';
import 'package:lonora/features/voice/call_transcript.dart';
import 'package:lonora/features/voice/voice_api.dart';
import 'package:lonora/features/voice/voice_transport.dart';
import 'package:lonora/state/actions/thread_actions.dart';
import 'package:lonora/state/app_state.dart';

import 'voice_fakes.dart';

void main() {
  late FakeApi api;
  late FakeTransport? transport;
  late List<bool> awake;
  late List<String> ongoing;
  late int hidden;
  late Store<AppState> store;
  late List<bool> proximity;
  late StreamController<LonoraEvent> feed;
  var mic = MicPermission.granted;

  VoiceCallController controller({
    Duration approvalsEvery = const Duration(hours: 1),
    Duration snapshotEvery = const Duration(hours: 1),
  }) {
    api = FakeApi()
      ..on('GET /voice/status', (_) => {'transport_configured': true})
      ..on('GET /trading/approvals', (_) => const []);
    transport = null;
    awake = [];
    ongoing = [];
    hidden = 0;
    proximity = [];
    store = voiceStore();
    feed = StreamController.broadcast();
    addTearDown(feed.close);
    final c = VoiceCallController(
      api: () => api,
      store: () => store,
      transport: (callbacks, client) =>
          transport = FakeTransport(callbacks, client),
      microphone: () async => mic,
      keepAwake: (on) async => awake.add(on),
      showOngoing: (s) async => ongoing.add(s.phase.name),
      hideOngoing: () async => hidden++,
      proximity: (on) async => proximity.add(on),
      endedLinger: const Duration(milliseconds: 20),
      approvalsEvery: approvalsEvery,
      snapshotEvery: snapshotEvery,
      events: () => feed.stream,
    );
    // Its timers never outlive the test (they read the next test's fake API).
    addTearDown(c.dispose);
    return c;
  }

  LonoraEvent said(
    String session,
    String channel,
    String id,
    num start,
    String delta,
  ) => LonoraEvent(
    cursor: 1,
    kind: 'voice.transcript',
    threadId: 't-sara',
    payload: {
      'session_id': session,
      'channel': channel,
      'event_id': id,
      'start_ms': start,
      'end_ms': start + 50,
      'delta': delta,
    },
  );

  Future<VoiceCallController> connectedCall({
    Duration snapshotEvery = const Duration(hours: 1),
  }) async {
    final c = controller(snapshotEvery: snapshotEvery);
    await c.start(agentId: 'a-sara', threadId: 't-sara');
    transport!.sessionId = 's1';
    transport!.callbacks.onConnected();
    return c;
  }

  setUp(() => mic = MicPermission.granted);

  test(
    'Calling… → connected → ended → idle, with wakelock and notification',
    () async {
      final c = controller();
      await c.start(agentId: 'a-sara', threadId: 't-sara');
      expect(c.state.phase, CallPhase.calling);
      expect(VoiceCalls.active.value, isTrue);
      expect(transport!.connected, isTrue);
      expect(awake, [true]);
      expect(ongoing, ['calling']);

      transport!.callbacks.onConnected();
      expect(c.state.phase, CallPhase.connected);
      expect(c.state.connectedAt, isNotNull);
      expect(ongoing, ['calling', 'connected']);

      transport!.callbacks.onActivity(
        const VoiceActivity(speaking: true, level: 0.6),
      );
      expect(c.state.speaking, isTrue);
      expect(c.state.level, 0.6);

      await c.end();
      expect(transport!.closed, isTrue);
      expect(transport!.finalized, isTrue);
      expect(
        api.calls.map((x) => '${x.method} ${x.path}'),
        contains('DELETE /voice/sessions/s1'),
      );
      expect(c.state.phase, CallPhase.ended);
      expect(c.state.endedAfter, isNotNull);
      expect(VoiceCalls.active.value, isFalse);
      expect(awake, [true, false]);
      expect(hidden, 1);
      await Future<void>.delayed(const Duration(milliseconds: 40));
      expect(c.state.phase, CallPhase.idle);
    },
  );

  test('no voice provider: a clear error, no microphone', () async {
    final c = controller();
    api.on('GET /voice/status', (_) => {'transport_configured': false});
    await c.start(agentId: 'a-sara', threadId: 't-sara');
    expect(c.state.phase, CallPhase.failed);
    expect(c.state.error, 'voice_transport_unconfigured');
    expect(transport, isNull);
    expect(awake, isEmpty);
    expect(c.state.canRetry, isTrue);
  });

  test('microphone refused (for good: Settings)', () async {
    mic = MicPermission.permanentlyDenied;
    final c = controller();
    await c.start(agentId: 'a-sara', threadId: 't-sara');
    expect(c.state.error, 'voice_permission_denied');
    expect(c.state.openSettings, isTrue);
    expect(transport, isNull);
  });

  test(
    'a server refusal or a dropped peer fails the call and releases everything',
    () async {
      final c = controller();
      await c.start(agentId: 'a-sara', threadId: 't-sara');
      transport!.callbacks.onError('voice_connection_failed');
      expect(c.state.phase, CallPhase.failed);
      expect(c.state.minimized, isFalse);
      await Future<void>.delayed(Duration.zero);
      expect(transport!.closed, isTrue);
      expect(awake.last, isFalse);

      api.on(
        'GET /voice/status',
        (_) => ApiError(status: 409, code: 'agent_paused'),
      );
      c.dismiss();
      await c.start(agentId: 'a-sara', threadId: 't-sara');
      expect(c.state.error, 'agent_paused');
    },
  );

  test('a second start brings the running call back instead', () async {
    final c = controller();
    await c.start(agentId: 'a-sara', threadId: 't-sara');
    c.minimize();
    expect(c.state.minimized, isTrue);
    final first = transport;
    await c.start(agentId: 'a-other', threadId: 't-other');
    expect(transport, same(first));
    expect(c.state.minimized, isFalse);
    expect(c.state.agentId, 'a-sara');
  });

  test('mute and speaker reach the transport', () async {
    final c = controller();
    await c.start(agentId: 'a-sara', threadId: 't-sara');
    transport!.callbacks.onConnected();
    await c.toggleMute();
    expect(c.state.muted, isTrue);
    expect(transport!.muted, isTrue);
    await c.toggleSpeaker();
    expect(c.state.speaker, isFalse);
    expect(transport!.speaker, isFalse);
  });

  test('sign-out without a token closes on the phone only', () async {
    final c = controller();
    await c.start(agentId: 'a-sara', threadId: 't-sara');
    await c.end(finalize: false);
    expect(transport!.finalized, isFalse);
    expect(api.calls.where((x) => x.method == 'DELETE'), isEmpty);
  });

  test('an answered incoming call joins with its id', () async {
    final c = controller();
    await c.start(
      agentId: 'a-sara',
      threadId: 't-sara',
      incomingCallId: 'ic-1',
    );
    expect(transport!.incomingCallId, 'ic-1');
  });

  test(
    'pending trade approvals of the conversation are shown under the controls',
    () async {
      final c = controller();
      final since = DateTime.now().toUtc();
      api.on(
        'GET /trading/approvals',
        (_) => [
          {
            'id': 'old',
            'status': 'approved',
            'created_at': since
                .subtract(const Duration(hours: 1))
                .toIso8601String(),
          },
          {
            'id': 'p1',
            'status': 'pending',
            'created_at': since
                .subtract(const Duration(hours: 1))
                .toIso8601String(),
          },
          {
            'id': 'new',
            'status': 'rejected',
            'created_at': since
                .add(const Duration(seconds: 5))
                .toIso8601String(),
          },
        ],
      );
      await c.start(agentId: 'a-sara', threadId: 't-sara');
      await Future<void>.delayed(Duration.zero);
      expect(c.state.approvalIds, ['p1', 'new']);
    },
  );

  test(
    'a late read never takes a card the owner decided back to pending',
    () async {
      final c = controller(approvalsEvery: const Duration(milliseconds: 5));
      final created = DateTime.now()
          .toUtc()
          .subtract(const Duration(hours: 1))
          .toIso8601String();
      api.on(
        'GET /trading/approvals',
        (_) => [
          {'id': 'p1', 'status': 'pending', 'created_at': created},
        ],
      );
      await c.start(agentId: 'a-sara', threadId: 't-sara');
      await Future<void>.delayed(Duration.zero);
      expect(c.state.approvalIds, ['p1']);
      // The owner approves on the card (TradeApprovalDecisionAction writes the merged row);
      // reads that left before the tap still answer «pending».
      store.dispatch(
        PatchThreadAction(
          't-sara',
          (t) => t.copyWith(
            side: {
              ...t.side,
              SideKeys.approvals: [
                {'id': 'p1', 'status': 'approved', 'created_at': created},
              ],
            },
          ),
        ),
      );
      await Future<void>.delayed(const Duration(milliseconds: 30));
      final rows = sideList(store.state.thread('t-sara'), SideKeys.approvals);
      expect(rows.single['status'], 'approved');
      // The card the call showed stays under the controls, decided.
      expect(c.state.approvalIds, ['p1']);
      await c.end();
    },
  );

  test('the earpiece turns the screen off at the ear; the speaker and the end release it', () async {
    final c = controller();
    await c.start(agentId: 'a-sara', threadId: 't-sara');
    transport!.callbacks.onConnected();
    expect(proximity, isEmpty);
    await c.toggleSpeaker();
    expect(proximity, [true]);
    await c.toggleSpeaker();
    expect(proximity, [true, false]);
    await c.toggleSpeaker();
    await c.end();
    expect(proximity, [true, false, true, false]);
  });

  group('the transcript', () {
    test('this session\'s voice.transcript events, each once', () async {
      final c = await connectedCall();
      feed.add(said('s1', 'input', 'i1', 0, 'Is gold up?'));
      feed.add(said('other', 'output', 'x', 10, 'Not this call'));
      feed.add(
        const LonoraEvent(
          cursor: 2,
          kind: 'run.delta',
          payload: {'session_id': 's1'},
        ),
      );
      feed.add(said('s1', 'output', 'o1', 100, 'Yes, '));
      feed.add(said('s1', 'output', 'o2', 200, 'by 1%.'));
      feed.add(said('s1', 'output', 'o2', 200, 'by 1%.'));
      await Future<void>.delayed(Duration.zero);
      expect(c.state.transcript, const [
        VoiceExchange(
          id: 'input:i1',
          side: VoiceSide.input,
          text: 'Is gold up?',
        ),
        VoiceExchange(
          id: 'output:o1',
          side: VoiceSide.output,
          text: 'Yes, by 1%.',
        ),
      ]);
      await c.end();
      // The ended call keeps its words until it closes; the next call starts empty.
      expect(c.state.transcript, hasLength(2));
      await Future<void>.delayed(const Duration(milliseconds: 40));
      await c.start(agentId: 'a-sara', threadId: 't-sara');
      expect(c.state.transcript, isEmpty);
      await c.end();
    });

    test(
      'the snapshot brings what the feed missed, then nothing twice',
      () async {
        final c = await connectedCall(
          snapshotEvery: const Duration(milliseconds: 5),
        );
        api.on(
          'GET /voice/sessions/s1',
          (_) => {
            'session_id': 's1',
            'status': 'connected',
            'input': [
              {'event_id': 'i1', 'start_ms': 0, 'end_ms': 40, 'delta': 'Hello'},
            ],
            'output': [
              {
                'event_id': 'o1',
                'start_ms': 60,
                'end_ms': 90,
                'delta': 'Hi there',
              },
            ],
          },
        );
        feed.add(said('s1', 'output', 'o1', 60, 'Hi there'));
        await Future<void>.delayed(const Duration(milliseconds: 30));
        expect(c.state.transcript.map((e) => e.text), ['Hello', 'Hi there']);
        expect(
          api.calls.where((x) => x.path == '/voice/sessions/s1'),
          isNotEmpty,
        );
        await c.end();
        final reads = api.calls
            .where((x) => x.path == '/voice/sessions/s1')
            .length;
        await Future<void>.delayed(const Duration(milliseconds: 30));
        // Stopped with the call.
        expect(
          api.calls.where((x) => x.path == '/voice/sessions/s1').length,
          reads,
        );
      },
    );

    test(
      'no snapshot before the session exists; a failed read changes nothing',
      () async {
        final c = controller(snapshotEvery: const Duration(milliseconds: 5));
        await c.start(agentId: 'a-sara', threadId: 't-sara');
        await Future<void>.delayed(const Duration(milliseconds: 20));
        expect(
          api.calls.where((x) => x.path.startsWith('/voice/sessions/')),
          isEmpty,
        );
        transport!.sessionId = 's1';
        transport!.callbacks.onConnected();
        api.on(
          'GET /voice/sessions/s1',
          (_) => ApiError(status: 502, code: 'bad_gateway'),
        );
        await Future<void>.delayed(const Duration(milliseconds: 20));
        expect(c.state.phase, CallPhase.connected);
        await c.end();
      },
    );

    test('a session the server failed ends the call with its reason', () async {
      final c = await connectedCall(
        snapshotEvery: const Duration(milliseconds: 5),
      );
      api.on(
        'GET /voice/sessions/s1',
        (_) => {'status': 'failed', 'error': 'voice_provider_failed'},
      );
      await Future<void>.delayed(const Duration(milliseconds: 20));
      expect(c.state.phase, CallPhase.failed);
      expect(c.state.error, 'voice_provider_failed');
      expect(transport!.closed, isTrue);
    });

    test('a session the server closed ends the call', () async {
      final c = await connectedCall(
        snapshotEvery: const Duration(milliseconds: 5),
      );
      api.on('GET /voice/sessions/s1', (_) => {'status': 'closed'});
      await Future<void>.delayed(const Duration(milliseconds: 20));
      expect(c.state.phase, isNot(CallPhase.connected));
      expect(c.state.error, isNull);
      expect(transport!.closed, isTrue);
    });
  });

  // On a slow network a read can take longer than the 2 s between reads: the next one is
  // armed only when the last one ended, so reads never pile up, and the call's end leaves no
  // timer (testWidgets fails on a timer still pending at its end).
  group('one read at a time', () {
    int reads(String path) =>
        api.calls.where((x) => x.method == 'GET' && x.path == path).length;

    testWidgets('a snapshot read that never answers stays the only one; the '
        'end leaves no poll', (tester) async {
      final c = await connectedCall(snapshotEvery: const Duration(seconds: 2));
      final never = Completer<Object?>();
      api.on('GET /voice/sessions/s1', (_) => never.future);
      await tester.pump(const Duration(seconds: 20));
      expect(reads('/voice/sessions/s1'), 1);
      await c.end();
      never.complete({'status': 'connected'});
      await tester.pump(const Duration(seconds: 20));
      expect(reads('/voice/sessions/s1'), 1);
    });

    testWidgets('an approvals read that never answers stays the only one', (
      tester,
    ) async {
      final c = controller(approvalsEvery: const Duration(seconds: 2));
      final never = Completer<Object?>();
      api.on('GET /trading/approvals', (_) => never.future);
      await c.start(agentId: 'a-sara', threadId: 't-sara');
      await tester.pump(const Duration(seconds: 20));
      expect(reads('/trading/approvals'), 1);
      await c.end();
      never.complete(const <Object?>[]);
      await tester.pump(const Duration(seconds: 20));
      expect(reads('/trading/approvals'), 1);
    });

    testWidgets('a quick read is followed by the next one 2 s after it', (
      tester,
    ) async {
      final c = await connectedCall(snapshotEvery: const Duration(seconds: 2));
      api.on('GET /voice/sessions/s1', (_) => {'status': 'connected'});
      await tester.pump(const Duration(seconds: 2));
      expect(reads('/voice/sessions/s1'), 1);
      await tester.pump(const Duration(seconds: 2));
      expect(reads('/voice/sessions/s1'), 2);
      await tester.pump(const Duration(seconds: 6));
      expect(reads('/voice/sessions/s1'), 5);
      await c.end();
      await tester.pump(const Duration(seconds: 20));
      expect(reads('/voice/sessions/s1'), 5);
    });
  });
}
