// The bridge between the app and its chart page (assets/chart/lonora-chart.js, whose header lists
// the same messages), version 1: what Flutter sends the page, the colours it draws with, and the
// page's messages Flutter accepts, a drawing the owner placed above all.
import 'dart:convert';
import 'dart:ui' show Color;

import '../../core/json.dart';
import '../../design/tokens.dart' show LnPalette;
import '../../l10n/languages.dart';

/// The bridge version both sides speak; a message of another version is ignored.
const chartBridgeVersion = 1;

/// The page's JavaScript channel: the name the server renderer posts to as well (renderer.js
/// `notify`).
const chartChannel = 'LonoraChartHost';

/// The page, a Flutter asset; nothing else is ever loaded in its WebView.
const chartPageAsset = 'assets/chart/index.html';

/// The drawing types the owner places, in the toolbar's order, with the taps each takes. `price`
/// draws as a `horizontal_line` and is not offered twice.
const drawingTools = <String, int>{
  'horizontal_line': 1,
  'trend_line': 2,
  'ray': 2,
  'arrow': 2,
  'price_zone': 2,
  'channel': 3,
  'fibonacci': 2,
  'scenario': 3,
  'note': 1,
};

/// A colour as CSS: `#rrggbb` when opaque, else `rgba(r, g, b, a)` with up to three decimals
/// (the page refuses any other form).
String cssColor(Color color) {
  final argb = color.toARGB32();
  int part(int shift) => (argb >> shift) & 0xFF;
  final alpha = part(24);
  if (alpha == 0xFF) {
    return '#${(argb & 0xFFFFFF).toRadixString(16).padLeft(6, '0')}';
  }
  var a = (alpha / 255).toStringAsFixed(3);
  a = a.replaceFirst(RegExp(r'0+$'), '').replaceFirst(RegExp(r'\.$'), '');
  return 'rgba(${part(16)}, ${part(8)}, ${part(0)}, $a)';
}

/// The chart's colours from Lonora's palette. Drawings keep the server renderer's colours (the
/// agent's blue, the owner's gold), so both see them alike.
class ChartTheme {
  const ChartTheme({
    required this.background,
    required this.grid,
    required this.axis,
    required this.text,
    required this.muted,
    required this.up,
    required this.down,
    required this.crosshair,
    required this.onCrosshair,
    required this.accent,
  });

  factory ChartTheme.of(LnPalette c) => ChartTheme(
    background: c.bg,
    grid: c.border,
    axis: c.borderStrong,
    text: c.fg,
    muted: c.fgMuted,
    up: c.positive,
    down: c.negative,
    crosshair: c.inverseSurface,
    onCrosshair: c.onInverse,
    accent: c.selection,
  );

  final Color background;
  final Color grid;
  final Color axis;
  final Color text;
  final Color muted;
  final Color up;
  final Color down;
  final Color crosshair;
  final Color onCrosshair;

  /// The handles of a drawing being placed.
  final Color accent;

  Json toJson() => {
    'background': cssColor(background),
    'grid': cssColor(grid),
    'axis': cssColor(axis),
    'text': cssColor(text),
    'muted': cssColor(muted),
    'up': cssColor(up),
    'down': cssColor(down),
    'crosshair': cssColor(crosshair),
    'onCrosshair': cssColor(onCrosshair),
    'accent': cssColor(accent),
  };
}

String _message(String type, Json fields) =>
    jsonEncode({'v': chartBridgeVersion, 'type': type, ...fields});

/// The page's colours.
String chartThemeMessage(ChartTheme theme) =>
    _message('lonora.chart.theme', {'theme': theme.toJson()});

/// A scene to draw: the server's (`GET /charts/{id}/scene`), as its renderer takes it for the
/// agent's captures (visual.py `_payload`).
String chartSceneMessage(
  Json scene, {
  required String? accountId,
  required String locale,
}) => _message('lonora.chart.scene', {
  'scene': scene,
  'account_id': accountId,
  'locale': appLanguage(locale),
});

/// The fields of a server scene that stamp it or carry its quote, which the page does not draw: a
/// live quote changes these alone (lonora_charts runtime.py `publish_stream_update`).
const _sceneStamps = {
  'quote',
  'scene_version',
  'updated_at',
  'status',
  'candle_observed_at',
  'observation_source',
};

/// What the page draws of [scene] for [accountId] in [locale], as one string: the scene less
/// [_sceneStamps]. Two scenes with the same are drawn alike, so the second is not sent.
String chartSceneDrawn(
  Json scene, {
  required String? accountId,
  required String locale,
}) => jsonEncode([
  {
    for (final MapEntry(:key, :value) in scene.entries)
      if (!_sceneStamps.contains(key)) key: value,
  },
  accountId,
  locale,
]);

