// The app lock's rules (apps/web AppLock.tsx, lock-state.ts): choosing a code, unlocking, the
// cool-down, auto-lock, fingerprint, and the paths that never leave the owner locked out.
import 'dart:async';

import 'package:flutter/widgets.dart' show AppLifecycleState;
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/features/lock/app_lock.dart';
import 'package:lonora/features/lock/lock_code.dart';
import 'package:lonora/l10n/l10n.dart';

import '../settings_core/feature_harness.dart';
import 'lock_harness.dart';

class BrokenVault extends LockVault {
  const BrokenVault();
  @override
  Future<LockSettings?> read() => Future.error(StateError('keystore'));
}

/// A secure storage whose read answers when the test says ([answer]), if ever.
class SlowVault extends LockVault {
  SlowVault();
  final _answer = Completer<LockSettings?>();
  bool cleared = false;

  @override
  Future<LockSettings?> read() => _answer.future;

  void answer(LockSettings? settings) => _answer.complete(settings);

  @override
  Future<void> clear() async => cleared = true;
}

/// A fingerprint key that never answers.
class SilentKey extends FakeBiometrics {
  @override
  Future<bool?> keyValid() => Completer<bool?>().future;
}

/// A digest that finishes when the test says.
class SlowHash {
  final List<Completer<void>> pending = [];

  Future<String> call(String code, String salt, int rounds) async {
    final done = Completer<void>();
    pending.add(done);
    await done.future;
    return lockDigest(code, salt, rounds);
  }

  void finish() => pending.removeAt(0).complete();
}

