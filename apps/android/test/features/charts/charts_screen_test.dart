// Charts: scene and row parsing, the scene the chart page draws (the owner's saved drawings at
// once), the chart chips, the KLineChart page through its bridge (a fake page here: what it is
// sent, its veil, its failure and retry), the toolbar (timeframe, indicators, drawing tools, full
// screen) and the owner's edits saved with `PUT /charts/{id}`, refresh request, live scene
// updates, creation (no automatic symbol pick), empty / initialising / offline states, Arabic and
// English, targets and labels; goldens. The page itself is chart_page_test.dart and
// js/chart_page_test.mjs.
//
// Regenerate goldens with: flutter test --update-goldens test/features/charts
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/core/api/api_error.dart';
import 'package:lonora/core/json.dart';
import 'package:lonora/design/design.dart';
import 'package:lonora/features/charts/charts_data.dart';
import 'package:lonora/features/charts/charts_screen.dart';
import 'package:lonora/features/charts/kline_chart.dart';
import 'package:lonora/features/charts/sparkline.dart';
import 'package:lonora/l10n/l10n.dart';

import '../market/market_fixtures.dart';
import '../market/wpf_harness.dart';
import 'fake_chart_surface.dart';

List<double?> ema(List<Json> candles, int period) {
  final out = <double?>[];
  double? prev;
  final k = 2 / (period + 1);
  for (final (i, c) in candles.indexed) {
    final close = double.parse(c['close']! as String);
    prev = prev == null ? close : close * k + prev * (1 - k);
    out.add(i < period - 1 ? null : double.parse(prev.toStringAsFixed(2)));
  }
  return out;
}

List<double?> rsi(List<Json> candles) => [
  for (final (i, _) in candles.indexed)
    i < 14 ? null : 50 + 22 * ((i * 7 % 13) / 13 - 0.5) + (i > 80 ? -8 : 6),
];

Json sceneFixture({
  String id = 'c-1',
  int n = 120,
  int version = 7,
  int revision = 4,
}) {
  final candles = hourlyCandles('XAUUSD', n);
  return {
    'chart_id': id,
    'revision': revision,
    'scene_version': version,
    'data_revision': 'd-$version',
    'status': 'ready',
    'updated_at': '2026-11-27T09:40:00Z',
    'symbol': 'XAUUSD',
    'timeframe': '1h',
    'candles': candles,
    'quote': quoteFor('XAUUSD'),
    'indicators': [
      {
        'name': 'ema',
        'period': 20,
        'series': {'value': ema(candles, 20)},
      },
      {
        'name': 'rsi',
        'period': 14,
        'series': {'value': rsi(candles)},
      },
    ],
    'annotations': [
      {'type': 'horizontal_line', 'price': 2395, 'label': 'Resistance 2395'},
      {'type': 'note', 'text': 'الاختراق فوق 2395 يؤكد الاتجاه.'},
    ],
  };
}

/// Every drawing kind an agent can save (lonora_core chart_annotations), plus two scoped
/// elsewhere that must stay hidden.
final drawingsFixture = <Json>[
  {'type': 'horizontal_line', 'price': 2395, 'label': 'Resistance 2395'},
  {
    'type': 'trend_line',
    'source': 'agent',
    'label': 'Support',
    'start': {'time': '2026-11-27T14:00:00Z', 'price': 2384},
    'end': {'time': '2026-11-29T10:00:00Z', 'price': 2392},
  },
  {
    'type': 'ray',
    'style': {'color': '#d95a64', 'line_style': 'dashed', 'line_width': 2},
    'start': {'time': '2026-11-28T00:00:00Z', 'price': 2398},
    'end': {'time': '2026-11-28T12:00:00Z', 'price': 2394},
  },
  {
    'type': 'channel',
    'source': 'agent',
    'start': {'time': '2026-11-27T16:00:00Z', 'price': 2376},
    'end': {'time': '2026-11-29T16:00:00Z', 'price': 2386},
    'parallel': {'time': '2026-11-28T12:00:00Z', 'price': 2391},
  },
  {
    'type': 'price_zone',
    'label': 'Demand',
    'start': {'time': '2026-11-28T06:00:00Z', 'price': 2372},
    'end': {'time': '2026-11-29T06:00:00Z', 'price': 2376},
  },
  {
    'type': 'fibonacci',
    'style': {'line_style': 'dotted'},
    'start': {'time': '2026-11-27T20:00:00Z', 'price': 2370},
    'end': {'time': '2026-11-29T20:00:00Z', 'price': 2400},
  },
  {
    'type': 'arrow',
    'source': 'agent',
    'start': {'time': '2026-11-29T12:00:00Z', 'price': 2378},
    'end': {'time': '2026-11-29T20:00:00Z', 'price': 2383},
  },
  {
    'type': 'scenario',
    'source': 'agent',
    'label': 'Long idea',
    'start': {'time': '2026-11-28T18:00:00Z', 'price': 2380},
    'end': {'time': '2026-11-29T22:00:00Z', 'price': 2392},
    'stop': 2374,
  },
  {
    'type': 'note',
    'text': 'Breakout?',
    'time': '2026-11-28T08:00:00Z',
    'price': 2396,
  },
  {'type': 'note', 'text': 'الاختراق فوق 2395 يؤكد الاتجاه.'},
  {
    'type': 'horizontal_line',
    'price': 2200,
    'label': 'Weekly only',
    'timeframes': ['4h'],
  },
  {
    'type': 'price',
    'price': 1.08,
    'label': 'Euro level',
    'scope': {'account_id': 'acct-1', 'symbol': 'EURUSD', 'chart_id': 'c-1'},
  },
];

/// The row of chart c-1 at [version] with [annotations] and [indicators].
Json rowFixture({
  int version = 4,
  String timeframe = '1h',
  List<Json>? annotations,
  List<Json>? indicators,
}) => {
  ...chartsFixture.first,
  'version': version,
  'payload': {
    ...chartsFixture.first['payload'] as Json,
    'timeframe': timeframe,
    'indicators':
        indicators ??
        [
          {'name': 'ema', 'period': 20},
          {'name': 'rsi', 'period': 14},
        ],
    'annotations': annotations ?? drawingsFixture.take(3).toList(),
  },
};

