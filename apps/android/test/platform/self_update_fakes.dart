// Fakes of the automatic update's tests: MainActivity's `ai.lonora.android/updates` channel (a
// mock handler, so the real channel calls and their arguments are what is checked), an APK's
// bytes and its release.
import 'dart:async';
import 'dart:io';

import 'package:crypto/crypto.dart' as crypto;
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/platform/updates/update_service.dart';

const pkg = 'ai.lonora.android';
final signer = 'ab' * 32;
final apkBytes = Uint8List.fromList(
  List.generate(300000, (i) => (i * 7 + i ~/ 251) % 256),
);
final apkSha = crypto.sha256.convert(apkBytes).toString();
final apkUrl = Uri.parse('https://lonora.io/download/lonora-android-1.2.0.apk');

UpdateInfo release({
  int code = 12,
  String? sha256,
  bool noSha = false,
  String? signerSha256,
}) => UpdateInfo(
  versionName: '1.2.0',
  versionCode: code,
  notes: 'إصلاحات',
  downloadUrl: apkUrl,
  sha256: noSha ? null : (sha256 ?? apkSha),
  signerSha256: signerSha256,
);

/// MainActivity's side of `ai.lonora.android/updates`.
class FakeAndroid {
  int sdk = 34;
  bool canRequestInstalls = true;
  bool supported = true;

  /// What `inspectApk` reads; null answers `invalid_apk`.
  Map<String, Object?>? archive = {
    'package': pkg,
    'versionCode': 12,
    'certSha256': ['ab' * 32],
    'sameSigner': true,
  };

  /// null: the install succeeds, so Android replaces the app and no answer ever comes.
  String? installAnswer;

  /// While set, `inspectApk` waits for it.
  Completer<void>? inspecting;
  final calls = <MethodCall>[];

  List<String> get installs => [
    for (final c in calls)
      if (c.method == 'install') (c.arguments as Map)['path'] as String,
  ];
  int count(String method) => calls.where((c) => c.method == method).length;

  Future<Object?> handle(MethodCall call) async {
    calls.add(call);
    switch (call.method) {
      case 'installState':
        return {
          'sdk': sdk,
          'canRequestInstalls': canRequestInstalls,
          'selfUpdateSupported': supported,
          'installerPackage': null,
        };
      case 'openInstallSettings':
        return null;
      case 'inspectApk':
        await inspecting?.future;
        final a = archive;
        if (a == null) throw PlatformException(code: 'invalid_apk');
        return a;
      case 'install':
        // As UpdateInstaller.kt: only the bytes with the SHA-256 Dart verified are committed.
        final args = call.arguments as Map;
        final bytes = await File(args['path'] as String).readAsBytes();
        if ('${crypto.sha256.convert(bytes)}' != args['sha256']) {
          return {'status': 'failure', 'code': 4, 'message': 'SHA-256'};
        }
        final answer = installAnswer;
        if (answer == null) return Completer<Object?>().future;
        return {'status': answer, 'code': 3, 'message': 'no'};
    }
    throw MissingPluginException();
  }
}

/// Polls [ok] while real I/O runs (the engine hashes and moves real files).
Future<void> until(bool Function() ok, {String? reason}) async {
  for (var i = 0; i < 500 && !ok(); i++) {
    await Future<void>.delayed(const Duration(milliseconds: 5));
  }
  expect(ok(), isTrue, reason: reason);
}

/// Lets a step that should do nothing more run to its end.
Future<void> settle() =>
    Future<void>.delayed(const Duration(milliseconds: 150));
