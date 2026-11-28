// The lock over the app (AppLockGate, LockView): what it hides and blocks, the keypad in both
// languages, back, the cover, «Forgot the code?» and its sign-out, and goldens.
//
// Regenerate goldens with: flutter test --update-goldens test/features/lock
import 'dart:async';

import 'package:async_redux/async_redux.dart';
import 'package:flutter/material.dart';
import 'package:flutter/semantics.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:lonora/app/routes.dart';
import 'package:lonora/design/design.dart';
import 'package:lonora/features/lock/app_lock.dart';
import 'package:lonora/features/lock/lock_screen.dart';
import 'package:lonora/features/lock/lock_strings.dart';
import 'package:lonora/state/actions/session_actions.dart';
import 'package:lonora/state/app_state.dart';

import '../../design/harness.dart';
import '../settings_core/feature_harness.dart';
import 'lock_harness.dart';

/// A page with something to tap and a field to type in.
class SecretPage extends StatefulWidget {
  const SecretPage({super.key});

  @override
  State<SecretPage> createState() => SecretPageState();
}

class SecretPageState extends State<SecretPage> {
  int taps = 0;
  final field = FocusNode();

  @override
  void dispose() {
    field.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    body: Column(
      mainAxisAlignment: MainAxisAlignment.center,
      children: [
        GestureDetector(
          onTap: () => setState(() => taps++),
          child: const SizedBox(
            width: 200,
            height: 60,
            child: Center(child: Text('secret')),
          ),
        ),
        TextField(focusNode: field),
      ],
    ),
  );
}

