// LonoraApp's overlays (appOverlays), as the app lays them: while Lonora is locked, a heads-up
// banner and a ringing call lie under the lock, out of reach of a tap and of the screen reader
// (the banner is not announced either); once the code opens Lonora they are there.
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/core/realtime/lonora_event.dart';
import 'package:lonora/features/lock/lock_screen.dart';
import 'package:lonora/features/lock/lock_strings.dart';
import 'package:lonora/features/voice/incoming_call.dart';
import 'package:lonora/features/voice/voice_strings.dart';
import 'package:lonora/platform/heads_up/heads_up_controller.dart';
import 'package:lonora/platform/heads_up/heads_up_rules.dart';

import '../features/lock/lock_harness.dart';
import '../features/settings_core/feature_harness.dart';

const banner = HeadsUpBanner(
  threadId: 't-desk',
  text: 'Gold broke above the weekly range',
  kind: HeadsUpKind.message,
  key: 'm1',
);

void main() {
  setUpAll(() async {
    await setUpFeatureTests();
    registerLockStrings(testL10n);
    registerVoiceStrings(testL10n);
  });

  setUp(() => FlutterSecureStorage.setMockInitialValues({}));

  testWidgets('locked: the banner and a ringing call are under the lock, '
      'untappable and unread; the code opens them', (tester) async {
    final semantics = tester.ensureSemantics();
    final api = await setUpServices();
    final expires = DateTime.now().toUtc().add(const Duration(minutes: 5));
    api
      ..on(
        'GET /voice/incoming/policy',
        (_) => {'enabled': true, 'device_id': 'dev-1', 'channel': 'call'},
      )
      ..on(
        'GET /voice/incoming',
        (_) => [
          {
            'id': 'ic-1',
            'agent_id': 'a-sara',
            'thread_id': 't-sara',
            'status': 'ringing',
            'reason': 'Gold broke 2,400',
            'expires_at': expires.toIso8601String(),
            'execution_authorized': false,
          },
        ],
      );
    await storeLock('2580');
    final store = testStore(locale: 'en');
    final lock = testLock();
    setFeatureViewport(tester);
    await tester.pumpWidget(
      lockApp(store, lock, testRouter(const Scaffold(body: SizedBox()))),
    );
    await tester.pumpAndSettle();
    final events = StreamController<LonoraEvent>.broadcast();
    final incoming = IncomingCallController.instance;
    final headsUp = HeadsUpController.instance;
    incoming.start(store, events.stream);
    headsUp.show(banner);
    await tester.pumpAndSettle();

    expect(find.byType(LockView), findsOneWidget);
    // Drawn under the lock, but nothing reaches them.
    final bannerText = find.textContaining(banner.text, findRichText: true);
    expect(bannerText, findsOneWidget);
    expect(find.text('Gold broke 2,400'), findsOneWidget);
    expect(find.semantics.byLabel(RegExp('Gold broke')), findsNothing);
    expect(
      find.semantics.byLabel(RegExp(testL10n.t('vc_answer'))),
      findsNothing,
    );
    await tester.tap(bannerText, warnIfMissed: false);
    await tester.tap(find.text(testL10n.t('vc_answer')), warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(headsUp.current.value, isNotNull);
    expect(api.callsTo('POST', '/voice/incoming/ic-1/respond'), isEmpty);
    // Nor is the banner read out.
    expect(
      tester.takeAnnouncements().where((a) => a.message.contains('Gold broke')),
      isEmpty,
    );
    // The taps landed on the keypad.
    while (lock.entered > 0) {
      lock.backspace();
    }

    for (final d in '2580'.split('')) {
      await tester.tap(find.text(d));
      await tester.pump(const Duration(milliseconds: 50));
    }
    await tester.pumpAndSettle();
    expect(find.byType(LockView), findsNothing);
    expect(find.semantics.byLabel(RegExp('Gold broke 2,400')), findsOne);
    expect(find.semantics.byLabel(RegExp('Gold broke above')), findsOne);
    expect(find.semantics.byLabel(RegExp(testL10n.t('vc_answer'))), findsOne);
    api.on(
      'POST /voice/incoming/ic-1/respond',
      (_) => {'id': 'ic-1', 'status': 'rejected'},
    );
    await tester.tap(find.text(testL10n.t('vc_decline')));
    await tester.pumpAndSettle();
    expect(api.callsTo('POST', '/voice/incoming/ic-1/respond'), hasLength(1));
    // Their timers end with the test.
    incoming.stop();
    headsUp.dismiss();
    await events.close();
    semantics.dispose();
  });
}
