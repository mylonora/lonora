// «قفل التطبيق», as Lonora's Web client has it (apps/web/src/shell/settings/AppLock.tsx,
// lock-state.ts): a 4-digit code, unlock with fingerprint or face where the phone has it, an
// auto-lock delay after leaving the app (immediately, a minute, 15 minutes), and 5 wrong codes →
// a 30 s cool-down that a restart does not reset. It guards this phone's view of the owner's
// Lonora; it is not server authentication and grants nothing.
//
// Kept on this phone only, in Android Keystore-backed secure storage: the code's salted digest
// (lock_code.dart, never the digits), the settings and the wrong tries, for the owner who set it
// (server and owner id). It applies while that owner is signed in; another owner signing in on the
// phone removes it.
//
// Never a lock-out: signing out, from the lock page («نسيت الرمز؟») or anywhere else, removes the
// lock, and signing in again needs the account itself. A session that only expired keeps the
// lock, unlocked by that fresh sign-in until Lonora is next left for the delay. A store that
// cannot be read, or does not answer within 5 s, reads as no lock.
//
// The delay runs from when Lonora is hidden (another app, Home, the screen off). Lonora still on
// screen without focus (a pulled-down shade, a dialog, the other half of a split screen) is only
// covered, like a browser tab that is visible but not focused, and never locks by itself.
import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart' show AppLifecycleState;
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:local_auth/local_auth.dart';
// local_auth's own Android implementation (pinned by pubspec.lock): its prompt labels are not
// re-exported by local_auth, and without them the prompt's title and button stay in English.
// ignore: depend_on_referenced_packages
import 'package:local_auth_android/local_auth_android.dart';

import '../../core/json.dart';
import '../../l10n/l10n.dart';
import 'lock_code.dart';
import 'lock_strings.dart';

/// The auto-lock delays (seconds away from Lonora): immediately, a minute, 15 minutes.
const lockAfterChoices = [0, 60, 900];

const _maxTries = 5;
const _coolDown = Duration(seconds: 30);

/// The longest the lock waits for secure storage at launch.
const _readLimit = Duration(seconds: 5);

@immutable
class LockSettings {
  const LockSettings({
    required this.owner,
    required this.salt,
    required this.digest,
    required this.rounds,
    this.biometric = false,
    this.after = 60,
    this.tries = 0,
    this.until,
  });

  /// Whose lock it is: [lockOwner] of the session that set it.
  final String owner;
  final String salt;
  final String digest;
  final int rounds;

  /// «الفتح بالبصمة أو الوجه».
  final bool biometric;

  /// Seconds away from Lonora before the code is asked again.
  final int after;

  /// Wrong codes since the last unlock, and the end of the cool-down.
  final int tries;
  final DateTime? until;

  LockSettings copyWith({
    String? salt,
    String? digest,
    int? rounds,
    bool? biometric,
    int? after,
    int? tries,
    Object? until = _keep,
  }) => LockSettings(
    owner: owner,
    salt: salt ?? this.salt,
    digest: digest ?? this.digest,
    rounds: rounds ?? this.rounds,
    biometric: biometric ?? this.biometric,
    after: after ?? this.after,
    tries: tries ?? this.tries,
    until: identical(until, _keep) ? this.until : until as DateTime?,
  );

  Json toJson() => {
    'owner': owner,
    'salt': salt,
    'digest': digest,
    'rounds': rounds,
    'biometric': biometric,
    'after': after,
    'tries': tries,
    'until': until?.toUtc().toIso8601String(),
  };

  static LockSettings? fromJson(Json json) {
    final owner = asString(json['owner']);
    final salt = asString(json['salt']);
    final digest = asString(json['digest']);
    final rounds = asInt(json['rounds']);
    if (owner == null ||
        salt == null ||
        digest == null ||
        rounds == null ||
        rounds < 1) {
      return null;
    }
    final after = asInt(json['after']);
    return LockSettings(
      owner: owner,
      salt: salt,
      digest: digest,
      rounds: rounds,
      biometric: asBool(json['biometric']),
      after: lockAfterChoices.contains(after) ? after! : 60,
      tries: asInt(json['tries']) ?? 0,
      until: asDate(json['until']),
    );
  }
}