final Json otherRow = {
  'id': 'c-2',
  'agent_id': 'a-research',
  'thread_id': 't-research',
  'version': 1,
  'payload': {
    'account_id': 'acct-1',
    'symbol': 'EURUSD',
    'timeframe': '4h',
    'indicators': [],
    'annotations': [],
  },
  'state': {},
};

void scriptCharts({Json? row}) {
  fakeApi
    ..on('GET /charts', (_, _) => [row ?? rowFixture(), otherRow])
    ..on('GET /charts/c-1/scene', (_, _) => sceneFixture())
    ..on(
      'GET /charts/c-2/scene',
      (_, _) => {
        ...sceneFixture(id: 'c-2', n: 0),
        'symbol': 'EURUSD',
        'timeframe': '4h',
      },
    )
    ..on('POST /charts/c-1/refresh', (_, _) => {'requested': true})
    ..on('GET /trading/connections', (_, _) => connectionsFixture)
    ..on('GET /market/symbols', (_, _) => ['XAUUSD', 'EURUSD', 'US30']);
}

/// Answers `PUT /charts/c-1` as the server does: the payload saved, the version one up.
void answerSaves() => fakeApi.on('PUT /charts/c-1', (body, _) {
  final b = body! as Json;
  return {
    ...rowFixture(),
    'version': (b['version'] as int) + 1,
    'payload': b['payload'],
  };
});

Json savedPayload() =>
    (fakeApi.callsTo('PUT', '/charts/c-1').last.body! as Json)['payload']
        as Json;

late FakeChartSurface page;

ChartsScreen screen({String? chartId, String? agentId, String? threadId}) =>
    ChartsScreen(
      chartId: chartId,
      agentId: agentId,
      threadId: threadId,
      chartSurface: page.create,
    );

Finder toolbarButton(String label) => find.bySemanticsLabel(label);

