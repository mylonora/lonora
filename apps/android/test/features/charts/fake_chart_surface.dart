// The chart page of the widget tests: no WebView. It records what Flutter sends the page (the
// bridge messages, decoded), answers like the page (ready on load, applied for each scene) and
// lets a test send the page's own messages (a placed drawing, a failure).
import 'dart:async';
import 'dart:convert';

import 'package:flutter/widgets.dart';
import 'package:lonora/core/json.dart';
import 'package:lonora/design/design.dart';
import 'package:lonora/features/charts/kline_chart.dart';

class FakeChartSurface implements ChartSurface {
  FakeChartSurface({this.answer = true});

  /// Answers like the page: ready after each load, applied after each scene.
  bool answer;

  /// Charts whose scenes it refuses, as the page refuses a scene it cannot draw.
  final refused = <String>{};

  /// Pages loaded (the first load and each retry).
  int loads = 0;

  /// Surfaces made: one per screen, however the chart moves.
  static int made = 0;

  /// Every message sent to the page, decoded.
  final sent = <Json>[];

  /// Whether the page was last built to take every touch (chartGestures).
  bool? allTouches;

  ValueChanged<String>? _onMessage;
  ValueChanged<String>? _onError;

  /// For ChartsScreen.chartSurface.
  ChartSurface create() {
    made++;
    return this;
  }

  /// The messages of [type] sent to the page.
  List<Json> of(String type) => [
    for (final m in sent)
      if (m['type'] == type) m,
  ];

  /// The last scene sent.
  Json get scene => of('lonora.chart.scene').last['scene'] as Json;

  /// The page posts [message] (its bridge version added).
  void post(Json message) => _onMessage?.call(jsonEncode({'v': 1, ...message}));

  /// The page could not load.
  void fail(String code) => _onError?.call(code);

  @override
  Future<void> load({
    required Color background,
    required ValueChanged<String> onMessage,
    required ValueChanged<String> onError,
  }) async {
    loads++;
    _onMessage = onMessage;
    _onError = onError;
    if (answer) {
      scheduleMicrotask(
        () => post({
          'type': 'lonora.chart.ready',
          'renderer': 'klinecharts',
          'version': '10.1.1',
        }),
      );
    }
  }

  @override
  Future<void> run(String javaScript) async {
    // window.lonoraChart&&window.lonoraChart.receive("<message as a JSON string>");
    final start = javaScript.indexOf('receive(') + 'receive('.length;
    final literal = javaScript.substring(start, javaScript.lastIndexOf(');'));
    final message = jsonDecode(jsonDecode(literal) as String) as Json;
    sent.add(message);
    if (answer && message['type'] == 'lonora.chart.scene') {
      final scene = message['scene'] as Json;
      scheduleMicrotask(
        () => post(
          refused.contains(scene['chart_id'])
              ? {
                  'type': 'lonora.chart.failed',
                  'chart_id': scene['chart_id'],
                  'code': 'chart_scene_refused',
                }
              : {
                  'type': 'lonora.chart.applied',
                  'chart_id': scene['chart_id'],
                  'scene_version': scene['scene_version'],
                  'data_revision': scene['data_revision'],
                },
        ),
      );
    }
  }

  /// Where the WebView would be: a plain surface in the chart's colours.
  @override
  Widget build(BuildContext context, {required bool allTouches}) {
    this.allTouches = allTouches;
    final c = context.ln.colors;
    return DecoratedBox(
      key: const ValueKey('chart-surface'),
      decoration: BoxDecoration(
        color: c.fill1,
        border: Border.all(color: c.border),
      ),
    );
  }
}