/// The drawing type the owner's next taps place, or null: no tool, and no placed drawing kept.
String chartToolMessage(String? tool) =>
    _message('lonora.chart.tool', {'tool': tool});

/// The JavaScript that hands [message] to the page, as one string literal it parses itself.
String chartPageCall(String message) =>
    'window.lonoraChart&&window.lonoraChart.receive(${jsonEncode(message)});';

/// A message of the page.
sealed class ChartPageEvent {
  const ChartPageEvent();
}

/// The page is loaded and takes messages.
final class ChartPageReady extends ChartPageEvent {
  const ChartPageReady(this.version);

  /// KLineChart's version.
  final String version;
}

/// The page drew a scene.
final class ChartPageApplied extends ChartPageEvent {
  const ChartPageApplied(this.chartId, this.sceneVersion);
  final String chartId;
  final int sceneVersion;
}

/// The page could not draw a scene.
final class ChartPageFailed extends ChartPageEvent {
  const ChartPageFailed(this.chartId, this.code);
  final String? chartId;
  final String code;
}

/// The owner placed a drawing: its type and geometry only, checked here (the server checks it
/// again when it is saved).
final class ChartPageDrawn extends ChartPageEvent {
  const ChartPageDrawn(this.drawing);
  final Json drawing;
}

/// Why the page did not send points the owner placed: the server would refuse them (lonora_core
/// chart_annotations). Two at one time; a zone or Fibonacci without height; a channel's parallel
/// on its line; a scenario whose target is not later than its entry, or whose stop is not across
/// the entry from the target.
const chartUnplacedCodes = {
  'same_time',
  'same_price',
  'on_line',
  'scenario_order',
};

/// The owner's points were not sent ([code], one of [chartUnplacedCodes]); [tool] is armed again.
final class ChartPageUnplaced extends ChartPageEvent {
  const ChartPageUnplaced(this.tool, this.code);
  final String tool;
  final String code;
}

/// [text] as a message of the page, or null when it is not one of this bridge version.
ChartPageEvent? parseChartPageMessage(String text) {
  final Object? decoded;
  try {
    decoded = jsonDecode(text);
  } on FormatException {
    return null;
  }
  if (decoded is! Map<String, dynamic>) return null;
  final m = decoded;
  if (m['v'] != chartBridgeVersion) return null;
  switch (m['type']) {
    case 'lonora.chart.ready':
      return ChartPageReady(asStr(m['version']));
    case 'lonora.chart.applied':
      final id = asString(m['chart_id']);
      final version = m['scene_version'];
      return id == null || version is! int
          ? null
          : ChartPageApplied(id, version);
    case 'lonora.chart.failed':
      return ChartPageFailed(
        asString(m['chart_id']),
        asString(m['code']) ?? 'chart_render_failed',
      );
    case 'lonora.chart.drawn':
      final drawing = _drawing(m['drawing']);
      return drawing == null ? null : ChartPageDrawn(drawing);
    case 'lonora.chart.unplaced':
      final tool = m['tool'];
      final code = m['code'];
      return tool is String &&
              drawingTools.containsKey(tool) &&
              chartUnplacedCodes.contains(code)
          ? ChartPageUnplaced(tool, code as String)
          : null;
  }
  return null;
}

double? _price(Object? value) =>
    value is num && value.isFinite && value > 0 ? value.toDouble() : null;

String? _time(Object? value) =>
    value is String && DateTime.tryParse(value)?.isUtc == true ? value : null;

Json? _point(Object? value) {
  if (value is! Map) return null;
  final time = _time(value['time']);
  final price = _price(value['price']);
  return time == null || price == null ? null : {'time': time, 'price': price};
}

/// The geometry the drawing type takes, and nothing else.
Json? _drawing(Object? value) {
  if (value is! Map) return null;
  final type = value['type'];
  if (type is! String || !drawingTools.containsKey(type)) return null;
  final out = <String, Object?>{'type': type};
  switch (type) {
    case 'horizontal_line':
      out['price'] = _price(value['price']);
    case 'note':
      out['time'] = _time(value['time']);
      out['price'] = _price(value['price']);
    default:
      out['start'] = _point(value['start']);
      out['end'] = _point(value['end']);
      if (type == 'channel') out['parallel'] = _point(value['parallel']);
      if (type == 'scenario') out['stop'] = _price(value['stop']);
  }
  return out.values.contains(null) ? null : out;
}
