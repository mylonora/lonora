// Push on this phone (11 §8.5, §11.7): FCM data messages, shown here as local notifications.
// Registered after sign-in under protocol 2 when the build carries the Firebase client options
// (--dart-define LONORA_FCM_PROJECT_ID, LONORA_FCM_APP_ID, LONORA_FCM_API_KEY,
// LONORA_FCM_SENDER_ID); removed before sign-out drops the session. In the foreground nothing
// is posted: the event feed's alert frame drives the in-app heads-up.
import 'dart:async';

import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../../app/services.dart';
import '../../core/api/api_client.dart' show eventsProtocol;
import '../../core/json.dart';
import '../../l10n/l10n.dart';
import '../../state/actions/prefs_actions.dart'
    show readNotifyPrefs, readStoredLocale;
import '../notifications/local_notifications.dart';
import '../platform_strings.dart';
import 'push_notice.dart';

const _projectId = String.fromEnvironment('LONORA_FCM_PROJECT_ID');
const _appId = String.fromEnvironment('LONORA_FCM_APP_ID');
const _apiKey = String.fromEnvironment('LONORA_FCM_API_KEY');
const _senderId = String.fromEnvironment('LONORA_FCM_SENDER_ID');

/// The Firebase client options of this build; null when it has none (no push).
FirebaseOptions? get fcmOptions =>
    [_projectId, _appId, _apiKey, _senderId].any((v) => v.isEmpty)
    ? null
    : const FirebaseOptions(
        apiKey: _apiKey,
        appId: _appId,
        messagingSenderId: _senderId,
        projectId: _projectId,
      );

/// `PUT /push/devices/{id}`'s body (11 §8.5).
Json pushRegistrationBody(String token, String appVersion) => {
  'provider': 'fcm',
  'token': token,
  'platform': 'android',
  'presentation': 'android_sender',
  'app_version': appVersion,
};

abstract final class Push {
  static StreamSubscription<String>? _refresh;
  static String? _deviceId;

  /// Registers this phone for the signed-in owner; quiet when the build has no push.
  static Future<void> start() async {
    final options = fcmOptions;
    if (eventsProtocol != 2 || options == null || _deviceId != null) return;
    try {
      await Firebase.initializeApp(options: options);
      FirebaseMessaging.onBackgroundMessage(lonoraPushBackground);
      final messaging = FirebaseMessaging.instance;
      final id = await secureStore.pushDeviceId();
      _deviceId = id;
      // The registration token API: the server's FCM v1 send addresses `message.token`
      // (push.py), which the newer installation-id API does not give.
      // ignore: deprecated_member_use
      _refresh = messaging.onTokenRefresh.listen(
        (token) => unawaited(_register(id, token)),
      );
      // ignore: deprecated_member_use
      final token = await messaging.getToken();
      if (token != null) await _register(id, token);
    } catch (e) {
      debugPrint('push: not started ($e)');
    }
  }

  static Future<void> _register(String id, String token) async {
    try {
      await api.put(
        '/push/devices/$id',
        pushRegistrationBody(token, appInfo.version),
      );
    } catch (_) {
      // The next start or token refresh registers again.
    }
  }

  /// Before sign-out drops the session: the server forgets this phone, then FCM its token.
  static Future<void> stop() async {
    final id = _deviceId;
    if (id == null) return;
    _deviceId = null;
    await _refresh?.cancel();
    _refresh = null;
    try {
      await api.delete('/push/devices/$id');
    } catch (_) {}
    try {
      // ignore: deprecated_member_use
      await FirebaseMessaging.instance.deleteToken();
    } catch (_) {}
  }
}

/// FCM's background entry point: a separate isolate with no app state.
@pragma('vm:entry-point')
Future<void> lonoraPushBackground(RemoteMessage message) async {
  final notice = PushNotice.fromData(message.data);
  if (notice == null) return;
  final prefs = await SharedPreferences.getInstance();
  await prefs.reload();
  final l10n = await L10n.load(
    locale: L10n.localeOf(appLanguage(readStoredLocale(prefs) ?? 'ar')),
  );
  registerPlatformStrings(l10n);
  await LnNotifications.init(l10n, appIsolate: false);
  await LnNotifications.show(
    notice.planned(
      hiddenBody: l10n.t('newMessage'),
      preview: readNotifyPrefs(prefs).preview,
    ),
    l10n,
  );
}