void main() {
  setUpAll(setUpWpf);
  setUp(() async {
    await resetWpf();
    page = FakeChartSurface();
    FakeChartSurface.made = 0;
  });

  group('data', () {
    test('scene parsing, notes, update order, the server scene kept', () {
      final json = sceneFixture();
      final scene = ChartScene.fromJson(json);
      expect(scene.candles, hasLength(120));
      expect(scene.quote!.bid, '2401.74');
      expect(
        [for (final i in scene.indicators) (i.name, i.period)],
        [('ema', 20), ('rsi', 14)],
      );
      expect(identical(scene.raw, json), isTrue);
      final level = scene.drawings().first;
      expect(
        (level.kind, level.price, level.label),
        ('horizontal_line', 2395, 'Resistance 2395'),
      );
      expect(scene.notes().single, startsWith('الاختراق'));
      final older = ChartScene.fromJson(sceneFixture(version: 6));
      expect(scene.acceptsUpdate(older), isFalse);
      expect(older.acceptsUpdate(scene), isTrue);
    });

    test('drawings: every kind, scope and timeframes', () {
      final scene = ChartScene.fromJson({
        ...sceneFixture(),
        'annotations': drawingsFixture,
      });
      final drawings = scene.drawings(accountId: 'acct-1');
      expect(
        [for (final d in drawings) d.kind],
        [
          'horizontal_line',
          'trend_line',
          'ray',
          'channel',
          'price_zone',
          'fibonacci',
          'arrow',
          'scenario',
          'note',
          'note',
        ],
      );
      expect(drawings[1].byAgent, isTrue);
      expect(drawings[1].label, 'Support');
      expect(drawings[8].onChart, isTrue);
      expect(drawings[9].onChart, isFalse);
      expect(scene.notes(accountId: 'acct-1').single, startsWith('الاختراق'));
      expect(ChartDrawing.fromJson({'type': 'trend_line'}), isNull);
      expect(ChartDrawing.fromJson({'type': 'unknown', 'price': 1}), isNull);
    });

    test('rows: version, indicators, and the drawings of its scene', () {
      final row = ChartRow(rowFixture(annotations: drawingsFixture));
      expect(row.version, 4);
      expect(
        [for (final i in row.indicators) indicatorLabel(i)],
        ['EMA 20', 'RSI 14'],
      );
      // As lonora_charts scene.py: not the 4h level, not the EURUSD one.
      expect(row.sceneAnnotations, hasLength(drawingsFixture.length - 2));
      expect(
        row.sceneAnnotations.map((a) => a['label']),
        isNot(contains('Weekly only')),
      );
      expect(ChartRow(rowFixture(timeframe: '4h')).sceneAnnotations, [
        for (final a in drawingsFixture.take(3)) a,
      ]);
      expect(chartIndicators, [
        'sma',
        'ema',
        'bollinger',
        'rsi',
        'macd',
        'atr',
      ]);
      expect(chartTimeframes, hasLength(21));
      expect(chartTimeframes.last, '1mn');
      expect(readoutTime(DateTime(2026, 11, 27, 9, 5)), '2026-11-27 09:05');
    });

    test('the scene to draw: the owner\'s saved drawings at once', () {
      final scene = ChartScene.fromJson(sceneFixture());
      final current = ChartRow(rowFixture());
      expect(identical(sceneToDraw(scene, current), scene.raw), isTrue);
      expect(sceneReshaping(scene, current), isFalse);
      // Saved after the scene was drawn: the row's drawings, the rest the server's.
      final added = [
        ...drawingsFixture.take(3),
        {'id': 'd-1', 'type': 'horizontal_line', 'price': 2390},
      ];
      final saved = ChartRow(rowFixture(version: 5, annotations: added));
      final drawn = sceneToDraw(scene, saved);
      expect(drawn['annotations'], added);
      expect(drawn['candles'], same(scene.raw['candles']));
      expect(drawn['scene_version'], 7);
      expect(sceneReshaping(scene, saved), isFalse);
      // A new timeframe or new indicators wait for the server.
      final tf = ChartRow(rowFixture(version: 5, timeframe: '4h'));
      expect(identical(sceneToDraw(scene, tf), scene.raw), isTrue);
      expect(sceneReshaping(scene, tf), isTrue);
      final ind = ChartRow(
        rowFixture(
          version: 5,
          indicators: [
            {'name': 'EMA', 'period': 20},
          ],
        ),
      );
      expect(sceneReshaping(scene, ind), isTrue);
      expect(sceneToDraw(scene, null), same(scene.raw));
    });

    test('the owner\'s drawing, and removing one', () {
      final level = ownerDrawing({'type': 'horizontal_line', 'price': 2390.5});
      expect(level['id'], matches(RegExp(r'^[0-9a-f-]{36}$')));
      expect(level..remove('id'), {
        'type': 'horizontal_line',
        'price': 2390.5,
        'source': 'user',
      });
      final note = ownerDrawing({
        'type': 'note',
        'time': '2026-11-28T08:00:00Z',
        'price': 2396,
      }, text: '  Watch this  ');
      expect(note['text'], 'Watch this');
      expect(ownerDrawing({'type': 'ray'}, text: 'Top')['label'], 'Top');
      expect(
        ownerDrawing({'type': 'ray'}, text: ' ').containsKey('label'),
        isFalse,
      );
      final list = [
        drawingsFixture[0],
        drawingsFixture[1],
        {...drawingsFixture[1]},
      ];
      expect(withoutDrawing(list, {...drawingsFixture[1]}), [
        drawingsFixture[0],
        drawingsFixture[1],
      ]);
      expect(withoutDrawing(list, {'type': 'x'}), list);
    });
  });

  testWidgets('draws the selected chart through the page', (tester) async {
    scriptCharts();
    await pumpWpf(tester, screen(chartId: 'c-1'), locale: 'en');
    expect(find.text('XAUUSD · 1h'), findsOneWidget);
    expect(find.text('EURUSD · 4h'), findsOneWidget);
    expect(find.byType(KLineChartView), findsOneWidget);
    // The page got its colours, no tool, then the server's scene as the renderer takes it.
    expect(
      [for (final m in page.sent) m['type']],
      ['lonora.chart.theme', 'lonora.chart.tool', 'lonora.chart.scene'],
    );
    final message = page.of('lonora.chart.scene').single;
    expect(message['scene'], sceneFixture());
    expect((message['account_id'], message['locale']), ('acct-1', 'en'));
    expect(page.of('lonora.chart.tool').single['tool'], isNull);
    expect(
      page.of('lonora.chart.theme').single['theme'],
      containsPair('background', '#ffffff'),
    );
    // Drawn: no veil.
    expect(find.bySemanticsLabel('Loading'), findsNothing);
    expect(
      find.descendant(
        of: find.byType(KLineChartView),
        matching: find.bySemanticsLabel('XAUUSD · 1h'),
      ),
      findsOneWidget,
    );
    expect(
      find.text(
        'Touch the chart to read a candle, drag to move, pinch to zoom',
      ),
      findsOneWidget,
    );
    // ma:C3: the quote's source is named under the market sheet's label.
    await scrollTo(tester, find.text('Source'));
    expect(find.text('Simulation'), findsOneWidget);
    expect(find.text('simulation'), findsNothing);
    // The unanchored note is listed too.
    await scrollTo(tester, find.text('Chart notes'));
    expect(find.textContaining('الاختراق'), findsOneWidget);
    await unmount(tester);
  });

  testWidgets('the chart is veiled until the page has drawn it', (
    tester,
  ) async {
    scriptCharts();
    page.answer = false;
    await pumpWpf(tester, screen(), locale: 'en', settle: false);
    expect(find.bySemanticsLabel('Loading'), findsOneWidget);
    expect(page.sent, isEmpty);
    page.post({'type': 'lonora.chart.ready', 'version': '10.1.1'});
    await tester.pump();
    expect(page.of('lonora.chart.scene'), hasLength(1));
    expect(find.bySemanticsLabel('Loading'), findsOneWidget);
    page.post({
      'type': 'lonora.chart.applied',
      'chart_id': 'c-1',
      'scene_version': 7,
    });
    await tester.pump();
    expect(find.bySemanticsLabel('Loading'), findsNothing);
    // Another version of the bridge is not listened to.
    page.post({'v': 2, 'type': 'lonora.chart.failed', 'code': 'x'});
    await tester.pump();
    expect(find.text('Chart renderer is currently unavailable'), findsNothing);
    await unmount(tester);
  });

  testWidgets('a page that does not load says so, and loads again', (
    tester,
  ) async {
    scriptCharts();
    page.answer = false;
    await pumpWpf(tester, screen(), locale: 'en', settle: false);
    await tester.pump(const Duration(seconds: 16));
    expect(
      find.text('Chart renderer is currently unavailable'),
      findsOneWidget,
    );
    expect(page.loads, 1);
    page.answer = true;
    await tapAndSettle(tester, find.text('Retry'));
    expect(page.loads, 2);
    expect(find.text('Chart renderer is currently unavailable'), findsNothing);
    expect(page.of('lonora.chart.scene'), hasLength(1));
    // A scene the page cannot draw, or a page that stops loading, says so too.
    page.post({
      'type': 'lonora.chart.failed',
      'chart_id': 'c-1',
      'code': 'chart_scene_refused',
    });
    await tester.pump();
    expect(
      find.text('Chart renderer is currently unavailable'),
      findsOneWidget,
    );
    await tapAndSettle(tester, find.text('Retry'));
    page.fail('chart_page_unavailable');
    await tester.pump();
    expect(
      find.text('Chart renderer is currently unavailable'),
      findsOneWidget,
    );
    await unmount(tester);
  });

  testWidgets('a live scene update is drawn; other charts are not read', (
    tester,
  ) async {
    scriptCharts();
    await pumpWpf(tester, screen(), locale: 'en');
    final reads = fakeApi.callsTo('GET', '/charts/c-1/scene').length;
    fakeRealtime.emit('cloud_charts.scene_updated', {'id': 'c-2'});
    await tester.pump();
    expect(fakeApi.callsTo('GET', '/charts/c-1/scene'), hasLength(reads));
    fakeApi.on('GET /charts/c-1/scene', (_, _) => sceneFixture(version: 8));
    fakeRealtime.emit('cloud_charts.scene_updated', {'id': 'c-1'});
    await tester.pumpAndSettle();
    expect(fakeApi.callsTo('GET', '/charts/c-1/scene'), hasLength(reads + 1));
    expect(page.scene['scene_version'], 8);
    // The same scene read again is not sent again.
    final sent = page.of('lonora.chart.scene').length;
    fakeRealtime.emit('cloud_charts.scene_updated', {'id': 'c-1'});
    await tester.pumpAndSettle();
    expect(page.of('lonora.chart.scene'), hasLength(sent));
    await unmount(tester);
  });

  testWidgets('a scene the page cannot draw fails that chart alone', (
    tester,
  ) async {
    scriptCharts();
    fakeApi.on(
      'GET /charts/c-2/scene',
      (_, _) => {
        ...sceneFixture(id: 'c-2'),
        'symbol': 'EURUSD',
        'timeframe': '4h',
      },
    );
    page.refused.add('c-1');
    await pumpWpf(tester, screen(), locale: 'en');
    expect(
      find.text('Chart renderer is currently unavailable'),
      findsOneWidget,
    );
    // The page itself is fine: the next chart is sent and drawn, with no reload.
    await tapAndSettle(tester, find.text('EURUSD · 4h'));
    expect(page.scene['chart_id'], 'c-2');
    expect(find.text('Chart renderer is currently unavailable'), findsNothing);
    expect(find.bySemanticsLabel('Loading'), findsNothing);
    // Back to the first chart, which the page draws now.
    page.refused.clear();
    await tapAndSettle(tester, find.text('XAUUSD · 1h'));
    expect(page.scene['chart_id'], 'c-1');
    expect(find.text('Chart renderer is currently unavailable'), findsNothing);
    expect(find.bySemanticsLabel('Loading'), findsNothing);
    expect(page.loads, 1);
    await unmount(tester);
  });

  testWidgets('a new quote alone is not sent to the page', (tester) async {
    scriptCharts();
    await pumpWpf(tester, screen(), locale: 'en');
    final sent = page.of('lonora.chart.scene').length;
    // A live quote (lonora_charts runtime.py publish_stream_update): the stamps and the quote.
    fakeApi.on(
      'GET /charts/c-1/scene',
      (_, _) => {
        ...sceneFixture(version: 8),
        'data_revision': 'd-7',
        'updated_at': '2026-11-27T09:40:05Z',
        'quote': {...quoteFor('XAUUSD'), 'bid': '2402.50'},
        'observation_source': 'broker_quote_stream',
        'candle_observed_at': '2026-11-27T09:40:04Z',
      },
    );
    fakeRealtime.emit('cloud_charts.scene_updated', {'id': 'c-1'});
    await tester.pumpAndSettle();
    expect(page.of('lonora.chart.scene'), hasLength(sent));
    // The screen reads the new quote; the chart, and the owner's crosshair on it, stay.
    expect(find.text('2402.50'), findsWidgets);
    // New candles are sent.
    fakeApi.on('GET /charts/c-1/scene', (_, _) => sceneFixture(version: 9));
    fakeRealtime.emit('cloud_charts.scene_updated', {'id': 'c-1'});
    await tester.pumpAndSettle();
    expect(page.of('lonora.chart.scene'), hasLength(sent + 1));
    expect(page.scene['scene_version'], 9);
    await unmount(tester);
  });

  testWidgets('a failed later read is shown over the last chart', (
    tester,
  ) async {
    scriptCharts();
    await pumpWpf(tester, screen(), locale: 'en');
    fakeApi.on(
      'GET /charts/c-1/scene',
      (_, _) => throw ApiError(status: 409, code: 'chart_data_unavailable'),
    );
    fakeRealtime.emit('cloud_charts.scene_updated', {'id': 'c-1'});
    await tester.pumpAndSettle();
    expect(find.byType(KLineChartView), findsOneWidget);
    expect(
      find.text(L10n.instance.errorText('chart_data_unavailable')),
      findsOneWidget,
    );
    await unmount(tester);
  });

  testWidgets('offline at the first read: the offline state and Retry', (
    tester,
  ) async {
    scriptCharts();
    fakeApi.on(
      'GET /charts/c-1/scene',
      (_, _) => throw ApiError(status: null, code: 'network'),
    );
    await pumpWpf(tester, screen(), locale: 'en');
    expect(find.text(L10n.instance.errorText(null)), findsOneWidget);
    expect(find.byType(KLineChartView), findsNothing);
    fakeApi.on('GET /charts/c-1/scene', (_, _) => sceneFixture());
    await tapAndSettle(tester, find.text('Retry'));
    expect(find.byType(KLineChartView), findsOneWidget);
    await unmount(tester);
  });

  testWidgets('refresh request', (tester) async {
    scriptCharts();
    await pumpWpf(tester, screen(), locale: 'en');
    await tapAndSettle(tester, find.bySemanticsLabel('Refresh'));
    expect(fakeApi.callsTo('POST', '/charts/c-1/refresh'), hasLength(1));
    expect(find.text('Chart refresh requested'), findsOneWidget);
    await settleToasts(tester);
    await unmount(tester);
  });

  testWidgets('the timeframe: chosen by the owner, prepared by the server', (
    tester,
  ) async {
    scriptCharts();
    answerSaves();
    await pumpWpf(tester, screen(), locale: 'en');
    await tapAndSettle(tester, toolbarButton('Timeframe 1h'));
    expect(find.text('1mn'), findsOneWidget);
    await tapAndSettle(tester, find.text('4h'));
    final put = fakeApi.callsTo('PUT', '/charts/c-1').single.body! as Json;
    expect(put['version'], 4);
    expect(put['payload'], {
      ...rowFixture()['payload'] as Json,
      'timeframe': '4h',
    });
    expect(find.text('XAUUSD · 4h'), findsOneWidget);
    expect(find.bySemanticsLabel('Timeframe 4h'), findsOneWidget);
    // The chart shown stays until the server's 4h scene comes.
    expect(find.text('Preparing chart'), findsOneWidget);
    expect(page.of('lonora.chart.scene'), hasLength(1));
    await unmount(tester);
  });

  testWidgets('indicators: added and removed as the Web workspace does', (
    tester,
  ) async {
    scriptCharts();
    answerSaves();
    await pumpWpf(tester, screen(), locale: 'en');
    await tapAndSettle(tester, toolbarButton('Indicators'));
    expect(find.text('EMA 20'), findsOneWidget);
    expect(find.text('RSI 14'), findsOneWidget);
    // EMA 20 is there already: not twice.
    await tester.enterText(find.byType(EditableText), '20');
    await tester.pump();
    BlockButton add() => tester.widget<BlockButton>(
      find.widgetWithText(BlockButton, 'Add indicator'),
    );
    expect(add().onPressed, isNull);
    await tester.enterText(find.byType(EditableText), '1');
    await tester.pump();
    expect(add().onPressed, isNull, reason: 'a period from 2 to 500');
    await tapAndSettle(tester, find.text('MACD'));
    await tester.enterText(find.byType(EditableText), '12');
    await tester.pump();
    await tapAndSettle(
      tester,
      find.widgetWithText(BlockButton, 'Add indicator'),
    );
    expect(savedPayload()['indicators'], [
      {'name': 'ema', 'period': 20},
      {'name': 'rsi', 'period': 14},
      {'name': 'macd', 'period': 12},
    ]);
    expect(find.text('Preparing chart'), findsOneWidget);
    await tapAndSettle(tester, toolbarButton('Indicators'));
    await tapAndSettle(tester, find.bySemanticsLabel('Remove EMA 20'));
    expect(savedPayload()['indicators'], [
      {'name': 'rsi', 'period': 14},
      {'name': 'macd', 'period': 12},
    ]);
    // The second edit names the version the first one made.
    expect(
      (fakeApi.callsTo('PUT', '/charts/c-1').last.body! as Json)['version'],
      5,
    );
    await unmount(tester);
  });

  testWidgets('the owner places a trend line: saved as theirs, drawn at once', (
    tester,
  ) async {
    scriptCharts();
    answerSaves();
    await pumpWpf(tester, screen(), locale: 'en');
    // In the page, a vertical swipe on the chart scrolls the page; placing points, every touch
    // is the chart's.
    expect(page.allTouches, isFalse);
    await tapAndSettle(tester, toolbarButton('Drawings'));
    expect(find.text('Drawing tools'), findsOneWidget);
    await tapAndSettle(tester, find.bySemanticsLabel('Trend line'));
    expect(page.of('lonora.chart.tool').last['tool'], 'trend_line');
    expect(page.allTouches, isTrue);
    expect(
      find.text('Trend line · Tap the start, then the end'),
      findsOneWidget,
    );
    expect(toolbarButton('Drawings'), findsNothing);
    const start = {'time': '2026-11-28T08:00:00Z', 'price': 2380.5};
    const end = {'time': '2026-11-29T10:00:00Z', 'price': 2392.25};
    page.post({
      'type': 'lonora.chart.drawn',
      'drawing': {'type': 'trend_line', 'start': start, 'end': end},
    });
    await tester.pumpAndSettle();
    final annotations = savedPayload()['annotations'] as List;
    expect(annotations.take(3), drawingsFixture.take(3));
    final mine = annotations.last as Json;
    expect(mine['id'], isA<String>());
    expect(mine..remove('id'), {
      'type': 'trend_line',
      'start': start,
      'end': end,
      'source': 'user',
    });
    // The placed line is let go, then drawn from the scene, which holds it now.
    expect(page.of('lonora.chart.tool').last['tool'], isNull);
    final types = [for (final m in page.sent) m['type']];
    expect(types.lastIndexOf('lonora.chart.tool'), lessThan(types.length - 1));
    expect(
      (page.scene['annotations'] as List).last,
      containsPair('source', 'user'),
    );
    expect(page.scene['scene_version'], 7);
    expect(toolbarButton('Drawings'), findsOneWidget);
    expect(find.text('Preparing chart'), findsNothing);
    expect(page.allTouches, isFalse);
    await unmount(tester);
  });

  testWidgets(
    'a drawing saved: no «Preparing chart» while the server draws it',
    (tester) async {
      scriptCharts();
      answerSaves();
      await pumpWpf(tester, screen(), locale: 'en');
      await tapAndSettle(tester, toolbarButton('Drawings'));
      await tapAndSettle(tester, find.bySemanticsLabel('Price level'));
      // As the server: after the edit, the scene is being prepared until it draws the new version
      // (lonora_charts state.py stored_scene).
      fakeApi.on(
        'GET /charts/c-1/scene',
        (_, _) => throw ApiError(status: 409, code: 'chart_initializing'),
      );
      page.post({
        'type': 'lonora.chart.drawn',
        'drawing': {'type': 'horizontal_line', 'price': 2390},
      });
      await tester.pumpAndSettle();
      fakeRealtime.emit('cloud_charts.scene_updated', {'id': 'c-1'});
      await tester.pumpAndSettle();
      expect(fakeApi.callsTo('PUT', '/charts/c-1'), hasLength(1));
      // The level is drawn already: nothing to wait for.
      expect(
        (page.scene['annotations'] as List).last,
        containsPair('price', 2390.0),
      );
      expect(find.text('Preparing chart'), findsNothing);
      await unmount(tester);
    },
  );

  testWidgets('an edit the screen has not read yet: «Preparing chart»', (
    tester,
  ) async {
    scriptCharts();
    await pumpWpf(tester, screen(), locale: 'en');
    // The agent changed the chart: the server prepares it, the row read is still the old one.
    fakeApi.on(
      'GET /charts/c-1/scene',
      (_, _) => throw ApiError(status: 409, code: 'chart_initializing'),
    );
    fakeRealtime.emit('cloud_charts.scene_updated', {'id': 'c-1'});
    await tester.pumpAndSettle();
    expect(find.byType(KLineChartView), findsOneWidget);
    expect(find.text('Preparing chart'), findsOneWidget);
    await unmount(tester);
  });

  testWidgets('points the server would refuse: why, and the tool stays', (
    tester,
  ) async {
    scriptCharts();
    answerSaves();
    await pumpWpf(tester, screen(), locale: 'en');
    await tapAndSettle(tester, toolbarButton('Drawings'));
    await tapAndSettle(tester, find.bySemanticsLabel('Scenario'));
    page.post({
      'type': 'lonora.chart.unplaced',
      'tool': 'scenario',
      'code': 'scenario_order',
    });
    await tester.pump();
    expect(
      find.text(
        'Place the target after the entry, and the stop on the other side of the entry',
      ),
      findsOneWidget,
    );
    expect(
      find.text('Scenario · Tap the entry, the target, then the stop'),
      findsOneWidget,
    );
    expect(page.of('lonora.chart.tool').last['tool'], 'scenario');
    expect(fakeApi.callsTo('PUT', '/charts/c-1'), isEmpty);
    await settleToasts(tester);
    await unmount(tester);
  });

  testWidgets('a price level at a typed price, with its label', (tester) async {
    scriptCharts();
    answerSaves();
    await pumpWpf(tester, screen(), locale: 'ar');
    await tapAndSettle(tester, toolbarButton('الرسومات'));
    BlockButton add() => tester.widget<BlockButton>(
      find.widgetWithText(BlockButton, 'إضافة خط'),
    );
    expect(add().onPressed, isNull);
    final fields = find.byType(EditableText);
    await tester.enterText(fields.first, '0');
    await tester.pump();
    expect(add().onPressed, isNull, reason: 'above zero');
    // Typed in Arabic-Indic digits, with the Arabic decimal mark.
    await tester.enterText(fields.first, '٢٣٩٠٫٥');
    await tester.enterText(fields.last, '  محور  ');
    await tester.pump();
    await tapAndSettle(tester, find.widgetWithText(BlockButton, 'إضافة خط'));
    final level = (savedPayload()['annotations'] as List).last as Json;
    expect(level['id'], isA<String>());
    expect(level..remove('id'), {
      'type': 'horizontal_line',
      'price': 2390.5,
      'source': 'user',
      'label': 'محور',
    });
    expect(
      (page.scene['annotations'] as List).last,
      containsPair('price', 2390.5),
    );
    await unmount(tester);
  });

  testWidgets('a note asks for its text; Cancel lets a tool go', (
    tester,
  ) async {
    scriptCharts();
    answerSaves();
    await pumpWpf(tester, screen(), locale: 'en');
    await tapAndSettle(tester, toolbarButton('Drawings'));
    await tapAndSettle(tester, find.bySemanticsLabel('Note'));
    expect(find.text('Note · Tap the chart where it goes'), findsOneWidget);
    page.post({
      'type': 'lonora.chart.drawn',
      'drawing': {
        'type': 'note',
        'time': '2026-11-28T08:00:00Z',
        'price': 2396,
      },
    });
    await tester.pumpAndSettle();
    BlockButton save() =>
        tester.widget<BlockButton>(find.widgetWithText(BlockButton, 'Save'));
    expect(save().onPressed, isNull);
    await tester.enterText(find.byType(EditableText), 'Watch the open');
    await tester.pump();
    await tapAndSettle(tester, find.widgetWithText(BlockButton, 'Save'));
    final note = (savedPayload()['annotations'] as List).last as Json;
    expect(
      (note['type'], note['text'], note['price']),
      ('note', 'Watch the open', 2396.0),
    );
    // Armed again, then let go without a drawing.
    await tapAndSettle(tester, toolbarButton('Drawings'));
    await tapAndSettle(tester, find.bySemanticsLabel('Fibonacci'));
    expect(page.of('lonora.chart.tool').last['tool'], 'fibonacci');
    await tapAndSettle(tester, find.bySemanticsLabel('Cancel'));
    expect(page.of('lonora.chart.tool').last['tool'], isNull);
    expect(fakeApi.callsTo('PUT', '/charts/c-1'), hasLength(1));
    await unmount(tester);
  });

  testWidgets('removing a drawing, the agent\'s or the owner\'s', (
    tester,
  ) async {
    scriptCharts();
    answerSaves();
    await pumpWpf(tester, screen(), locale: 'en');
    await tapAndSettle(tester, toolbarButton('Drawings'));
    expect(find.text('On this chart'), findsOneWidget);
    expect(find.text('Support'), findsOneWidget);
    expect(find.text('Trend line${dotSeparator}Agent'), findsOneWidget);
    expect(find.text('Price level${dotSeparator}You'), findsOneWidget);
    await tapAndSettle(tester, find.bySemanticsLabel('Remove Support'));
    expect(savedPayload()['annotations'], [
      drawingsFixture[0],
      drawingsFixture[2],
    ]);
    // Gone from the chart at once.
    expect(page.scene['annotations'], [drawingsFixture[0], drawingsFixture[2]]);
    await unmount(tester);
  });

  testWidgets('a chart holding 100 drawings offers no tool', (tester) async {
    scriptCharts(
      row: rowFixture(
        annotations: [
          for (var i = 0; i < 100; i++)
            {'id': 'd-$i', 'type': 'horizontal_line', 'price': 2300 + i},
        ],
      ),
    );
    await pumpWpf(tester, screen(), locale: 'en');
    await tapAndSettle(tester, toolbarButton('Drawings'));
    expect(
      find.text('This chart holds 100 drawings: remove one to add another'),
      findsOneWidget,
    );
    expect(find.bySemanticsLabel('Trend line'), findsNothing);
    await unmount(tester);
  });

  testWidgets('a refused drawing: the reason, and the placed one goes', (
    tester,
  ) async {
    scriptCharts();
    fakeApi.on(
      'PUT /charts/c-1',
      (_, _) => throw ApiError(status: 400, code: 'invalid_chart_annotation'),
    );
    await pumpWpf(tester, screen(), locale: 'en');
    await tapAndSettle(tester, toolbarButton('Drawings'));
    await tapAndSettle(tester, find.bySemanticsLabel('Arrow'));
    page.post({
      'type': 'lonora.chart.drawn',
      'drawing': {
        'type': 'arrow',
        'start': {'time': '2026-11-28T08:00:00Z', 'price': 2380},
        'end': {'time': '2026-11-28T08:00:00Z', 'price': 2390},
      },
    });
    await tester.pumpAndSettle();
    expect(
      find.text(
        'The drawing could not be saved: its points are not valid. Draw it again.',
      ),
      findsOneWidget,
    );
    expect(page.of('lonora.chart.tool').last['tool'], isNull);
    expect(page.of('lonora.chart.scene'), hasLength(1));
    await settleToasts(tester);
    await unmount(tester);
  });

  testWidgets('a chart the agent changed meanwhile: the edit is made on it', (
    tester,
  ) async {
    scriptCharts();
    var puts = 0;
    fakeApi
      ..on('PUT /charts/c-1', (body, _) {
        if (puts++ == 0) throw ApiError(status: 409, code: 'version_conflict');
        final b = body! as Json;
        return {
          ...rowFixture(),
          'version': (b['version'] as int) + 1,
          'payload': b['payload'],
        };
      })
      ..on(
        'GET /charts/c-1',
        (_, _) => rowFixture(
          version: 6,
          annotations: [...drawingsFixture.take(3), drawingsFixture[6]],
        ),
      );
    await pumpWpf(tester, screen(), locale: 'en');
    await tapAndSettle(tester, toolbarButton('Drawings'));
    await tapAndSettle(tester, find.bySemanticsLabel('Price level'));
    page.post({
      'type': 'lonora.chart.drawn',
      'drawing': {'type': 'horizontal_line', 'price': 2390},
    });
    await tester.pumpAndSettle();
    final calls = fakeApi.callsTo('PUT', '/charts/c-1');
    expect([for (final c in calls) (c.body! as Json)['version']], [4, 6]);
    final annotations = savedPayload()['annotations'] as List;
    expect(annotations, hasLength(5));
    expect(annotations[3], drawingsFixture[6]);
    expect(annotations[4], containsPair('price', 2390.0));
    await unmount(tester);
  });

  testWidgets('full screen: the same page across the screen; back leaves', (
    tester,
  ) async {
    scriptCharts();
    final modes = <Object?>[];
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
      SystemChannels.platform,
      (call) async {
        if (call.method == 'SystemChrome.setEnabledSystemUIMode') {
          modes.add(call.arguments);
        }
        return null;
      },
    );
    addTearDown(
      () => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
        SystemChannels.platform,
        null,
      ),
    );
    await pumpWpf(tester, screen(), locale: 'en');
    final small = tester.getSize(find.byType(KLineChartView));
    await tapAndSettle(tester, find.bySemanticsLabel('Expand chart'));
    expect(find.text('Charts'), findsNothing);
    expect(find.text('XAUUSD · 1h'), findsNothing);
    final big = tester.getSize(find.byType(KLineChartView));
    expect(big.height, greaterThan(small.height + 200));
    expect(modes.last, 'SystemUiMode.immersiveSticky');
    expect(page.allTouches, isTrue);
    // One page: moved, not loaded again.
    expect((FakeChartSurface.made, page.loads), (1, 1));
    expect(page.of('lonora.chart.scene'), hasLength(1));
    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    expect(find.text('Charts'), findsOneWidget);
    expect(modes.last, 'SystemUiMode.edgeToEdge');
    expect(page.allTouches, isFalse);
    expect((FakeChartSurface.made, page.loads), (1, 1));
    await tapAndSettle(tester, find.bySemanticsLabel('Expand chart'));
    await tapAndSettle(tester, find.bySemanticsLabel('Collapse chart'));
    expect(find.text('Charts'), findsOneWidget);
    await unmount(tester);
  });

  testWidgets('Arabic: the toolbar reads right to left; the scene in Arabic', (
    tester,
  ) async {
    scriptCharts();
    await pumpWpf(tester, screen(), locale: 'ar');
    final timeframe = tester.getCenter(toolbarButton('الفاصل الزمني 1h'));
    final drawings = tester.getCenter(toolbarButton('الرسومات'));
    final full = tester.getCenter(toolbarButton('توسيع الرسم'));
    expect(timeframe.dx, greaterThan(drawings.dx));
    expect(full.dx, lessThan(drawings.dx));
    expect(page.of('lonora.chart.scene').single['locale'], 'ar');
    expect(
      find.text('المس الرسم لقراءة شمعة، واسحب للتنقل، وباعد بإصبعين للتكبير'),
      findsOneWidget,
    );
    await unmount(tester);
  });

  for (final locale in ['en', 'ar']) {
    testWidgets('toolbar targets are 48 dp and labelled ($locale)', (
      tester,
    ) async {
      scriptCharts();
      final handle = tester.ensureSemantics();
      await pumpWpf(tester, screen(), locale: locale);
      for (final label
          in locale == 'en'
              ? ['Timeframe 1h', 'Indicators', 'Drawings', 'Expand chart']
              : ['الفاصل الزمني 1h', 'المؤشرات', 'الرسومات', 'توسيع الرسم']) {
        final size = tester.getSize(toolbarButton(label));
        expect(size.height, greaterThanOrEqualTo(48), reason: label);
        expect(size.width, greaterThanOrEqualTo(48), reason: label);
      }
      await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
      await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
      await tapAndSettle(
        tester,
        toolbarButton(locale == 'en' ? 'Drawings' : 'الرسومات'),
      );
      await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
      await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
      handle.dispose();
      await unmount(tester);
    });
  }

  testWidgets('switching charts and an empty scene', (tester) async {
    scriptCharts();
    await pumpWpf(tester, screen(), locale: 'en');
    bool selected(String label) => tester
        .widget<LnChoiceChip>(find.widgetWithText(LnChoiceChip, label))
        .selected;
    expect(selected('XAUUSD · 1h'), isTrue);
    State chart() =>
        tester.state(find.byType(KLineChartView, skipOffstage: false));
    final shown = chart();
    await tapAndSettle(tester, find.text('EURUSD · 4h'));
    expect(selected('EURUSD · 4h'), isTrue);
    expect(selected('XAUUSD · 1h'), isFalse);
    expect(find.text('No saved candles yet'), findsOneWidget);
    expect(find.byType(KLineChartView), findsNothing);
    // The chart, and its WebView, are kept hidden for the next scene: not made again.
    expect(chart(), same(shown));
    await tapAndSettle(tester, find.text('XAUUSD · 1h'));
    expect(find.byType(KLineChartView), findsOneWidget);
    expect(chart(), same(shown));
    expect((FakeChartSurface.made, page.loads), (1, 1));
    await tapAndSettle(tester, find.text('EURUSD · 4h'));
    expect(find.text('Open conversation'), findsOneWidget);
    await tapAndSettle(tester, find.text('Open conversation'));
    expect(shownRoute(tester), '/chats/thread/t-research');
    await unmount(tester);
  });

  testWidgets('a chart still initialising says so', (tester) async {
    scriptCharts();
    fakeApi.on(
      'GET /charts/c-1/scene',
      (_, _) => throw ApiError(status: 409, code: 'chart_initializing'),
    );
    await pumpWpf(tester, screen(), locale: 'en', settle: false);
    expect(find.text('Preparing chart'), findsOneWidget);
    await unmount(tester);
  });

  testWidgets('creates a chart without picking a symbol for the owner', (
    tester,
  ) async {
    scriptCharts();
    fakeApi
      ..on('GET /charts', (_, _) => [])
      ..on(
        'POST /charts',
        (body, _) => {
          'id': 'c-new',
          'payload': (body! as Map)['payload'],
          'version': 1,
        },
      );
    await pumpWpf(tester, screen(threadId: 't-gold'), locale: 'en');
    expect(find.text('No charts yet'), findsOneWidget);
    await tapAndSettle(tester, find.text('Create chart').last);
    await tapAndSettle(tester, find.textContaining('Lonora Sim'));
    expect(find.text('US30'), findsOneWidget);
    // No symbol is chosen yet, so Save is disabled.
    await tapAndSettle(tester, find.text('Save'));
    expect(fakeApi.callsTo('POST', '/charts'), isEmpty);
    await tapAndSettle(tester, find.text('US30'));
    await tester.scrollUntilVisible(
      find.text('4h'),
      100,
      scrollable: find.byType(Scrollable).last,
    );
    await tapAndSettle(tester, find.text('4h'));
    fakeApi.on(
      'GET /charts',
      (_, _) => [
        {
          'id': 'c-new',
          'thread_id': 't-gold',
          'payload': {
            'account_id': 'acct-1',
            'symbol': 'US30',
            'timeframe': '4h',
          },
        },
      ],
    );
    await tapAndSettle(tester, find.text('Save'));
    expect(fakeApi.callsTo('POST', '/charts').single.body, {
      'payload': {
        'account_id': 'acct-1',
        'symbol': 'US30',
        'timeframe': '4h',
        'indicators': [],
        'annotations': [],
      },
      'agent_id': null,
      'thread_id': 't-gold',
    });
    expect(find.text('US30 · 4h'), findsOneWidget);
    await unmount(tester);
  });

  testWidgets('an agent bound to a market only sees its charts', (
    tester,
  ) async {
    scriptCharts();
    await pumpWpf(tester, screen(agentId: 'a-gold'), locale: 'en');
    expect(find.text('XAUUSD · 1h'), findsOneWidget);
    expect(find.text('EURUSD · 4h'), findsNothing);
    await unmount(tester);
  });

  testWidgets('in Arabic the update time reads in Arabic-Indic digits', (
    tester,
  ) async {
    scriptCharts();
    await pumpWpf(tester, screen(), locale: 'ar');
    final updated = find.textContaining('آخر تحديث · ');
    await scrollTo(tester, updated);
    final line = tester.widget<Text>(updated).data!;
    final local = DateTime.parse('2026-11-27T09:40:00Z').toLocal();
    expect(line, contains(dateDigits(readoutTime(local), 'ar')));
    expect(RegExp('[0-9]').hasMatch(line), isFalse, reason: line);
    await unmount(tester);
  });

  testWidgets('text scale 1.3 does not overflow', (tester) async {
    scriptCharts();
    await pumpWpf(tester, screen(), textScale: 1.3);
    expect(tester.takeException(), isNull);
    await tapAndSettle(tester, toolbarButton('الرسومات'));
    expect(tester.takeException(), isNull);
    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    await scrollTo(tester, find.textContaining('آخر تحديث'));
    expect(tester.takeException(), isNull);
    await unmount(tester);
  });

  // ---- Goldens ----

  Future<void> golden(
    WidgetTester tester,
    String name, {
    required ({Brightness brightness, String locale, String name}) v,
    Future<void> Function()? then,
  }) async {
    scriptCharts(row: rowFixture(annotations: drawingsFixture));
    await withRealShadows(() async {
      await pumpWpf(
        tester,
        screen(),
        brightness: v.brightness,
        locale: v.locale,
      );
      await then?.call();
      await expectLater(
        find.byType(MaterialApp),
        matchesGoldenFile('goldens/charts_$name.png'),
      );
    });
    await unmount(tester);
  }

  String t(String locale, String en, String ar) => locale == 'en' ? en : ar;

  for (final v in goldenVariants) {
    testWidgets('golden ${v.name}', (tester) => golden(tester, v.name, v: v));

    testWidgets('golden drawings sheet ${v.name}', (tester) async {
      await golden(
        tester,
        'drawings_sheet_${v.name}',
        v: v,
        then: () => tapAndSettle(
          tester,
          toolbarButton(t(v.locale, 'Drawings', 'الرسومات')),
        ),
      );
    });
  }

  for (final v in [goldenVariants[0], goldenVariants[3]]) {
    testWidgets('golden indicators sheet ${v.name}', (tester) async {
      await golden(
        tester,
        'indicators_sheet_${v.name}',
        v: v,
        then: () => tapAndSettle(
          tester,
          toolbarButton(t(v.locale, 'Indicators', 'المؤشرات')),
        ),
      );
    });

    testWidgets('golden page error ${v.name}', (tester) async {
      await golden(
        tester,
        'page_error_${v.name}',
        v: v,
        then: () async {
          page.fail('chart_page_unavailable');
          await tester.pumpAndSettle();
        },
      );
    });
  }

  for (final v in [goldenVariants[1], goldenVariants[2]]) {
    testWidgets('golden armed tool ${v.name}', (tester) async {
      await golden(
        tester,
        'armed_${v.name}',
        v: v,
        then: () async {
          await tapAndSettle(
            tester,
            toolbarButton(t(v.locale, 'Drawings', 'الرسومات')),
          );
          await tapAndSettle(
            tester,
            find.bySemanticsLabel(t(v.locale, 'Scenario', 'سيناريو')),
          );
        },
      );
    });

    testWidgets('golden full screen ${v.name}', (tester) async {
      await golden(
        tester,
        'fullscreen_${v.name}',
        v: v,
        then: () => tapAndSettle(
          tester,
          toolbarButton(t(v.locale, 'Expand chart', 'توسيع الرسم')),
        ),
      );
    });
  }

  testWidgets('golden lower part', (tester) async {
    await golden(
      tester,
      'lower_ar',
      v: goldenVariants[0],
      then: () async {
        await tester.drag(find.byType(Scrollable).first, const Offset(0, -500));
        await tester.pumpAndSettle();
      },
    );
  });

  testWidgets('golden create sheet', (tester) async {
    await golden(
      tester,
      'create_ar',
      v: goldenVariants[0],
      then: () async {
        await tapAndSettle(tester, find.bySemanticsLabel('إنشاء رسم بياني'));
        await tapAndSettle(tester, find.textContaining('Lonora Sim'));
      },
    );
  });
}