void main() {
  // The phone's clock, and one that setting it does not move.
  late DateTime now;
  late Duration ticks;
  late FakeBiometrics phone;
  late List<bool> handlesBack;
  late ScriptedApi api;

  setUpAll(() async {
    await setUpFeatureTests();
    registerLockStrings(testL10n);
  });

  setUp(() {
    FlutterSecureStorage.setMockInitialValues({});
    now = DateTime.utc(2026, 11, 28, 9);
    ticks = Duration.zero;
    phone = FakeBiometrics();
  });

  Future<(AppLockController, Store<AppState>, GoRouter)> pumpLocked(
    WidgetTester tester, {
    String locale = 'en',
    AppThemeMode theme = AppThemeMode.light,
    bool stored = true,
    bool biometric = false,
    bool signedIn = true,
    DateTime? until,
  }) async {
    api = await setUpServices();
    if (stored) await storeLock('2580', biometric: biometric, until: until);
    final store = testStore(locale: locale, theme: theme, signedIn: signedIn);
    final lock = testLock(
      biometrics: phone,
      clock: () => now,
      monotonic: () => ticks,
    );
    final router = testRouter(const SecretPage());
    setFeatureViewport(tester);
    handlesBack = [];
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
      SystemChannels.platform,
      (call) async {
        if (call.method == 'SystemNavigator.setFrameworkHandlesBack') {
          handlesBack.add(call.arguments as bool);
        }
        return null;
      },
    );
    addTearDown(
      () => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
        SystemChannels.platform,
        null,
      ),
    );
    await tester.pumpWidget(lockApp(store, lock, router));
    await tester.pumpAndSettle();
    return (lock, store, router);
  }

  Future<void> type(WidgetTester tester, String code) async {
    for (final d in code.split('')) {
      await tester.tap(find.text(d));
      await tester.pump(const Duration(milliseconds: 50));
    }
    await tester.pumpAndSettle();
  }

  testWidgets('locked: the app under the keypad takes no tap, focus or screen '
      'reader; the code opens it', (tester) async {
    final semantics = tester.ensureSemantics();
    final (lock, _, _) = await pumpLocked(tester);
    expect(find.byType(LockView), findsOneWidget);
    expect(find.text('Enter the lock code'), findsOneWidget);
    expect(find.semantics.byLabel('secret'), findsNothing);
    await tester.tap(find.text('secret'), warnIfMissed: false);
    await tester.pumpAndSettle();
    final page = tester.state<SecretPageState>(find.byType(SecretPage));
    expect(page.taps, 0);
    // The tap landed on the keypad instead.
    while (lock.entered > 0) {
      await tester.tap(find.bySemanticsLabel(testL10n.t('delete')));
      await tester.pumpAndSettle();
    }
    page.field.requestFocus();
    await tester.pump();
    expect(page.field.hasFocus, isFalse);

    await type(tester, '2580');
    expect(find.byType(LockView), findsNothing);
    expect(find.semantics.byLabel('secret'), findsOne);
    await tester.tap(find.text('secret'));
    expect(page.taps, 1);
    semantics.dispose();
  });

  for (final locale in ['ar', 'en']) {
    testWidgets('the keypad reads left to right; every key labelled and 48 dp '
        '($locale)', (tester) async {
      final semantics = tester.ensureSemantics();
      await pumpLocked(tester, locale: locale, biometric: true);
      expect(
        tester.getCenter(find.text('1')).dx,
        lessThan(tester.getCenter(find.text('3')).dx),
      );
      expect(
        tester.getCenter(find.bySemanticsLabel(testL10n.t('lk_bio'))).dx,
        lessThan(tester.getCenter(find.text('0')).dx),
      );
      expect(
        tester.getCenter(find.text('0')).dx,
        lessThan(
          tester.getCenter(find.bySemanticsLabel(testL10n.t('delete'))).dx,
        ),
      );
      for (final d in '0123456789'.split('')) {
        expect(tester.getSize(find.bySemanticsLabel(d)), const Size(72, 72));
      }
      expect(
        tester.getSize(find.bySemanticsLabel(testL10n.t('lk_forgot'))).height,
        greaterThanOrEqualTo(48),
      );
      await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
      await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
      semantics.dispose();
    });
  }

  testWidgets('wrong codes count down, then the keys rest for 30 s', (
    tester,
  ) async {
    final (lock, _, _) = await pumpLocked(tester);
    for (final message in [
      'Wrong code. 4 tries left',
      'Wrong code. 3 tries left',
      'Wrong code. 2 tries left',
      'Wrong code. 1 try left',
    ]) {
      await type(tester, '1111');
      expect(find.text(message), findsOneWidget);
    }
    await type(tester, '1111');
    expect(find.text('Too many tries. Try again in 30 s'), findsOneWidget);
    await type(tester, '2580');
    expect(lock.layer, LockLayer.keypad);
    // Set forward meanwhile, the phone's clock does not shorten it.
    now = now.add(const Duration(hours: 1, seconds: 12));
    ticks += const Duration(seconds: 12);
    await tester.pump(const Duration(seconds: 1));
    expect(find.text('Too many tries. Try again in 18 s'), findsOneWidget);
    now = now.add(const Duration(seconds: 18));
    ticks += const Duration(seconds: 18);
    await tester.pump(const Duration(seconds: 1));
    expect(find.text('Enter the lock code'), findsOneWidget);
    await type(tester, '2580');
    expect(find.byType(LockView), findsNothing);
  });

  testWidgets('the fingerprint key opens with the phone\'s prompt', (
    tester,
  ) async {
    await pumpLocked(tester, biometric: true);
    await tester.tap(find.bySemanticsLabel(testL10n.t('lk_bio')));
    await tester.pumpAndSettle();
    expect(phone.prompts, 1);
    expect(find.byType(LockView), findsNothing);
  });

  testWidgets('a fingerprint added while the keypad is up: the fingerprint '
      'key says so and goes; the code opens', (tester) async {
    final (lock, _, _) = await pumpLocked(tester, biometric: true);
    phone.valid = false;
    await tester.tap(find.bySemanticsLabel(testL10n.t('lk_bio')));
    await tester.pumpAndSettle();
    expect(phone.prompts, 0);
    expect(lock.biometric, isFalse);
    expect(find.text(testL10n.t('lk_bioChanged')), findsOneWidget);
    expect(find.bySemanticsLabel(testL10n.t('lk_bio')), findsNothing);
    await type(tester, '2580');
    expect(find.byType(LockView), findsNothing);
  });

  testWidgets('a fingerprint added before the lock closes: the fingerprint key '
      'is never shown, a line says why; the code opens', (tester) async {
    final answer = phone.keyAnswer = Completer<bool?>();
    final (lock, _, _) = await pumpLocked(tester, biometric: true);
    expect(find.byType(LockView), findsOneWidget);
    expect(find.bySemanticsLabel(testL10n.t('lk_bio')), findsNothing);
    answer.complete(false);
    await tester.pumpAndSettle();
    expect(find.bySemanticsLabel(testL10n.t('lk_bio')), findsNothing);
    expect(find.text(testL10n.t('lk_bioChanged')), findsOneWidget);
    expect(lock.biometric, isFalse);
    expect(phone.prompts, 0);
    await type(tester, '2580');
    expect(find.byType(LockView), findsNothing);
  });

  testWidgets('back stays on the lock and leaves the pages behind alone; '
      'Android is told back is its own until it opens', (tester) async {
    final (lock, _, router) = await pumpLocked(tester, stored: false);
    // The owner turns the lock on (immediately), then opens a page.
    lock.chooseCode().ignore();
    await tester.pumpAndSettle();
    await type(tester, '2580');
    await type(tester, '2580');
    await lock.setAfter(0);
    expect(lock.enabled, isTrue);
    router.push(Routes.settings);
    await tester.pumpAndSettle();
    expect(find.text('stub:${Routes.settings}'), findsOneWidget);
    handlesBack.clear();
    for (final state in const [
      AppLifecycleState.inactive,
      AppLifecycleState.hidden,
      AppLifecycleState.paused,
      AppLifecycleState.hidden,
      AppLifecycleState.inactive,
      AppLifecycleState.resumed,
    ]) {
      tester.binding.handleAppLifecycleStateChanged(state);
    }
    await tester.pumpAndSettle();
    expect(find.byType(LockView), findsOneWidget);
    expect(handlesBack.last, isFalse);

    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    expect(find.byType(LockView), findsOneWidget);
    await type(tester, '2580');
    expect(find.text('stub:${Routes.settings}'), findsOneWidget);
    expect(handlesBack.last, isTrue);
  });

  void leaveAndComeBack(WidgetTester tester) {
    for (final state in const [
      AppLifecycleState.inactive,
      AppLifecycleState.hidden,
      AppLifecycleState.paused,
    ]) {
      tester.binding.handleAppLifecycleStateChanged(state);
    }
    now = now.add(const Duration(hours: 2));
    for (final state in const [
      AppLifecycleState.hidden,
      AppLifecycleState.inactive,
      AppLifecycleState.resumed,
    ]) {
      tester.binding.handleAppLifecycleStateChanged(state);
    }
  }

  testWidgets('«Change the code» left open when Lonora locks: back on the '
      'unlock keypad; a new code typed twice does not open', (tester) async {
    final semantics = tester.ensureSemantics();
    final (lock, _, _) = await pumpLocked(tester);
    await type(tester, '2580');
    final saved = lock.chooseCode();
    await tester.pumpAndSettle();
    expect(find.text('Choose a 4-digit code'), findsOneWidget);
    await type(tester, '1');
    leaveAndComeBack(tester);
    await tester.pumpAndSettle();
    expect(await saved, isFalse);
    expect(find.text('Enter the lock code'), findsOneWidget);
    expect(find.text('Forgot the code?'), findsOneWidget);
    expect(find.bySemanticsLabel(testL10n.t('sh_cancel')), findsNothing);
    await type(tester, '9999');
    await type(tester, '9999');
    expect(find.byType(LockView), findsOneWidget);
    expect(find.text('Wrong code. 3 tries left'), findsOneWidget);
    expect(find.semantics.byLabel('secret'), findsNothing);
    await type(tester, '2580');
    expect(find.byType(LockView), findsNothing);
    semantics.dispose();
  });

  testWidgets('back: while a new code is chosen it cancels, on «Forgot the '
      'code?» it returns to the keypad; while the code is asked Android takes '
      'it', (tester) async {
    final (lock, _, router) = await pumpLocked(tester);
    // Android hears of back only once the app runs.
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.tap(find.text('Forgot the code?'));
    await tester.pumpAndSettle();
    expect(handlesBack.last, isTrue);
    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    expect(find.byType(LockForgotView), findsNothing);
    expect(find.text('Enter the lock code'), findsOneWidget);
    expect(handlesBack.last, isFalse);

    await type(tester, '2580');
    router.push(Routes.settings);
    await tester.pumpAndSettle();
    final saved = lock.chooseCode();
    await tester.pumpAndSettle();
    expect(handlesBack.last, isTrue);
    await type(tester, '12');
    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    expect(await saved, isFalse);
    expect(find.byType(LockView), findsNothing);
    // The page behind did not move.
    expect(find.text('stub:${Routes.settings}'), findsOneWidget);
    expect(handlesBack.last, isTrue);
  });

  testWidgets('the screen reader is told: the lock and «Forgot the code?» are '
      'named pages', (tester) async {
    final semantics = tester.ensureSemantics();
    await pumpLocked(tester);
    // The page's own node (the forgotten-code page also has its heading).
    List<SemanticsData> nodes(String label) => [
      for (final e in find.bySemanticsLabel(label).evaluate())
        (e as RenderObjectElement).renderObject.debugSemantics!
            .getSemanticsData(),
    ];
    expect(
      nodes('App lock'),
      contains(
        isSemantics(label: 'App lock', scopesRoute: true, namesRoute: true),
      ),
    );
    await tester.tap(find.text('Forgot the code?'));
    await tester.pumpAndSettle();
    expect(
      nodes('Forgot the code?'),
      contains(
        isSemantics(
          label: 'Forgot the code?',
          scopesRoute: true,
          namesRoute: true,
        ),
      ),
    );
    semantics.dispose();
  });

  testWidgets('a sign-out that fails says so and stays on «Forgot the code?»; '
      'trying again signs out', (tester) async {
    final (lock, store, _) = await pumpLocked(tester);
    var failures = 1;
    Future<void> failing() async {
      if (failures-- > 0) throw StateError('keystore');
    }

    signOutHooks.add(failing);
    addTearDown(() => signOutHooks.remove(failing));
    await tester.tap(find.text('Forgot the code?'));
    await tester.pumpAndSettle();
    await tester.tap(find.text(testL10n.t('logout')));
    await tester.pumpAndSettle();
    expect(find.byType(LockForgotView), findsOneWidget);
    expect(find.text('The request failed. Try again.'), findsOneWidget);
    expect(store.state.session.signedIn, isTrue);
    expect(lock.enabled, isTrue);

    await tester.tap(find.text(testL10n.t('logout')));
    await tester.pumpAndSettle();
    expect(store.state.session.status, SessionStatus.signedOut);
    expect(find.byType(LockForgotView), findsNothing);
    expect(await storedLock(), isNull);
  });

  testWidgets('away from Lonora a cover hides the app; the field keeps its '
      'focus', (tester) async {
    final (lock, _, _) = await pumpLocked(tester);
    await type(tester, '2580');
    final page = tester.state<SecretPageState>(find.byType(SecretPage));
    page.field.requestFocus();
    await tester.pump();
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    await tester.pump();
    expect(find.byType(LockCover), findsOneWidget);
    expect(page.field.hasFocus, isTrue);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pump();
    expect(find.byType(LockCover), findsNothing);
    expect(lock.layer, LockLayer.none);
  });

  testWidgets('signed out, nothing covers the app', (tester) async {
    await pumpLocked(tester, signedIn: false);
    expect(find.byType(LockView), findsNothing);
    expect(find.byType(LockCover), findsNothing);
    expect(find.text('secret'), findsOneWidget);
  });

  testWidgets('«Forgot the code?» says what signing out does; signing out '
      'removes the lock and signs out', (tester) async {
    final semantics = tester.ensureSemantics();
    final (lock, store, _) = await pumpLocked(tester);
    await tester.tap(find.text('Forgot the code?'));
    await tester.pumpAndSettle();
    expect(find.text(testL10n.t('lk_forgotBody')), findsOneWidget);
    // Back (the ‹ circle) returns to the keypad.
    await tester.tap(find.bySemanticsLabel(testL10n.t('back')));
    await tester.pumpAndSettle();
    expect(find.text('Enter the lock code'), findsOneWidget);

    await tester.tap(find.text('Forgot the code?'));
    await tester.pumpAndSettle();
    // A slow sign-out: the app stays hidden until the session is gone.
    final logout = Completer<Object?>();
    api.on('POST /auth/logout', (_) => logout.future);
    await tester.tap(find.text(testL10n.t('logout')));
    await tester.pump(const Duration(milliseconds: 300));
    expect(find.byType(LockForgotView), findsOneWidget);
    expect(find.byType(LnSpinner), findsOneWidget);
    expect(find.semantics.byLabel('secret'), findsNothing);
    expect(await storedLock(), isNotNull);
    logout.complete(<String, Object?>{});
    await tester.pumpAndSettle();
    expect(store.state.session.status, SessionStatus.signedOut);
    expect(await storedLock(), isNull);
    expect(lock.enabled, isFalse);
    expect(find.byType(LockView), findsNothing);
    expect(find.byType(LockForgotView), findsNothing);
    semantics.dispose();
  });

  for (final (expired, kept) in [(false, false), (true, true)]) {
    testWidgets(
      expired
          ? 'an expired session keeps the lock for the next sign-in'
          : 'the owner signing out anywhere else removes the lock',
      (tester) async {
        final (lock, store, _) = await pumpLocked(tester);
        await store.dispatchAndWait(
          expired
              ? SignOutAction(expired: true, revoke: false)
              : SignOutAction(),
        );
        await tester.pumpAndSettle();
        expect(find.byType(LockView), findsNothing);
        expect(await storedLock(), kept ? isNotNull : isNull);
        expect(lock.settingsOwner, kept ? ownerKey : isNull);
      },
    );
  }

  group('goldens', () {
    for (final v in goldenVariants) {
      testWidgets('unlock ${v.name}', (tester) async {
        await withRealShadows(() async {
          await pumpLocked(
            tester,
            locale: v.locale,
            theme: v.theme,
            biometric: true,
          );
          await tester.tap(find.text('2'));
          await tester.tap(find.text('5'));
          await tester.pumpAndSettle();
          await expectLater(
            find.byType(WidgetsApp),
            matchesGoldenFile('goldens/lock_unlock_${v.name}.png'),
          );
        });
      });

      testWidgets('the phone\'s fingerprints changed ${v.name}', (
        tester,
      ) async {
        await withRealShadows(() async {
          await pumpLocked(
            tester,
            locale: v.locale,
            theme: v.theme,
            biometric: true,
          );
          phone.valid = false;
          await tester.tap(find.bySemanticsLabel(testL10n.t('lk_bio')));
          await tester.pumpAndSettle();
          await expectLater(
            find.byType(WidgetsApp),
            matchesGoldenFile('goldens/lock_bio_changed_${v.name}.png'),
          );
        });
      });

      testWidgets('forgot ${v.name}', (tester) async {
        await withRealShadows(() async {
          await pumpLocked(tester, locale: v.locale, theme: v.theme);
          await tester.tap(find.text(testL10n.t('lk_forgot')));
          await tester.pumpAndSettle();
          await expectLater(
            find.byType(WidgetsApp),
            matchesGoldenFile('goldens/lock_forgot_${v.name}.png'),
          );
        });
      });
    }

    // Each state in both directions and both themes.
    const pairs = [
      ('ar', AppThemeMode.light, 'light_ar'),
      ('en', AppThemeMode.dark, 'dark_en'),
    ];
    const crossed = [
      ('en', AppThemeMode.light, 'light_en'),
      ('ar', AppThemeMode.dark, 'dark_ar'),
    ];

    for (final (locale, theme, name) in pairs) {
      testWidgets('a wrong code $name', (tester) async {
        await withRealShadows(() async {
          await pumpLocked(tester, locale: locale, theme: theme);
          await type(tester, '1111');
          await expectLater(
            find.byType(WidgetsApp),
            matchesGoldenFile('goldens/lock_wrong_$name.png'),
          );
        });
      });

      testWidgets('the cool-down $name', (tester) async {
        await withRealShadows(() async {
          await pumpLocked(
            tester,
            locale: locale,
            theme: theme,
            until: now.add(const Duration(seconds: 25)),
          );
          await expectLater(
            find.byType(WidgetsApp),
            matchesGoldenFile('goldens/lock_cooldown_$name.png'),
          );
        });
      });

      testWidgets('a sign-out that failed $name', (tester) async {
        await withRealShadows(() async {
          await pumpLocked(tester, locale: locale, theme: theme);
          var fail = true;
          Future<void> failing() async {
            if (fail) throw StateError('keystore');
          }

          signOutHooks.add(failing);
          addTearDown(() => signOutHooks.remove(failing));
          await tester.tap(find.text(testL10n.t('lk_forgot')));
          await tester.pumpAndSettle();
          await tester.tap(find.text(testL10n.t('logout')));
          await tester.pumpAndSettle();
          await expectLater(
            find.byType(WidgetsApp),
            matchesGoldenFile('goldens/lock_forgot_error_$name.png'),
          );
          // Then it goes through.
          fail = false;
          await tester.tap(find.text(testL10n.t('logout')));
          await tester.pumpAndSettle();
          expect(find.byType(LockForgotView), findsNothing);
        });
      });

      testWidgets('the cover ${theme.name}', (tester) async {
        await pumpLocked(tester, locale: locale, theme: theme);
        await type(tester, '2580');
        tester.binding.handleAppLifecycleStateChanged(
          AppLifecycleState.inactive,
        );
        await tester.pump();
        await expectLater(
          find.byType(WidgetsApp),
          matchesGoldenFile('goldens/lock_cover_$name.png'),
        );
        tester.binding.handleAppLifecycleStateChanged(
          AppLifecycleState.resumed,
        );
        await tester.pump();
      });
    }

    for (final (locale, theme, name) in crossed) {
      testWidgets('a new code $name', (tester) async {
        await withRealShadows(() async {
          final (lock, _, _) = await pumpLocked(
            tester,
            stored: false,
            locale: locale,
            theme: theme,
          );
          lock.chooseCode().ignore();
          await tester.pumpAndSettle();
          await tester.tap(find.text('1'));
          await tester.pumpAndSettle();
          await expectLater(
            find.byType(WidgetsApp),
            matchesGoldenFile('goldens/lock_choose_$name.png'),
          );
        });
      });

      testWidgets('the codes do not match $name', (tester) async {
        await withRealShadows(() async {
          final (lock, _, _) = await pumpLocked(
            tester,
            stored: false,
            locale: locale,
            theme: theme,
          );
          lock.chooseCode().ignore();
          await tester.pumpAndSettle();
          await type(tester, '1234');
          await type(tester, '4321');
          await expectLater(
            find.byType(WidgetsApp),
            matchesGoldenFile('goldens/lock_mismatch_$name.png'),
          );
          await tester.tap(find.bySemanticsLabel(testL10n.t('sh_cancel')));
          await tester.pumpAndSettle();
          expect(find.byType(LockView), findsNothing);
        });
      });
    }
  });

  testWidgets('text at 1.3×: the keypad and «Forgot the code?» fit', (
    tester,
  ) async {
    tester.platformDispatcher.textScaleFactorTestValue = 1.3;
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
    for (final locale in ['ar', 'en']) {
      await pumpLocked(tester, locale: locale, biometric: true);
      expect(tester.takeException(), isNull);
      await tester.tap(find.text(testL10n.t('lk_forgot')));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
    }
  });

  test('every lock line is in Arabic and English', () {
    registerLockStrings(testL10n);
    for (final key in [
      'lk_title',
      'lk_enterCode',
      'lk_chooseCode',
      'lk_enterAgain',
      'lk_mismatch',
      'lk_forgot',
      'lk_forgotBody',
      'lk_forgotNote',
      'lk_bio',
      'lk_bioChanged',
    ]) {
      testL10n.setLocale(const Locale('ar'));
      final ar = testL10n.t(key);
      testL10n.setLocale(const Locale('en'));
      final en = testL10n.t(key);
      expect(ar, isNot(en), reason: key);
      expect(ar, isNot(key), reason: key);
    }
  });

  testWidgets('a lock line: the tries left in Arabic', (tester) async {
    testL10n.setLocale(const Locale('ar'));
    expect(
      lockMessage(testL10n, LockPrompt.wrong, triesLeft: 4),
      'رمز غير صحيح. بقيت 4 محاولات',
    );
    expect(
      lockMessage(testL10n, LockPrompt.wrong, triesLeft: 2),
      'رمز غير صحيح. بقيت محاولتان',
    );
    expect(
      lockMessage(testL10n, LockPrompt.wrong, triesLeft: 1),
      'رمز غير صحيح. بقيت محاولة واحدة',
    );
    expect(
      lockMessage(testL10n, LockPrompt.enterCode, coolDownSeconds: 9),
      'محاولات كثيرة. حاول بعد 9 ث',
    );
    testL10n.setLocale(const Locale('en'));
  });

  testWidgets('the cover and the keypad keep to the theme', (tester) async {
    await pumpLocked(tester, theme: AppThemeMode.dark);
    final box = tester.widget<ColoredBox>(
      find
          .descendant(
            of: find.byType(LockView),
            matching: find.byType(ColoredBox),
          )
          .first,
    );
    expect(box.color, LnPalette.dark.bg);
  });
}
