// Automatic updates of the build installed from lonora.io (sideloaded, Android 12+). When the
// release manifest names a newer version_code and the APK's SHA-256:
//
// 1. the APK is downloaded in the background into the app's private files
//    (`files/updates/lonora-<versionCode>.apk`); an interrupted download continues where it
//    stopped (HTTP Range). On Wi-Fi or Ethernet it starts at once; on any other connection it
//    waits [SelfUpdate.mobileDataAfter] from when this version was first seen, then goes ahead;
// 2. it is verified: the file's SHA-256 is the manifest's (else it is deleted and fetched again
//    [SelfUpdate.retryAfter] later, [SelfUpdate.maxBadFiles] times at most), then MainActivity's
//    `ai.lonora.android/updates` channel reads the archive (`inspectApk`): this app's package,
//    the manifest's versionCode, signed with the installed app's certificate (or a certificate
//    of its rotation lineage), and the manifest's `signer_sha256`, when named, among its
//    certificates (else the notice: the same bytes would come again). It is never installed
//    otherwise;
// 3. «install unknown apps» is asked for once, behind Lonora's own explanation sheet;
// 4. it is installed (`install`: a PackageInstaller session that needs no tap, of the bytes with
//    the manifest's SHA-256) when the app goes to the background, also after a restart, never
//    while the owner can see it, during a voice call or while an order sheet is open or an
//    order is on its way (install_guard.dart). MainActivity drops the session if Lonora comes
//    back to the front before its commit (`deferred`): the next background tries again.
//
// Whenever Android still needs the owner (Android 11 or older, the permission refused, a pending
// user action, any failure, too many bad files), [SelfUpdate.fallback] shows today's notice with
// «تنزيل» (PlatformServices, heads_up.dart); [SelfUpdate.noticeAfter] after a release was first
// seen, the notice comes too while the automatic update goes on. The Google Play build
// (`--dart-define=LONORA_DISTRIBUTION=play`) has none of this. The state survives restarts in
// device prefs.
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:connectivity_plus/connectivity_plus.dart';
import 'package:crypto/crypto.dart' as crypto;
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:path_provider/path_provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../../app/services.dart';
import '../../core/json.dart';
import '../install_guard.dart';
import 'update_manifest.dart' show sha256Hex;
import 'update_service.dart';

/// What MainActivity says about installing updates on this phone.
@immutable
class InstallState {
  const InstallState({
    required this.sdk,
    required this.canRequestInstalls,
    required this.selfUpdateSupported,
  });

  final int sdk;

  /// «Install unknown apps» is allowed for Lonora.
  final bool canRequestInstalls;

  /// Android 12+ and not the Google Play build.
  final bool selfUpdateSupported;

  static InstallState? fromJson(Object? value) {
    final j = asJson(value);
    final sdk = asInt(j['sdk']);
    if (sdk == null) return null;
    return InstallState(
      sdk: sdk,
      canRequestInstalls: asBool(j['canRequestInstalls']),
      selfUpdateSupported: asBool(j['selfUpdateSupported']),
    );
  }
}

/// What a downloaded archive is, as MainActivity read it.
@immutable
class ApkInfo {
  const ApkInfo({
    required this.package,
    required this.versionCode,
    required this.certSha256,
    required this.sameSigner,
  });

  final String package;
  final int versionCode;

  /// Its signing certificates' SHA-256 (lower-case hex), after a key rotation the past ones too.
  final List<String> certSha256;

  /// Signed like the installed app (its certificate or rotation lineage).
  final bool sameSigner;

  static ApkInfo? fromJson(Object? value) {
    final j = asJson(value);
    final package = asString(j['package']);
    final code = asInt(j['versionCode']);
    if (package == null || code == null) return null;
    return ApkInfo(
      package: package,
      versionCode: code,
      certSha256: [
        for (final c in asStringList(j['certSha256']))
          ?sha256Hex(c.replaceAll(':', '')),
      ],
      sameSigner: asBool(j['sameSigner']),
    );
  }
}

/// MainActivity's `ai.lonora.android/updates` channel. Where it is missing (tests, background
/// isolates) every answer reads as «not possible».
abstract final class UpdateChannel {
  static const channel = MethodChannel('ai.lonora.android/updates');

  static Future<InstallState?> installState() async =>
      InstallState.fromJson(await _call('installState'));

  /// Android's «install unknown apps» page for Lonora; its answer is read on resume.
  static Future<void> openInstallSettings() => _call('openInstallSettings');

  /// The archive at [path]; null when it is not a readable APK (`invalid_apk`).
  static Future<ApkInfo?> inspectApk(String path) async =>
      ApkInfo.fromJson(await _call('inspectApk', {'path': path}));

