// The owner's subscription, prepaid balance, payments and usage (11 §11.6.3, 07 §4.10):
// `GET /billing`, `POST /billing/refresh`, `POST /billing/payments`, `GET /usage` and its CSV.
// [billingStore] holds the last state for the hold banner and the Billing screen; it re-reads on
// the `billing` change frame and on every reconnect.
import 'dart:async';

import 'package:flutter/foundation.dart';

import '../../app/services.dart';
import '../../core/api/api_error.dart';
import '../../core/json.dart';
import '../../core/realtime/lonora_event.dart' show StreamStatus;
import '../../state/realtime.dart';

/// The only wallet shape the app shows (a TRON address).
final _walletShape = RegExp(r'^T[1-9A-HJ-NP-Za-km-z]{33}$');
final _txShape = RegExp(r'^[0-9a-f]{64}$');

/// The transfer id as the server takes it: trimmed and lower-cased, or null when it is not 64
/// hex digits.
String? normalizeTx(String input) {
  final tx = input.trim().toLowerCase();
  return _txShape.hasMatch(tx) ? tx : null;
}

/// A transfer id shortened for a row: its first 8 and last 6 characters.
String shortTx(String tx) => tx.length <= 16
    ? tx
    : '${tx.substring(0, 8)}…${tx.substring(tx.length - 6)}';

/// A USD or USDT amount from the server's decimal string, with two decimals.
String money(String? value) =>
    (double.tryParse(value ?? '') ?? 0).toStringAsFixed(2);

@immutable
class TopUpOption {
  const TopUpOption({
    required this.id,
    required this.priceUsd,
    required this.creditUsd,
  });

  final String id;
  final String priceUsd;
  final String creditUsd;
}

@immutable
class BillingPayment {
  const BillingPayment(this.raw);
  final Json raw;

  String get id => asStr(raw['id']);

  /// `subscription` or `topup`.
  String get kind => asStr(raw['kind']);
  String? get optionId => asString(raw['option_id']);
  String? get priceUsd => asString(raw['price_usd']);
  String? get creditUsd => asString(raw['credit_usd']);
  String get tx => asStr(raw['tx']);

  /// `submitted`, `verified` or `rejected`.
  String get status => asStr(raw['status'], 'submitted');
  String? get reason => asString(raw['reason']);
  DateTime? get submittedAt => asDate(raw['submitted_at']);
  DateTime? get decidedAt => asDate(raw['decided_at']);
}

@immutable
class BillingState {
  const BillingState(this.raw);
  final Json raw;

  Json get _subscription => asJson(raw['subscription']);
  Json get _balance => asJson(raw['balance']);

  /// `active`, `expired`, `cancelled` or anything else (unknown).
  String get subscriptionStatus => asStr(_subscription['status']);
  DateTime? get periodEnd => asDate(_subscription['current_period_end']);
  String? get subscriptionPriceUsd => asString(_subscription['price_usd']);
  String? get availableUsd => asString(_balance['available_usd']);
  String? get heldUsd => asString(_balance['held_usd']);

  /// `balance` or `subscription` while Lonora is paused, else null.
  String? get holdReason => asString(_balance['hold_reason']);
  String? get modelName => asString(asJson(raw['model'])['display_name']);

  List<TopUpOption> get topups => [
    for (final t in asJsonList(raw['topups']))
      if (asString(t['id']) != null)
        TopUpOption(
          id: asStr(t['id']),
          priceUsd: asStr(t['price_usd']),
          creditUsd: asStr(t['credit_usd']),
        ),
  ];

  /// The wallet to pay into, only when it has a TRON address's shape.
  String? get wallet {
    final w = asString(asJson(raw['payment'])['wallet']);
    return w != null && _walletShape.hasMatch(w) ? w : null;
  }

  /// Newest first.
  List<BillingPayment> get payments {
    final rows = [
      for (final p in asJsonList(raw['payments'])) BillingPayment(p),
    ];
    rows.sort((a, b) {
      final x = a.submittedAt, y = b.submittedAt;
      if (x == null || y == null) return 0;
      return y.compareTo(x);
    });
    return rows;
  }
}

Future<BillingState> fetchBilling() async =>
    BillingState(asJson(await api.get('/billing')));

