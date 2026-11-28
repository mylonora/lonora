// The app's own lock (AppLock.controller) and LockBiometrics as the app builds them, on
// MainActivity's `ai.lonora.android/platform` channel: the boot clock read on leaving and on the
// way back, and the fingerprint key made, checked and removed there.
import 'package:flutter/widgets.dart' show AppLifecycleState;
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/features/lock/app_lock.dart';
import 'package:lonora/platform/platform_bridge.dart';

import 'lock_harness.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final messenger =
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
  late List<String> calls;
  // Milliseconds since the phone started, and what the fingerprint key answers.
  late int boot;
  late bool? valid;

  setUp(() {
    FlutterSecureStorage.setMockInitialValues({});
    calls = [];
    boot = 7200000;
    valid = true;
    messenger.setMockMethodCallHandler(PlatformBridge.channel, (call) async {
      calls.add(call.method);
      return switch (call.method) {
        'elapsedRealtime' => boot,
        'biometricKeyValid' => valid,
        _ => null,
      };
    });
  });
  tearDown(
    () => messenger.setMockMethodCallHandler(PlatformBridge.channel, null),
  );

  /// Until [done] (the digest runs on another isolate), at most 10 s.
  Future<void> until(bool Function() done) async {
    for (var i = 0; i < 1000 && !done(); i++) {
      await Future<void>.delayed(const Duration(milliseconds: 10));
    }
  }

  test('LockBiometrics makes, checks and removes its key there', () async {
    final biometrics = LockBiometrics();
    await biometrics.createKey();
    valid = false;
    expect(await biometrics.keyValid(), isFalse);
    valid = null;
    expect(await biometrics.keyValid(), isNull);
    await biometrics.deleteKey();
    expect(calls, [
      'biometricKeyCreate',
      'biometricKeyValid',
      'biometricKeyValid',
      'biometricKeyDelete',
    ]);
  });

  test('the app\'s lock: 2 h away by the boot clock (seconds by the phone\'s '
      'clock) asks the code, and an invalidated fingerprint key is not '
      'offered', () async {
    await storeLock('2580', biometric: true);
    final lock = AppLock.controller;
    await lock.load();
    lock.session(owner: ownerKey, signedOut: false);
    for (final d in '2580'.split('')) {
      lock.press(d);
    }
    await until(() => lock.layer == LockLayer.none);
    expect(lock.layer, LockLayer.none);
    // Checked as the lock closed at launch.
    expect(calls, ['biometricKeyValid']);
    expect(lock.offersBiometric, isTrue);
    calls.clear();

    lock.lifecycle(AppLifecycleState.inactive);
    lock.lifecycle(AppLifecycleState.hidden);
    lock.lifecycle(AppLifecycleState.paused);
    await until(() => calls.isNotEmpty);
    expect(calls, ['elapsedRealtime']);
    boot += const Duration(hours: 2).inMilliseconds;
    valid = false;
    lock.lifecycle(AppLifecycleState.hidden);
    lock.lifecycle(AppLifecycleState.inactive);
    lock.lifecycle(AppLifecycleState.resumed);
    expect(lock.layer, LockLayer.cover);
    await until(() => calls.contains('biometricKeyDelete'));
    expect(calls, [
      'elapsedRealtime',
      'elapsedRealtime',
      'biometricKeyValid',
      'biometricKeyDelete',
    ]);
    expect(lock.layer, LockLayer.keypad);
    expect(lock.biometric, isFalse);
    expect(lock.prompt, LockPrompt.biometricsChanged);
  });
}
