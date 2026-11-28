// When an update must not replace the running app: during a voice call, and while an order sheet
// is open or an order is being sent (the trading sheets and `sendReviewed` hold the guard,
// lib/features/trading/, and so does a trade approval's decision, lib/features/cards/). The
// automatic update (updates/self_update.dart) installs only when neither holds.
import 'package:flutter/foundation.dart';

import '../features/voice/voice_api.dart';

abstract final class InstallGuard {
  static final ValueNotifier<int> _orders = ValueNotifier(0);

  /// A call is connecting, connected or ending, or an order sheet is open.
  static bool get active => _orders.value > 0 || VoiceCalls.active.value;

  /// Notifies when [active] may have changed.
  static final Listenable changes = Listenable.merge([
    _orders,
    VoiceCalls.active,
  ]);

  /// Runs [body] (an order sheet, or an order's send) with the guard held.
  static Future<T> hold<T>(Future<T> Function() body) async {
    _orders.value++;
    try {
      return await body();
    } finally {
      _orders.value--;
    }
  }
}