const _keep = Object();

/// Whose lock: the signed-in session's server and owner id.
String lockOwner(String server, String ownerId) => '$server\n$ownerId';

/// The lock's one entry in secure storage.
class LockVault {
  const LockVault([this._storage = const FlutterSecureStorage()]);

  final FlutterSecureStorage _storage;
  static const key = 'lonora.lock';

  Future<LockSettings?> read() async {
    final raw = await _storage.read(key: key);
    if (raw == null) return null;
    return LockSettings.fromJson(asJson(jsonDecode(raw)));
  }

  Future<void> write(LockSettings settings) =>
      _storage.write(key: key, value: jsonEncode(settings.toJson()));

  Future<void> clear() => _storage.delete(key: key);
}

/// Fingerprint or face, through the phone's own prompt (local_auth).
class LockBiometrics {
  LockBiometrics([LocalAuthentication? auth])
    : _auth = auth ?? LocalAuthentication();

  final LocalAuthentication _auth;

  /// The phone can check a fingerprint or face and has one enrolled.
  Future<bool> available() async {
    try {
      return await _auth.canCheckBiometrics &&
          (await _auth.getAvailableBiometrics()).isNotEmpty;
    } catch (_) {
      return false;
    }
  }

  /// True when the person was recognised; false when not; throws when the prompt could not be
  /// shown or was cancelled.
  Future<bool> confirm(L10n l10n) {
    registerLockStrings(l10n);
    return _auth.authenticate(
      localizedReason: l10n.t('lk_bio'),
      biometricOnly: true,
      // A recognised face opens at once, without a further «Confirm» tap.
      sensitiveTransaction: false,
      authMessages: [
        AndroidAuthMessages(
          signInTitle: l10n.t('lk_title'),
          signInHint: l10n.t('lk_bioHint'),
          cancelButton: l10n.t('sh_cancel'),
        ),
      ],
    );
  }
}

/// What the lock page asks or says.
enum LockPrompt {
  enterCode,
  chooseCode,
  enterAgain,
  mismatch,
  wrong,
  verifying,
}

/// The keypad's purpose: none shown, the code to open Lonora, or a new code (twice).
enum LockStage { none, unlock, choose, confirm }

/// What covers the app.
enum LockLayer { none, cover, keypad }

typedef LockHasher = Future<String> Function(
  String code,
  String salt,
  int rounds,
);

class AppLockController extends ChangeNotifier {
  AppLockController({
    this._vault = const LockVault(),
    this._biometrics,
    this._hash = lockDigestInBackground,
    DateTime Function()? clock,
    this.rounds = lockRounds,
  }) : _clock = clock ?? DateTime.now;

  final LockVault _vault;
  LockBiometrics? _biometrics;
  final LockHasher _hash;
  final DateTime Function() _clock;

  /// The PBKDF2 cost of a new code.
  final int rounds;

  LockBiometrics get biometrics => _biometrics ??= LockBiometrics();

  bool _loaded = false;
  Future<void>? _loading;
  LockSettings? _settings;
  String? _owner;
  bool _signedOut = false;
  bool _expired = false;
  bool _locked = false;
  bool _away = false;
  DateTime? _leftAt;
  bool _prompting = false;
  LockStage _choosing = LockStage.none;
  Completer<bool>? _chosen;
  String _entry = '';
  String _first = '';
  LockPrompt _prompt = LockPrompt.enterCode;
  int _triesLeft = 0;
  bool _bad = false;
  bool _busy = false;

  bool get loaded => _loaded;

  /// The lock is on for the signed-in owner.
  bool get enabled =>
      _owner != null && _settings != null && _settings!.owner == _owner;
  bool get biometric => enabled && _settings!.biometric;
  int get after => _settings?.after ?? 60;

  /// While the lock is closed only the code is asked, whatever else was under way.
  LockStage get stage => enabled && _locked ? LockStage.unlock : _choosing;

