// Fakes and an app shell for the app lock's tests: a phone «fingerprint» that answers what the
// test says, a lock with a cheap digest, a stored lock, and the app's builder with the app's own
// overlays (appOverlays: the gate over the toasts, the call layers and the banners).
import 'dart:async';
import 'dart:convert';

import 'package:async_redux/async_redux.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:forui/forui.dart';
import 'package:go_router/go_router.dart';
import 'package:lonora/app/app.dart';
import 'package:lonora/design/design.dart';
import 'package:lonora/features/lock/app_lock.dart';
import 'package:lonora/features/lock/lock_code.dart';
import 'package:lonora/l10n/l10n.dart';
import 'package:lonora/state/app_state.dart';

import '../../design/harness.dart';
import '../settings_core/feature_harness.dart';

final ownerKey = lockOwner(testServer, testOwner.id);

/// The phone's fingerprint prompt: answers [answer] (true, false, or throws when null); its
/// key answers [keyValid] ([valid]: false once a fingerprint was added, null when it cannot
/// tell; or [keyAnswer] once the test completes it).
class FakeBiometrics extends LockBiometrics {
  bool canCheck = true;
  bool? answer = true;
  int prompts = 0;
  bool? valid = true;
  int keysMade = 0;
  int keysChecked = 0;
  int keysDeleted = 0;
  Completer<bool?>? keyAnswer;

  /// Runs while the prompt is up (the phone's lifecycle changes, a gate).
  Future<void> Function()? during;

  @override
  Future<bool> available() async => canCheck;

  @override
  Future<bool> confirm(L10n l10n) async {
    prompts++;
    await during?.call();
    final a = answer;
    if (a == null) throw StateError('cancelled');
    return a;
  }

  @override
  Future<void> createKey() async => keysMade++;

  @override
  Future<bool?> keyValid() async {
    keysChecked++;
    final answer = keyAnswer;
    return answer == null ? valid : await answer.future;
  }

  @override
  Future<void> deleteKey() async => keysDeleted++;
}

/// A lock whose digest costs 2 rounds and runs on this isolate (with no [bootClock], only the
/// phone's clock measures the time away; [monotonic] keeps the cool-down).
AppLockController testLock({
  FakeBiometrics? biometrics,
  DateTime Function()? clock,
  Duration Function()? monotonic,
  Future<int?> Function()? bootClock,
  LockVault vault = const LockVault(),
}) => AppLockController(
  vault: vault,
  biometrics: biometrics ?? FakeBiometrics(),
  hash: (code, salt, rounds) async => lockDigest(code, salt, rounds),
  clock: clock,
  monotonic: monotonic,
  bootClock: bootClock,
  rounds: 2,
);

/// A lock with [code], as a phone that set it earlier keeps it.
LockSettings testSettings(
  String code, {
  String? owner,
  bool biometric = false,
  int after = 60,
  int tries = 0,
  DateTime? until,
}) {
  final salt = newLockSalt();
  return LockSettings(
    owner: owner ?? ownerKey,
    salt: salt,
    digest: lockDigest(code, salt, 2),
    rounds: 2,
    biometric: biometric,
    after: after,
    tries: tries,
    until: until,
  );
}

/// Puts a lock with [code] in the (mock) secure storage, as a phone that set it earlier.
Future<void> storeLock(
  String code, {
  String? owner,
  bool biometric = false,
  int after = 60,
  int tries = 0,
  DateTime? until,
}) => const LockVault().write(
  testSettings(
    code,
    owner: owner,
    biometric: biometric,
    after: after,
    tries: tries,
    until: until,
  ),
);

/// What secure storage holds for the lock, decoded (null when nothing).
Future<Map<String, dynamic>?> storedLock() async {
  final raw = await const FlutterSecureStorage().read(key: LockVault.key);
  return raw == null ? null : jsonDecode(raw) as Map<String, dynamic>;
}

/// [featureApp] with LonoraApp's overlays ([appOverlays]: the lock over the toaster, the call
/// layers, the banners and the pages).
Widget lockApp(
  Store<AppState> store,
  AppLockController lock,
  GoRouter router,
) => StoreProvider<AppState>(
  store: store,
  child: StoreConnector<AppState, ({AppThemeMode mode, String locale})>(
    converter: (s) =>
        (mode: s.state.prefs.themeMode, locale: s.state.prefs.locale),
    builder: (context, vm) {
      final locale = Locale(vm.locale);
      testL10n.setLocale(locale);
      final dark = vm.mode == AppThemeMode.dark;
      final palette = dark ? LnPalette.dark : LnPalette.light;
      return MaterialApp.router(
        debugShowCheckedModeBanner: false,
        routerConfig: router,
        locale: locale,
        supportedLocales: L10n.supportedLocales,
        localizationsDelegates: [
          testL10n.delegate,
          GlobalMaterialLocalizations.delegate,
          GlobalWidgetsLocalizations.delegate,
          GlobalCupertinoLocalizations.delegate,
          ...FLocalizations.localizationsDelegates,
        ],
        theme: lnMaterialTheme(
          palette,
          fontFamily: testFontFamily,
          fontFamilyFallback: testFontFallback,
        ),
        builder: (context, child) => LnTheme(
          data: testTheme(dark ? Brightness.dark : Brightness.light),
          child: FTheme(
            data: lnForuiTheme(
              palette,
              fontFamily: testFontFamily,
              fontFamilyFallback: testFontFallback,
            ),
            child: appOverlays(
              lock: lock,
              navigatorKey: router.routerDelegate.navigatorKey,
              child: child ?? const SizedBox.shrink(),
            ),
          ),
        ),
      );
    },
  ),
);
