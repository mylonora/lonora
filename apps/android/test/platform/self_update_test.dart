// The lonora.io build's automatic update (lib/platform/updates/self_update.dart) against fakes:
// MainActivity's `ai.lonora.android/updates` channel (a mock handler, so the real channel calls
// and their arguments are what is checked), the download, the connection, the clock, device
// prefs and a temporary folder for the app's private files. The real download runs against a
// loopback HTTP server: resume with Range, a server that ignores it, 416, redirects.
import 'dart:async';
import 'dart:convert' show latin1;
import 'dart:io';

import 'package:connectivity_plus/connectivity_plus.dart';
import 'package:crypto/crypto.dart' as crypto;
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/features/voice/voice_api.dart';
import 'package:lonora/platform/install_guard.dart';
import 'package:lonora/platform/updates/self_update.dart';
import 'package:lonora/platform/updates/update_service.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'self_update_fakes.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final messenger =
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
  final auto = SelfUpdate.instance;

  late FakeAndroid android;
  late Directory root;
  late SharedPreferences prefs;
  late List<Uri> downloads;
  late List<UpdateInfo> notices;
  late List<ConnectivityResult> net;
  late StreamController<List<ConnectivityResult>> netChanges;
  late DateTime now;
  late int build;
  late List<int> served;
  late bool? explainAnswer;
  late int explained;

  Directory updates() => Directory('${root.path}/updates');
  File apk([int code = 12]) => File('${updates().path}/lonora-$code.apk');

  /// The engine's seams, as after a fresh start of the app (state in [prefs] and [root]).
  Future<void> configure() async {
    await auto.resetForTest();
    auto
      ..playBuild = false
      ..prefs = (() => prefs)
      ..directory = (() async => updates())
      ..current = (() => (build: build, package: pkg))
      ..clock = (() => now)
      ..network = (() async => net)
      ..networkChanges = (() => netChanges.stream)
      ..download = (url, part) async {
        downloads.add(url);
        await part.writeAsBytes(served);
      }
      ..explain = (() async {
        explained++;
        return explainAnswer;
      })
      ..fallback = notices.add;
  }

  setUp(() async {
    SharedPreferences.setMockInitialValues({});
    prefs = await SharedPreferences.getInstance();
    root = Directory.systemTemp.createTempSync('lonora_self_update');
    android = FakeAndroid();
    messenger.setMockMethodCallHandler(UpdateChannel.channel, android.handle);
    downloads = [];
    notices = [];
    net = [ConnectivityResult.wifi];
    netChanges = StreamController.broadcast();
    now = DateTime(2026, 11, 28, 10);
    build = 11;
    served = apkBytes;
    explainAnswer = true;
    explained = 0;
    await configure();
  });

  tearDown(() async {
    // A step still running would reach the next test's fakes; one waiting on a successful
    // install never ends, and never goes on.
    if (android.installAnswer != null || android.installs.isEmpty) {
      await auto.idle;
    }
    await auto.resetForTest();
    messenger.setMockMethodCallHandler(UpdateChannel.channel, null);
    VoiceCalls.active.value = false;
    await netChanges.close();
    root.deleteSync(recursive: true);
  });

  /// Offers [info] and waits until the step it started is over.
  Future<bool> offerAndSettle([UpdateInfo? info]) async {
    final taken = await auto.offer(info ?? release());
    await settle();
    return taken;
  }

  group('the channel', () {
    test('speaks the contract MainActivity implements', () async {
      final state = await UpdateChannel.installState();
      expect(state?.sdk, 34);
      expect(state?.canRequestInstalls, isTrue);
      expect(state?.selfUpdateSupported, isTrue);

      await UpdateChannel.openInstallSettings();
      expect(android.calls.last.method, 'openInstallSettings');

      android.archive = {
        'package': pkg,
        'versionCode': 12,
        'certSha256': [List.filled(32, 'AB').join(':'), 'cd' * 32],
        'sameSigner': true,
      };
      final read = await UpdateChannel.inspectApk('/data/x/files/a.apk');
      expect(android.calls.last.arguments, {'path': '/data/x/files/a.apk'});
      expect(read?.package, pkg);
      expect(read?.versionCode, 12);
      expect(read?.certSha256, ['ab' * 32, 'cd' * 32], reason: 'hex, any case');
      expect(read?.sameSigner, isTrue);

      android.archive = null;
      expect(await UpdateChannel.inspectApk('/x.apk'), isNull);

      final file = File('${root.path}/a.apk')..writeAsBytesSync(apkBytes);
      for (final answer in ['pending_user_action', 'deferred']) {
        android.installAnswer = answer;
        expect(await UpdateChannel.install(file.path, apkSha), answer);
        expect(android.calls.last.arguments, {
          'path': file.path,
          'sha256': apkSha,
        });
      }
    });

    test('without MainActivity nothing is possible', () async {
      messenger.setMockMethodCallHandler(UpdateChannel.channel, null);
      expect(await UpdateChannel.installState(), isNull);
      expect(await UpdateChannel.inspectApk('/x.apk'), isNull);
      expect(await UpdateChannel.install('/x.apk', apkSha), 'failure');
      expect(await auto.offer(release()), isFalse);
    });
  });

  group('the automatic update', () {
    test('a newer release downloads on Wi-Fi, is verified and installs once the app goes to the '
        'background', () async {
      expect(await offerAndSettle(), isTrue);
      expect(downloads, [apkUrl]);
      expect(apk().readAsBytesSync(), apkBytes);
      expect(android.count('inspectApk'), 1);
      expect(
        (android.calls.firstWhere((c) => c.method == 'inspectApk').arguments
            as Map)['path'],
        apk().path,
        reason: 'inside the app\'s private files',
      );
      expect(auto.handles(release()), isTrue);
      expect(android.installs, isEmpty, reason: 'not while the owner is here');

      auto.foregrounded();
      await settle();
      expect(android.installs, isEmpty);

      auto.backgrounded();
      await until(() => android.installs.isNotEmpty);
      expect(android.installs, [apk().path]);
      expect(downloads, hasLength(1), reason: 'verified once, not again');
      expect(notices, isEmpty);
    });

    test('left to the notice: the Play build, no SHA-256, Android 11, Play, not newer, '
        'http', () async {
      Future<bool> offered(UpdateInfo info) async {
        final taken = await auto.offer(info);
        await settle();
        return taken;
      }

      auto.playBuild = true;
      expect(await offered(release()), isFalse);
      auto.playBuild = false;
      expect(await offered(release(noSha: true)), isFalse);
      expect(
        await offered(
          const UpdateInfo(versionName: '', versionCode: 13, viaStore: true),
        ),
        isFalse,
      );
      expect(await offered(release(code: 11)), isFalse);
      expect(
        await offered(
          UpdateInfo(
            versionName: '1.2.0',
            versionCode: 12,
            downloadUrl: Uri.parse('http://lonora.io/x.apk'),
            sha256: apkSha,
          ),
        ),
        isFalse,
      );
      android
        ..sdk = 30
        ..supported = false;
      expect(await offered(release()), isFalse);
      expect(downloads, isEmpty);
      expect(android.installs, isEmpty);
    });

    test('the Play build ignores even a pending update', () async {
      await offerAndSettle();
      auto.playBuild = true;
      auto.backgrounded();
      await settle();
      expect(android.installs, isEmpty);
    });

    test('away from Wi-Fi it waits three days, then downloads; Wi-Fi coming back starts it at once', () async {
      net = [ConnectivityResult.mobile];
      expect(await offerAndSettle(), isTrue);
      expect(downloads, isEmpty);

      now = now.add(const Duration(days: 2));
      auto.foregrounded();
      await settle();
      expect(downloads, isEmpty);

      net = [ConnectivityResult.wifi];
      netChanges.add(net);
      await until(() => downloads.isNotEmpty);
      await auto.idle;
      expect(apk().existsSync(), isTrue);
    });

    test('after three days mobile data is used; without a connection nothing starts', () async {
      net = [ConnectivityResult.none];
      await offerAndSettle();
      now = now.add(const Duration(days: 4));
      auto.foregrounded();
      await settle();
      expect(downloads, isEmpty);

      net = [ConnectivityResult.mobile];
      auto.foregrounded();
      await until(() => downloads.isNotEmpty);
    });

    test('an interrupted download keeps what arrived and goes on from there at the next try', () async {
      final parts = <int>[];
      var calls = 0;
      auto.download = (url, part) async {
        calls++;
        parts.add(part.existsSync() ? part.lengthSync() : 0);
        if (calls == 1) {
          await part.writeAsBytes(apkBytes.sublist(0, 1000));
          throw const HttpException('Connection closed while receiving data');
        }
        await part.writeAsBytes(apkBytes.sublist(1000), mode: FileMode.append);
      };
      await offerAndSettle();
      expect(apk().existsSync(), isFalse);
      expect(File('${apk().path}.part').lengthSync(), 1000);
      expect(android.count('inspectApk'), 0, reason: 'not a bad file');

      auto.foregrounded();
      await until(() => apk().existsSync());
      expect(parts, [0, 1000]);
      expect(apk().readAsBytesSync(), apkBytes);
      auto.backgrounded();
      await until(() => android.installs.isNotEmpty);
    });

    test('a file with another SHA-256 is deleted, never installed, fetched again later; the '
        'third hands over to the notice', () async {
      served = Uint8List.fromList([...apkBytes]..[5000] ^= 1);
      await offerAndSettle();
      expect(downloads, hasLength(1));
      expect(updates().listSync(), isEmpty, reason: 'deleted');
      expect(android.count('inspectApk'), 0);

      auto.backgrounded();
      await settle();
      expect(downloads, hasLength(1), reason: 'later, not at once');
      expect(android.installs, isEmpty);

      // Nor sooner after a restart (and the next check offers it again).
      await configure();
      await auto.start();
      expect(await offerAndSettle(), isTrue);
      expect(downloads, hasLength(1));

      for (final expected in [2, 3]) {
        now = now.add(SelfUpdate.retryAfter);
        auto.foregrounded();
        await until(() => downloads.length == expected);
        await settle();
      }
      expect(android.installs, isEmpty);
      expect(notices.map((n) => n.versionCode), [12]);
      expect(notices.single.notes, 'إصلاحات');
      expect(auto.handles(release()), isFalse);

      now = now.add(const Duration(days: 1));
      auto.foregrounded();
      await settle();
      expect(downloads, hasLength(3), reason: 'given up for this version');
      expect(await auto.offer(release()), isFalse, reason: 'the notice stays');
    });

    for (final bad in <(String, Map<String, Object?>?, String?)>[
      (
        'another package',
        {
          'package': 'ai.lonora.mobile',
          'versionCode': 12,
          'certSha256': ['ab' * 32],
          'sameSigner': true,
        },
        null,
      ),
      (
        'another signer',
        {
          'package': pkg,
          'versionCode': 12,
          'certSha256': ['ef' * 32],
          'sameSigner': false,
        },
        null,
      ),
      (
        'an older version',
        {
          'package': pkg,
          'versionCode': 11,
          'certSha256': ['ab' * 32],
          'sameSigner': true,
        },
        null,
      ),
      (
        'another version than the manifest names',
        {
          'package': pkg,
          'versionCode': 13,
          'certSha256': ['ab' * 32],
          'sameSigner': true,
        },
        null,
      ),
      ('an unreadable archive', null, null),
      (
        'a signer the manifest does not name',
        {
          'package': pkg,
          'versionCode': 12,
          'certSha256': ['ab' * 32],
          'sameSigner': true,
        },
        'cd' * 32,
      ),
    ]) {
      test(
        '${bad.$1}: deleted, never installed, and the notice at once (the same bytes would '
        'come again)',
        () async {
          android.archive = bad.$2;
          await offerAndSettle(release(signerSha256: bad.$3));
          expect(android.count('inspectApk'), 1);
          expect(updates().existsSync(), isFalse);
          expect(notices.map((n) => n.versionCode), [12]);
          auto.backgrounded();
          now = now.add(const Duration(days: 1));
          auto.foregrounded();
          await settle();
          expect(android.installs, isEmpty);
          expect(downloads, hasLength(1), reason: 'not fetched again');
        },
      );
    }

    test('the manifest\'s signer, when it is the APK\'s, passes', () async {
      await offerAndSettle(release(signerSha256: signer));
      auto.backgrounded();
      await until(() => android.installs.isNotEmpty);
    });

    test('after a key rotation the manifest\'s signer (the original key) is in the APK\'s '
        'lineage: it passes', () async {
      android.archive = {
        ...android.archive!,
        'certSha256': [signer, 'cd' * 32],
      };
      await offerAndSettle(release(signerSha256: signer));
      auto.backgrounded();
      await until(() => android.installs.isNotEmpty);
    });

    test('«install unknown apps» is asked for once, in front, behind Lonora\'s explanation; '
        'granted, the update installs in the background', () async {
      android.canRequestInstalls = false;
      VoiceCalls.active.value = true;
      await offerAndSettle();
      expect(explained, 0, reason: 'not during a call');
      VoiceCalls.active.value = false;

      auto.backgrounded();
      await settle();
      expect(explained, 0, reason: 'not while the app is away');

      auto.foregrounded();
      await until(() => android.count('openInstallSettings') == 1);
      expect(explained, 1);
      expect(prefs.getBool('lonora.update.installAsked'), isTrue);

      // Android's page covers the app; the answer is read when the owner is back.
      auto.backgrounded();
      await settle();
      expect(notices, isEmpty);
      android.canRequestInstalls = true;
      auto.foregrounded();
      await settle();
      expect(android.installs, isEmpty);
      auto.backgrounded();
      await until(() => android.installs.isNotEmpty);
      expect(explained, 1);
    });

    test('«ليس الآن»: today\'s notice, and it is not asked again', () async {
      android.canRequestInstalls = false;
      explainAnswer = false;
      await offerAndSettle();
      expect(explained, 1);
      expect(android.count('openInstallSettings'), 0);
      expect(notices.map((n) => n.versionCode), [12]);
      expect(updates().existsSync(), isFalse, reason: 'its file is gone');

      expect(await offerAndSettle(release(code: 13)), isFalse);
      expect(explained, 1);
      expect(
        downloads,
        hasLength(1),
        reason: 'the next version is not downloaded',
      );
    });

    test('permission left off in Android\'s page: today\'s notice', () async {
      android.canRequestInstalls = false;
      await offerAndSettle();
      auto.backgrounded();
      auto.foregrounded();
      await until(() => notices.isNotEmpty);
      expect(android.installs, isEmpty);
    });

    test(
      'no screen for the explanation yet: asked at the next return',
      () async {
        android.canRequestInstalls = false;
        explainAnswer = null;
        await offerAndSettle();
        expect(explained, 1);
        expect(prefs.getBool('lonora.update.installAsked'), isNull);
        explainAnswer = true;
        auto.foregrounded();
        await until(() => android.count('openInstallSettings') == 1);
      },
    );

    test('never during a call; once it ends, while the app is still away, it installs', () async {
      await offerAndSettle();
      VoiceCalls.active.value = true;
      auto.backgrounded();
      await settle();
      expect(android.installs, isEmpty);
      VoiceCalls.active.value = false;
      await until(() => android.installs.isNotEmpty);
    });

    test(
      'never while an order sheet is open or an order is on its way',
      () async {
        await offerAndSettle();
        final sheet = Completer<void>();
        final open = InstallGuard.hold(() => sheet.future);
        expect(InstallGuard.active, isTrue);
        auto.backgrounded();
        await settle();
        expect(android.installs, isEmpty);
        sheet.complete();
        await open;
        expect(InstallGuard.active, isFalse);
        await until(() => android.installs.isNotEmpty);
      },
    );

    for (final answer in ['pending_user_action', 'failure', 'aborted']) {
      test('$answer: today\'s notice, the file deleted', () async {
        android.installAnswer = answer;
        await offerAndSettle();
        auto.backgrounded();
        await until(() => notices.isNotEmpty);
        expect(android.installs, hasLength(1));
        expect(notices.single.versionCode, 12);
        expect(notices.single.downloadUrl, apkUrl);
        expect(updates().existsSync(), isFalse);

        auto
          ..foregrounded()
          ..backgrounded();
        await settle();
        expect(android.installs, hasLength(1), reason: 'not tried again');
        expect(notices, hasLength(1));
      });
    }

    test('it survives a restart: a verified update installs at the first background, not while '
        'the owner is in front', () async {
      await offerAndSettle();
      expect(
        prefs.getString('lonora.update.auto'),
        contains('"verified":true'),
      );

      await configure(); // the app was closed before it went to the background
      await auto.start();
      await settle();
      expect(android.installs, isEmpty, reason: 'the owner just opened it');
      auto.backgrounded();
      await until(() => android.installs.isNotEmpty);
      expect(downloads, hasLength(1), reason: 'not downloaded again');
      expect(notices, isEmpty);
    });

    test('the install is of the bytes verified: the manifest\'s SHA-256 goes with it, and a file '
        'changed since is not installed', () async {
      await offerAndSettle();
      apk().writeAsBytesSync([...apkBytes]..[7] ^= 1);
      auto.backgrounded();
      await until(() => notices.isNotEmpty);
      final call = android.calls.lastWhere((c) => c.method == 'install');
      expect(call.arguments, {'path': apk().path, 'sha256': apkSha});
      expect(updates().existsSync(), isFalse);
    });

    test('deferred (Lonora came back to the front before the commit): no notice, the next '
        'background installs', () async {
      android.installAnswer = 'deferred';
      await offerAndSettle();
      auto.backgrounded();
      await until(() => android.installs.isNotEmpty);
      await settle();
      expect(notices, isEmpty);
      expect(auto.handles(release()), isTrue);
      expect(apk().existsSync(), isTrue, reason: 'kept, verified');

      auto.foregrounded();
      await settle();
      expect(android.installs, hasLength(1), reason: 'not while in front');
      android.installAnswer = null;
      auto.backgrounded();
      await until(() => android.installs.length == 2);
      expect(downloads, hasLength(1));
      expect(android.count('inspectApk'), 1);
    });

    test('a release still not installed a week after it was first seen: the notice too, and '
        'the automatic update goes on', () async {
      net = [ConnectivityResult.none];
      expect(await offerAndSettle(), isTrue);
      now = now.add(const Duration(days: 6));
      expect(await offerAndSettle(), isTrue);
      now = now.add(const Duration(days: 1));
      expect(
        await offerAndSettle(),
        isFalse,
        reason: 'the caller announces it',
      );
      expect(auto.handles(release()), isTrue);
      net = [ConnectivityResult.wifi];
      netChanges.add(net);
      await until(() => apk().existsSync());
      auto.backgrounded();
      await until(() => android.installs.isNotEmpty);
    });

    test('a download cut by a restart resumes at the next start, then waits for the '
        'background', () async {
      auto.download = (url, part) async {
        await part.writeAsBytes(apkBytes.sublist(0, 1000));
        throw const HttpException('killed');
      };
      await offerAndSettle();
      await configure();
      auto.download = (url, part) async {
        downloads.add(url);
        expect(part.lengthSync(), 1000);
        await part.writeAsBytes(apkBytes.sublist(1000), mode: FileMode.append);
      };
      unawaited(auto.start());
      await until(() => apk().existsSync());
      await settle();
      expect(
        android.installs,
        isEmpty,
        reason: 'only an update verified before the start',
      );
      auto.backgrounded();
      await until(() => android.installs.isNotEmpty);
    });

    test('once installed, its file and state go', () async {
      await offerAndSettle();
      build = 12;
      await configure();
      await auto.start();
      expect(prefs.getString('lonora.update.auto'), isNull);
      expect(updates().existsSync(), isFalse);
      expect(android.installs, isEmpty);
    });

    test('a newer manifest replaces the pending one and its file', () async {
      await offerAndSettle();
      final newer = Uint8List.fromList([...apkBytes, 1, 2, 3]);
      served = newer;
      android.archive = {...android.archive!, 'versionCode': 13};
      await offerAndSettle(
        release(code: 13, sha256: crypto.sha256.convert(newer).toString()),
      );
      expect(apk().existsSync(), isFalse);
      expect(apk(13).readAsBytesSync(), newer);
    });

    test('a release offered while a step runs replaces the pending one after that step, never '
        'before it is over', () async {
      android.inspecting = Completer<void>();
      expect(await auto.offer(release()), isTrue);
      await until(() => android.count('inspectApk') == 1);

      // Republished meanwhile: the same version, other bytes.
      final other = Uint8List.fromList([...apkBytes, 7]);
      final otherSha = crypto.sha256.convert(other).toString();
      served = other;
      expect(await auto.offer(release(sha256: otherSha)), isTrue);
      expect(auto.handles(release(sha256: otherSha)), isTrue);
      expect(auto.handles(release()), isFalse);
      android.inspecting!.complete();
      await until(() => android.count('inspectApk') == 2);
      await auto.idle;
      final state = prefs.getString('lonora.update.auto')!;
      expect(state, contains(otherSha));
      expect(state, contains('"verified":true'));
      expect(apk().readAsBytesSync(), other);
      expect(downloads, hasLength(2));

      auto.backgrounded();
      await until(() => android.installs.isNotEmpty);
      final call = android.calls.lastWhere((c) => c.method == 'install');
      expect((call.arguments as Map)['sha256'], otherSha);
    });
  });

  group('downloadApk', () {
    late ApkServer server;
    late File part;

    setUp(() async {
      final overrides = HttpOverrides.current;
      HttpOverrides.global =
          null; // an in-process loopback server, nothing else
      addTearDown(() => HttpOverrides.global = overrides);
      server = ApkServer(apkBytes);
      await server.start();
      addTearDown(server.close);
      part = File('${root.path}/lonora-12.apk.part');
    });

    test(
      'a cut connection keeps what arrived; the next call asks for the rest',
      () async {
        server.cutAfter = 100000;
        await expectLater(
          downloadApk(server.url('/lonora.apk'), part),
          throwsA(isA<HttpException>()),
        );
        expect(part.lengthSync(), 100000);
        await downloadApk(server.url('/lonora.apk'), part);
        expect(server.ranges, [null, 'bytes=100000-']);
        expect(part.readAsBytesSync(), apkBytes);
      },
    );

    test(
      'a server that ignores Range sends the whole file: it starts over',
      () async {
        part.writeAsBytesSync(apkBytes.sublist(0, 500));
        server.ignoreRange = true;
        await downloadApk(server.url('/lonora.apk'), part);
        expect(server.ranges, ['bytes=500-']);
        expect(part.readAsBytesSync(), apkBytes);
      },
    );

    test('a part that no longer fits the file (416) is dropped', () async {
      part.writeAsBytesSync([...apkBytes, 9]);
      await expectLater(
        downloadApk(server.url('/lonora.apk'), part),
        throwsA(isA<HttpException>()),
      );
      expect(part.existsSync(), isFalse);
      await downloadApk(server.url('/lonora.apk'), part);
      expect(part.readAsBytesSync(), apkBytes);
    });

    test('redirects are followed, never from https to http', () async {
      await downloadApk(server.url('/moved'), part);
      expect(part.readAsBytesSync(), apkBytes);
      expect(server.paths, ['/moved', '/lonora.apk']);
      expect(
        redirectAllowed(apkUrl, Uri.parse('http://cdn.example.com/a.apk')),
        isFalse,
      );
      expect(
        redirectAllowed(apkUrl, Uri.parse('https://cdn.example.com/a.apk')),
        isTrue,
      );
    });

    test('an error answer is an error, and nothing is written', () async {
      await expectLater(
        downloadApk(server.url('/missing'), part),
        throwsA(isA<HttpException>()),
      );
      expect(part.existsSync(), isFalse);
    });
  });
}