  /// Installs [path] if its bytes have [sha256] (MainActivity hashes what it streams). On success
  /// Android replaces the app and this never completes; otherwise `deferred` (Lonora was in front
  /// at the commit: again later), `pending_user_action`, `failure` or `aborted`.
  static Future<String> install(String path, String sha256) async =>
      asString(
        asJson(
          await _call('install', {'path': path, 'sha256': sha256}),
        )['status'],
      ) ??
      'failure';

  static Future<Object?> _call(String method, [Object? arguments]) async {
    try {
      return await channel.invokeMethod<Object?>(method, arguments);
    } on MissingPluginException {
      return null;
    } on PlatformException {
      return null;
    }
  }
}

/// The release being installed automatically, as kept in device prefs.
@immutable
class _Pending {
  const _Pending({
    required this.code,
    required this.name,
    required this.url,
    required this.sha256,
    required this.seenAt,
    this.signer,
    this.verified = false,
    this.badFiles = 0,
    this.retryAt,
    this.done = false,
  });

  _Pending.of(UpdateInfo info, {required this.seenAt})
    : code = info.versionCode,
      name = info.versionName,
      url = info.downloadUrl!,
      sha256 = info.sha256!,
      signer = info.signerSha256,
      verified = false,
      badFiles = 0,
      retryAt = null,
      done = false;

  final int code;
  final String name;
  final Uri url;
  final String sha256;
  final String? signer;

  /// When this version was first seen (the mobile-data wait counts from here).
  final DateTime seenAt;

  /// The downloaded file passed every check.
  final bool verified;
  final int badFiles;

  /// After a bad file, no download before this.
  final DateTime? retryAt;

  /// Handed over to the notice: never tried again automatically.
  final bool done;

  bool same(UpdateInfo info) =>
      info.versionCode == code &&
      info.sha256 == sha256 &&
      info.downloadUrl == url;

  UpdateInfo get info => UpdateInfo(
    versionName: name,
    versionCode: code,
    downloadUrl: url,
    sha256: sha256,
    signerSha256: signer,
  );

  _Pending copyWith({
    bool? verified,
    int? badFiles,
    DateTime? retryAt,
    bool? done,
  }) => _Pending(
    code: code,
    name: name,
    url: url,
    sha256: sha256,
    signer: signer,
    seenAt: seenAt,
    verified: verified ?? this.verified,
    badFiles: badFiles ?? this.badFiles,
    retryAt: retryAt ?? this.retryAt,
    done: done ?? this.done,
  );

  Json toJson() => {
    'code': code,
    'name': name,
    'url': '$url',
    'sha256': sha256,
    'signer': signer,
    'seen_at': seenAt.millisecondsSinceEpoch,
    'verified': verified,
    'bad_files': badFiles,
    'retry_at': retryAt?.millisecondsSinceEpoch,
    'done': done,
  };

  static _Pending? fromJson(Object? value) {
    final j = asJson(value);
    final code = asInt(j['code']);
    final url = Uri.tryParse(asStr(j['url']));
    final sha = sha256Hex(j['sha256']);
    final seen = asInt(j['seen_at']);
    if (code == null || url == null || !url.isScheme('https')) return null;
    if (sha == null || seen == null) return null;
    return _Pending(
      code: code,
      name: asStr(j['name']),
      url: url,
      sha256: sha,
      signer: sha256Hex(j['signer']),
      seenAt: DateTime.fromMillisecondsSinceEpoch(seen),
      verified: asBool(j['verified']),
      badFiles: asInt(j['bad_files']) ?? 0,
      retryAt: switch (asInt(j['retry_at'])) {
        final int at => DateTime.fromMillisecondsSinceEpoch(at),
        null => null,
      },
      done: asBool(j['done']),
    );
  }
}

class SelfUpdate {
  SelfUpdate._();
  static final SelfUpdate instance = SelfUpdate._();

  /// `play` makes the Google Play build: no automatic update here, and Gradle drops the install
  /// permission and the installer's receiver (android/app/build.gradle.kts).
  static const distribution = String.fromEnvironment('LONORA_DISTRIBUTION');

  /// Away from Wi-Fi and Ethernet, the download waits this long after the version was first
  /// seen, then uses the connection there is.
  static const mobileDataAfter = Duration(days: 3);

  /// A bad file is fetched again no sooner than this (across restarts)…
  static const retryAfter = Duration(hours: 1);

  /// …and this many bad files of one version hand it over to the notice.
  static const maxBadFiles = 3;

