import 'package:async_redux/async_redux.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/features/voice/call_session.dart';
import 'package:lonora/features/voice/call_transcript.dart';
import 'package:lonora/features/voice/voice_api.dart';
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
  var mic = MicPermission.granted;

  VoiceCallController controller() {
    api = FakeApi();
    transport = null;
    awake = [];
    ongoing = [];
    hidden = 0;
    proximity = [];
    store = voiceStore();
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
    );
    addTearDown(c.dispose);
    return c;
  }

  Future<VoiceCallController> connectedCall() async {
    final c = controller();
    await c.start(agentId: 'a-sara', threadId: 't-sara');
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

  test('the session\'s fragments make the transcript, each once', () async {
    final c = await connectedCall();
    final cb = transport!.callbacks;
    cb.onFragment!('input', const {
      'event_id': 'i1',
      'start_ms': 0,
      'end_ms': 50,
      'delta': 'Is gold up?',
    });
    cb.onFragment!('output', const {
      'event_id': 'o1',
      'start_ms': 100,
      'end_ms': 150,
      'delta': 'Yes, ',
    });
    cb.onFragment!('output', const {
      'event_id': 'o2',
      'start_ms': 200,
      'end_ms': 250,
      'delta': 'by 1%.',
    });
    cb.onFragment!('output', const {
      'event_id': 'o2',
      'start_ms': 200,
      'end_ms': 250,
      'delta': 'by 1%.',
    });
    expect(c.state.transcript, const [
      VoiceExchange(id: 'input:i1', side: VoiceSide.input, text: 'Is gold up?'),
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
}