/// Asks the billing site for news, then returns the state. When the site cannot be reached the
/// last known state comes back with `unavailable`.
Future<(BillingState, bool unavailable)> refreshBilling() async {
  try {
    return (BillingState(asJson(await api.post('/billing/refresh'))), false);
  } on ApiError catch (e) {
    final body = e.body;
    if (e.code == 'billing_site_unavailable' &&
        body != null &&
        body['balance'] != null) {
      return (BillingState(body), true);
    }
    rethrow;
  }
}

Future<BillingPayment> submitPayment({
  required String kind,
  String? optionId,
  required String tx,
}) async {
  final answer = await api.post('/billing/payments', {
    'kind': kind,
    'option_id': ?optionId,
    'tx': tx,
  });
  return BillingPayment(asJson(asJson(answer)['payment']));
}

@immutable
class UsageRow {
  const UsageRow(this.raw);
  final Json raw;

  /// The UTC day, as `YYYY-MM-DD`.
  String get day => asStr(raw['day']);
  String? get agentId => asString(raw['agent_id']);
  String get operationKind => asStr(raw['operation_kind']);
  double get costUsd => asDouble(raw['cost_usd']) ?? 0;
}

@immutable
class UsageReport {
  const UsageReport({required this.rows, required this.totalUsd});
  final List<UsageRow> rows;
  final double totalUsd;

  /// Cost by day, in [days] order (days with no usage are 0).
  List<double> byDay(List<String> days) {
    final sums = <String, double>{};
    for (final r in rows) {
      sums[r.day] = (sums[r.day] ?? 0) + r.costUsd;
    }
    return [for (final d in days) sums[d] ?? 0];
  }

  /// Cost by [key] of the rows, largest first.
  List<(String?, double)> by(String? Function(UsageRow) key) {
    final sums = <String?, double>{};
    for (final r in rows) {
      final k = key(r);
      sums[k] = (sums[k] ?? 0) + r.costUsd;
    }
    return sums.entries.map((e) => (e.key, e.value)).toList()
      ..sort((a, b) => b.$2.compareTo(a.$2));
  }
}

/// The UTC days `from` up to and including `to`.
List<String> usageDays(DateTime from, DateTime to) {
  final start = DateTime.utc(from.year, from.month, from.day);
  final end = DateTime.utc(to.year, to.month, to.day);
  return [
    for (var d = start; !d.isAfter(end); d = d.add(const Duration(days: 1)))
      d.toIso8601String().substring(0, 10),
  ];
}

Map<String, Object?> _range(DateTime from, DateTime to) => {
  'from': DateTime.utc(from.year, from.month, from.day).toIso8601String(),
  'to': DateTime.utc(to.year, to.month, to.day + 1).toIso8601String(),
};

Future<UsageReport> fetchUsage(DateTime from, DateTime to) async {
  final j = asJson(await api.get('/usage', query: _range(from, to)));
  return UsageReport(
    rows: [for (final r in asJsonList(j['rows'])) UsageRow(r)],
    totalUsd: asDouble(j['total_usd']) ?? 0,
  );
}

Future<void> downloadUsageCsv(String savePath, DateTime from, DateTime to) =>
    api.downloadTo('/usage/export.csv', savePath, query: _range(from, to));

/// The last billing state read, shared by the hold banner and the Billing screen.
class BillingStore {
  final ValueNotifier<BillingState?> state = ValueNotifier(null);
  StreamSubscription<String>? _changes;
  StreamSubscription<Object?>? _connection;
  bool _reading = false;

  /// Starts following changes once and reads the state.
  void start() {
    if (_changes != null) return;
    try {
      _changes = realtime.changes.listen((kind) {
        if (kind == 'billing') unawaited(read());
      });
      var connected = appStore.state.connection == StreamStatus.connected;
      _connection = appStore.onChange.listen((s) {
        final now = s.connection == StreamStatus.connected;
        if (now && !connected) unawaited(read());
        if (!s.session.signedIn) state.value = null;
        connected = now;
      });
    } catch (_) {
      // No realtime controller or store (previews and tests).
    }
    unawaited(read());
  }

  Future<void> read() async {
    if (_reading) return;
    _reading = true;
    try {
      state.value = await fetchBilling();
    } catch (_) {
      // The banner and the screen keep the last state; the screen shows its own errors.
    } finally {
      _reading = false;
    }
  }

  @visibleForTesting
  void reset() {
    // Not awaited: a subscription from an earlier test's zone may never finish cancelling.
    unawaited(_changes?.cancel());
    unawaited(_connection?.cancel());
    _changes = null;
    _connection = null;
    _reading = false;
    state.value = null;
  }
}

final billingStore = BillingStore();
