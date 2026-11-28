// The app lock's code is never kept: only a PBKDF2-HMAC-SHA-256 digest of it under a random
// 16-byte salt, with Lonora's Web client's cost (apps/web/src/shell/settings/lock-state.ts:
// 210 000 rounds). The rounds are stored with the digest, so a later cost still reads older ones.
import 'dart:convert';
import 'dart:isolate';
import 'dart:math';
import 'dart:typed_data';

import 'package:crypto/crypto.dart';

const lockCodeLength = 4;
const lockRounds = 210000;

/// A fresh random salt (16 bytes, base64url).
String newLockSalt([Random? random]) {
  final r = random ?? Random.secure();
  return base64Url.encode([for (var i = 0; i < 16; i++) r.nextInt(256)]);
}

/// PBKDF2-HMAC-SHA-256 of [code] under [salt] (base64url), one 32-byte block, base64url.
String lockDigest(String code, String salt, int rounds) {
  final hmac = Hmac(sha256, utf8.encode(code));
  var u = hmac.convert([...base64Url.decode(salt), 0, 0, 0, 1]).bytes;
  final out = Uint8List.fromList(u);
  for (var i = 1; i < rounds; i++) {
    u = hmac.convert(u).bytes;
    for (var j = 0; j < out.length; j++) {
      out[j] ^= u[j];
    }
  }
  return base64Url.encode(out);
}

/// [lockDigest] off the UI thread (it takes a moment on a phone).
Future<String> lockDigestInBackground(String code, String salt, int rounds) =>
    Isolate.run(() => lockDigest(code, salt, rounds));

/// Compares two digests in constant time.
bool sameLockDigest(String a, String b) {
  if (a.length != b.length) return false;
  var diff = 0;
  for (var i = 0; i < a.length; i++) {
    diff |= a.codeUnitAt(i) ^ b.codeUnitAt(i);
  }
  return diff == 0;
}
