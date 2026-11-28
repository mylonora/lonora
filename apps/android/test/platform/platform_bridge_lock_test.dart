// PlatformBridge's calls for the app lock on MainActivity's `ai.lonora.android/platform`
// channel: the boot clock and the fingerprint key (LockKey.kt), under the names MainActivity
// answers, and null where the channel is missing.
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/platform/platform_bridge.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final messenger =
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
  tearDown(
    () => messenger.setMockMethodCallHandler(PlatformBridge.channel, null),
  );

  const methods = [
    'elapsedRealtime',
    'biometricKeyCreate',
    'biometricKeyValid',
    'biometricKeyDelete',
  ];

  test(
    'the boot clock and the fingerprint key, as the channel answers',
    () async {
      final calls = <String>[];
      messenger.setMockMethodCallHandler(PlatformBridge.channel, (call) async {
        calls.add(call.method);
        return switch (call.method) {
          'elapsedRealtime' => 86400000,
          'biometricKeyValid' => false,
          _ => null,
        };
      });
      expect(await PlatformBridge.sinceBoot(), 86400000);
      await PlatformBridge.biometricKeyCreate();
      expect(await PlatformBridge.biometricKeyValid(), isFalse);
      await PlatformBridge.biometricKeyDelete();
      expect(calls, methods);
    },
  );

  test('without the channel: no answer', () async {
    expect(await PlatformBridge.sinceBoot(), isNull);
    expect(await PlatformBridge.biometricKeyValid(), isNull);
    await PlatformBridge.biometricKeyCreate();
    await PlatformBridge.biometricKeyDelete();
  });

  test('MainActivity answers each of them', () {
    final activity = File(
      'android/app/src/main/kotlin/ai/lonora/android/MainActivity.kt',
    ).readAsStringSync();
    for (final method in methods) {
      expect(activity, contains('"$method" ->'), reason: method);
    }
  });
}