  /// Still not installed this long after the release was first seen (a download that never
  /// ends, no screen for the question…): today's notice too, and the automatic update goes on.
  static const noticeAfter = Duration(days: 7);

  static const _stateKey = 'lonora.update.auto';
  static const _askedKey = 'lonora.update.installAsked';

  /// Lonora's explanation of «install unknown apps»: true when the owner chose to open Android's
  /// page, false when not, null when no screen can show it now.
  Future<bool?> Function()? explain;

  /// Android needs the owner for [UpdateInfo]: today's notice.
  void Function(UpdateInfo info)? fallback;

  @visibleForTesting
  bool playBuild = distribution == 'play';
  @visibleForTesting
  Future<InstallState?> Function() installState = UpdateChannel.installState;
  @visibleForTesting
  Future<void> Function() openInstallSettings =
      UpdateChannel.openInstallSettings;
  @visibleForTesting
  Future<ApkInfo?> Function(String path) inspectApk = UpdateChannel.inspectApk;
  @visibleForTesting
  Future<String> Function(String path, String sha256) install =
      UpdateChannel.install;
  @visibleForTesting
  Future<void> Function(Uri url, File part) download = downloadApk;
  @visibleForTesting
  Future<List<ConnectivityResult>> Function() network = () =>
      Connectivity().checkConnectivity();
  @visibleForTesting
  Stream<List<ConnectivityResult>> Function() networkChanges = () =>
      Connectivity().onConnectivityChanged;
  @visibleForTesting
  Future<Directory> Function() directory = () async =>
      Directory('${(await getApplicationSupportDirectory()).path}/updates');
  @visibleForTesting
  SharedPreferences Function() prefs = () => devicePrefs;
  @visibleForTesting
  ({int build, String package}) Function() current = () => (
    build: int.tryParse(appInfo.buildNumber) ?? 0,
    package: appInfo.packageName,
  );
  @visibleForTesting
  DateTime Function() clock = DateTime.now;

  bool _background = false;
  bool _inSettings = false;
  bool _again = false;
  Future<void>? _running;

  /// The release [offer] took last; the next step makes it the pending one.
  UpdateInfo? _offered;
  StreamSubscription<List<ConnectivityResult>>? _network;

  /// The app started: a pending download goes on; a verified update waits for the background
  /// (the owner is in front now).
  Future<void> start() {
    if (_read() != null) _watch();
    return _kick();
  }

  /// The app can be seen again (also back from Android's settings page).
  void foregrounded() {
    _background = false;
    _inSettings = false;
    unawaited(_kick());
  }

  /// The app can no longer be seen (hidden): the moment to install.
  void backgrounded() {
    _background = true;
    unawaited(_kick());
  }

  /// Takes over [info] (a newer lonora.io release) when this phone can install it without the
  /// owner: true, and the notice waits for [fallback]. False: today's notice (past
  /// [noticeAfter], while the automatic update goes on). The state is written by the next step,
  /// never here: a step running now would write its older state back.
  Future<bool> offer(UpdateInfo info) async {
    final url = info.downloadUrl;
    if (playBuild || info.viaStore || info.sha256 == null) return false;
    if (url == null || !url.isScheme('https')) return false;
    final _Pending p;
    try {
      if (info.versionCode <= current().build) return false;
      final state = await installState();
      if (state == null || !state.selfUpdateSupported) return false;
      final kept = _read();
      p = kept != null && kept.same(info)
          ? kept
          : _Pending.of(info, seenAt: clock());
      if (p.done) return false;
      if (!state.canRequestInstalls && _asked) {
        // Refused once: the caller shows the notice. A pending release the owner refused since
        // is handed over by the next step, as this one.
        if (kept != null && !kept.done) {
          _offered = info;
          unawaited(_kick());
        }
        return false;
      }
    } catch (_) {
      return false;
    }
    _offered = info;
    _watch();
    unawaited(_kick());
    return clock().isBefore(p.seenAt.add(noticeAfter));
  }

  /// [info] is being installed automatically (the update sheet says so).
  bool handles(UpdateInfo info) {
    final p = _pending();
    return p != null && p.same(info) && !p.done;
  }

  /// The pending release: the stored one, or the one [offer] took that the next step stores.
  _Pending? _pending() {
    final p = _read();
    final offered = _offered;
    if (offered == null || (p != null && p.same(offered))) return p;
    return _Pending.of(offered, seenAt: clock());
  }

  void _guardChanged() {
    if (_background && !InstallGuard.active) unawaited(_kick());
  }

  /// While an update is pending: a connection coming back, or a call or an order ending.
  void _watch() {
    InstallGuard.changes
      ..removeListener(_guardChanged)
      ..addListener(_guardChanged);
    _network ??= networkChanges().listen(
      (_) => unawaited(_kick()),
      onError: (Object _) {},
    );
  }