  /// What covers the app now: the keypad while the code is needed or a new one is chosen; a
  /// plain cover while the lock is on and Lonora is not in front (the recent-apps preview) or
  /// before the lock is read. Nothing while signed out.
  LockLayer get layer {
    if (_owner == null) return LockLayer.none;
    if (stage != LockStage.none) return LockLayer.keypad;
    if (!_loaded || (enabled && _away)) return LockLayer.cover;
    return LockLayer.none;
  }

  int get entered => _entry.length;
  LockPrompt get prompt => _prompt;
  int get triesLeft => _triesLeft;
  bool get bad => _bad;
  bool get busy => _busy;

  /// The end of the cool-down after 5 wrong codes, while it runs and the code is asked (it never
  /// holds back choosing a new code). Never more than 30 s ahead: a phone clock set back restarts
  /// it from now instead of stretching it.
  DateTime? get coolingUntil {
    final settings = _settings;
    final until = settings?.until;
    final now = _clock();
    if (stage != LockStage.unlock || until == null || !until.isAfter(now)) {
      return null;
    }
    final latest = now.add(_coolDown);
    if (!until.isAfter(latest)) return until;
    // Kept here (the next write stores it); a restart meanwhile caps it again.
    _settings = settings!.copyWith(until: latest);
    return latest;
  }

  /// Whole seconds left of the cool-down (0 when none).
  int get coolDownSeconds {
    final until = coolingUntil;
    if (until == null) return 0;
    return (until.difference(_clock()).inMilliseconds / 1000).ceil();
  }

  /// The session the lock last heard of ([session]) and whose lock is stored.
  String? get ownerSeen => _owner;
  bool get signedOutSeen => _signedOut;
  bool get expiredSeen => _expired;
  String? get settingsOwner => _settings?.owner;

  Future<void> load() => _loading ??= _load();

  Future<void> _load() async {
    try {
      // A store that never answers must not keep the owner behind the cover.
      _settings = await _vault.read().timeout(_readLimit);
    } catch (_) {
      _settings = null;
    }
    if (_settings != null && _stale(_settings!)) {
      _settings = null;
      try {
        await _vault.clear().timeout(_readLimit);
      } catch (_) {}
    }
    // The session restored at launch opens locked.
    _locked = _settings != null && !_signedOut;
    _loaded = true;
    notifyListeners();
  }

  /// The session changed: [owner] is [lockOwner] of the signed-in owner, null otherwise
  /// ([signedOut] once the session is known to be gone, [expired] when it ran out rather than the
  /// owner signing out).
  void session({
    required String? owner,
    required bool signedOut,
    bool expired = false,
  }) {
    if (owner == _owner && signedOut == _signedOut && expired == _expired) {
      return;
    }
    _owner = owner;
    _signedOut = signedOut;
    _expired = expired;
    if (signedOut) {
      // Nothing to guard; the next sign-in is the account itself.
      _locked = false;
      _endChoosing(false);
    }
    final settings = _settings;
    if (_loaded && settings != null && _stale(settings)) unawaited(forget());
    notifyListeners();
  }

  /// A lock that goes: the owner signed out, or another owner signed in on the phone.
  bool _stale(LockSettings settings) =>
      (_signedOut && !_expired) || (_owner != null && settings.owner != _owner);

  void lifecycle(AppLifecycleState state) {
    switch (state) {
      case AppLifecycleState.resumed:
        _away = false;
        // Back from behind the phone's own prompt: its answer decides (_withPrompt).
        if (!_prompting) _cameBack();
      case AppLifecycleState.inactive:
        // On screen without focus: covered, not left.
        _away = true;
      case AppLifecycleState.hidden:
      case AppLifecycleState.paused:
        _away = true;
        _leftAt ??= _clock();
      case AppLifecycleState.detached:
        return;
    }
    notifyListeners();
  }

  /// Lonora is in front again: it locks when it was left for the delay or longer.
  void _cameBack() {
    final left = _leftAt;
    _leftAt = null;
    final settings = _settings;
    if (left != null &&
        settings != null &&
        !_clock().isBefore(left.add(Duration(seconds: settings.after)))) {
      _lockNow();
    }
  }

