// A conversation behind the closed lock is not on screen (AppLockGate turns its tickers off): it
// marks nothing read, reads no agent state and is not the open conversation, whose notification
// goes (PlatformServices, on openThreadId). Once the code opens Lonora it is read once, up to date.
import 'package:async_redux/async_redux.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/core/json.dart';
import 'package:lonora/core/models/models.dart';
import 'package:lonora/features/conversation/conversation_screen.dart';
import 'package:lonora/features/lock/app_lock.dart';
import 'package:lonora/features/lock/lock_screen.dart';
import 'package:lonora/features/lock/lock_strings.dart';
import 'package:lonora/state/app_state.dart';

import '../conversation/conversation_harness.dart'
    show agentId, at, fixtureAgent, messageJson, threadId;
import '../settings_core/feature_harness.dart';
import 'lock_harness.dart';

/// A message the live feed brought in.
class _Arrived extends ReduxAction<AppState> {
  _Arrived(this.message);
  final Message message;
  @override
  AppState reduce() =>
      state.withThread(state.thread(threadId).mergeMessages([message]));
}

void main() {
  late DateTime now;
  late ScriptedApi api;
  late Store<AppState> store;
  late List<String?> opened;

  setUpAll(() async {
    await setUpFeatureTests();
    registerLockStrings(testL10n);
  });

  setUp(() {
    FlutterSecureStorage.setMockInitialValues({});
    now = DateTime.utc(2026, 11, 28, 9);
  });

  /// The conversation (two messages) as the app's first page, under [lock].
  Future<void> pumpConversation(
    WidgetTester tester,
    AppLockController lock,
  ) async {
    api = await setUpServices();
    api
      ..on(
        'GET /threads/$threadId',
        (_) => {'id': threadId, 'agent_id': agentId, 'title': ''},
      )
      ..on(
        'GET /threads/$threadId/messages',
        (_) => [
          messageJson(
            id: 'm1',
            seq: 1,
            role: 'user',
            content: 'Gold?',
            createdAt: at(1),
          ),
          messageJson(
            id: 'm2',
            seq: 2,
            role: 'assistant',
            content: 'Holding above the range',
            createdAt: at(2),
          ),
        ],
      )
      ..on('GET /runs', (_) => const []);
    final agent = fixtureAgent();
    store = testStore(
      locale: 'en',
      shell: ShellState(
        agents: {agent.id: agent},
        agentOrder: [agent.id],
        loaded: true,
      ),
    );
    opened = [];
    final changes = store.onChange.listen((s) => opened.add(s.openThreadId));
    addTearDown(changes.cancel);
    setFeatureViewport(tester);
    await tester.pumpWidget(
      lockApp(
        store,
        lock,
        testRouter(const ConversationScreen(threadId: threadId)),
      ),
    );
    await settle(tester);
  }

  List<int> reads() => [
    for (final c in api.callsTo('POST', '/threads/$threadId/read'))
      asInt(asJson(c.body)['seq'])!,
  ];

  /// The agent's live state, read while the conversation is on screen.
  int stateReads() => api.callsTo('GET', '/agents/$agentId/state').length;

  void arrives(int seq, String text) => store.dispatch(
    _Arrived(
      Message.fromJson(
        messageJson(
          id: 'm$seq',
          seq: seq,
          role: 'assistant',
          content: text,
          createdAt: at(seq),
        ),
      ),
    ),
  );

  testWidgets('behind the keypad a conversation marks nothing read and is not '
      'the open one; the code opens it, read once and up to date', (
    tester,
  ) async {
    await storeLock('2580');
    final lock = testLock();
    await pumpConversation(tester, lock);

    // Loaded behind the keypad, but not on screen.
    expect(find.byType(LockView), findsOneWidget);
    expect(api.callsTo('GET', '/threads/$threadId/messages'), isNotEmpty);
    expect(store.state.thread(threadId).messages, hasLength(2));
    expect(reads(), isEmpty);
    expect(store.state.openThreadId, isNull);
    // A message arrives meanwhile.
    arrives(3, 'It broke out while you were away');
    await settle(tester);
    expect(reads(), isEmpty);
    expect(opened, isNot(contains(threadId)));

    for (final d in '2580'.split('')) {
      lock.press(d);
    }
    await settle(tester);
    expect(lock.layer, LockLayer.none);
    expect(find.byType(LockView), findsNothing);
    expect(store.state.openThreadId, threadId);
    expect(reads(), [3]);
    expect(
      find.text('It broke out while you were away', findRichText: true),
      findsOneWidget,
    );
  });

  testWidgets('a pulled-down shade or a short trip away leaves the '
      'conversation open; Lonora locking on the way back takes it off until '
      'the code, with no read of the agent\'s state behind the keypad', (
    tester,
  ) async {
    await storeLock('2580');
    // The boot clock moves with the phone's.
    final lock = testLock(
      clock: () => now,
      bootClock: () async => now.millisecondsSinceEpoch,
    );
    await pumpConversation(tester, lock);
    for (final d in '2580'.split('')) {
      lock.press(d);
    }
    await settle(tester);
    expect(store.state.openThreadId, threadId);
    expect(reads(), [2]);

    /// Lonora left for [away].
    Future<void> leave(Duration away) async {
      for (final state in const [
        AppLifecycleState.inactive,
        AppLifecycleState.hidden,
        AppLifecycleState.paused,
      ]) {
        tester.binding.handleAppLifecycleStateChanged(state);
      }
      now = now.add(away);
      for (final state in const [
        AppLifecycleState.hidden,
        AppLifecycleState.inactive,
        AppLifecycleState.resumed,
      ]) {
        tester.binding.handleAppLifecycleStateChanged(state);
      }
      await settle(tester);
    }

    // The shade, then 10 s in another app: covered meanwhile, but still the open conversation.
    final before = opened.length;
    final shown = stateReads();
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    await settle(tester);
    expect(find.byType(LockCover), findsOneWidget);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await settle(tester);
    expect(find.byType(LockCover), findsNothing);
    await leave(const Duration(seconds: 10));
    expect(find.byType(LockCover), findsNothing);
    expect(find.byType(LockView), findsNothing);
    expect(opened.skip(before), everyElement(threadId));
    // Each return to the open conversation reads the agent's state again.
    expect(stateReads(), shown + 2);

    // Left for an hour: back on the keypad, off screen.
    final away = stateReads();
    await leave(const Duration(hours: 1));
    expect(find.byType(LockView), findsOneWidget);
    expect(store.state.openThreadId, isNull);
    arrives(3, 'It broke out while you were away');
    await settle(tester);
    expect(reads(), [2]);
    await tester.pump(const Duration(seconds: 30));
    expect(stateReads(), away);

    for (final d in '2580'.split('')) {
      lock.press(d);
    }
    await settle(tester);
    expect(store.state.openThreadId, threadId);
    expect(reads(), [2, 3]);
    expect(stateReads(), away + 1);
  });
}

/// A second of frames (the conversation's loads and post-frame read marks).
Future<void> settle(WidgetTester tester) async {
  for (var i = 0; i < 5; i++) {
    await tester.pump(const Duration(milliseconds: 200));
  }
}
