// While the event feed is down (a network that breaks WebSockets and lets HTTPS through), the
// chat lists and the open conversation are read every 15 s, one read at a time; never while the
// feed is connected, in the background or signed out. A conversation landed around a searched
// message keeps its window, and one the server does not know is not read again.
import 'dart:async';

import 'package:async_redux/async_redux.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/core/api/api_error.dart';
import 'package:lonora/core/realtime/lonora_event.dart';
import 'package:lonora/state/actions/session_actions.dart';
import 'package:lonora/state/actions/thread_actions.dart';
import 'package:lonora/state/app_state.dart';
import 'package:lonora/state/realtime.dart';

import '../features/settings_core/feature_harness.dart';

void main() {
  late ScriptedApi api;
  late Store<AppState> store;

  Future<void> signedIn({String? open}) async {
    api = await setUpServices();
    store = testStore();
    if (open != null) store.dispatch(SetOpenThreadAction(open));
  }

  int lists() => api.callsTo('GET', '/threads/inbox').length;
  int thread(String id) => api.callsTo('GET', '/threads/$id').length;
  int pages(String id) => api.callsTo('GET', '/threads/$id/messages').length;

  List<Object?> page(int from) => [
    for (var seq = from; seq < from + 100; seq++)
      {'id': 'm$seq', 'thread_id': 't1', 'seq': seq},
  ];

  /// The page around seq 150 (100..199) first, the newest page (900..999) after it.
  void aroundThenNewest([Future<Object?>? around]) {
    var served = 0;
    api.on(
      'GET /threads/t1/messages',
      (_) => served++ == 0 ? (around ?? page(100)) : page(900),
    );
  }

  testWidgets('no reads while the feed is connected', (tester) async {
    await signedIn(open: 't1');
    realtime.debugStatus = StreamStatus.connected;
    await tester.pump(const Duration(minutes: 1));
    expect(api.calls, isEmpty);
    realtime.stop();
  });

  testWidgets('every 15 s while it reconnects: the lists and the open '
      'conversation', (tester) async {
    await signedIn(open: 't1');
    realtime.debugStatus = StreamStatus.reconnecting;
    await tester.pump(const Duration(seconds: 14));
    expect(api.calls, isEmpty);
    await tester.pump(const Duration(seconds: 1));
    expect((lists(), thread('t1')), (1, 1));
    await tester.pump(const Duration(seconds: 15));
    expect((lists(), thread('t1')), (2, 2));
    realtime.stop();
  });

  testWidgets('no conversation open: the lists only', (tester) async {
    await signedIn();
    realtime.debugStatus = StreamStatus.connecting;
    await tester.pump(const Duration(seconds: 15));
    expect(lists(), 1);
    expect(api.calls.where((c) => c.path.startsWith('/threads/t')), isEmpty);
    realtime.stop();
  });

  testWidgets('stops when the feed connects', (tester) async {
    await signedIn(open: 't1');
    realtime.debugStatus = StreamStatus.reconnecting;
    await tester.pump(const Duration(seconds: 15));
    expect(lists(), 1);
    realtime.debugStatus = StreamStatus.connected;
    await tester.pump(const Duration(minutes: 1));
    expect(lists(), 1);
    realtime.stop();
  });

  testWidgets('stops in the background; a network change there reads '
      'nothing; back in front it reads again', (tester) async {
    await signedIn(open: 't1');
    realtime.debugStatus = StreamStatus.offline;
    await tester.pump(const Duration(seconds: 15));
    expect(lists(), 1);
    // As app.dart: paused closes the feed.
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.paused);
    realtime.pause();
    await tester.pump(const Duration(minutes: 1));
    expect(lists(), 1);
    // A new network in the background resumes the feed (app.dart) but polls nothing.
    realtime.debugStatus = StreamStatus.reconnecting;
    realtime.resume();
    await tester.pump(const Duration(minutes: 1));
    expect(lists(), 1);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    realtime.resume();
    await tester.pump(const Duration(seconds: 15));
    expect(lists(), 2);
    realtime.stop();
  });

  testWidgets('stops on sign-out', (tester) async {
    await signedIn(open: 't1');
    realtime.debugStatus = StreamStatus.reconnecting;
    await tester.pump(const Duration(seconds: 15));
    expect(lists(), 1);
    await store.dispatchAndWait(SignOutAction(revoke: false));
    expect(store.state.session.signedIn, isFalse);
    final calls = api.calls.length;
    await tester.pump(const Duration(minutes: 1));
    expect(api.calls.length, calls);
  });

  testWidgets('one read at a time: a slow read skips the ticks until it '
      'ends', (tester) async {
    await signedIn(open: 't1');
    final slow = Completer<Object?>();
    api.on('GET /threads/t1', (_) => slow.future);
    realtime.debugStatus = StreamStatus.reconnecting;
    await tester.pump(const Duration(seconds: 15));
    await tester.pump(const Duration(minutes: 1));
    expect((lists(), thread('t1')), (1, 1));
    slow.complete({'id': 't1'});
    await tester.pump();
    await tester.pump(const Duration(seconds: 15));
    expect((lists(), thread('t1')), (2, 2));
    realtime.stop();
  });

  testWidgets('a window landed around a searched message keeps its place', (
    tester,
  ) async {
    await signedIn(open: 't1');
    aroundThenNewest();
    await store.dispatchAndWait(LoadThreadAction('t1', around: 150));
    realtime.debugStatus = StreamStatus.reconnecting;
    await tester.pump(const Duration(seconds: 15));
    expect(lists(), 1);
    final t = store.state.threads['t1']!;
    expect((t.focusSeq, pages('t1')), (150, 1));
    expect((t.messages.first.seq, t.messages.last.seq), (100, 199));
    realtime.stop();
  });

  testWidgets('a tick while the searched page loads leaves the landing', (
    tester,
  ) async {
    await signedIn(open: 't1');
    final slow = Completer<Object?>();
    aroundThenNewest(slow.future);
    realtime.debugStatus = StreamStatus.reconnecting;
    await tester.pump(const Duration(seconds: 10));
    final landing = store.dispatchAndWait(LoadThreadAction('t1', around: 150));
    await tester.pump(const Duration(seconds: 5));
    expect(lists(), 1);
    slow.complete(page(100));
    await landing;
    expect(store.state.threads['t1']!.focusSeq, 150);
    expect(pages('t1'), 1);
    realtime.stop();
  });

  testWidgets('a conversation the server does not know is not read again', (
    tester,
  ) async {
    await signedIn(open: 't1');
    api.on(
      'GET /threads/t1',
      (_) => throw ApiError(status: 404, code: 'thread_not_found'),
    );
    await store.dispatchAndWait(LoadThreadAction('t1'));
    realtime.debugStatus = StreamStatus.reconnecting;
    await tester.pump(const Duration(seconds: 15));
    expect((lists(), thread('t1')), (1, 1));
    expect(store.state.threads['t1']!.error, 'thread_not_found');
    realtime.stop();
  });
}