  void _lockNow() {
    if (!enabled || _locked) return;
    _locked = true;
    // A new code left half chosen goes: only the owner's code opens Lonora again.
    _endChoosing(false);
  }

  /// One digit on the keypad.
  void press(String digit) {
    if (stage == LockStage.none || _busy || coolingUntil != null) return;
    if (_entry.length >= lockCodeLength) return;
    _entry += digit;
    _bad = false;
    notifyListeners();
    if (_entry.length == lockCodeLength) unawaited(_complete());
  }

  void backspace() {
    if (_busy || _entry.isEmpty) return;
    _entry = _entry.substring(0, _entry.length - 1);
    _bad = false;
    notifyListeners();
  }

  Future<void> _complete() async {
    final entry = _entry;
    switch (stage) {
      case LockStage.none:
        return;
      case LockStage.choose:
        _first = entry;
        _entry = '';
        _choosing = LockStage.confirm;
        _prompt = LockPrompt.enterAgain;
        notifyListeners();
      case LockStage.confirm:
        if (entry != _first) {
          _entry = '';
          _first = '';
          _choosing = LockStage.choose;
          _prompt = LockPrompt.mismatch;
          _bad = true;
          notifyListeners();
          return;
        }
        await _save(entry);
      case LockStage.unlock:
        await _check(entry);
    }
  }

  Future<void> _save(String code) async {
    final owner = _owner;
    final chosen = _chosen;
    if (owner == null || chosen == null) return;
    _busy = true;
    notifyListeners();
    try {
      final salt = newLockSalt();
      final digest = await _hash(code, salt, rounds);
      if (!identical(_chosen, chosen)) {
        // Dropped meanwhile (Lonora locked, a sign-out, turned off): nothing is saved.
        _busy = false;
        notifyListeners();
        return;
      }
      final current = _settings;
      final next = current != null && current.owner == owner
          ? current.copyWith(
              salt: salt,
              digest: digest,
              rounds: rounds,
              tries: 0,
              until: null,
            )
          : LockSettings(
              owner: owner,
              salt: salt,
              digest: digest,
              rounds: rounds,
            );
      await _vault.write(next);
      // A new code never opens a closed lock.
      _settings = next;
      _busy = false;
      _endChoosing(true);
    } catch (error) {
      _busy = false;
      if (identical(_chosen, chosen)) {
        _entry = '';
        _first = '';
        _chosen = null;
        _choosing = LockStage.none;
        chosen.completeError(error);
      }
      notifyListeners();
    }
  }

  Future<void> _check(String code) async {
    final settings = _settings;
    if (settings == null) return;
    _busy = true;
    _prompt = LockPrompt.verifying;
    notifyListeners();
    // The try is stored as wrong before the slow digest (as the phone's own lock screen does):
    // closing Lonora meanwhile does not take it back. The right code clears it.
    final tries = settings.tries + 1;
    final out = tries >= _maxTries;
    final counted = settings.copyWith(
      tries: out ? 0 : tries,
      until: out ? _clock().add(_coolDown) : null,
    );
    try {
      await _vault.write(counted);
    } catch (_) {}
    bool ok;
    try {
      ok = sameLockDigest(
        await _hash(code, settings.salt, settings.rounds),
        settings.digest,
      );
    } catch (_) {
      ok = false;
    }
    _busy = false;
    _entry = '';
    if (!identical(_settings, settings)) {
      // Turned off or forgotten meanwhile.
      notifyListeners();
      return;
    }
    _settings = counted;
    if (ok) {
      await _unlocked();
      return;
    }
    _triesLeft = out ? 0 : _maxTries - tries;
    _prompt = out ? LockPrompt.enterCode : LockPrompt.wrong;
    _bad = true;
    notifyListeners();
  }

  Future<void> _unlocked() async {
    _locked = false;
    _bad = false;
    _prompt = LockPrompt.enterCode;
    final settings = _settings;
    notifyListeners();
    if (settings != null && (settings.tries != 0 || settings.until != null)) {
      await _store(settings.copyWith(tries: 0, until: null));
    }
  }

