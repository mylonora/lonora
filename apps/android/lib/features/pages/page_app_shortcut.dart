// A page on the home screen (09 §9.5.4, 11 §11.6.2): `POST /pages/{id}/app` returns an `lnpa_`
// token shown once; it stays in secure storage under the app's id, and the pinned shortcut
// opens `lonora://pages/<pageId>?app=<appId>`, the page in app mode. Removing the app deletes
// it on the server, forgets the token and disables the shortcut (Android cannot unpin one).
import 'dart:convert';

import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import '../../app/services.dart';
import '../../core/json.dart';
import 'pages_api.dart';

/// App ids are UUIDs; anything else never reaches storage.
final pageAppIdPattern = RegExp(r'^[A-Za-z0-9-]{1,64}$');

abstract final class PageApps {
  static FlutterSecureStorage storage = const FlutterSecureStorage();
  static const channel = MethodChannel('ai.lonora.android/platform');

  static String _key(String appId) => 'lonora.page_app.$appId';

  /// Adds [page] to the home screen; false when this phone cannot pin a shortcut.
  static Future<bool> add(PageDetail page) async {
    final body = asJson(
      await api.post('/pages/${Uri.encodeComponent(page.id)}/app', {
        'abilities': page.abilities,
      }),
    );
    final appId = asStr(body['id']);
    final token = asStr(body['token']);
    if (!pageAppIdPattern.hasMatch(appId) || token.isEmpty) return false;
    await storage.write(
      key: _key(appId),
      value: jsonEncode({'token': token, 'page_id': page.id}),
    );
    final pinned = await _call<bool>('pinPageShortcut', {
      'id': appId,
      'label': page.title,
      'uri': 'lonora://pages/${Uri.encodeComponent(page.id)}?app=$appId',
    });
    if (pinned != true) await remove(appId);
    return pinned == true;
  }

  /// The token of [appId] when it is this phone's app for [pageId].
  static Future<String?> token(String appId, String pageId) async {
    if (!pageAppIdPattern.hasMatch(appId)) return null;
    try {
      final raw = await storage.read(key: _key(appId));
      if (raw == null) return null;
      final stored = asJson(jsonDecode(raw));
      return asString(stored['page_id']) == pageId
          ? asString(stored['token'])
          : null;
    } catch (_) {
      return null;
    }
  }

  /// Forgets [appId] on this phone and disables its shortcut.
  static Future<void> forget(String appId) async {
    try {
      await storage.delete(key: _key(appId));
    } catch (_) {}
    await _call<void>('disablePageShortcut', {'id': appId});
  }

  /// Removes [appId] on the server, then here.
  static Future<void> remove(String appId) async {
    try {
      await api.delete('/pages/apps/${Uri.encodeComponent(appId)}');
    } finally {
      await forget(appId);
    }
  }

  static Future<T?> _call<T>(String method, Object arguments) async {
    try {
      return await channel.invokeMethod<T>(method, arguments);
    } on MissingPluginException {
      return null;
    } on PlatformException {
      return null;
    }
  }
}
