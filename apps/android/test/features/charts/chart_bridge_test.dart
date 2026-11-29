// The data the app and its chart page exchange (bridge version 1, chart_bridge.dart and
// assets/chart/lonora-chart.js): the exact messages Flutter sends, the colours from Lonora's
// palette, and what Flutter accepts from the page (a placed drawing is reduced to its type's
// geometry; anything else, another version or a malformed message is refused).
import 'dart:convert';

import 'package:flutter/gestures.dart';
import 'package:flutter/rendering.dart' show PlatformViewHitTestBehavior;
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/design/tokens.dart';
import 'package:lonora/features/charts/chart_bridge.dart';
import 'package:lonora/features/charts/kline_chart.dart';

void main() {
  group('Flutter → page', () {
    test('colours are #rrggbb or rgba(r, g, b, a)', () {
      expect(cssColor(const Color(0xFF1FA971)), '#1fa971');
      expect(cssColor(const Color(0x0F000000)), 'rgba(0, 0, 0, 0.059)');
      expect(cssColor(const Color(0x80FFFFFF)), 'rgba(255, 255, 255, 0.502)');
      expect(cssColor(const Color(0x00FFFFFF)), 'rgba(255, 255, 255, 0)');
      // The page's own check (lonora-chart.js COLOUR) takes each of them.
      final page = RegExp(
        r'^(#[0-9a-fA-F]{6}|rgba\(\d{1,3}, \d{1,3}, \d{1,3}, (0|1|0\.\d{1,3})\))$',
      );
      for (final palette in [LnPalette.light, LnPalette.dark]) {
        for (final v in ChartTheme.of(palette).toJson().values) {
          expect(page.hasMatch(v as String), isTrue, reason: v);
        }
      }
    });

    test('the theme follows the palette', () {
      expect(ChartTheme.of(LnPalette.light).toJson(), {
        'background': '#ffffff',
        'grid': 'rgba(0, 0, 0, 0.059)',
        'axis': 'rgba(0, 0, 0, 0.122)',
        'text': '#1f1f1f',
        'muted': 'rgba(31, 31, 31, 0.62)',
        'up': '#1fa971',
        'down': '#e5484d',
        'crosshair': 'rgba(20, 20, 20, 0.949)',
        'onCrosshair': '#ffffff',
        'accent': '#2276ec',
      });
      final dark = ChartTheme.of(LnPalette.dark).toJson();
      expect(
        (dark['background'], dark['up'], dark['down']),
        ('#141414', '#2fd39a', '#ff6369'),
      );
    });

    test('messages carry the version and the server scene unchanged', () {
      final scene = {
        'chart_id': 'c-1',
        'scene_version': 3,
        'annotations': [
          {'type': 'note', 'text': 'الاختراق "فوق" 2395\n</script>'},
        ],
      };
      expect(
        jsonDecode(chartSceneMessage(scene, accountId: 'acct-1', locale: 'ar')),
        {
          'v': 1,
          'type': 'lonora.chart.scene',
          'scene': scene,
          'account_id': 'acct-1',
          'locale': 'ar',
        },
      );
      expect(
        jsonDecode(chartSceneMessage(scene, accountId: null, locale: 'fr')),
        containsPair('locale', 'fr'),
      );
      expect(
        jsonDecode(chartSceneMessage(scene, accountId: null, locale: 'sv')),
        containsPair('locale', 'en'),
      );
      expect(jsonDecode(chartToolMessage('trend_line')), {
        'v': 1,
        'type': 'lonora.chart.tool',
        'tool': 'trend_line',
      });
      expect(jsonDecode(chartToolMessage(null)), containsPair('tool', null));
      expect(
        jsonDecode(chartThemeMessage(ChartTheme.of(LnPalette.dark))),
        containsPair('type', 'lonora.chart.theme'),
      );
    });

    test(
      'a scene that differs in its quote or stamps alone is drawn alike',
      () {
        final scene = {
          'chart_id': 'c-1',
          'revision': 4,
          'scene_version': 7,
          'data_revision': 'd-1',
          'status': 'ready',
          'updated_at': '2026-11-27T09:40:00Z',
          'candles': [
            {'time': '2026-11-27T09:00:00Z', 'close': '2380.5'},
          ],
          'annotations': <Object?>[],
          'quote': {'bid': '2380.1'},
        };
        String drawn(Map<String, Object?> s, {String locale = 'en'}) =>
            chartSceneDrawn(s, accountId: 'acct-1', locale: locale);
        // A live quote (lonora_charts runtime.py publish_stream_update): the same chart.
        final quote = {
          ...scene,
          'scene_version': 8,
          'updated_at': '2026-11-27T09:40:05Z',
          'quote': {'bid': '2381.3'},
          'observation_source': 'broker_quote_stream',
          'candle_observed_at': '2026-11-27T09:40:04Z',
        };
        expect(drawn(quote), drawn(scene));
        // New candles, a new revision, a drawing, another account or language: drawn again.
        for (final other in [
          {...scene, 'data_revision': 'd-2'},
          {...scene, 'revision': 5},
          {
            ...scene,
            'annotations': [
              {'type': 'horizontal_line', 'price': 2390},
            ],
          },
        ]) {
          expect(drawn(other), isNot(drawn(scene)), reason: '$other');
        }
        expect(drawn(scene, locale: 'ar'), isNot(drawn(scene)));
        expect(
          chartSceneDrawn(scene, accountId: null, locale: 'en'),
          isNot(drawn(scene)),
        );
      },
    );

    test('the call hands the page one string literal, whatever the text', () {
      final message = chartSceneMessage(
        {
          'annotations': [
            {'text': '"); alert(1); (" </script>'},
          ],
        },
        accountId: null,
        locale: 'en',
      );
      final call = chartPageCall(message);
      expect(
        call,
        startsWith('window.lonoraChart&&window.lonoraChart.receive("'),
      );
      expect(call, endsWith('");'));
      final literal = call.substring(
        call.indexOf('receive(') + 8,
        call.length - 2,
      );
      expect(jsonDecode(literal), message);
    });
  });

  group('page → Flutter', () {
    String page(Map<String, Object?> m) => jsonEncode({'v': 1, ...m});

    test('ready, applied and failed', () {
      expect(
        (parseChartPageMessage(
                  page({'type': 'lonora.chart.ready', 'version': '10.1.1'}),
                )!
                as ChartPageReady)
            .version,
        '10.1.1',
      );
      final applied =
          parseChartPageMessage(
                page({
                  'type': 'lonora.chart.applied',
                  'chart_id': 'c-1',
                  'scene_version': 7,
                }),
              )!
              as ChartPageApplied;
      expect((applied.chartId, applied.sceneVersion), ('c-1', 7));
      final failed =
          parseChartPageMessage(
                page({'type': 'lonora.chart.failed', 'chart_id': null}),
              )!
              as ChartPageFailed;
      expect((failed.chartId, failed.code), (null, 'chart_render_failed'));
    });

    test('another version, another type or broken text is refused', () {
      for (final text in [
        jsonEncode({'v': 2, 'type': 'lonora.chart.ready'}),
        jsonEncode({'type': 'lonora.chart.ready'}),
        page({'type': 'lonora.chart.navigate', 'url': 'https://example.com'}),
        page({'type': 'lonora.chart.applied', 'chart_id': 'c-1'}),
        '[1, 2]',
        'not json',
      ]) {
        expect(parseChartPageMessage(text), isNull, reason: text);
      }
    });

    ChartPageDrawn? drawn(Map<String, Object?> drawing) =>
        parseChartPageMessage(
          page({'type': 'lonora.chart.drawn', 'drawing': drawing}),
        ) as ChartPageDrawn?;

    test('a placed drawing keeps its type\'s geometry only', () {
      const start = {'time': '2026-11-28T08:00:00Z', 'price': 2380.5};
      const end = {'time': '2026-11-29T10:00:00Z', 'price': 2392};
      expect(
        drawn({
          'type': 'trend_line',
          'start': start,
          'end': end,
          'source': 'agent',
          'author_id': 'a-gold',
          'style': {'color': '#ff0000'},
        })!.drawing,
        {'type': 'trend_line', 'start': start, 'end': end},
      );
      expect(
        drawn({'type': 'horizontal_line', 'price': 2395, 'time': 'x'})!.drawing,
        {'type': 'horizontal_line', 'price': 2395.0},
      );
      expect(
        drawn({'type': 'note', 'time': '2026-11-28T08:00:00Z', 'price': 2396})!
            .drawing,
        {'type': 'note', 'time': '2026-11-28T08:00:00Z', 'price': 2396.0},
      );
      expect(
        drawn({
          'type': 'channel',
          'start': start,
          'end': end,
          'parallel': {'time': '2026-11-28T12:00:00Z', 'price': 2391},
        })!.drawing.keys,
        ['type', 'start', 'end', 'parallel'],
      );
      expect(
        drawn({'type': 'scenario', 'start': start, 'end': end, 'stop': 2374})!
            .drawing['stop'],
        2374.0,
      );
    });

    test(
      'a drawing without its geometry, or of an unknown type, is refused',
      () {
        const point = {'time': '2026-11-28T08:00:00Z', 'price': 2380};
        for (final d in <Map<String, Object?>>[
          {'type': 'brush', 'start': point, 'end': point},
          {'type': 'price', 'price': 2380},
          {'type': 'trend_line', 'start': point},
          {'type': 'horizontal_line', 'price': -1},
          {'type': 'horizontal_line', 'price': double.nan.toString()},
          {
            'type': 'trend_line',
            'start': {'time': '2026-11-28 08:00', 'price': 2380},
            'end': point,
          },
          {'type': 'channel', 'start': point, 'end': point},
          {'type': 'scenario', 'start': point, 'end': point, 'stop': 0},
          {'type': 'note', 'price': 2380},
        ]) {
          expect(drawn(d), isNull, reason: '$d');
        }
      },
    );

    test('points the server would refuse: the tool and the reason', () {
      ChartPageEvent? unplaced(Object? tool, Object? code) =>
          parseChartPageMessage(
            page({'type': 'lonora.chart.unplaced', 'tool': tool, 'code': code}),
          );
      for (final code in chartUnplacedCodes) {
        final event = unplaced('channel', code)! as ChartPageUnplaced;
        expect((event.tool, event.code), ('channel', code));
      }
      expect(chartUnplacedCodes, {
        'same_time',
        'same_price',
        'on_line',
        'scenario_order',
      });
      expect(unplaced('channel', 'other'), isNull);
      expect(unplaced('brush', 'same_time'), isNull);
      expect(unplaced(null, 'same_time'), isNull);
    });

    test('the tools are the ten kinds, a level offered once', () {
      expect(drawingTools.keys, [
        'horizontal_line',
        'trend_line',
        'ray',
        'arrow',
        'price_zone',
        'channel',
        'fibonacci',
        'scenario',
        'note',
      ]);
      expect(drawingTools['channel'], 3);
      expect(drawingTools['note'], 1);
    });
  });

  test('in the page the chart leaves a vertical swipe to the list', () {
    Set<Type> types(bool all) => {
      for (final f in chartGestures(allTouches: all)) f.type,
    };
    expect(types(false), {
      HorizontalDragGestureRecognizer,
      ScaleGestureRecognizer,
      LongPressGestureRecognizer,
      TapGestureRecognizer,
    });
    expect(types(true), {EagerGestureRecognizer});
  });

  testWidgets(
    'a vertical swipe on the chart scrolls the page; in full screen it is the chart\'s',
    (tester) async {
      final view = _PlatformView();
      final scroll = ScrollController();
      addTearDown(scroll.dispose);
      Future<void> pump({required bool allTouches}) => tester.pumpWidget(
        Directionality(
          textDirection: TextDirection.ltr,
          child: ListView(
            controller: scroll,
            children: [
              SizedBox(
                height: 300,
                child: PlatformViewSurface(
                  controller: view,
                  gestureRecognizers: chartGestures(allTouches: allTouches),
                  hitTestBehavior: PlatformViewHitTestBehavior.opaque,
                ),
              ),
              const SizedBox(height: 2000),
            ],
          ),
        ),
      );
      final chart = find.byType(PlatformViewSurface);
      await pump(allTouches: false);
      await tester.drag(chart, const Offset(0, -150));
      await tester.pumpAndSettle();
      expect(scroll.offset, greaterThan(0));
      expect(view.events, isEmpty);
      scroll.jumpTo(0);
      await tester.drag(chart, const Offset(-150, 0));
      await tester.pumpAndSettle();
      expect(view.events.whereType<PointerMoveEvent>(), isNotEmpty);
      expect(scroll.offset, 0);
      view.events.clear();
      await pump(allTouches: true);
      await tester.drag(chart, const Offset(0, -150));
      await tester.pumpAndSettle();
      expect(scroll.offset, 0);
      expect(view.events.whereType<PointerMoveEvent>(), isNotEmpty);
    },
  );

  test('the WebView may show the page alone', () {
    expect(
      chartPageUrl,
      'file:///android_asset/flutter_assets/assets/chart/index.html',
    );
    expect(chartNavigationAllowed(chartPageUrl), isTrue);
    for (final url in [
      'https://example.com/',
      'file:///android_asset/flutter_assets/assets/chart/index.html?x=1',
      'file:///data/data/ai.lonora.android/shared_prefs/x.xml',
      'javascript:alert(1)',
      'about:blank',
    ]) {
      expect(chartNavigationAllowed(url), isFalse, reason: url);
    }
  });
}

/// A platform view that records the touches the chart's gestures hand it.
class _PlatformView extends PlatformViewController {
  final events = <PointerEvent>[];

  @override
  int get viewId => 0;

  @override
  Future<void> dispatchPointerEvent(PointerEvent event) async =>
      events.add(event);

  @override
  Future<void> clearFocus() async {}

  @override
  Future<void> dispose() async {}
}
