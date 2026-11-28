// Lonora's persistent market charts (`/api/charts`, apps/mobile lib/charts.ts): the catalog,
// the stored scene (`GET /charts/{id}/scene`: candles, quote, indicator series, annotations),
// a refresh request, chart creation (`POST /charts`, as the Expo app's Save does) and the owner's
// edits of its timeframe, indicators and drawings (`PUT /charts/{id}`, as the Web chart workspace
// does: apps/web hooks/useCharts.ts `update`).
import 'package:collection/collection.dart';
import 'package:flutter/foundation.dart';
import 'package:uuid/uuid.dart';

import '../../app/services.dart';
import '../../core/api/api_error.dart';
import '../../core/json.dart';
import '../market/market_data.dart';

/// The 21 canonical MT5 intervals, with the official SDK's monthly spelling
/// (apps/mobile/lib/charts.ts `CHART_TIMEFRAMES`).
const chartTimeframes = [
  '1m',
  '2m',
  '3m',
  '4m',
  '5m',
  '6m',
  '10m',
  '12m',
  '15m',
  '20m',
  '30m',
  '1h',
  '2h',
  '3h',
  '4h',
  '6h',
  '8h',
  '12h',
  '1d',
  '1w',
  '1mn',
];

/// A chart resource row of `GET /charts` (its catalog state omits the scene).
@immutable
class ChartRow {
  const ChartRow(this.raw);

  final Json raw;

  String get id => asStr(raw['id']);
  String? get agentId => asString(raw['agent_id']);
  String? get threadId => asString(raw['thread_id']);
  Json get payload => asJson(raw['payload']);
  String get accountId => asStr(payload['account_id']);
  String get symbol => asStr(payload['symbol']);
  String get timeframe => asStr(payload['timeframe']);
  DateTime? get updatedAt => asDate(raw['updated_at']);

  /// The row's version: an edit names it, and the server draws a scene of it (`revision`).
  int get version => asInt(raw['version']) ?? 0;

  /// `{name, period}` of each indicator, in order.
  List<Json> get indicators => asJsonList(payload['indicators']);

  /// The saved drawings, the agent's and the owner's.
  List<Json> get annotations => asJsonList(payload['annotations']);

  /// The drawings the server puts in this chart's scene (lonora_charts scene.py `chart_scene`):
  /// those of its account and market, on its timeframe.
  List<Json> get sceneAnnotations => [
    for (final a in annotations)
      if (asStr(asJson(a['scope'])['account_id'], accountId) == accountId &&
          asStr(asJson(a['scope'])['symbol'], symbol) == symbol &&
          (a['timeframes'] is! List ||
              (a['timeframes'] as List).contains(timeframe)))
        a,
  ];
}

/// The indicators the server computes (lonora_core chart_indicator `SUPPORTED`).
const chartIndicators = ['sma', 'ema', 'bollinger', 'rsi', 'macd', 'atr'];

/// «EMA 20».
String indicatorLabel(Json indicator) => [
  asStr(indicator['name']).toUpperCase(),
  ?asInt(indicator['period'])?.toString(),
].join(' ');

/// One indicator of a scene: its name and period (the page draws its series).
@immutable
class SceneIndicator {
  const SceneIndicator({required this.name, required this.period});

  factory SceneIndicator.fromJson(Json j) => SceneIndicator(
    name: asStr(j['name']).toLowerCase(),
    period: asInt(j['period']),
  );

  final String name;
  final int? period;
}

/// `GET /charts/{id}/scene` (apps/mobile lib/charts.ts `ChartScene`).
@immutable
class ChartScene {
  const ChartScene({
    required this.chartId,
    required this.revision,
    required this.sceneVersion,
    required this.symbol,
    required this.timeframe,
    required this.candles,
    this.quote,
    this.indicators = const [],
    this.annotations = const [],
    this.updatedAt,
    this.raw = const {},
  });

