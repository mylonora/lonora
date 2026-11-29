// Sign-in with Google (VISION Amendment 8) through Android's Credential Manager
// (MainActivity's `ai.lonora.android/google` channel, GoogleIdentity.kt): an ID token for Lonora
// Cloud's web client id carrying the nonce this app chose. Phones without Google services have
// none, and sign-in then shows no Google button.
import 'package:flutter/services.dart';

abstract final class GoogleIdentity {
  static const channel = MethodChannel('ai.lonora.android/google');

  static Future<bool> available() async {
    try {
      return await channel.invokeMethod<bool>('available') ?? false;
    } on PlatformException {
      return false;
    } on MissingPluginException {
      return false;
    }
  }

  /// The ID token, or null when the owner closed Google's sheet.
  static Future<String?> idToken({
    required String clientId,
    required String nonce,
  }) => channel.invokeMethod<String>('idToken', {
    'clientId': clientId,
    'nonce': nonce,
  });
}
