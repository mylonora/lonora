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

/// A secure storage that never answers.
class SilentVault extends LockVault {
  SilentVault();
  final _never = Completer<LockSettings?>();
  @override
  Future<LockSettings?> read() => _never.future;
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
  late DateTime now;
  late L10n l10n;

  TestWidgetsFlutterBinding.ensureInitialized();
  setUpAll(() async => l10n = await L10n.load());

  setUp(() {
    FlutterSecureStorage.setMockInitialValues({});
    now = DateTime.utc(2026, 11, 28, 9);
  });

  AppLockController lock({FakeBiometrics? biometrics}) =>
      testLock(biometrics: biometrics, clock: () => now);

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
    now = now.add(const Duration(seconds: 12));
    expect(again.coolDownSeconds, 18);
    now = now.add(const Duration(seconds: 18));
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
      now = now.add(const Duration(seconds: 10));
      expect(c.coolDownSeconds, 20);
      now = now.add(const Duration(seconds: 20));
      expect(c.coolingUntil, isNull);
      await type(c, '2580');
      expect(c.layer, LockLayer.none);
    });

    test('a stored end far ahead (the clock went back while Lonora was '
        'closed) rests 30 s from launch', () async {
      await storeLock('2580', until: now.add(const Duration(hours: 2)));
      final c = await signedIn();
      expect(c.coolDownSeconds, 30);
      now = now.add(const Duration(seconds: 30));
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

  testWidgets('a store that never answers reads as no lock after 5 s', (
    tester,
  ) async {
    final c = testLock(vault: SilentVault());
    c.session(owner: ownerKey, signedOut: false);
    unawaited(c.load());
    await tester.pump(const Duration(seconds: 4));
    expect(c.layer, LockLayer.cover);
    await tester.pump(const Duration(seconds: 1));
    expect(c.loaded, isTrue);
    expect(c.layer, LockLayer.none);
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
