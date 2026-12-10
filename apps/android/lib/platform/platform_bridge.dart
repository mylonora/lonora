// Dart side of MainActivity's `ai.lonora.android/platform` channel for this package: the
// phone's IANA time zone and another zone's offset (quiet hours), the installer (update
// channel), the call's proximity screen-off and speaker route, and the app lock's boot clock and fingerprint key.
// All answer null / do nothing where the channel is missing (tests, background isolates: the
// channel is registered only on the activity's engine).
import 'package:flutter/services.dart';

abstract final class PlatformBridge {
  static const channel = MethodChannel('ai.lonora.android/platform');

  /// `java.util.TimeZone.getDefault().id`, e.g. `Asia/Riyadh`.
  static Future<String?> timeZone() => _call<String>('timeZone');

  /// The UTC offset of the IANA [zone] at [at] (daylight saving included), in minutes; null
  /// for a zone the phone does not know.
  static Future<int?> zoneOffsetMinutes(String zone, DateTime at) =>
      _call<int>('zoneOffset', {'zone': zone, 'at': at.millisecondsSinceEpoch});

  /// While [on], the proximity sensor turns the screen off at the ear (a call on the
  /// earpiece); off releases it once nothing is near.
  static Future<void> proximityScreenOff(bool on) =>
      _call<void>('proximityScreenOff', {'on': on});

  /// A call's sound plays on the loudspeaker ([on]) or the earpiece.
  static Future<void> speakerphone(bool on) =>
      _call<void>('speakerphone', {'on': on});

  /// Buzzes in [pattern]: on, off, on, ... in milliseconds (the design's `vibrate([10, 60, 10])`).
  static Future<void> vibrate(List<int> pattern) =>
      _call<void>('vibrate', {'pattern': pattern});

  /// The package that installed this app (`com.android.vending` for Google Play), or null
  /// for a sideloaded/adb install.
  static Future<String?> installerPackage() =>
      _call<String>('installerPackage');

  /// Opens an http(s) URL outside the app (the browser). False when nothing could open it.
  static Future<bool> openExternal(Uri url) async =>
      await _call<bool>('openExternal', {'url': url.toString()}) ?? false;

  /// Milliseconds since the phone started (`SystemClock.elapsedRealtime`): deep sleep counts,
  /// and setting the phone's clock does not move it.
  static Future<int?> sinceBoot() => _call<int>('elapsedRealtime');

  /// The app lock's fingerprint key (LockKey.kt), which Android invalidates once a fingerprint
  /// or face is added to the phone: made (replacing the last one), checked (false once
  /// invalidated; null without a key or when the phone cannot tell) and removed.
  static Future<void> biometricKeyCreate() => _call<void>('biometricKeyCreate');
  static Future<bool?> biometricKeyValid() => _call<bool>('biometricKeyValid');
  static Future<void> biometricKeyDelete() => _call<void>('biometricKeyDelete');

  static Future<T?> _call<T>(String method, [Object? arguments]) async {
    try {
      return await channel.invokeMethod<T>(method, arguments);
    } on MissingPluginException {
      return null;
    } on PlatformException {
      return null;
    }
  }
}