/// A loopback HTTP/1.1 server for one APK (raw sockets, so a response can stop mid-body):
/// honours `Range` unless [ignoreRange], ends the next response after [cutAfter] body bytes,
/// redirects `/moved` to `/lonora.apk` and answers 404 for anything else.
class ApkServer {
  ApkServer(this.body);
  final List<int> body;
  bool ignoreRange = false;
  int? cutAfter;
  final ranges = <String?>[];
  final paths = <String>[];
  late final ServerSocket _socket;

  Uri url(String path) => Uri.parse('http://127.0.0.1:${_socket.port}$path');

  Future<void> start() async {
    _socket = await ServerSocket.bind(InternetAddress.loopbackIPv4, 0);
    _socket.listen(_serve);
  }

  Future<void> close() => _socket.close();

  void _serve(Socket client) {
    final head = <int>[];
    var answered = false;
    client.listen((chunk) {
      if (answered) return;
      head.addAll(chunk);
      final text = latin1.decode(head);
      final end = text.indexOf('\r\n\r\n');
      if (end < 0) return;
      answered = true;
      unawaited(_answer(client, text.substring(0, end).split('\r\n')));
    }, onError: (Object _) {});
  }

  Future<void> _answer(Socket client, List<String> lines) async {
    final path = lines.first.split(' ')[1];
    paths.add(path);
    String? range;
    for (final line in lines.skip(1)) {
      final colon = line.indexOf(':');
      if (line.substring(0, colon).toLowerCase() == 'range') {
        range = line.substring(colon + 1).trim();
      }
    }
    void head(String status, List<String> headers) => client.add(
      latin1.encode(
        'HTTP/1.1 $status\r\n${[...headers, 'Connection: close'].join('\r\n')}\r\n\r\n',
      ),
    );
    if (path == '/moved') {
      head('302 Found', ['Location: /lonora.apk', 'Content-Length: 0']);
    } else if (path != '/lonora.apk') {
      head('404 Not Found', ['Content-Length: 0']);
    } else {
      ranges.add(range);
      final asked = RegExp(r'^bytes=(\d+)-$').firstMatch(range ?? '');
      final start = asked == null || ignoreRange
          ? 0
          : int.parse(asked.group(1)!);
      if (start >= body.length) {
        head('416 Range Not Satisfiable', [
          'Content-Range: bytes */${body.length}',
          'Content-Length: 0',
        ]);
      } else {
        final rest = body.sublist(start);
        head(start > 0 ? '206 Partial Content' : '200 OK', [
          'Content-Type: application/vnd.android.package-archive',
          'Content-Length: ${rest.length}',
          if (start > 0)
            'Content-Range: bytes $start-${body.length - 1}/${body.length}',
        ]);
        final cut = cutAfter;
        cutAfter = null;
        client.add(cut == null ? rest : rest.sublist(0, cut));
      }
    }
    await client.flush();
    await client.close();
  }
}
