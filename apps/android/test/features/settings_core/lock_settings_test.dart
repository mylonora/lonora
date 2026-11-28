// The Settings page's «قفل التطبيق» rows: turning the lock on asks for a code twice, then the
// fingerprint, auto-lock and change-the-code rows and what to do if the code is forgotten; off
// removes it. Goldens of the rows with the lock on.
//
// Regenerate goldens with: flutter test --update-goldens test/features/settings_core
import 'package:async_redux/async_redux.dart';
import 'package:flutter/semantics.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/features/lock/app_lock.dart';
import 'package:lonora/features/lock/lock_strings.dart';
import 'package:lonora/features/settings/settings_screen.dart';
import 'package:lonora/state/app_state.dart';

import '../../design/harness.dart';
import '../lock/lock_harness.dart';
import 'feature_harness.dart';

void main() {
  late FakeBiometrics phone;
  late AppLockController lock;

  setUpAll(() async {
    await setUpFeatureTests();
    registerLockStrings(testL10n);
  });

  setUp(() {
    FlutterSecureStorage.setMockInitialValues({});
    phone = FakeBiometrics();
    lock = AppLock.controller = testLock(biometrics: phone);
  });

  Future<Store<AppState>> pumpSettings(
    WidgetTester tester, {
    String locale = 'en',
    AppThemeMode theme = AppThemeMode.light,
    bool on = false,
  }) async {
    final api = await setUpServices(prefs: {'lonora.locale': locale});
    api.on('GET /owner/profile', (_) => profileJson(name: 'Ahmed'));
    if (on) await storeLock('2580', after: 900);
    final store = testStore(locale: locale, theme: theme);
    setFeatureViewport(tester);
    await tester.pumpWidget(
      lockApp(store, lock, testRouter(const SettingsScreen())),
    );
    await tester.pumpAndSettle();
    if (on) {
      // Opened at launch: the code first.
      for (final d in '2580'.split('')) {
        lock.press(d);
      }
      await tester.pumpAndSettle();
    }
    return store;
  }

  Future<void> typeTwice(WidgetTester tester, String code) async {
    for (var i = 0; i < 2; i++) {
      for (final d in code.split('')) {
        await tester.tap(find.text(d));
        await tester.pump(const Duration(milliseconds: 50));
      }
      await tester.pumpAndSettle();
    }
  }

  testWidgets('off: one row; on asks for a code twice, then the other rows and '
      'the forgotten-code note', (tester) async {
    await pumpSettings(tester);
    await scrollTo(tester, find.text('Lock the app with a code'));
    expect(
      find.text('Protect your conversations with a 4-digit code'),
      findsOneWidget,
    );
    expect(find.text('Auto-lock'), findsNothing);
    await tester.tap(find.text('Lock the app with a code'));
    await tester.pumpAndSettle();
    expect(find.text('Choose a 4-digit code'), findsOneWidget);
    await typeTwice(tester, '1397');
    expect(find.text('App lock turned on'), findsOneWidget);
    expect(find.text('The code is asked when Lonora opens'), findsOneWidget);
    expect(find.text('Unlock with fingerprint or face'), findsOneWidget);
    expect(find.text('Auto-lock'), findsOneWidget);
    expect(find.text('After a minute'), findsOneWidget);
    expect(find.text('Change the code'), findsOneWidget);
    expect(find.text(testL10n.t('lk_forgotNote')), findsOneWidget);
    expect((await storedLock())!['digest'], isNot(contains('1397')));
  });

  testWidgets('no fingerprint row on a phone without one', (tester) async {
    phone.canCheck = false;
    await pumpSettings(tester, on: true);
    await scrollTo(tester, find.text('Change the code'));
    expect(find.text('Unlock with fingerprint or face'), findsNothing);
  });

  testWidgets('cancelling the new code leaves the lock off', (tester) async {
    await pumpSettings(tester);
    await scrollTo(tester, find.text('Lock the app with a code'));
    await tester.tap(find.text('Lock the app with a code'));
    await tester.pumpAndSettle();
    await tester.tap(find.bySemanticsLabel(testL10n.t('sh_cancel')));
    await tester.pumpAndSettle();
    expect(find.text('App lock turned on'), findsNothing);
    expect(lock.enabled, isFalse);
    expect(await storedLock(), isNull);
  });

  testWidgets('fingerprint: the phone confirms first; a refusal says so', (
    tester,
  ) async {
    await pumpSettings(tester, on: true);
    await scrollTo(tester, find.text('Unlock with fingerprint or face'));
    phone.answer = false;
    await tester.tap(find.text('Unlock with fingerprint or face'));
    await tester.pumpAndSettle();
    expect(find.text('The device did not confirm. Try again.'), findsOneWidget);
    expect(lock.biometric, isFalse);
    phone.answer = true;
    await tester.tap(find.text('Unlock with fingerprint or face'));
    await tester.pumpAndSettle();
    expect(find.text('Fingerprint or face unlock is on'), findsOneWidget);
    expect(lock.biometric, isTrue);
  });

  testWidgets('auto-lock is chosen in place', (tester) async {
    await pumpSettings(tester, on: true);
    await scrollTo(tester, find.text('Auto-lock'));
    expect(find.text('After 15 minutes'), findsOneWidget);
    await tester.tap(find.text('Auto-lock'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Immediately').last);
    await tester.pumpAndSettle();
    expect(lock.after, 0);
    expect(find.text('Immediately'), findsOneWidget);
  });

  testWidgets('a new code twice, then off', (tester) async {
    await pumpSettings(tester, on: true);
    await scrollTo(tester, find.text('Change the code'));
    await tester.tap(find.text('Change the code'));
    await tester.pumpAndSettle();
    await typeTwice(tester, '4826');
    expect(find.text('The lock code was changed'), findsOneWidget);
    await scrollTo(tester, find.text('Lock the app with a code'));
    await tester.tap(find.text('Lock the app with a code'));
    await tester.pumpAndSettle();
    expect(find.text('App lock turned off'), findsOneWidget);
    expect(lock.enabled, isFalse);
    expect(await storedLock(), isNull);
  });

  for (final locale in ['ar', 'en']) {
    testWidgets('the rows: labelled 48 dp targets, the switches\' state '
        '($locale)', (tester) async {
      final semantics = tester.ensureSemantics();
      await pumpSettings(tester, locale: locale, on: true);
      await scrollTo(tester, find.text(testL10n.t('lk_changeCode')));
      await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
      await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
      SemanticsData row(String key) =>
          tester.getSemantics(find.text(testL10n.t(key))).getSemanticsData();
      expect(
        row('lk_lockWithCode'),
        isSemantics(hasToggledState: true, isToggled: true, hasTapAction: true),
      );
      expect(
        row('lk_bio'),
        isSemantics(
          hasToggledState: true,
          isToggled: false,
          hasTapAction: true,
        ),
      );
      phone.answer = true;
      tester.semantics.tap(
        find.semantics.byLabel(RegExp(testL10n.t('lk_bio'))),
      );
      await tester.pumpAndSettle();
      expect(
        row('lk_bio'),
        isSemantics(hasToggledState: true, isToggled: true),
      );
      semantics.dispose();
    });
  }

  for (final v in goldenVariants) {
    testWidgets('golden: the lock on ${v.name}', (tester) async {
      await withRealShadows(() async {
        await pumpSettings(tester, locale: v.locale, theme: v.theme, on: true);
        await scrollTo(tester, find.text(testL10n.t('lk_lockWithCode')));
        await expectLater(
          find.byType(WidgetsApp),
          matchesGoldenFile('goldens/settings_lock_${v.name}.png'),
        );
      });
    });
  }
}