  factory ChartScene.fromJson(Json j) {
    final quote = asJson(j['quote']);
    return ChartScene(
      raw: j,
      chartId: asStr(j['chart_id']),
      revision: asInt(j['revision']) ?? 0,
      sceneVersion: asInt(j['scene_version']) ?? 0,
      symbol: asStr(j['symbol']),
      timeframe: asStr(j['timeframe']),
      candles: candlesFrom(j['candles']),
      quote: quote.isEmpty ? null : MarketQuote.fromJson(quote),
      indicators: asJsonList(j['indicators'])
          .map(SceneIndicator.fromJson)
          .toList(),
      annotations: asJsonList(j['annotations']),
      updatedAt: asDate(j['updated_at']),
    );
  }

  final String chartId;
  final int revision;
  final int sceneVersion;
  final String symbol;
  final String timeframe;
  final List<MarketCandle> candles;
  final MarketQuote? quote;
  final List<SceneIndicator> indicators;
  final List<Json> annotations;
  final DateTime? updatedAt;

  /// The scene as the server sent it: the chart page draws it as the server's renderer does.
  final Json raw;

  /// Whether [next] may replace this scene: an older revision or scene version never does
  /// (apps/mobile app/charts.tsx scene refresh).
  bool acceptsUpdate(ChartScene next) =>
      next.chartId != chartId ||
      (next.revision >= revision && next.sceneVersion >= sceneVersion);

  /// The drawings of this chart on [accountId]: those scoped to another chart, market or
  /// account, or to other timeframes, are left out (the web client's `drawingVisible`).
  List<ChartDrawing> drawings({String? accountId}) => [
    for (final a in annotations)
      if (_visible(a, accountId)) ?ChartDrawing.fromJson(a),
  ];

  bool _visible(Json a, String? accountId) {
    final scope = asJson(a['scope']);
    bool same(String key, String? value) {
      final v = asString(scope[key]);
      return v == null || v.isEmpty || value == null || v == value;
    }

    final frames = a['timeframes'];
    return same('chart_id', chartId) &&
        same('symbol', symbol) &&
        same('account_id', accountId) &&
        (frames is! List || frames.contains(timeframe));
  }

  /// The notes not anchored on the chart, listed under it.
  List<String> notes({String? accountId}) => [
    for (final d in drawings(accountId: accountId))
      if (d.kind == 'note' && !d.onChart && d.label.trim().isNotEmpty)
        d.label.trim(),
  ];
}

/// A point of a drawing.
@immutable
class ChartPoint {
  const ChartPoint(this.time, this.price);

  final DateTime time;
  final double price;

  static ChartPoint? fromJson(Object? value) {
    final j = asJson(value);
    final time = asDate(j['time']);
    final price = asDouble(j['price']);
    return time == null || price == null ? null : ChartPoint(time, price);
  }
}

/// The ten drawing kinds of a chart (lonora_core chart_annotations `ANNOTATION_TYPES`).
const chartDrawingKinds = {
  'price',
  'horizontal_line',
  'trend_line',
  'note',
  'price_zone',
  'ray',
  'channel',
  'fibonacci',
  'arrow',
  'scenario',
};

/// One saved drawing, as the charts screen lists it: its kind, label, author and anchor. The
/// chart page draws it from the scene itself.
@immutable
class ChartDrawing {
  const ChartDrawing({
    required this.kind,
    this.label = '',
    this.price,
    this.time,
    this.byAgent = false,
  });

  /// Null for an unknown kind or missing geometry (the server validated it; nothing is
  /// guessed here).
  static ChartDrawing? fromJson(Json a) {
    final kind = asStr(a['type']);
    if (!chartDrawingKinds.contains(kind)) return null;
    final start = ChartPoint.fromJson(a['start']);
    final end = ChartPoint.fromJson(a['end']);
    final price = asDouble(a['price']);
    final line = kind == 'price' || kind == 'horizontal_line';
    if (line && price == null) return null;
    if (!line && kind != 'note' && (start == null || end == null)) return null;
    return ChartDrawing(
      kind: kind,
      label: asString(a['label']) ?? asString(a['text']) ?? '',
      price: price,
      time: asDate(a['time']),
      byAgent: a['source'] == 'agent',
    );
  }

