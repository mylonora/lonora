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
// Fingerprint unlock goes off by itself once a fingerprint or face is added to the phone (a key
// that Android then invalidates, LockKey.kt), checked as the lock closes and before the phone's
// prompt: the code is asked instead. Turned on before the key existed, it gets one at the next
// unlock by code. A weak (Class 2) face unlock cannot be told apart this way.
//
// Never a lock-out: signing out, from the lock page («نسيت الرمز؟») or anywhere else, removes the
// lock, and signing in again needs the account itself. A session that only expired keeps the
// lock, unlocked by that fresh sign-in until Lonora is next left for the delay. A store that
// cannot be read reads as no lock, and so does one that does not answer within 5 s, until its
// answer comes.
//
// The delay runs from when Lonora is hidden (another app, Home, the screen off). Lonora still on
// screen without focus (a pulled-down shade, a dialog, the other half of a split screen) is only
// covered, like a browser tab that is visible but not focused, and never locks by itself. The time
// away is taken from the phone's clock and from its boot clock, which setting the clock does not
// move: either one long enough locks, and so does a phone clock that went back meanwhile.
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
import '../../platform/platform_bridge.dart';
import 'lock_code.dart';
import 'lock_strings.dart';

/// The auto-lock delays (seconds away from Lonora): immediately, a minute, 15 minutes.
const lockAfterChoices = [0, 60, 900];

const _maxTries = 5;
const _coolDown = Duration(seconds: 30);

/// The longest the lock waits for secure storage at launch.
const _readLimit = Duration(seconds: 5);

/// The longest the lock waits for the phone itself: its boot clock on the way back, the
/// fingerprint key before the phone's prompt.
const _phoneLimit = Duration(seconds: 1);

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

/// Fingerprint or face, through the phone's own prompt (local_auth), and a key that Android
/// invalidates once a fingerprint or face is added to the phone (MainActivity's LockKey): the
/// prompt alone accepts whatever the phone has enrolled at the time.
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

  /// Made (replacing the last one) once the phone has recognised the owner, or by the code
  /// when the phone has none (AppLockController._check).
  Future<void> createKey() => PlatformBridge.biometricKeyCreate();

  /// False once a fingerprint or face was added to the phone since [createKey]; null without a
  /// key (none could be made, or the option was turned on before the key existed) or an answer.
  Future<bool?> keyValid() => PlatformBridge.biometricKeyValid();

  Future<void> deleteKey() => PlatformBridge.biometricKeyDelete();
}

/// What the lock page asks or says.
enum LockPrompt {
  enterCode,
  chooseCode,
  enterAgain,
  mismatch,
  wrong,
  verifying,