  /// One step at a time: a trigger during a step runs the next step after it.
  Future<void> _kick() {
    final running = _running;
    if (running != null) {
      _again = true;
      return running;
    }
    return _running = () async {
      try {
        do {
          _again = false;
          try {
            await _advance();
          } catch (_) {
            // Unreadable prefs or files, a missing plugin: the next trigger tries again.
          }
        } while (_again);
      } finally {
        _running = null;
      }
    }();
  }

  Future<void> _advance() async {
    var p = _read();
    final offered = _offered;
    if (offered != null && (p == null || !p.same(offered))) {
      // A new release replaces the pending one and its file.
      await _deleteFiles();
      p = _Pending.of(offered, seenAt: clock());
      await _write(p);
    }
    if (p == null || p.done || _inSettings || playBuild) return;
    if (p.code <= current().build) return _forget(); // installed, or overtaken
    var state = await installState();
    if (state == null || !state.selfUpdateSupported) return;
    if (!state.canRequestInstalls && _asked) return _fallBack(p);
    final dir = await directory();
    final apk = File('${dir.path}/lonora-${p.code}.apk');
    if (!p.verified || !await apk.exists()) {
      if (!await apk.exists()) {
        if (!await _mayDownload(p)) return;
        await dir.create(recursive: true);
        final part = File('${apk.path}.part');
        try {
          await download(p.url, part);
        } catch (_) {
          return; // interrupted: what arrived is kept and the next try resumes it
        }
        await part.rename(apk.path);
      }
      final digest = await crypto.sha256.bind(apk.openRead()).first;
      if ('$digest' != p.sha256) {
        // Damaged or cut short: fetched again later.
        await apk.delete();
        p = p.copyWith(
          verified: false,
          badFiles: p.badFiles + 1,
          retryAt: clock().add(retryAfter),
        );
        await _write(p);
        if (p.badFiles >= maxBadFiles) await _fallBack(p);
        return;
      }
      // The manifest's file, but not this app's update: fetched again, it would be the same.
      if (!_isUpdate(p, await inspectApk(apk.path))) return _fallBack(p);
      p = p.copyWith(verified: true);
      await _write(p);
      state = await installState() ?? state;
    }
    if (!state.canRequestInstalls) {
      // Asked once, while the owner is here and neither on a call nor in an order.
      if (_background || InstallGuard.active) return;
      final allow = await explain?.call();
      if (allow == null) return;
      await prefs().setBool(_askedKey, true);
      if (!allow) return _fallBack(p);
      _inSettings = true;
      await openInstallSettings();
      return;
    }
    if (!_background || InstallGuard.active) return;
    // Success replaces the app. `deferred`: Lonora came back to the front before the commit (or,
    // on Android 14+, a phone call outlasted Android's wait): the next background tries again.
    // Any other answer: Android still needs the owner.
    if (await install(apk.path, p.sha256) == 'deferred') return;
    await _fallBack(p);
  }

  Future<bool> _mayDownload(_Pending p) async {
    final retry = p.retryAt;
    final now = clock();
    if (retry != null && now.isBefore(retry)) return false;
    final kinds = await network();
    if (kinds.contains(ConnectivityResult.wifi) ||
        kinds.contains(ConnectivityResult.ethernet)) {
      return true;
    }
    return kinds.any((k) => k != ConnectivityResult.none) &&
        !now.isBefore(p.seenAt.add(mobileDataAfter));
  }

  /// [archive], as Android read it, is [p]: our package, the manifest's versionCode (above this
  /// build's), signed like the installed app (and by the manifest's signer when named).
  bool _isUpdate(_Pending p, ApkInfo? archive) {
    final signer = p.signer;
    return archive != null &&
        archive.package == current().package &&
        archive.versionCode == p.code &&
        archive.sameSigner &&
        (signer == null || archive.certSha256.contains(signer));
  }

  Future<void> _fallBack(_Pending p) async {
    await _write(p.copyWith(verified: false, done: true));
    await _deleteFiles();
    await _stopWatching();
    final offered = _offered;
    fallback?.call(offered?.versionCode == p.code ? offered! : p.info);
  }

  Future<void> _forget() async {
    await prefs().remove(_stateKey);
    await _deleteFiles();
    await _stopWatching();
  }

  Future<void> _stopWatching() async {
    InstallGuard.changes.removeListener(_guardChanged);
    await _network?.cancel();
    _network = null;
  }

