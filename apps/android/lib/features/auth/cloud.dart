// Lonora Cloud (VISION Amendment 8): the app carries the service's address, a build setting the
// server's release script supplies (`--dart-define=LONORA_CLOUD_URL=https://…`), so sign-in asks
// for no server. The site answers where the owner's own installation is, and only after a proof
// of who they are (`POST /api/app/locate`); the installation then checks the sign-in itself. A
// Google or Telegram proof carries the SHA-256 of a secret only this app holds and sends to the
// installation alone, so the proof the site sees on its way signs nobody in.
import 'dart:async';
import 'dart:convert';
import 'dart:math';

import 'package:crypto/crypto.dart';
import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';

import '../../core/api/api_error.dart';
import '../../core/json.dart';

abstract final class Cloud {
  /// Lonora Cloud's address; empty in builds made without it (debug builds and tests keep the
  /// server step for a local server). Tests set it.
  static String url = const String.fromEnvironment('LONORA_CLOUD_URL');

  static bool get bound => url.isNotEmpty;

  /// The site's routes for the app; tests give a fake.
  static CloudApi api = CloudApi();

  /// The website's own pages: creating an account, and the account itself.
  static Uri get signUp => Uri.parse('$url/#start');
}

/// A fresh secret for one sign-in, and the commitment the provider's proof carries.
({String secret, String commitment}) signInSecret() {
  final random = Random.secure();
  final secret = base64Url
      .encode(List<int>.generate(32, (_) => random.nextInt(256)))
      .replaceAll('=', '');
  return (secret: secret, commitment: commitmentOf(secret));
}

String commitmentOf(String secret) => base64Url
    .encode(sha256.convert(utf8.encode(secret)).bytes)
    .replaceAll('=', '');

/// What the site answered: the account's state, its installation's address once it is active,
/// and the account page on the website.
typedef CloudPlace = ({String state, String? server, String accountUrl});

/// What sign-in shows: Google with its web client id, Telegram with the sign-in bot.
typedef CloudConfig = ({String? googleClientId, String? telegramBot});

class CloudApi {
  CloudApi({Dio? dio})
    : _dio =
          dio ??
          Dio(
            BaseOptions(
              connectTimeout: const Duration(seconds: 15),
              receiveTimeout: const Duration(seconds: 30),
              validateStatus: (_) => true,
            ),
          );

  final Dio _dio;

  Future<CloudConfig> config() async {
    final j = asJson((await _get('/api/config')).data);
    return (
      googleClientId: asString(j['google_client_id']),
      telegramBot: asString(j['telegram_bot_username']),
    );
  }

  /// [proof]: `{method: password, email, password}`, `{method: google, id_token}` or
  /// `{method: telegram, init_data}`. A refused proof is `ApiError` `unauthorized`.
  Future<CloudPlace> locate(Json proof) async {
    final Response<Object?> answer;
    try {
      answer = await _dio.post<Object?>(
        '${Cloud.url}/api/app/locate',
        data: proof,
      );
    } on DioException {
      throw ApiError(status: null, code: 'network');
    }
    final j = asJson(answer.data);
    if (answer.statusCode == 429) {
      throw ApiError(status: 429, code: 'rate_limited');
    }
    if (answer.statusCode != 200 || j['ok'] != true) {
      throw ApiError(status: answer.statusCode ?? 0, code: 'unauthorized');
    }
    return (
      state: asStr(j['state'], 'pending'),
      server: asString(j['instance_url'])?.replaceFirst(RegExp(r'/$'), ''),
      accountUrl: asStr(j['account_url'], '${Cloud.url}/#account'),
    );
  }

  Future<Response<Object?>> _get(String path) async {
    try {
      return await _dio.get<Object?>('${Cloud.url}$path');
    } on DioException {
      throw ApiError(status: null, code: 'network');
    }
  }
}

/// Telegram's Mini App data, handed back by `lonora://telegram#<data>` (the website's Mini App page
/// opens it); whoever waits for a Telegram sign-in takes it.
final ValueNotifier<String?> pendingTelegramProof = ValueNotifier(null);

/// The next Telegram proof, or null after [timeout].
Future<String?> nextTelegramProof({
  Duration timeout = const Duration(minutes: 5),
}) {
  pendingTelegramProof.value = null;
  final done = Completer<String?>();
  void listener() {
    final value = pendingTelegramProof.value;
    if (value != null && !done.isCompleted) done.complete(value);
  }

  pendingTelegramProof.addListener(listener);
  return done.future.timeout(timeout, onTimeout: () => null).whenComplete(() {
    pendingTelegramProof.removeListener(listener);
    pendingTelegramProof.value = null;
  });
}