  /// The phone's fingerprints changed, so fingerprint unlock went off.
  biometricsChanged,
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
    Duration Function()? monotonic,
    this._bootClock,
    this.rounds = lockRounds,
  }) : _clock = clock ?? DateTime.now,
       _monotonic = monotonic ?? _sinceStart();

  final LockVault _vault;
  LockBiometrics? _biometrics;
  final LockHasher _hash;
  final DateTime Function() _clock;

  /// Time on a clock that setting the phone's clock does not move (the cool-down).
  final Duration Function() _monotonic;

  /// Milliseconds since the phone started ([PlatformBridge.sinceBoot]), which setting the
  /// phone's clock does not move; null when it cannot tell. Without it, only the phone's clock
  /// measures the time away.
  final Future<int?> Function()? _bootClock;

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

  /// The boot clock when Lonora was left, and while it decides on the way back (_bootDecides).
  Future<int?>? _leftBoot;
  Object? _waking;

  /// While the phone answers for the fingerprint key as the lock closes (_checkKey).
  Object? _keyCheck;

  /// The phone answered that there is no fingerprint key (or that it cannot tell) as the lock
  /// closed: the code that opens it makes one (_check).
  bool _noKey = false;
  bool _prompting = false;
  LockStage _choosing = LockStage.none;
  Completer<bool>? _chosen;
  String _entry = '';
  String _first = '';
  LockPrompt _prompt = LockPrompt.enterCode;
  int _triesLeft = 0;
  bool _bad = false;
  bool _busy = false;

  /// The stored end of the cool-down, and that end on [_monotonic].
  DateTime? _coolFrom;
  Duration? _coolEnd;

  bool get loaded => _loaded;

  /// The lock is on for the signed-in owner.
  bool get enabled =>
      _owner != null && _settings != null && _settings!.owner == _owner;
  bool get biometric => enabled && _settings!.biometric;

  /// The keypad's fingerprint key: once the phone has answered for its key as the lock closed.
  bool get offersBiometric => biometric && _keyCheck == null;
  int get after => _settings?.after ?? 60;

  /// While the lock is closed only the code is asked, whatever else was under way.
  LockStage get stage => enabled && _locked ? LockStage.unlock : _choosing;

  /// What covers the app now: the keypad while the code is needed or a new one is chosen; a
  /// plain cover while the lock is on and Lonora is not in front (the recent-apps preview),
  /// before the lock is read, or back in front until the boot clock has said whether to lock.
  /// Nothing while signed out.
  LockLayer get layer {
    if (_owner == null) return LockLayer.none;
    if (_waking != null && enabled && !_locked) return LockLayer.cover;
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
  /// holds back choosing a new code). Once set (the fifth wrong code, or the stored end after a
  /// restart, never more than 30 s ahead) a clock that setting the phone's clock does not move
  /// keeps it: a phone clock set back does not stretch it, nor one set forward end it.
  DateTime? get coolingUntil {
    final until = _settings?.until;
    if (stage != LockStage.unlock || until == null) return null;
    if (!identical(until, _coolFrom)) {
      _coolFrom = until;
      final left = until.difference(_clock());
      _coolEnd = _monotonic() + (left > _coolDown ? _coolDown : left);
    }
    final left = _coolEnd! - _monotonic();
    return left > Duration.zero ? _clock().add(left) : null;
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
    final read = _vault.read();
    try {
      // A store that never answers must not keep the owner behind the cover.
      _settings = await read.timeout(_readLimit);
    } on TimeoutException {
      _settings = null;
      // Its answer still counts when it comes.
      unawaited(_readLate(read));
    } catch (_) {
      _settings = null;
    }
    if (_settings != null && _stale(_settings!)) {
      _settings = null;
      unawaited(biometrics.deleteKey());
      try {
        await _vault.clear().timeout(_readLimit);
      } catch (_) {}
    }
    // The session restored at launch opens locked.
    _locked = _settings != null && !_signedOut;
    if (_locked) unawaited(_checkKey());
    _loaded = true;
    notifyListeners();
  }

  /// The store answered after [_readLimit], with Lonora open: this owner's lock closes it now,
  /// as a launch does, unless a new code was saved meanwhile. A new code being chosen decides
  /// first: saved, it wins; left unsaved, this lock closes Lonora. A lock that goes (another
  /// owner's, or left by a sign-out) is removed, as at launch.
  Future<void> _readLate(Future<LockSettings?> read) async {
    final LockSettings? settings;
    try {
      settings = await read;
    } catch (_) {
      return;
    }
    if (settings == null) return;
    final chosen = _chosen;
    if (chosen != null) {
      try {
        await chosen.future;
      } catch (_) {}
    }
    if (_settings != null) return;
    if (_stale(settings)) {
      unawaited(biometrics.deleteKey());
      try {
        await _vault.clear();
      } catch (_) {}
      return;
    }
    _settings = settings;
    _locked = !_signedOut;
    if (_locked) unawaited(_checkKey());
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
        if (_leftAt == null) {
          _leftAt = _clock();
          if (_bootClock != null) _leftBoot = _bootNow();
        }
      case AppLifecycleState.detached:
        return;
    }
    notifyListeners();
  }

  /// Lonora is in front again: it locks when it was left for the delay or longer, or when the
  /// phone's clock is now earlier than when it was left (set back meanwhile). When the phone's
  /// clock says not long enough, the boot clock still may (_bootDecides).
  void _cameBack() {
    final left = _leftAt;
    final leftBoot = _leftBoot;
    _leftAt = null;
    _leftBoot = null;
    final settings = _settings;
    if (left == null || settings == null) return;
    final after = Duration(seconds: settings.after);
    final now = _clock();
    if (now.isBefore(left) || !now.isBefore(left.add(after))) {
      _lockNow();
    } else if (leftBoot != null && enabled && !_locked) {
      unawaited(_bootDecides(leftBoot, after));
    }
  }

  /// The boot clock's time away: a phone clock set back by less than the time away still
  /// locks. The cover stays until it answers; with no answer within [_phoneLimit] (or after a
  /// restart of the phone, which restarts it) the phone's clock has decided.
  Future<void> _bootDecides(Future<int?> leftBoot, Duration after) async {
    final waking = _waking = Object();
    List<int?> boot;
    try {
      boot = await Future.wait([leftBoot, _bootNow()]).timeout(_phoneLimit);
    } catch (_) {
      boot = const [null, null];
    }
    final [then, now] = boot;
    if (then != null &&
        now != null &&
        now >= then &&
        now - then >= after.inMilliseconds) {
      _lockNow();
    }
    if (identical(_waking, waking)) _waking = null;
    notifyListeners();
  }

  /// The boot clock now (null without an answer).
  Future<int?> _bootNow() async {
    try {
      return await _bootClock!();
    } catch (_) {
      return null;
    }
  }

  void _lockNow() {
    if (!enabled || _locked) return;
    _locked = true;
    // A new code left half chosen goes: only the owner's code opens Lonora again.
    _endChoosing(false);
    unawaited(_checkKey());
  }

  /// The lock closed with fingerprint unlock on: a fingerprint or face added to the phone since
  /// it was turned on is never offered. No answer within [_phoneLimit] changes nothing.
  Future<void> _checkKey() async {
    final settings = _settings;
    if (settings == null || !settings.biometric) return;
    final check = _keyCheck = Object();
    _noKey = false;
    var answered = true;
    final valid = await biometrics.keyValid().timeout(
      _phoneLimit,
      onTimeout: () {
        answered = false;
        return null;
      },
    );
    if (valid == false && _locked && identical(_settings, settings)) {
      await _biometricsChanged(settings);
    }
    if (identical(_keyCheck, check)) {
      _keyCheck = null;
      // No answer is not «no key»: a key that is late may be one Android invalidated.
      _noKey = answered && valid == null;
    }
    notifyListeners();
  }

  /// Fingerprint unlock goes (its key was invalidated) and the code is asked, with a line.
  Future<void> _biometricsChanged(LockSettings settings) async {
    _prompt = LockPrompt.biometricsChanged;
    await _store(settings.copyWith(biometric: false));
    unawaited(biometrics.deleteKey());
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
      // Fingerprint unlock turned on before its key existed (an earlier Lonora): the code makes
      // it now, so a fingerprint or face added later is told apart. Never after a fingerprint,
      // which may be the added one. A key that cannot be made changes nothing.
      if (_noKey && biometric) {
        _noKey = false;
        try {
          await biometrics.createKey();
        } catch (_) {}
      }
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
    // A fingerprint or face added to the phone since the option was turned on does not open
    // Lonora: the option goes and the code is asked. No answer changes nothing.
    final valid = await biometrics.keyValid().timeout(
      _phoneLimit,
      onTimeout: () => null,
    );
    if (valid == false) {
      _busy = false;
      _prompt = LockPrompt.enterCode;
      if (identical(_settings, settings)) await _biometricsChanged(settings!);
      notifyListeners();
      return;
    }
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
    final bootBefore = _leftBoot;
    _prompting = true;
    var recognised = false;
    try {
      return recognised = await confirm();
    } finally {
      _prompting = false;
      if (recognised) {
        _leftAt = leftBefore;
        _leftBoot = bootBefore;
      }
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
      // Made now that the phone has recognised the owner: what is added later invalidates it.
      await biometrics.createKey();
    }
    if (!identical(_settings, settings)) return false;
    await _vault.write(settings.copyWith(biometric: on));
    _settings = settings.copyWith(biometric: on);
    if (!on) unawaited(biometrics.deleteKey());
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
    unawaited(biometrics.deleteKey());
    try {
      await _vault.clear();
    } catch (_) {}
  }
}

/// A clock from now that setting the phone's clock does not move.
Duration Function() _sinceStart() {
  final watch = Stopwatch()..start();
  return () => watch.elapsed;
}

/// The app's lock (replaced in tests).
abstract final class AppLock {
  static AppLockController controller = AppLockController(
    bootClock: PlatformBridge.sinceBoot,
  );
}