  Future<void> _deleteFiles() async {
    final dir = await directory();
    if (await dir.exists()) await dir.delete(recursive: true);
  }

  bool get _asked => prefs().getBool(_askedKey) ?? false;

  _Pending? _read() {
    try {
      final raw = prefs().getString(_stateKey);
      return raw == null ? null : _Pending.fromJson(jsonDecode(raw));
    } catch (_) {
      return null;
    }
  }

  Future<void> _write(_Pending p) =>
      prefs().setString(_stateKey, jsonEncode(p.toJson()));

  /// Completes when no step runs (a successful install never completes it).
  @visibleForTesting
  Future<void> get idle => _running ?? Future<void>.value();

  @visibleForTesting
  Future<void> resetForTest() async {
    await _stopWatching();
    _background = false;
    _inSettings = false;
    _again = false;
    _running = null;
    _offered = null;
    explain = null;
    fallback = null;
    playBuild = distribution == 'play';
    installState = UpdateChannel.installState;
    openInstallSettings = UpdateChannel.openInstallSettings;
    inspectApk = UpdateChannel.inspectApk;
    install = UpdateChannel.install;
    download = downloadApk;
    network = () => Connectivity().checkConnectivity();
    networkChanges = () => Connectivity().onConnectivityChanged;
    directory = () async =>
        Directory('${(await getApplicationSupportDirectory()).path}/updates');
    prefs = () => devicePrefs;
    current = () => (
      build: int.tryParse(appInfo.buildNumber) ?? 0,
      package: appInfo.packageName,
    );
    clock = DateTime.now;
  }
}

/// The largest APK accepted (Lonora's is about 120 MB).
const maxApkBytes = 512 * 1024 * 1024;

/// Downloads [url] into [part], continuing from what [part] already holds (HTTP Range; a server
/// that answers the whole file starts it over). The file is asked for as is (no compression, so
/// offsets are the file's), and redirects never leave https. Throws when the transfer stops or
/// stalls (no answer in 30 s, no byte for 60 s); what arrived stays for the next call.
Future<void> downloadApk(Uri url, File part) async {
  final client = HttpClient()
    ..connectionTimeout = const Duration(seconds: 20)
    ..autoUncompress = false;
  try {
    var target = url;
    for (var hops = 0; ; hops++) {
      final have = await part.exists() ? await part.length() : 0;
      final request = await client.getUrl(target);
      request
        ..followRedirects = false
        ..headers.set(HttpHeaders.acceptEncodingHeader, 'identity');
      if (have > 0) {
        request.headers.set(HttpHeaders.rangeHeader, 'bytes=$have-');
      }
      final response = await request.close().timeout(
        const Duration(seconds: 30),
      );
      if (response.isRedirect) {
        await response.drain<void>();
        final location = response.headers.value(HttpHeaders.locationHeader);
        final next = location == null ? null : target.resolve(location);
        if (next == null || hops >= 5 || !redirectAllowed(url, next)) {
          throw HttpException('redirect refused', uri: target);
        }
        target = next;
        continue;
      }
      final resumed =
          response.statusCode == HttpStatus.partialContent &&
          have > 0 &&
          _rangeStart(response) == have;
      if (!resumed && response.statusCode != HttpStatus.ok) {
        await response.drain<void>();
        // What is saved no longer lines up with the file: the next call starts over.
        if (response.statusCode == HttpStatus.requestedRangeNotSatisfiable ||
            response.statusCode == HttpStatus.partialContent) {
          await part.delete();
        }
        throw HttpException('HTTP ${response.statusCode}', uri: target);
      }
      final sink = part.openWrite(
        mode: resumed ? FileMode.append : FileMode.write,
      );
      var size = resumed ? have : 0;
      var tooLarge = false;
      try {
        await for (final chunk in response.timeout(
          const Duration(seconds: 60),
        )) {
          size += chunk.length;
          if (size > maxApkBytes) {
            tooLarge = true;
            break;
          }
          sink.add(chunk);
        }
      } finally {
        await sink.close();
      }
      if (tooLarge) {
        await part.delete();
        throw HttpException('larger than $maxApkBytes bytes', uri: target);
      }
      return;
    }
  } finally {
    client.close(force: true);
  }
}

/// A redirect of a download that started on https stays on https.
@visibleForTesting
bool redirectAllowed(Uri from, Uri to) =>
    !from.isScheme('https') || to.isScheme('https');

int? _rangeStart(HttpClientResponse response) {
  final range = response.headers.value(HttpHeaders.contentRangeHeader);
  final start = RegExp(r'^bytes (\d+)-').firstMatch(range ?? '');
  return start == null ? null : int.tryParse(start.group(1)!);
}