void main() {
  // The phone's clock, and one that setting it does not move.
  late DateTime now;
  late Duration ticks;
  late L10n l10n;

  TestWidgetsFlutterBinding.ensureInitialized();
  setUpAll(() async => l10n = await L10n.load());

  setUp(() {
    FlutterSecureStorage.setMockInitialValues({});
    now = DateTime.utc(2026, 11, 28, 9);
    ticks = Duration.zero;
  });

  /// Time passes: both clocks move.
  void pass(Duration time) {
    now = now.add(time);
    ticks += time;
  }

  AppLockController lock({FakeBiometrics? biometrics}) => testLock(
    biometrics: biometrics,
    clock: () => now,
    monotonic: () => ticks,
  );

  Future<AppLockController> signedIn({FakeBiometrics? biometrics}) async {
    final c = lock(biometrics: biometrics);
    await c.load();
    c.session(owner: ownerKey, signedOut: false);
    return c;
  }

  Future<void> type(AppLockController c, String code) async {
    for (final d in code.split('')) {
      c.press(d);
    }
    // The digest and the store answer in microtasks.
    for (var i = 0; i < 5; i++) {
      await Future<void>.delayed(Duration.zero);
    }
  }

  test('off: nothing covers the app, signed in or not', () async {
    final c = await signedIn();
    expect(c.enabled, isFalse);
    expect(c.layer, LockLayer.none);
    c.lifecycle(AppLifecycleState.paused);
    expect(c.layer, LockLayer.none);
  });

  test('a new code is asked twice; a mismatch starts over; only a salted '
      'digest is kept', () async {
    final c = await signedIn();
    final saved = c.chooseCode();
    expect(c.stage, LockStage.choose);
    expect(c.layer, LockLayer.keypad);
    await type(c, '1234');
    expect(c.stage, LockStage.confirm);
    expect(c.prompt, LockPrompt.enterAgain);
    await type(c, '1243');
    expect(c.stage, LockStage.choose);
    expect(c.prompt, LockPrompt.mismatch);
    expect(c.bad, isTrue);
    await type(c, '2580');
    await type(c, '2580');
    expect(await saved, isTrue);
    expect(c.enabled, isTrue);
    expect(c.layer, LockLayer.none);

    final stored = (await storedLock())!;
    expect(stored.keys, containsAll(['owner', 'salt', 'digest', 'rounds']));
    expect(stored.values.whereType<String>(), isNot(contains('2580')));
    expect(stored['digest'], isNot(contains('2580')));
    expect(
      stored['digest'],
      lockDigest('2580', stored['salt'] as String, stored['rounds'] as int),
    );
    expect(stored['owner'], ownerKey);
  });

  test('cancelling a new code keeps what was there', () async {
    final c = await signedIn();
    final saved = c.chooseCode();
    await type(c, '12');
    c.cancelChoosing();
    expect(await saved, isFalse);
    expect(c.layer, LockLayer.none);
    expect(await storedLock(), isNull);
  });

  test('launch with a lock: covered until it is read, then the keypad; the '
      'right code opens', () async {
    await storeLock('2580');
    final c = lock();
    c.session(owner: ownerKey, signedOut: false);
    expect(c.layer, LockLayer.cover);
    await c.load();
    expect(c.layer, LockLayer.keypad);
    expect(c.stage, LockStage.unlock);
    c.press('2');
    c.backspace();
    expect(c.entered, 0);
    await type(c, '2580');
    expect(c.layer, LockLayer.none);
  });

  test('5 wrong codes: tries left, then 30 s that a restart keeps', () async {
    await storeLock('2580');
    final c = lock();
    await c.load();
    c.session(owner: ownerKey, signedOut: false);
    for (final left in [4, 3, 2, 1]) {
      await type(c, '0000');
      expect(c.prompt, LockPrompt.wrong);
      expect(c.triesLeft, left);
      expect(c.layer, LockLayer.keypad);
    }
    await type(c, '0000');
    expect(c.coolDownSeconds, 30);
    // The keys rest meanwhile, the right code included.
    await type(c, '2580');
    expect(c.layer, LockLayer.keypad);
    expect(c.entered, 0);

    final again = lock();
    await again.load();
    again.session(owner: ownerKey, signedOut: false);
    pass(const Duration(seconds: 12));
    expect(again.coolDownSeconds, 18);
    pass(const Duration(seconds: 18));
    expect(again.coolingUntil, isNull);
    await type(again, '2580');
    expect(again.layer, LockLayer.none);
    expect((await storedLock())!['tries'], 0);
    expect((await storedLock())!['until'], isNull);
  });

  group('auto-lock', () {
    for (final (after, away, locks) in [
      (60, 59, false),
      (60, 60, true),
      (0, 0, true),
      (900, 899, false),
      (900, 900, true),
    ]) {
      test(
        'after $after s, away $away s: ${locks ? 'locked' : 'open'}',
        () async {
          await storeLock('2580', after: after);
          final c = await signedIn();
          await type(c, '2580');
          c.lifecycle(AppLifecycleState.inactive);
          expect(c.layer, LockLayer.cover);
          c.lifecycle(AppLifecycleState.hidden);
          c.lifecycle(AppLifecycleState.paused);
          now = now.add(Duration(seconds: away));
          c.lifecycle(AppLifecycleState.inactive);
          c.lifecycle(AppLifecycleState.resumed);
          expect(c.layer, locks ? LockLayer.keypad : LockLayer.none);
        },
      );
    }

    for (final after in lockAfterChoices) {
      test('after $after s: the phone\'s clock set back while away (2 h away, '
          'set back 2 h 1 s) locks', () async {
        await storeLock('2580', after: after);
        final c = await signedIn();
        await type(c, '2580');
        c.lifecycle(AppLifecycleState.inactive);
        c.lifecycle(AppLifecycleState.hidden);
        c.lifecycle(AppLifecycleState.paused);
        now = now.subtract(const Duration(seconds: 1));
        c.lifecycle(AppLifecycleState.hidden);
        c.lifecycle(AppLifecycleState.inactive);
        c.lifecycle(AppLifecycleState.resumed);
        expect(c.layer, LockLayer.keypad);
      });
    }

    test('a pulled-down shade or a dialog only covers', () async {
      await storeLock('2580', after: 0);
      final c = await signedIn();
      await type(c, '2580');
      c.lifecycle(AppLifecycleState.inactive);
      expect(c.layer, LockLayer.cover);
      now = now.add(const Duration(minutes: 30));
      c.lifecycle(AppLifecycleState.resumed);
      expect(c.layer, LockLayer.none);
    });
  });

  group('the boot clock (which setting the phone\'s clock does not move)', () {
    // Milliseconds since the phone started.
    late int boot;
    late List<Completer<int?>> asked;

    setUp(() {
      boot = 7200000;
      asked = [];
    });

    Future<AppLockController> open(
      Future<int?> Function() bootClock, {
      int after = 60,
    }) async {
      await storeLock('2580', after: after);
      final c = testLock(clock: () => now, bootClock: bootClock);
      await c.load();
      c.session(owner: ownerKey, signedOut: false);
      await type(c, '2580');
      expect(c.layer, LockLayer.none);
      return c;
    }

    /// Lonora left for [real] (the boot clock) while the phone's clock moved [shown].
    void away(AppLockController c, Duration real, Duration shown) {
      c.lifecycle(AppLifecycleState.inactive);
      c.lifecycle(AppLifecycleState.hidden);
      c.lifecycle(AppLifecycleState.paused);
      boot += real.inMilliseconds;
      now = now.add(shown);
      c.lifecycle(AppLifecycleState.hidden);
      c.lifecycle(AppLifecycleState.inactive);
      c.lifecycle(AppLifecycleState.resumed);
    }

    for (final (after, real, shown, locks) in [
      // The clock set back by all but 30 s, or all but 10 minutes, of 2 h away.
      (60, const Duration(hours: 2), const Duration(seconds: 30), true),
      (900, const Duration(hours: 2), const Duration(minutes: 10), true),
      (60, const Duration(seconds: 60), const Duration(seconds: 5), true),
      (60, const Duration(seconds: 59), const Duration(seconds: 59), false),
      (900, const Duration(seconds: 899), const Duration(seconds: 899), false),
      // The phone's clock alone still locks (it moved forward).
      (60, const Duration(seconds: 30), const Duration(hours: 1), true),
    ]) {
      test('after ${after}s, ${real.inSeconds}s away by the boot clock and '
          '${shown.inSeconds}s by the phone\'s: '
          '${locks ? 'locked' : 'open'}', () async {
        final c = await open(() async => boot, after: after);
        away(c, real, shown);
        await type(c, '');
        expect(c.layer, locks ? LockLayer.keypad : LockLayer.none);
      });
    }

    test('the cover stays until the boot clock answers', () async {
      final c = await open(() {
        final answer = Completer<int?>();
        asked.add(answer);
        return answer.future;
      });
      away(c, const Duration(hours: 2), const Duration(seconds: 30));
      expect(asked, hasLength(2));
      asked[0].complete(0);
      await type(c, '');
      expect(c.layer, LockLayer.cover);
      asked[1].complete(const Duration(hours: 2).inMilliseconds);
      await type(c, '');
      expect(c.layer, LockLayer.keypad);

      // Not long enough: the cover goes once it answers.
      await type(c, '2580');
      away(c, const Duration(seconds: 30), const Duration(seconds: 30));
      expect(c.layer, LockLayer.cover);
      asked[2].complete(1000);
      asked[3].complete(31000);
      await type(c, '');
      expect(c.layer, LockLayer.none);
    });

    test('no answer (null, an error): the phone\'s clock decides', () async {
      for (final bootClock in <Future<int?> Function()>[
        () async => null,
        () => Future.error(StateError('channel')),
      ]) {
        final c = await open(bootClock);
        away(c, const Duration(hours: 2), const Duration(seconds: 30));
        await type(c, '');
        expect(c.layer, LockLayer.none);
        away(c, const Duration(hours: 2), const Duration(hours: 2));
        await type(c, '');
        expect(c.layer, LockLayer.keypad);
      }
    });

    test('the phone restarted meanwhile (its boot clock restarted): the '
        'phone\'s clock decides', () async {
      final c = await open(() async => boot);
      c.lifecycle(AppLifecycleState.paused);
      boot = 5000;
      now = now.add(const Duration(seconds: 30));
      c.lifecycle(AppLifecycleState.resumed);
      await type(c, '');
      expect(c.layer, LockLayer.none);
    });

    testWidgets('a boot clock that does not answer within 1 s: the phone\'s '
        'clock decides', (tester) async {
      await storeLock('2580');
      final c = testLock(
        clock: () => now,
        bootClock: () => Completer<int?>().future,
      );
      await c.load();
      c.session(owner: ownerKey, signedOut: false);
      for (final d in '2580'.split('')) {
        c.press(d);
      }
      await tester.pump();
      expect(c.layer, LockLayer.none);
      away(c, const Duration(hours: 2), const Duration(seconds: 30));
      await tester.pump(const Duration(milliseconds: 999));
      expect(c.layer, LockLayer.cover);
      await tester.pump(const Duration(milliseconds: 1));
      expect(c.layer, LockLayer.none);
    });
  });

  group('fingerprint or face', () {
    test('recognised opens; not recognised says so; a cancelled prompt goes '
        'back quietly', () async {
      final phone = FakeBiometrics();
      await storeLock('2580', biometric: true);
      final c = await signedIn(biometrics: phone);
      expect(c.biometric, isTrue);

      phone.answer = false;
      await c.unlockWithBiometrics(l10n);
      expect(c.layer, LockLayer.keypad);
      expect(c.bad, isTrue);

      phone.answer = null;
      await c.unlockWithBiometrics(l10n);
      expect(c.layer, LockLayer.keypad);
      expect(c.bad, isFalse);
      expect(c.prompt, LockPrompt.enterCode);

      phone.answer = true;
      await c.unlockWithBiometrics(l10n);
      expect(c.layer, LockLayer.none);
      expect(phone.prompts, 3);
    });

    test('the phone\'s prompt is not leaving Lonora', () async {
      final phone = FakeBiometrics();
      await storeLock('2580', biometric: true, after: 0);
      final c = await signedIn(biometrics: phone);
      phone.during = () async {
        c.lifecycle(AppLifecycleState.inactive);
        c.lifecycle(AppLifecycleState.paused);
      };
      await c.unlockWithBiometrics(l10n);
      c.lifecycle(AppLifecycleState.resumed);
      expect(c.layer, LockLayer.none);
    });

    test('not offered during the cool-down', () async {
      final phone = FakeBiometrics();
      await storeLock(
        '2580',
        biometric: true,
        until: now.add(const Duration(seconds: 20)),
      );
      final c = await signedIn(biometrics: phone);
      await c.unlockWithBiometrics(l10n);
      expect(phone.prompts, 0);
      expect(c.layer, LockLayer.keypad);
    });

    test(
      'a fingerprint added to the phone while the keypad is up: no prompt, '
      'the option goes off, the code is asked with a line and opens',
      () async {
        final phone = FakeBiometrics();
        await storeLock('2580', biometric: true);
        final c = await signedIn(biometrics: phone);
        await type(c, '');
        expect(phone.keysChecked, 1);
        expect(c.offersBiometric, isTrue);
        phone.valid = false;
        await c.unlockWithBiometrics(l10n);
        expect(phone.keysChecked, 2);
        expect(phone.prompts, 0);
        expect(c.biometric, isFalse);
        expect((await storedLock())!['biometric'], isFalse);
        expect(phone.keysDeleted, 1);
        expect(c.layer, LockLayer.keypad);
        expect(c.prompt, LockPrompt.biometricsChanged);
        expect(c.busy, isFalse);
        expect(c.bad, isFalse);
        // The key is gone: nothing more is asked of the phone.
        await c.unlockWithBiometrics(l10n);
        expect(phone.keysChecked, 2);
        await type(c, '2580');
        expect(c.layer, LockLayer.none);
      },
    );

    test(
      'a fingerprint added to the phone, then the lock closes (at launch, on '
      'the way back): the fingerprint key is never offered, the option goes '
      'off, the code is asked with a line and opens',
      () async {
        final phone = FakeBiometrics()..valid = false;
        await storeLock('2580', biometric: true);
        final c = lock(biometrics: phone);
        await c.load();
        c.session(owner: ownerKey, signedOut: false);
        expect(c.layer, LockLayer.keypad);
        expect(c.offersBiometric, isFalse);
        await type(c, '');
        expect(phone.keysChecked, 1);
        expect(phone.prompts, 0);
        expect(c.biometric, isFalse);
        expect(c.offersBiometric, isFalse);
        expect((await storedLock())!['biometric'], isFalse);
        expect(phone.keysDeleted, 1);
        expect(c.prompt, LockPrompt.biometricsChanged);
        await type(c, '2580');
        expect(c.layer, LockLayer.none);

        phone.valid = true;
        expect(await c.setBiometric(true, l10n), isTrue);
        phone.valid = false;
        c.lifecycle(AppLifecycleState.paused);
        pass(const Duration(hours: 1));
        c.lifecycle(AppLifecycleState.resumed);
        expect(c.layer, LockLayer.keypad);
        expect(c.offersBiometric, isFalse);
        await type(c, '');
        expect(phone.keysChecked, 2);
        expect(c.biometric, isFalse);
        expect(c.offersBiometric, isFalse);
        expect((await storedLock())!['biometric'], isFalse);
        expect(phone.keysDeleted, 2);
        expect(c.prompt, LockPrompt.biometricsChanged);
        // Only the prompt that turned it on again.
        expect(phone.prompts, 1);
        await type(c, '2580');
        expect(c.layer, LockLayer.none);
      },
    );

    test('as the lock closes, the fingerprint key waits for the phone to '
        'answer for it', () async {
      final phone = FakeBiometrics();
      final answer = phone.keyAnswer = Completer<bool?>();
      await storeLock('2580', biometric: true);
      final c = await signedIn(biometrics: phone);
      await type(c, '');
      expect(c.layer, LockLayer.keypad);
      expect(c.biometric, isTrue);
      expect(c.offersBiometric, isFalse);
      answer.complete(true);
      await type(c, '');
      expect(c.offersBiometric, isTrue);
      expect(c.prompt, LockPrompt.enterCode);
    });

    test('a key the phone cannot check (none, or no answer): the prompt '
        'decides, as before', () async {
      final phone = FakeBiometrics()..valid = null;
      await storeLock('2580', biometric: true);
      final c = await signedIn(biometrics: phone);
      await type(c, '');
      expect(c.offersBiometric, isTrue);
      await c.unlockWithBiometrics(l10n);
      expect(phone.keysChecked, 2);
      expect(phone.prompts, 1);
      expect(c.biometric, isTrue);
      expect(c.layer, LockLayer.none);
    });

    testWidgets('a key that does not answer within 1 s: the prompt decides', (
      tester,
    ) async {
      final phone = SilentKey();
      await storeLock('2580', biometric: true);
      final c = await signedIn(biometrics: phone);
      unawaited(c.unlockWithBiometrics(l10n));
      await tester.pump(const Duration(milliseconds: 999));
      expect(phone.prompts, 0);
      expect(c.busy, isTrue);
      expect(c.offersBiometric, isFalse);
      await tester.pump(const Duration(milliseconds: 1));
      expect(phone.prompts, 1);
      expect(c.offersBiometric, isTrue);
      expect(c.layer, LockLayer.none);
    });

    test('turned on before its key existed (none): the code that opens the '
        'lock makes it, once', () async {
      final phone = FakeBiometrics()..valid = null;
      await storeLock('2580', biometric: true);
      final c = await signedIn(biometrics: phone);
      await type(c, '2580');
      expect(c.layer, LockLayer.none);
      expect(phone.keysChecked, 1);
      expect(phone.keysMade, 1);
      expect(phone.prompts, 0);
      // The next time the lock closes the key answers; the code makes no other.
      phone.valid = true;
      c.lifecycle(AppLifecycleState.paused);
      pass(const Duration(hours: 1));
      c.lifecycle(AppLifecycleState.resumed);
      await type(c, '2580');
      expect(c.layer, LockLayer.none);
      expect(phone.keysChecked, 2);
      expect(phone.keysMade, 1);
    });

    test('a key that answers, an unlock by fingerprint, fingerprint unlock '
        'off: the code makes no key', () async {
      final valid = FakeBiometrics();
      await storeLock('2580', biometric: true);
      var c = await signedIn(biometrics: valid);
      await type(c, '2580');
      expect(c.layer, LockLayer.none);
      expect(valid.keysMade, 0);

      // The fingerprint may be one added since: never the key's baseline.
      final none = FakeBiometrics()..valid = null;
      c = await signedIn(biometrics: none);
      await type(c, '');
      await c.unlockWithBiometrics(l10n);
      expect(c.layer, LockLayer.none);
      expect(none.prompts, 1);
      expect(none.keysMade, 0);

      final off = FakeBiometrics()..valid = null;
      await storeLock('2580');
      c = await signedIn(biometrics: off);
      await type(c, '2580');
      expect(c.layer, LockLayer.none);
      expect(off.keysMade, 0);
    });

    testWidgets('a key that does not answer within 1 s is not «none»: the '
        'code makes no key', (tester) async {
      final phone = SilentKey();
      await storeLock('2580', biometric: true);
      final c = await signedIn(biometrics: phone);
      await tester.pump(const Duration(seconds: 1));
      expect(c.offersBiometric, isTrue);
      for (final d in '2580'.split('')) {
        c.press(d);
      }
      await tester.pump();
      expect(c.layer, LockLayer.none);
      expect(phone.keysMade, 0);
    });

    test('the key is made once the phone confirms; it goes with the option, '
        'the lock and a sign-out', () async {
      final phone = FakeBiometrics()..answer = false;
      await storeLock('2580');
      final c = await signedIn(biometrics: phone);
      await type(c, '2580');
      expect(await c.setBiometric(true, l10n), isFalse);
      expect(phone.keysMade, 0);
      phone.answer = true;
      expect(await c.setBiometric(true, l10n), isTrue);
      expect(phone.keysMade, 1);
      expect(phone.keysDeleted, 0);
      expect(await c.setBiometric(false, l10n), isTrue);
      expect(phone.keysDeleted, 1);
      await c.turnOff();
      expect(phone.keysDeleted, 2);

      final other = FakeBiometrics();
      await storeLock('2580', biometric: true);
      final d = await signedIn(biometrics: other);
      d.session(owner: null, signedOut: true);
      await type(d, '');
      expect(other.keysDeleted, 1);
      expect(await storedLock(), isNull);
    });

    test('turning it on needs the phone to confirm', () async {
      final phone = FakeBiometrics()..answer = false;
      await storeLock('2580');
      final c = await signedIn(biometrics: phone);
      await type(c, '2580');
      expect(await c.setBiometric(true, l10n), isFalse);
      expect(c.biometric, isFalse);
      phone.answer = true;
      expect(await c.setBiometric(true, l10n), isTrue);
      expect((await storedLock())!['biometric'], isTrue);
      expect(await c.setBiometric(false, l10n), isTrue);
      expect(c.biometric, isFalse);
    });
  });

  test('the auto-lock delay is kept', () async {
    await storeLock('2580');
    final c = await signedIn();
    await type(c, '2580');
    await c.setAfter(900);
    expect(c.after, 900);
    expect((await storedLock())!['after'], 900);
    await c.setAfter(42);
    expect(c.after, 900);
  });

  group('never a lock-out', () {
    test('the owner signing out removes the lock from the phone', () async {
      await storeLock('2580');
      final c = await signedIn();
      expect(c.layer, LockLayer.keypad);
      c.session(owner: null, signedOut: true);
      expect(c.layer, LockLayer.none);
      await Future<void>.delayed(Duration.zero);
      expect(c.enabled, isFalse);
      expect(await storedLock(), isNull);
      c.session(owner: ownerKey, signedOut: false);
      expect(c.layer, LockLayer.none);
    });

    test('an expired session uncovers the app and keeps the lock; signing in '
        'again (the account itself) opens it until it is next left', () async {
      await storeLock('2580', after: 0);
      final c = await signedIn();
      expect(c.layer, LockLayer.keypad);
      c.session(owner: null, signedOut: true, expired: true);
      expect(c.layer, LockLayer.none);
      await Future<void>.delayed(Duration.zero);
      expect(await storedLock(), isNotNull);
      c.session(owner: ownerKey, signedOut: false);
      expect(c.enabled, isTrue);
      expect(c.layer, LockLayer.none);
      c.lifecycle(AppLifecycleState.paused);
      c.lifecycle(AppLifecycleState.resumed);
      expect(c.layer, LockLayer.keypad);
    });

    test(
      'a launch whose session had expired opens unlocked after sign-in',
      () async {
        await storeLock('2580');
        final c = lock();
        c.session(owner: null, signedOut: true, expired: true);
        await c.load();
        c.session(owner: ownerKey, signedOut: false);
        expect(c.layer, LockLayer.none);
        expect(c.enabled, isTrue);
      },
    );

    test(
      'a launch with no session at all removes a lock left behind',
      () async {
        await storeLock('2580');
        final c = lock();
        c.session(owner: null, signedOut: true);
        await c.load();
        expect(await storedLock(), isNull);
        c.session(owner: ownerKey, signedOut: false);
        expect(c.layer, LockLayer.none);
        expect(c.enabled, isFalse);
      },
    );

    test(
      'forgetting (sign-out, «Forgot the code?») removes it from the phone',
      () async {
        await storeLock('2580');
        final c = await signedIn();
        await c.forget();
        expect(c.enabled, isFalse);
        expect(c.layer, LockLayer.none);
        expect(await storedLock(), isNull);
      },
    );

    test(
      'another owner signing in on the phone removes the previous lock',
      () async {
        await storeLock('2580');
        final c = lock();
        await c.load();
        c.session(
          owner: lockOwner(testServer, 'someone-else'),
          signedOut: false,
        );
        await Future<void>.delayed(Duration.zero);
        expect(c.layer, LockLayer.none);
        expect(await storedLock(), isNull);
      },
    );

    test('an unreadable store reads as no lock', () async {
      final c = testLock(vault: const BrokenVault());
      await c.load();
      c.session(owner: ownerKey, signedOut: false);
      expect(c.layer, LockLayer.none);
    });

    test('turning it off removes it', () async {
      await storeLock('2580');
      final c = await signedIn();
      await type(c, '2580');
      await c.turnOff();
      expect(c.enabled, isFalse);
      expect(await storedLock(), isNull);
    });
  });

  group('a new code never opens a closed lock', () {
    for (final typed in ['', '12', '1234']) {
      test('a new code left open (${typed.isEmpty ? 'nothing' : typed} typed) '
          'when Lonora locks goes: only the owner\'s code opens', () async {
        await storeLock('2580');
        final c = await signedIn();
        await type(c, '2580');
        final saved = c.chooseCode();
        await type(c, typed);
        c.lifecycle(AppLifecycleState.inactive);
        c.lifecycle(AppLifecycleState.hidden);
        c.lifecycle(AppLifecycleState.paused);
        now = now.add(const Duration(hours: 2));
        c.lifecycle(AppLifecycleState.hidden);
        c.lifecycle(AppLifecycleState.inactive);
        c.lifecycle(AppLifecycleState.resumed);
        expect(c.stage, LockStage.unlock);
        expect(c.prompt, LockPrompt.enterCode);
        expect(c.entered, 0);
        expect(await saved, isFalse);

        // Any 4 digits twice are two wrong codes, not a new code.
        await type(c, '9999');
        await type(c, '9999');
        expect(c.layer, LockLayer.keypad);
        expect(c.triesLeft, 3);
        final stored = (await storedLock())!;
        expect(
          stored['digest'],
          lockDigest('2580', stored['salt'] as String, stored['rounds'] as int),
        );
        await type(c, '2580');
        expect(c.layer, LockLayer.none);
      });
    }

    test('no new code is asked while the lock is closed', () async {
      await storeLock('2580');
      final c = await signedIn();
      expect(await c.chooseCode(), isFalse);
      expect(c.stage, LockStage.unlock);
      await type(c, '2580');
      expect(c.layer, LockLayer.none);
    });

    test('a new code still being saved when Lonora locks is dropped', () async {
      await storeLock('2580');
      final hash = SlowHash();
      final c = AppLockController(
        biometrics: FakeBiometrics(),
        hash: hash.call,
        clock: () => now,
        rounds: 2,
      );
      await c.load();
      c.session(owner: ownerKey, signedOut: false);
      c.press('2');
      c.press('5');
      c.press('8');
      c.press('0');
      await type(c, '');
      hash.finish();
      await type(c, '');
      expect(c.layer, LockLayer.none);
      final saved = c.chooseCode();
      await type(c, '7777');
      await type(c, '7777');
      expect(c.busy, isTrue);
      c.lifecycle(AppLifecycleState.paused);
      now = now.add(const Duration(hours: 1));
      c.lifecycle(AppLifecycleState.resumed);
      hash.finish();
      expect(await saved, isFalse);
      await type(c, '');
      expect(c.stage, LockStage.unlock);
      expect(c.busy, isFalse);
      final stored = (await storedLock())!;
      expect(
        stored['digest'],
        lockDigest('2580', stored['salt'] as String, stored['rounds'] as int),
      );
    });

    test('signing out while a new code is saved leaves no lock', () async {
      final hash = SlowHash();
      final c = AppLockController(
        biometrics: FakeBiometrics(),
        hash: hash.call,
        clock: () => now,
        rounds: 2,
      );
      await c.load();
      c.session(owner: ownerKey, signedOut: false);
      final saved = c.chooseCode();
      await type(c, '7777');
      await type(c, '7777');
      c.session(owner: null, signedOut: true);
      hash.finish();
      expect(await saved, isFalse);
      await type(c, '');
      expect(await storedLock(), isNull);
      expect(c.settingsOwner, isNull);
    });
  });

  test('a wrong try is stored before the digest is done; the right code '
      'takes it back', () async {
    await storeLock('2580');
    final hash = SlowHash();
    final c = AppLockController(
      biometrics: FakeBiometrics(),
      hash: hash.call,
      clock: () => now,
      rounds: 2,
    );
    await c.load();
    c.session(owner: ownerKey, signedOut: false);
    for (final d in '1111'.split('')) {
      c.press(d);
    }
    await type(c, '');
    expect(c.prompt, LockPrompt.verifying);
    // Lonora killed here would still have counted it.
    expect((await storedLock())!['tries'], 1);
    hash.finish();
    await type(c, '');
    expect(c.prompt, LockPrompt.wrong);
    expect(c.triesLeft, 4);
    expect((await storedLock())!['tries'], 1);

    for (final d in '2580'.split('')) {
      c.press(d);
    }
    await type(c, '');
    expect((await storedLock())!['tries'], 2);
    // Still «Verifying…», not the wrong-code line.
    expect(c.prompt, LockPrompt.verifying);
    hash.finish();
    await type(c, '');
    expect(c.layer, LockLayer.none);
    expect((await storedLock())!['tries'], 0);
  });

  test('the fifth try starts the cool-down in the store before its digest; '
      'the screen says «Verifying…» meanwhile', () async {
    await storeLock('2580', tries: 4);
    final hash = SlowHash();
    final c = AppLockController(
      biometrics: FakeBiometrics(),
      hash: hash.call,
      clock: () => now,
      rounds: 2,
    );
    await c.load();
    c.session(owner: ownerKey, signedOut: false);
    for (final d in '2580'.split('')) {
      c.press(d);
    }
    await type(c, '');
    expect((await storedLock())!['until'], isNotNull);
    expect(c.coolDownSeconds, 0);
    expect(c.prompt, LockPrompt.verifying);
    hash.finish();
    await type(c, '');
    expect(c.layer, LockLayer.none);
    expect((await storedLock())!['until'], isNull);
  });

  group('the cool-down', () {
    test('a phone clock set back never makes it longer than 30 s', () async {
      await storeLock('2580');
      final c = await signedIn();
      for (var i = 0; i < 5; i++) {
        await type(c, '0000');
      }
      expect(c.coolDownSeconds, 30);
      now = now.subtract(const Duration(hours: 2));
      expect(c.coolDownSeconds, 30);
      pass(const Duration(seconds: 10));
      expect(c.coolDownSeconds, 20);
      pass(const Duration(seconds: 20));
      expect(c.coolingUntil, isNull);
      await type(c, '2580');
      expect(c.layer, LockLayer.none);
    });

    test('a phone clock set forward does not end it', () async {
      await storeLock('2580');
      final c = await signedIn();
      for (var i = 0; i < 5; i++) {
        await type(c, '0000');
      }
      expect(c.coolDownSeconds, 30);
      now = now.add(const Duration(hours: 1));
      expect(c.coolDownSeconds, 30);
      // The keys still rest, the right code included.
      await type(c, '2580');
      expect(c.layer, LockLayer.keypad);
      expect(c.entered, 0);
      pass(const Duration(seconds: 29));
      expect(c.coolDownSeconds, 1);
      pass(const Duration(seconds: 1));
      expect(c.coolingUntil, isNull);
      await type(c, '2580');
      expect(c.layer, LockLayer.none);
    });

    test('a stored end far ahead (the clock went back while Lonora was '
        'closed) rests 30 s from launch', () async {
      await storeLock('2580', until: now.add(const Duration(hours: 2)));
      final c = await signedIn();
      expect(c.coolDownSeconds, 30);
      pass(const Duration(seconds: 30));
      expect(c.coolingUntil, isNull);
      await type(c, '2580');
      expect(c.layer, LockLayer.none);
    });

    test('it never holds back choosing a new code', () async {
      await storeLock(
        '2580',
        after: 0,
        until: now.add(const Duration(seconds: 20)),
      );
      final c = await signedIn();
      expect(c.coolDownSeconds, 20);
      // The session expires; signing in again (the account itself) opens Lonora.
      c.session(owner: null, signedOut: true, expired: true);
      c.session(owner: ownerKey, signedOut: false);
      expect(c.layer, LockLayer.none);
      final saved = c.chooseCode();
      expect(c.coolDownSeconds, 0);
      await type(c, '1357');
      expect(c.stage, LockStage.confirm);
      await type(c, '1357');
      expect(await saved, isTrue);
      expect((await storedLock())!['until'], isNull);
    });
  });

  group('the phone\'s prompt and leaving Lonora', () {
    test(
      'Home pressed while the Settings prompt is up: the time away counts',
      () async {
        final phone = FakeBiometrics()..answer = null;
        await storeLock('2580');
        final c = await signedIn(biometrics: phone);
        await type(c, '2580');
        phone.during = () async {
          c.lifecycle(AppLifecycleState.inactive);
          c.lifecycle(AppLifecycleState.hidden);
          c.lifecycle(AppLifecycleState.paused);
        };
        // The prompt is cancelled as Lonora goes.
        expect(await c.setBiometric(true, l10n), isFalse);
        now = now.add(const Duration(hours: 1));
        c.lifecycle(AppLifecycleState.inactive);
        c.lifecycle(AppLifecycleState.resumed);
        expect(c.layer, LockLayer.keypad);
      },
    );

    for (final (answer, locks) in [
      (true, false),
      (false, true),
      (null, true),
    ]) {
      test(
        'Lonora back before the prompt answers ($answer): '
        '${locks ? 'the time away counts' : 'recognised, never left'}',
        () async {
          final phone = FakeBiometrics()..answer = answer;
          await storeLock('2580', after: 0);
          final c = await signedIn(biometrics: phone);
          await type(c, '2580');
          phone.during = () async {
            for (final state in const [
              AppLifecycleState.inactive,
              AppLifecycleState.hidden,
              AppLifecycleState.paused,
              AppLifecycleState.hidden,
              AppLifecycleState.inactive,
              AppLifecycleState.resumed,
            ]) {
              c.lifecycle(state);
            }
            // Not yet decided while the prompt is up.
            expect(c.layer, LockLayer.none);
          };
          await c.setBiometric(true, l10n);
          expect(c.layer, locks ? LockLayer.keypad : LockLayer.none);
          expect(c.biometric, answer == true);
        },
      );
    }
  });

  group('a slow store', () {
    Future<(AppLockController, SlowVault)> openAfter5s(
      WidgetTester tester, {
      FakeBiometrics? biometrics,
    }) async {
      final vault = SlowVault();
      final c = testLock(
        vault: vault,
        clock: () => now,
        biometrics: biometrics,
      );
      c.session(owner: ownerKey, signedOut: false);
      unawaited(c.load());
      await tester.pump(const Duration(seconds: 4));
      expect(c.layer, LockLayer.cover);
      await tester.pump(const Duration(seconds: 1));
      expect(c.loaded, isTrue);
      expect(c.layer, LockLayer.none);
      return (c, vault);
    }

    testWidgets('no answer within 5 s reads as no lock', (tester) async {
      final (c, _) = await openAfter5s(tester);
      await tester.pump(const Duration(minutes: 1));
      expect(c.layer, LockLayer.none);
      expect(c.enabled, isFalse);
    });

    testWidgets('a late answer with this owner\'s lock closes Lonora at once', (
      tester,
    ) async {
      final (c, vault) = await openAfter5s(tester);
      vault.answer(testSettings('2580'));
      await tester.pump();
      expect(c.enabled, isTrue);
      expect(c.layer, LockLayer.keypad);
      for (final d in '2580'.split('')) {
        c.press(d);
      }
      await tester.pump();
      expect(c.layer, LockLayer.none);
    });

    testWidgets('a late answer with this owner\'s lock, a fingerprint added to '
        'the phone since: the fingerprint key is not offered', (tester) async {
      final phone = FakeBiometrics()..valid = false;
      final (c, vault) = await openAfter5s(tester, biometrics: phone);
      vault.answer(testSettings('2580', biometric: true));
      await tester.pump();
      expect(c.layer, LockLayer.keypad);
      expect(phone.keysChecked, 1);
      expect(c.biometric, isFalse);
      expect(c.offersBiometric, isFalse);
      expect(c.prompt, LockPrompt.biometricsChanged);
    });

    testWidgets('a late answer with another owner\'s lock: nothing, and it is '
        'removed as at launch', (tester) async {
      final (c, vault) = await openAfter5s(tester);
      vault.answer(
        testSettings('2580', owner: lockOwner(testServer, 'someone-else')),
      );
      await tester.pump();
      expect(c.enabled, isFalse);
      expect(c.layer, LockLayer.none);
      expect(vault.cleared, isTrue);
    });

    testWidgets('a code chosen meanwhile: the new one wins', (tester) async {
      final (c, vault) = await openAfter5s(tester);
      final saved = c.chooseCode();
      for (final d in '13571357'.split('')) {
        c.press(d);
        await tester.pump();
      }
      expect(await saved, isTrue);
      vault.answer(testSettings('2580'));
      await tester.pump();
      expect(c.layer, LockLayer.none);
      final stored = (await storedLock())!;
      expect(
        stored['digest'],
        lockDigest('1357', stored['salt'] as String, stored['rounds'] as int),
      );
      c.lifecycle(AppLifecycleState.paused);
      now = now.add(const Duration(hours: 1));
      c.lifecycle(AppLifecycleState.resumed);
      for (final d in '2580'.split('')) {
        c.press(d);
      }
      await tester.pump();
      expect(c.layer, LockLayer.keypad);
      for (final d in '1357'.split('')) {
        c.press(d);
      }
      await tester.pump();
      expect(c.layer, LockLayer.none);
    });

    testWidgets('a late answer while a new code is chosen: left unsaved, the '
        'lock closes Lonora', (tester) async {
      final (c, vault) = await openAfter5s(tester);
      final saved = c.chooseCode();
      c.press('1');
      vault.answer(testSettings('2580'));
      await tester.pump();
      expect(c.stage, LockStage.choose);
      expect(c.entered, 1);
      c.cancelChoosing();
      expect(await saved, isFalse);
      await tester.pump();
      expect(c.enabled, isTrue);
      expect(c.stage, LockStage.unlock);
      expect(c.layer, LockLayer.keypad);
      for (final d in '2580'.split('')) {
        c.press(d);
      }
      await tester.pump();
      expect(c.layer, LockLayer.none);
    });

    testWidgets('a late answer while a new code is chosen: saved, the new one '
        'wins', (tester) async {
      final (c, vault) = await openAfter5s(tester);
      final saved = c.chooseCode();
      c.press('1');
      vault.answer(testSettings('2580'));
      await tester.pump();
      for (final d in '3571357'.split('')) {
        c.press(d);
        await tester.pump();
      }
      expect(await saved, isTrue);
      await tester.pump();
      expect(c.layer, LockLayer.none);
      final stored = (await storedLock())!;
      expect(
        stored['digest'],
        lockDigest('1357', stored['salt'] as String, stored['rounds'] as int),
      );
    });
  });

  test('a new code keeps the other settings', () async {
    await storeLock('2580', biometric: true, after: 900);
    final c = await signedIn();
    await type(c, '2580');
    final saved = c.chooseCode();
    await type(c, '1111');
    await type(c, '1111');
    expect(await saved, isTrue);
    final stored = (await storedLock())!;
    expect(stored['biometric'], isTrue);
    expect(stored['after'], 900);
    c.lifecycle(AppLifecycleState.paused);
    now = now.add(const Duration(hours: 1));
    c.lifecycle(AppLifecycleState.resumed);
    await type(c, '2580');
    expect(c.layer, LockLayer.keypad);
    await type(c, '1111');
    expect(c.layer, LockLayer.none);
  });
}
