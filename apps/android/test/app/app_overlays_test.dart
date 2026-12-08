// LonoraApp's overlays (appOverlays), as the app lays them: while Lonora is locked, a heads-up
// banner lies under the lock, out of reach of a tap and of the screen reader (it is not
// announced either); once the code opens Lonora it is there.
import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/features/lock/lock_screen.dart';
import 'package:lonora/features/lock/lock_strings.dart';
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
  });

  setUp(() => FlutterSecureStorage.setMockInitialValues({}));

  testWidgets('locked: the banner is under the lock, untappable and unread; '
      'the code opens it', (tester) async {
    final semantics = tester.ensureSemantics();
    await setUpServices();
    await storeLock('2580');
    final store = testStore(locale: 'en');
    final lock = testLock();
    setFeatureViewport(tester);
    await tester.pumpWidget(
      lockApp(store, lock, testRouter(const Scaffold(body: SizedBox()))),
    );
    await tester.pumpAndSettle();
    final headsUp = HeadsUpController.instance;
    headsUp.show(banner);
    await tester.pumpAndSettle();

    expect(find.byType(LockView), findsOneWidget);
    // Drawn under the lock, but nothing reaches it.
    final bannerText = find.textContaining(banner.text, findRichText: true);
    expect(bannerText, findsOneWidget);
    expect(find.semantics.byLabel(RegExp('Gold broke')), findsNothing);
    await tester.tap(bannerText, warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(headsUp.current.value, isNotNull);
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
    expect(find.semantics.byLabel(RegExp('Gold broke above')), findsOne);
    // Its timer ends with the test.
    headsUp.dismiss();
    semantics.dispose();
  });
}