  /// Keeps [next] here and in the store (a failed write still applies until a restart).
  Future<void> _store(LockSettings next) async {
    _settings = next;
    try {
      await _vault.write(next);
    } catch (_) {}
  }

  /// The fingerprint key of the lock page.
  Future<void> unlockWithBiometrics(L10n l10n) async {
    if (stage != LockStage.unlock || !biometric || _busy) return;
    if (coolingUntil != null) return;
    final settings = _settings;
    _busy = true;
    _bad = false;
    _prompt = LockPrompt.verifying;
    notifyListeners();
    var recognised = false;
    var answered = true;
    try {
      recognised = await _withPrompt(() => biometrics.confirm(l10n));
    } catch (_) {
      answered = false;
    }
    _busy = false;
    if (recognised && identical(_settings, settings)) {
      await _unlocked();
      return;
    }
    _prompt = LockPrompt.enterCode;
    _bad = answered;
    notifyListeners();
  }

  /// Asks for a new code twice over the app («قفل التطبيق برمز», «تغيير الرمز»). Completes
  /// true once it is saved, false when cancelled (or the lock is closed).
  Future<bool> chooseCode() {
    if (_owner == null || stage == LockStage.unlock) return Future.value(false);
    _endChoosing(false);
    final chosen = _chosen = Completer<bool>();
    _choosing = LockStage.choose;
    _entry = '';
    _first = '';
    _prompt = LockPrompt.chooseCode;
    _bad = false;
    notifyListeners();
    return chosen.future;
  }

  /// The ✕ (or back) while a new code is chosen.
  void cancelChoosing() {
    if (_choosing == LockStage.none || _busy) return;
    _endChoosing(false);
    notifyListeners();
  }

  void _endChoosing(bool saved) {
    _choosing = LockStage.none;
    _entry = '';
    _first = '';
    _prompt = LockPrompt.enterCode;
    _bad = false;
    final chosen = _chosen;
    _chosen = null;
    chosen?.complete(saved);
  }

  /// The phone's own prompt over Lonora. The owner it recognises never left, even when the
  /// prompt hid Lonora; cancelled, not recognised or Home pressed, the time away counts as usual.
  Future<bool> _withPrompt(Future<bool> Function() confirm) async {
    final leftBefore = _leftAt;
    _prompting = true;
    var recognised = false;
    try {
      return recognised = await confirm();
    } finally {
      _prompting = false;
      if (recognised) _leftAt = leftBefore;
      if (!_away) {
        // Lonora came back before the answer.
        _cameBack();
        notifyListeners();
      }
    }
  }

  /// «قفل التطبيق برمز» off.
  Future<void> turnOff() => forget();

  /// Turns «الفتح بالبصمة أو الوجه» on (after the phone recognises the owner) or off. False when
  /// the phone did not confirm.
  Future<bool> setBiometric(bool on, L10n l10n) async {
    final settings = _settings;
    if (!enabled || settings == null) return false;
    if (on) {
      try {
        if (!await _withPrompt(() => biometrics.confirm(l10n))) return false;
      } catch (_) {
        return false;
      }
    }
    if (!identical(_settings, settings)) return false;
    await _vault.write(settings.copyWith(biometric: on));
    _settings = settings.copyWith(biometric: on);
    notifyListeners();
    return true;
  }

  Future<void> setAfter(int seconds) async {
    final settings = _settings;
    if (!enabled || settings == null || !lockAfterChoices.contains(seconds)) {
      return;
    }
    await _vault.write(settings.copyWith(after: seconds));
    _settings = settings.copyWith(after: seconds);
    notifyListeners();
  }

  /// Removes the lock from this phone (turned off, a sign-out, another owner).
  Future<void> forget() async {
    _settings = null;
    _locked = false;
    _busy = false;
    _endChoosing(false);
    notifyListeners();
    try {
      await _vault.clear();
    } catch (_) {}
  }
}

/// The app's lock (replaced in tests).
abstract final class AppLock {
  static AppLockController controller = AppLockController();
}
