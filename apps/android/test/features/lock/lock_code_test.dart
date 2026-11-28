import 'dart:convert';
import 'dart:math';

import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/features/lock/lock_code.dart';

String hex(String b64) => base64Url
    .decode(b64)
    .map((b) => b.toRadixString(16).padLeft(2, '0'))
    .join();

void main() {
  test('PBKDF2-HMAC-SHA-256 matches the published vectors', () {
    // RFC 7914 §11 / the common PBKDF2-HMAC-SHA-256 vectors ("password", "salt").
    final salt = base64Url.encode(utf8.encode('salt'));
    expect(
      hex(lockDigest('password', salt, 1)),
      '120fb6cffcf8b32c43e7225256c4f837a86548c92ccc35480805987cb70be17b',
    );
    expect(
      hex(lockDigest('password', salt, 2)),
      'ae4d0c95af6b46d32d0adff928f06dd02a303f8ef3c251dfd6e2d85a95474c43',
    );
    expect(
      hex(lockDigest('password', salt, 4096)),
      'c5e478d59288c841aa530db6845c4c8d962893a001ce4e11a4963873aa98134a',
    );
  });

  test('the digest depends on the code, the salt and the rounds; never the code itself', () {
    final salt = newLockSalt(Random(1));
    final digest = lockDigest('1234', salt, 3);
    expect(digest, isNot(contains('1234')));
    expect(lockDigest('1234', salt, 3), digest);
    expect(lockDigest('1235', salt, 3), isNot(digest));
    expect(lockDigest('1234', newLockSalt(Random(2)), 3), isNot(digest));
    expect(lockDigest('1234', salt, 4), isNot(digest));
  });

  test('a salt is 16 random bytes', () {
    expect(base64Url.decode(newLockSalt()), hasLength(16));
    expect(newLockSalt(), isNot(newLockSalt()));
  });

  test('digests compare whole', () {
    expect(sameLockDigest('abcd', 'abcd'), isTrue);
    expect(sameLockDigest('abcd', 'abce'), isFalse);
    expect(sameLockDigest('abcd', 'abc'), isFalse);
  });

  test('the background digest is the same digest', () async {
    final salt = newLockSalt();
    expect(
      await lockDigestInBackground('0000', salt, 5),
      lockDigest('0000', salt, 5),
    );
  });
}