  final String kind;
  final String label;
  final double? price;
  final DateTime? time;
  final bool byAgent;

  /// Anchored on the chart; a note without a time and a price is listed under it as well.
  bool get onChart => kind != 'note' || (time != null && price != null);
}

/// The scene to draw for [row]: the server's, except that when the owner saved the row after the
/// server drew this scene, its drawings are the row's (as the server will draw them), so a
/// drawing appears, or goes, as soon as it is saved. A new timeframe or new indicators wait for
/// the server's next scene.
Json sceneToDraw(ChartScene scene, ChartRow? row) {
  if (row == null ||
      row.id != scene.chartId ||
      row.version <= scene.revision ||
      row.symbol != scene.symbol ||
      row.timeframe != scene.timeframe) {
    return scene.raw;
  }
  return {...scene.raw, 'annotations': row.sceneAnnotations};
}

/// Whether [row] asks for a timeframe or indicators that [scene] does not have yet (the server
/// prepares the next scene).
bool sceneReshaping(ChartScene scene, ChartRow row) {
  if (row.id != scene.chartId || row.version <= scene.revision) return false;
  String key(String name, int? period) => '${name.toLowerCase()}:$period';
  return row.timeframe != scene.timeframe ||
      !const ListEquality<String>().equals(
        [
          for (final i in row.indicators)
            key(asStr(i['name']), asInt(i['period'])),
        ],
        [for (final i in scene.indicators) key(i.name, i.period)],
      );
}

/// The annotation the owner saves for a drawing placed on the chart (chart_bridge.dart
/// `ChartPageDrawn`): its own id, the owner as source, and a note's [text].
Json ownerDrawing(Json drawing, {String? text}) => {
  'id': const Uuid().v4(),
  ...drawing,
  'source': 'user',
  if (text != null && text.trim().isNotEmpty)
    drawing['type'] == 'note' ? 'text' : 'label': text.trim(),
};

/// [annotations] without [drawing] (its first identical copy: an agent's drawing may have no id).
List<Json> withoutDrawing(List<Json> annotations, Json drawing) {
  final i = annotations.indexWhere(
    (a) => const DeepCollectionEquality().equals(a, drawing),
  );
  return [
    for (final (n, a) in annotations.indexed)
      if (n != i) a,
  ];
}

Future<List<ChartRow>> fetchCharts({String? threadId}) async =>
    asJsonList(await api.get('/charts', query: {'thread_id': ?threadId}))
        .map(ChartRow.new)
        .toList();

Future<ChartScene> fetchScene(String id) async => ChartScene.fromJson(
  asJson(await api.get('/charts/${Uri.encodeComponent(id)}/scene')),
);

Future<void> requestChartRefresh(String id) async {
  await api.post('/charts/${Uri.encodeComponent(id)}/refresh', const {});
}

/// `PUT /charts/{id}` with [change] made to the row's payload. When the chart changed meanwhile
/// (an agent's edit: `version_conflict`), the same change is made once to the chart as it is now.
Future<ChartRow> saveChart(
  ChartRow row,
  Json Function(Json payload) change,
) async {
  final path = '/charts/${Uri.encodeComponent(row.id)}';
  Future<ChartRow> put(ChartRow current) async => ChartRow(
    asJson(
      await api.put(path, {
        'version': current.version,
        'payload': change(current.payload),
      }),
    ),
  );
  try {
    return await put(row);
  } on ApiError catch (e) {
    if (e.code != 'version_conflict') rethrow;
    return put(ChartRow(asJson(await api.get(path))));
  }
}

/// `POST /charts` with an empty set of indicators and annotations (the Expo app's Save).
Future<ChartRow> createChart({
  required String accountId,
  required String symbol,
  required String timeframe,
  String? agentId,
  String? threadId,
}) async => ChartRow(
  asJson(
    await api.post('/charts', {
      'payload': {
        'account_id': accountId,
        'symbol': symbol,
        'timeframe': timeframe,
        'indicators': <Object?>[],
        'annotations': <Object?>[],
      },
      'agent_id': agentId,
      'thread_id': threadId,
    }),
  ),
);
