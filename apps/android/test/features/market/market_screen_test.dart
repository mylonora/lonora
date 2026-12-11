// Market tab: data helpers, the account strip, followed markets, positions and pending orders
// with the owner's own orders (each behind its review), watches with the owner's brake, the
// symbol search and sheet, the outage notice, empty / error states; goldens.
//
// Regenerate goldens with: flutter test --update-goldens test/features/market
import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart' show RenderParagraph;
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/core/api/api_error.dart';
import 'package:lonora/core/json.dart';
import 'package:lonora/core/models/models.dart';
import 'package:lonora/design/design.dart'
    show ExploreSkeleton, LnChoiceChip, LnPalette;
import 'package:lonora/features/market/market_data.dart';
import 'package:lonora/features/market/market_redesign.dart'
    show MarketAccountChip, MarketHeroCard;
import 'package:lonora/features/market/market_kit.dart';
import 'package:lonora/features/market/market_screen.dart';
import 'package:lonora/features/market/symbol_sheet.dart';
import 'package:lonora/features/market/watch_sheet.dart';

import 'market_fixtures.dart';
import 'wpf_harness.dart';

void main() {
  setUpAll(setUpWpf);
  setUp(resetWpf);

  group('data', () {
    test(
      'followed symbols: positions, agents, watches, opportunities, charts',
      () {
        final agents = fixtureAgents.map(Agent.fromJson);
        final symbols = followedSymbols(
          accountId: 'acct-1',
          positions: [
            const MarketPosition({'symbol': 'EURUSD'}),
            const MarketPosition({'symbol': 'EURUSD'}),
          ],
          agents: agents,
          watches: watchesFixture.map(MarketWatch.new).toList(),
          opportunities: opportunitiesFixture.map(Opportunity.new).toList(),
          charts: [
            const ChartRef(
              id: 'c',
              accountId: 'acct-1',
              symbol: 'US30',
              timeframe: '1h',
            ),
            const ChartRef(
              id: 'd',
              accountId: 'other',
              symbol: 'BTCUSD',
              timeframe: '1h',
            ),
          ],
        );
        expect(symbols, ['EURUSD', 'XAUUSD', 'US30']);
        expect(
          followedSymbols(
            accountId: 'acct-1',
            positions: [
              for (var i = 0; i < 20; i++) MarketPosition({'symbol': 'S$i'}),
            ],
          ),
          hasLength(12),
        );
      },
    );

    test('close change, spread, default account, money', () {
      expect(closeChange(const []), isNull);
      final change = closeChange(candlesFrom(dailyFor('XAUUSD')));
      expect(change, closeTo(0.6496, 0.001));
      expect(MarketQuote.fromJson(quoteFor('XAUUSD')).spread, '0.32');
      expect(MarketQuote.fromJson(quoteFor('EURUSD')).spread, '0.00006');
      final connections = connectionsFixture
          .map(MarketConnection.fromJson)
          .toList();
      expect(defaultAccount(connections, const []), 'acct-1');
      expect(
        defaultAccount(connections, [
          Agent.fromJson({'id': 'x', 'trading_account_id': 'acct-2'}),
        ]),
        'acct-2',
      );
      expect(defaultAccount(const [], const []), isNull);
      expect(money(10248.6), '10,248.60');
      expect(signedMoney(-3), '-3.00');
      expect(signedMoney(212.4), '+212.40');
      expect(signedPercent(0.6496), '+0.65%');
    });

    test('watch states', () {
      final w = watchesFixture.map(MarketWatch.new).toList();
      expect(w[0].paused, isFalse);
      expect(w[0].ended, isFalse);
      expect(w[1].paused, isTrue);
      expect(w[2].cancelled, isTrue);
      expect(w[2].ended, isTrue);
      expect(w[1].summary['indicator'], 'rsi');
      expect(w[0].summary['indicator'], isNull);
    });

    test('changes map to the data they invalidate', () {
      expect(marketPartsOf('chart_scene'), isEmpty);
      expect(marketPartsOf('charts'), {MarketPart.charts});
      expect(marketPartsOf('routines'), {MarketPart.watches});
      expect(marketPartsOf('market_opportunities'), {MarketPart.opportunities});
      expect(marketPartsOf('market_account'), {MarketPart.account});
      expect(marketPartsOf('market_connections'), {
        MarketPart.connections,
        MarketPart.account,
      });
      expect(marketPartsOf('market_quotes'), {MarketPart.quotes});
      expect(marketPartsOf('ready'), MarketPart.values.toSet());
    });

    test('quotes never go back in time', () {
      MarketQuote q(String at) =>
          MarketQuote.fromJson({...quoteFor('XAUUSD'), 'observed_at': at});
      final shown = q('2026-11-27T10:00:00Z');
      expect(q('2026-11-27T10:00:01Z').supersedes(shown), isTrue);
      expect(q('2026-11-27T10:00:00Z').supersedes(shown), isFalse);
      expect(q('2026-11-27T10:00:00Z').supersedes(shown, orSame: true), isTrue);
      expect(
        q('2026-11-27T09:59:00Z').supersedes(shown, orSame: true),
        isFalse,
      );
      expect(shown.supersedes(null), isTrue);
    });

    test('a watch past its expiry is over; one with an expiry extends', () {
      Json at(String? expires, [String lifecycle = 'pending']) => {
        ...watchesFixture[0],
        'payload': {
          ...(watchesFixture[0]['payload']! as Map),
          'expires_at': expires,
        },
        'state': {'lifecycle': lifecycle},
      };
      expect(MarketWatch(at('2020-01-01T00:00:00Z')).ended, isTrue);
      expect(MarketWatch(at('2099-01-01T00:00:00Z')).ended, isFalse);
      expect(MarketWatch(at('2099-01-01T00:00:00Z')).extendable, isTrue);
      expect(MarketWatch(at(null)).extendable, isFalse);
      expect(MarketWatch(at(null, 'expired')).ended, isTrue);
    });

    test('each watch source sends its own fields', () {
      Json payload(String kind, String condition) => watchPayload(
        kind: kind,
        accountId: 'acct-1',
        symbol: 'XAUUSD',
        condition: condition,
        level: '30',
        prompt: 'p',
        indicator: 'macd',
        period: 26,
        timeframe: '4h',
        metric: kind == 'position' ? 'volume' : 'margin',
        positionId: 'p-1',
        integrationId: 'feed-1',
      );
      final base = {'account_id': 'acct-1', 'symbol': 'XAUUSD', 'prompt': 'p'};
      expect(payload('indicator', 'below'), {
        'kind': 'indicator',
        ...base,
        'condition': 'below',
        'level': '30',
        'indicator': 'macd',
        'period': 26,
        'timeframe': '4h',
      });
      expect(payload('account', 'changed'), {
        'kind': 'account',
        ...base,
        'condition': 'changed',
        'metric': 'margin',
      });
      expect(payload('position', 'closed'), {
        'kind': 'position',
        ...base,
        'condition': 'closed',
        'metric': 'volume',
        'position_id': 'p-1',
      });
      expect(payload('calendar', 'due'), {
        'kind': 'calendar',
        ...base,
        'condition': 'due',
        'integration_id': 'feed-1',
      });
      expect(watchConditionsFor('calendar'), ['due']);
      expect(watchConditionsFor('position').take(3), [
        'changed',
        'closed',
        'opened',
      ]);
      expect(defaultWatchCondition('account'), 'changed');
    });

    test('account snapshot sums open profit', () {
      final s = AccountSnapshot.fromJson(accountFixture);
      expect(s.openProfit, closeTo(248.6, 1e-9));
      expect(s.positions.first.isSell, isFalse);
      expect(s.orders.single.side, 'buy_limit');
    });
  });

  /// Turns the desk from its link under the account card, as the owner does.
  Future<void> openDesk(WidgetTester tester, String link) =>
      tapAndSettle(tester, find.text(link).first);

  testWidgets('shows the account, followed markets and positions', (
    tester,
  ) async {
    scriptMarket();
    await pumpWpf(tester, const MarketScreen(), locale: 'en');
    expect(find.textContaining('Lonora Sim'), findsWidgets);
    expect(find.text('10,248.60 USD'), findsOneWidget);
    // The account card names the account and its equity to a screen reader.
    expect(
      find.descendant(
        of: find.byType(MarketHeroCard),
        matching: find.bySemanticsLabel(RegExp('Lonora Sim.*10,248.60 USD')),
      ),
      findsOneWidget,
    );
    expect(find.text('XAUUSD'), findsWidgets);
    expect(find.text('2401.74'), findsOneWidget);
    expect(find.text('+0.65%'), findsOneWidget);
    expect(find.text('Simulation · imported snapshot'), findsOneWidget);
    await scrollTo(tester, find.text('Positions'));
    expect(find.textContaining('Open price'), findsWidgets);
    final reviewNote = find.text(
      'Every order from here is your own and is sent only after you review and confirm it.',
    );
    await scrollTo(tester, reviewNote);
    expect(reviewNote, findsOneWidget);
    // Nothing on this screen reaches the order executor by itself.
    expect(fakeApi.calls.where((c) => c.path.contains('execute')), isEmpty);
    expect(fakeApi.calls.where((c) => c.method != 'GET'), isEmpty);
    await unmount(tester);
  });

  testWidgets('cancelling a watch asks first, then uses the control brake', (
    tester,
  ) async {
    scriptMarket();
    fakeApi.on('DELETE /routines/w-1', (_, _) => {'deleted': true});
    await pumpWpf(tester, const MarketScreen(), locale: 'en');
    await openDesk(tester, 'Watches');
    final watch = find.textContaining('crosses above');
    await scrollTo(tester, watch);
    await tapAndSettle(tester, watch);
    await tapAndSettle(tester, find.text('Cancel watch'));
    expect(find.text('Cancel this watch?'), findsOneWidget);
    await tapAndSettle(tester, find.text('Keep'));
    expect(fakeApi.callsTo('DELETE', '/routines/w-1'), isEmpty);

    await tapAndSettle(tester, watch);
    await tapAndSettle(tester, find.text('Cancel watch'));
    await tapAndSettle(tester, find.text('Cancel watch').last);
    expect(fakeApi.callsTo('DELETE', '/routines/w-1'), hasLength(1));
    expect(find.textContaining('crosses above'), findsNothing);
    await settleToasts(tester);
    await unmount(tester);
  });

  List<String> reads() => [
    for (final c in fakeApi.calls) '${c.method} ${c.path}',
  ];

  /// Delivers the events, then lets the 800 ms debounce run out.
  Future<void> settleEvents(WidgetTester tester) async {
    await tester.pump();
    await tester.pump(const Duration(seconds: 1));
    await tester.pumpAndSettle();
  }

  testWidgets('events re-read only their part, never the calendar', (
    tester,
  ) async {
    scriptMarket();
    await pumpWpf(tester, const MarketScreen(), locale: 'en');
    fakeApi.calls.clear();
    // A live chart updates its scene all the time: the Market tab reads nothing for it.
    for (var i = 0; i < 5; i++) {
      fakeRealtime.change('chart_scene');
      await tester.pump(const Duration(milliseconds: 300));
    }
    await settleEvents(tester);
    expect(reads(), isEmpty);
    fakeRealtime.change('routines');
    await settleEvents(tester);
    expect(reads(), ['GET /routines']);
    fakeApi.calls.clear();
    fakeRealtime.change('market_account');
    await settleEvents(tester);
    expect(reads().toSet(), {
      'GET /trading/accounts/acct-1',
      'GET /trading/journal',
    });
    fakeApi.calls.clear();
    // A new chart on a market not followed yet: its list, then that market's quote and day.
    fakeApi.on(
      'GET /charts',
      (_, _) => [
        ...chartsFixture,
        {
          'id': 'c-9',
          'payload': {
            'account_id': 'acct-1',
            'symbol': 'US30',
            'timeframe': '1h',
          },
        },
      ],
    );
    fakeRealtime.change('charts');
    await settleEvents(tester);
    expect(reads().toSet(), {
      'GET /charts',
      'GET /market/quote',
      'GET /market/candles',
    });
    expect(
      [
        for (final c in fakeApi.callsTo('GET', '/market/quote'))
          c.query?['symbol'],
      ],
      ['US30'],
    );
    await unmount(tester);
  });

  testWidgets('hidden, it reads nothing and catches up when shown', (
    tester,
  ) async {
    scriptMarket();
    final shown = ValueNotifier(true);
    await pumpWpf(
      tester,
      ValueListenableBuilder<bool>(
        valueListenable: shown,
        builder: (_, on, _) =>
            TickerMode(enabled: on, child: const MarketScreen()),
      ),
      locale: 'en',
    );
    fakeApi.calls.clear();
    shown.value = false;
    await tester.pump();
    fakeRealtime
      ..change('routines')
      ..change('market_opportunities');
    await tester.pump(const Duration(seconds: 2));
    await tester.pump(const Duration(seconds: 15));
    expect(reads(), isEmpty);
    shown.value = true;
    await settleEvents(tester);
    expect(reads().toSet(), {'GET /routines', 'GET /trading/opportunities'});
    await unmount(tester);
  });

  testWidgets('quotes wait for a signal and reconnect reads the live parts', (
    tester,
  ) async {
    scriptMarket();
    await pumpWpf(tester, const MarketScreen(), locale: 'en');
    fakeApi.calls.clear();
    await tester.pump(const Duration(seconds: 15));
    expect(reads(), isEmpty);
    fakeRealtime.change('market_quotes');
    await settleEvents(tester);
    expect(reads().toSet(), {'GET /market/quote'});
    expect(fakeApi.callsTo('GET', '/market/quote'), hasLength(2));
    fakeApi.calls.clear();
    // The notification shade only makes the app inactive: nothing was missed.
    final binding = tester.binding;
    binding
      ..handleAppLifecycleStateChanged(AppLifecycleState.inactive)
      ..handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await settleEvents(tester);
    expect(reads(), isEmpty);
    binding
      ..handleAppLifecycleStateChanged(AppLifecycleState.inactive)
      ..handleAppLifecycleStateChanged(AppLifecycleState.hidden)
      ..handleAppLifecycleStateChanged(AppLifecycleState.paused)
      ..handleAppLifecycleStateChanged(AppLifecycleState.hidden)
      ..handleAppLifecycleStateChanged(AppLifecycleState.inactive)
      ..handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await settleEvents(tester);
    expect(reads(), isEmpty);
    fakeRealtime.change('ready');
    await settleEvents(tester);
    expect(reads().toSet(), {
      'GET /trading/connections',
      'GET /routines',
      'GET /trading/opportunities',
      'GET /charts',
      'GET /trading/accounts/acct-1',
      'GET /trading/journal',
      'GET /market/quote',
    });
    await unmount(tester);
  });

  testWidgets(
    'a quote signal reads data without showing an older observation',
    (tester) async {
      scriptMarket();
      await pumpWpf(tester, const MarketScreen(), locale: 'en');
      void quote(String bid, String at) =>
          fakeApi.on('GET /market/quote', (_, q) {
            final symbol = '${q?['symbol']}';
            return {
              ...quoteFor(symbol),
              if (symbol == 'XAUUSD') ...{'bid': bid, 'observed_at': at},
            };
          });
      quote('2410.00', '2026-11-27T09:59:45Z');
      fakeRealtime.change('market_quotes');
      await settleEvents(tester);
      expect(find.text('2410.00'), findsOneWidget);
      quote('2300.00', '2026-11-27T09:00:00Z');
      fakeRealtime.change('market_quotes');
      await settleEvents(tester);
      expect(find.text('2300.00'), findsNothing);
      expect(find.text('2410.00'), findsOneWidget);
      await unmount(tester);
    },
  );

  testWidgets('an expiring watch can extend and an expired watch is hidden', (
    tester,
  ) async {
    scriptMarket();
    final live = marketRoutine(watchesFixture[0]);
    fakeApi
      ..on(
        'GET /routines',
        (_, _) => [
          {...live, 'ends_at': '2099-01-01T00:00:00Z'},
          {
            ...marketRoutine(watchesFixture[1]),
            'ends_at': '2020-01-01T00:00:00Z',
          },
        ],
      )
      ..on(
        'PUT /routines/w-1',
        (_, _) => {...live, 'ends_at': '2099-01-01T02:00:00Z'},
      );
    await pumpWpf(tester, const MarketScreen(), locale: 'en');
    await openDesk(tester, 'Watches');
    final watch = find.textContaining('crosses above');
    await scrollTo(tester, watch);
    expect(find.textContaining('RSI'), findsNothing);
    await tapAndSettle(tester, watch);
    await tapAndSettle(tester, find.text('Extend two hours'));
    expect(fakeApi.callsTo('PUT', '/routines/w-1').single.body, {
      'market_watch': {'ends_at': '2099-01-01T02:00:00.000Z'},
    });
    expect(find.text('Extended by two hours'), findsOneWidget);
    await settleToasts(tester);
    await unmount(tester);
  });

  testWidgets('pausing a watch posts pause', (tester) async {
    scriptMarket();
    fakeApi.on(
      'PUT /routines/w-1',
      (_, _) => {...marketRoutine(watchesFixture[0]), 'active': false},
    );
    await pumpWpf(tester, const MarketScreen(), locale: 'en');
    await openDesk(tester, 'Watches');
    final watch = find.textContaining('crosses above');
    await scrollTo(tester, watch);
    await tapAndSettle(tester, watch);
    await tapAndSettle(tester, find.text('Pause'));
    expect(fakeApi.callsTo('PUT', '/routines/w-1').single.body, {
      'market_watch': {'enabled': false},
    });
    await unmount(tester);
  });

  testWidgets('symbol search opens the market sheet and its chart', (
    tester,
  ) async {
    scriptMarket();
    await pumpWpf(tester, const MarketScreen(), locale: 'en');
    await tapAndSettle(tester, find.text('Search broker symbols'));
    expect(find.text('USDJPY'), findsOneWidget);
    await tester.enterText(find.byType(TextField), 'gold vs');
    await tester.pumpAndSettle();
    expect(find.text('USDJPY'), findsNothing);
    await tapAndSettle(tester, find.text('XAUUSD').last);
    expect(find.text('Gold vs US Dollar'), findsOneWidget);
    expect(find.text('Spread'), findsOneWidget);
    expect(find.text('0.32'), findsOneWidget);
    expect(find.textContaining('Gold desk'), findsOneWidget);
    await tester.scrollUntilVisible(
      find.text('Open chart'),
      200,
      scrollable: find.byType(Scrollable).last,
    );
    await tapAndSettle(tester, find.text('Open chart'));
    expect(shownRoute(tester), '/charts?chart=c-1');
    await unmount(tester);
  });

  void echoWatch() => fakeApi.on(
    'POST /routines/a-gold',
    (body, _) => {
      'id': 'w-new',
      'agent_id': 'a-gold',
      'prompt': (body! as Map)['prompt'],
      'active': true,
      'watch': {'kind': 'market', 'market': (body as Map)['market']},
      'watch_state': {'lifecycle': 'pending'},
    },
  );

  testWidgets('creates a price watch from a market sheet', (tester) async {
    scriptMarket();
    echoWatch();
    await pumpWpf(tester, const MarketScreen(), locale: 'en');
    await tapAndSettle(tester, find.text('XAUUSD').first);
    final create = find.text('Create watch');
    await tester.scrollUntilVisible(
      create,
      200,
      scrollable: find.byType(Scrollable).last,
    );
    await tapAndSettle(tester, create);
    expect(find.text('Gold desk'), findsOneWidget);
    await tapAndSettle(tester, find.text('Below'));
    await tester.enterText(find.byType(TextField).first, '2350');
    await tester.enterText(find.byType(TextField).last, 'Review the stop');
    await tester.pumpAndSettle();
    await tapAndSettle(tester, find.text('Create watch').last);
    expect(fakeApi.callsTo('POST', '/routines/a-gold').single.body, {
      'market': {
        'kind': 'price',
        'account_id': 'acct-1',
        'symbol': 'XAUUSD',
        'condition': 'below',
        'level': '2350',
      },
      'prompt': 'Review the stop',
    });
    expect(find.text('Watch created'), findsOneWidget);
    await settleToasts(tester);
    await openDesk(tester, 'Watches');
    await scrollTo(tester, find.textContaining('2350'));
    await unmount(tester);
  });

  Finder inSheet<T>(Finder f) =>
      find.descendant(of: find.byType(T), matching: f);

  Future<void> openCreateWatch(WidgetTester tester) async {
    await tapAndSettle(tester, find.text('XAUUSD').first);
    final create = find.text('Create watch');
    await tester.scrollUntilVisible(
      create,
      200,
      scrollable: find.byType(Scrollable).last,
    );
    await tapAndSettle(tester, create);
  }

  Future<void> sheetTap(WidgetTester tester, Finder f) async {
    await tester.scrollUntilVisible(
      f,
      120,
      scrollable: inSheet<CreateWatchSheet>(find.byType(Scrollable)).first,
    );
    await tapAndSettle(tester, f);
  }

  testWidgets('creates an indicator watch', (tester) async {
    scriptMarket();
    echoWatch();
    await pumpWpf(tester, const MarketScreen(), locale: 'en');
    await openCreateWatch(tester);
    await sheetTap(tester, inSheet<CreateWatchSheet>(find.text('Indicator')));
    await sheetTap(tester, find.text('MACD'));
    await sheetTap(tester, find.text('4h'));
    expect(
      tester
          .widget<LnChoiceChip>(find.widgetWithText(LnChoiceChip, '4h'))
          .selected,
      isTrue,
    );
    final fields = inSheet<CreateWatchSheet>(find.byType(TextField));
    // Period, level, task.
    expect(fields, findsNWidgets(3));
    await tester.enterText(fields.at(0), '26');
    await tester.enterText(fields.at(1), '-0.5');
    await tester.enterText(fields.at(2), 'Momentum turned');
    await tester.pumpAndSettle();
    await tapAndSettle(tester, find.text('Create watch').last);
    expect(fakeApi.callsTo('POST', '/routines/a-gold').single.body, {
      'market': {
        'kind': 'indicator',
        'account_id': 'acct-1',
        'symbol': 'XAUUSD',
        'condition': 'cross_above',
        'level': '-0.5',
        'indicator': 'macd',
        'period': 26,
        'timeframe': '4h',
      },
      'prompt': 'Momentum turned',
    });
    await settleToasts(tester);
    await unmount(tester);
  });

  testWidgets('a calendar watch needs a feed and is due, with no level', (
    tester,
  ) async {
    scriptMarket();
    echoWatch();
    fakeApi.on(
      'GET /integrations',
      (_, _) => [
        {
          'id': 'feed-1',
          'payload': {'type': 'economic_calendar', 'name': 'ForexFactory'},
        },
        {
          'id': 'mcp-1',
          'payload': {'type': 'mcp', 'name': 'Other'},
        },
      ],
    );
    await pumpWpf(tester, const MarketScreen(), locale: 'en');
    await openCreateWatch(tester);
    await sheetTap(
      tester,
      inSheet<CreateWatchSheet>(find.text('Economic calendar')),
    );
    expect(fakeApi.callsTo('GET', '/integrations'), hasLength(1));
    expect(find.text('Other'), findsNothing);
    expect(find.text('Event is due'), findsOneWidget);
    expect(find.text('Crosses above'), findsNothing);
    // The only feed is chosen; no level is asked.
    final fields = inSheet<CreateWatchSheet>(find.byType(TextField));
    expect(fields, findsOneWidget);
    await tester.enterText(fields, 'Prepare for the release');
    await tester.pumpAndSettle();
    await tapAndSettle(tester, find.text('Create watch').last);
    expect(
      (fakeApi.callsTo('POST', '/routines/a-gold').single.body!
          as Map)['market'],
      {
        'kind': 'calendar',
        'account_id': 'acct-1',
        'symbol': 'XAUUSD',
        'condition': 'due',
        'integration_id': 'feed-1',
      },
    );
    await settleToasts(tester);
    await unmount(tester);
  });

  testWidgets('a position watch offers the open positions of the market', (
    tester,
  ) async {
    scriptMarket();
    echoWatch();
    await pumpWpf(tester, const MarketScreen(), locale: 'en');
    await openCreateWatch(tester);
    await sheetTap(tester, inSheet<CreateWatchSheet>(find.text('Position')));
    // The volume is isolated left to right inside the label.
    await sheetTap(
      tester,
      inSheet<CreateWatchSheet>(find.textContaining(RegExp(r'^Buy .*0\.10'))),
    );
    expect(find.text('Closes'), findsOneWidget);
    await sheetTap(tester, inSheet<CreateWatchSheet>(find.text('Profit')));
    final fields = inSheet<CreateWatchSheet>(find.byType(TextField));
    await tester.enterText(fields.last, 'Review the trade');
    await tester.pumpAndSettle();
    await tapAndSettle(tester, find.text('Create watch').last);
    expect(
      (fakeApi.callsTo('POST', '/routines/a-gold').single.body!
          as Map)['market'],
      {
        'kind': 'position',
        'account_id': 'acct-1',
        'symbol': 'XAUUSD',
        'condition': 'closed',
        'metric': 'profit',
        'position_id': 'p-1',
      },
    );
    await settleToasts(tester);
    await unmount(tester);
  });

  testWidgets('a market without a chart creates one and opens it', (
    tester,
  ) async {
    scriptMarket();
    fakeApi.on(
      'POST /charts',
      (body, _) => {
        'id': 'c-new',
        'payload': (body! as Map)['payload'],
        'version': 1,
      },
    );
    await pumpWpf(tester, const MarketScreen(), locale: 'en');
    await tapAndSettle(tester, find.text('EURUSD').first);
    final create = find.text('Create chart');
    await tester.scrollUntilVisible(
      create,
      200,
      scrollable: find.byType(Scrollable).last,
    );
    await tapAndSettle(tester, create);
    expect(fakeApi.callsTo('POST', '/charts').single.body, {
      'payload': {
        'account_id': 'acct-1',
        'symbol': 'EURUSD',
        'timeframe': '1h',
        'indicators': [],
        'annotations': [],
      },
      'agent_id': null,
      'thread_id': null,
    });
    expect(shownRoute(tester), '/charts?chart=c-new');
    await unmount(tester);
  });

  testWidgets('the market sheet keeps its quote fresh', (tester) async {
    scriptMarket();
    await pumpWpf(tester, const MarketScreen(), locale: 'en');
    await tapAndSettle(tester, find.text('XAUUSD').first);
    final sheet = find.byType(SymbolSheet);
    expect(
      find.descendant(of: sheet, matching: find.text('2401.74')),
      findsWidgets,
    );
    fakeApi.on(
      'GET /market/quote',
      (_, q) => {
        ...quoteFor('${q?['symbol']}'),
        'bid': '2403.10',
        'observed_at': '2026-11-27T10:00:05Z',
      },
    );
    await tester.pump(const Duration(seconds: 5));
    fakeRealtime.change('market_quotes');
    await tester.pumpAndSettle();
    expect(
      find.descendant(of: sheet, matching: find.text('2403.10')),
      findsWidgets,
    );
    fakeApi.on(
      'GET /market/quote',
      (_, q) => {
        ...quoteFor('${q?['symbol']}'),
        'bid': '2404.20',
        'observed_at': '2026-11-27T10:00:09Z',
      },
    );
    fakeRealtime.change('market_quotes');
    await tester.pumpAndSettle();
    expect(
      find.descendant(of: sheet, matching: find.text('2404.20')),
      findsWidgets,
    );
    await unmount(tester);
  });

  testWidgets('every account is listed and numbered; a disabled one waits', (
    tester,
  ) async {
    scriptMarket();
    fakeApi.on(
      'GET /trading/connections',
      (_, _) => [
        {
          'id': 'acct-0',
          'version': 1,
          'payload': {'provider': 'metaapi', 'enabled': false},
          'state': {},
        },
        ...connectionsFixture,
      ],
    );
    await pumpWpf(tester, const MarketScreen(), locale: 'en');
    await tapAndSettle(
      tester,
      find.bySemanticsLabel(RegExp('^Change account')),
    );
    expect(find.text('Unverified broker account · 1'), findsOneWidget);
    // The Web and Expo number over every connection: the second metaapi one is «3».
    expect(find.text('Unverified broker account · 3'), findsOneWidget);
    expect(find.text('Disabled'), findsOneWidget);
    await tapAndSettle(tester, find.text('Unverified broker account · 1'));
    expect(fakeApi.callsTo('GET', '/trading/accounts/acct-0'), isEmpty);
    await unmount(tester);
  });

  testWidgets('the symbol search is a 48 dp target', (tester) async {
    scriptMarket();
    await pumpWpf(tester, const MarketScreen(), locale: 'en');
    expect(
      tester.getSize(find.bySemanticsLabel('Search broker symbols')).height,
      48,
    );
    await unmount(tester);
  });

  testWidgets('without a broker account it offers to link one', (tester) async {
    scriptMarket(noAccounts: true);
    await pumpWpf(tester, const MarketScreen(), locale: 'en');
    expect(
      find.text('Link a trading account from Settings first.'),
      findsOneWidget,
    );
    expect(fakeApi.callsTo('GET', '/trading/accounts/acct-1'), isEmpty);
    await tapAndSettle(
      tester,
      find.text('Link a trading account from Settings first.'),
    );
    expect(shownRoute(tester), '/settings/integrations');
    await unmount(tester);
  });

  testWidgets('offline first load shows the retry state', (tester) async {
    for (final r in [
      '/trading/connections',
      '/routines',
      '/market/calendar',
      '/trading/opportunities',
      '/charts',
    ]) {
      fakeApi.on('GET $r', (_, _) => throw ApiError.network());
    }
    await pumpWpf(tester, const MarketScreen(), locale: 'en');
    expect(find.text('Retry'), findsOneWidget);
    scriptMarket();
    await tapAndSettle(tester, find.text('Retry'));
    expect(find.text('10,248.60 USD'), findsOneWidget);
    await unmount(tester);
  });

  testWidgets('event and order times read in Arabic-Indic digits in Arabic; '
      'prices stay Latin', (tester) async {
    scriptMarket();
    await pumpWpf(tester, const MarketScreen(), locale: 'ar');
    await openDesk(tester, 'التقويم الاقتصادي');
    await scrollTo(tester, find.text('ECB Press Conference'));
    final time = RegExp('^[٠-٩]+/[٠-٩]+ [٠-٩]{2}:[٠-٩]{2}\$');
    expect(find.textContaining(time), findsWidgets);
    await scrollTo(tester, find.text('سجل الأوامر'), delta: 300);
    final order = RegExp('[٠-٩]+/[٠-٩]+ [٠-٩]{2}:[٠-٩]{2}');
    expect(find.textContaining(order), findsWidgets);
    expect(
      find.textContaining(RegExp('[0-9]+/[0-9]+ [0-9]{2}:[0-9]{2}')),
      findsNothing,
    );
    // The order's volume is a count: Latin.
    expect(find.textContaining('0.10'), findsWidgets);
    await unmount(tester);
  });

  testWidgets('text scale 1.3 does not overflow', (tester) async {
    scriptMarket();
    await pumpWpf(tester, const MarketScreen(), locale: 'ar', textScale: 1.3);
    expect(tester.takeException(), isNull);
    await scrollTo(tester, find.text('سجل الأوامر'), delta: 300);
    expect(tester.takeException(), isNull);
    await unmount(tester);
  });

  for (final v in goldenVariants) {
    testWidgets('golden ${v.name}', (tester) async {
      scriptMarket();
      await withRealShadows(() async {
        await pumpWpf(
          tester,
          const TabFrame(child: MarketScreen()),
          brightness: v.brightness,
          locale: v.locale,
        );
        await expectLater(
          find.byType(MaterialApp),
          matchesGoldenFile('goldens/market_${v.name}.png'),
        );
        await tester.drag(find.byType(Scrollable).first, const Offset(0, -700));
        await tester.pumpAndSettle();
        await expectLater(
          find.byType(MaterialApp),
          matchesGoldenFile('goldens/market_${v.name}_scrolled.png'),
        );
      });
      await unmount(tester);
    });
  }

  testWidgets('golden symbol sheet', (tester) async {
    scriptMarket();
    await withRealShadows(() async {
      await pumpWpf(tester, const MarketScreen(), locale: 'ar');
      await tapAndSettle(tester, find.text('XAUUSD').first);
      await expectLater(
        find.byType(MaterialApp),
        matchesGoldenFile('goldens/market_symbol_sheet_ar.png'),
      );
    });
    await unmount(tester);
  });

  testWidgets('golden skeleton', (tester) async {
    scriptMarket();
    // The first read never answers: the tab stays on its skeleton.
    final never = Completer<Object?>();
    fakeApi.on('GET /trading/connections', (_, _) => never.future);
    await pumpWpf(
      tester,
      const TabFrame(child: MarketScreen()),
      locale: 'ar',
      settle: false,
    );
    expect(find.byType(ExploreSkeleton), findsOneWidget);
    expect(find.bySemanticsLabel('جارٍ التحميل'), findsOneWidget);
    await expectLater(
      find.byType(MaterialApp),
      matchesGoldenFile('goldens/market_skeleton_ar.png'),
    );
    await unmount(tester);
  });

  testWidgets('golden empty', (tester) async {
    scriptMarket(noAccounts: true);
    fakeApi
      ..on('GET /routines', (_, _) => [])
      ..on('GET /market/calendar', (_, _) => [])
      ..on('GET /trading/opportunities', (_, _) => []);
    await pumpWpf(
      tester,
      const TabFrame(child: MarketScreen()),
      locale: 'ar',
      brightness: Brightness.dark,
    );
    await expectLater(
      find.byType(MaterialApp),
      matchesGoldenFile('goldens/market_empty_dark_ar.png'),
    );
    await unmount(tester);
  });
  group('integration 3', () {
    // WCAG contrast of [fg] over [bg] (both opaque).
    double contrast(Color fg, Color bg) {
      final a = fg.computeLuminance(), b = bg.computeLuminance();
      return (math.max(a, b) + 0.05) / (math.min(a, b) + 0.05);
    }

    for (final dark in [false, true]) {
      testWidgets('ma:C0 the account card reads in solid white, its pill on a darker fill '
          '(${dark ? 'dark' : 'light'})', (tester) async {
        scriptMarket();
        await pumpWpf(
          tester,
          const MarketScreen(),
          locale: 'en',
          brightness: dark ? Brightness.dark : Brightness.light,
        );
        final brand = (dark ? LnPalette.dark : LnPalette.light).brand;
        final line = tester.widget<Text>(find.textContaining('Balance'));
        expect(line.style!.color, LnPalette.inkWhite);
        final pill = tester.widget<Container>(
          find
              .ancestor(
                of: find.text('Simulation'),
                matching: find.byType(Container),
              )
              .first,
        );
        final fill = Color.alphaBlend(
          (pill.decoration! as BoxDecoration).color!,
          brand,
        );
        expect(contrast(LnPalette.inkWhite, fill), greaterThan(4.5));
        await unmount(tester);
      });
    }

    testWidgets('ma:C3 the quote source is named, under one label', (
      tester,
    ) async {
      scriptMarket();
      await pumpWpf(tester, const MarketScreen(), locale: 'en');
      await tapAndSettle(tester, find.text('XAUUSD').first);
      await scrollTo(tester, find.text('Source'));
      expect(find.text('Simulation'), findsWidgets);
      expect(find.text('simulation'), findsNothing);
      await unmount(tester);
    });

    testWidgets(
      'ma:C6 an English event name sits beside its currency in Arabic',
      (tester) async {
        scriptMarket();
        await pumpWpf(tester, const MarketScreen(), locale: 'ar');
        await openDesk(tester, 'التقويم الاقتصادي');
        await scrollTo(tester, find.text('ECB Press Conference'));
        for (final (name, currency) in [
          ('Non-Farm Payrolls', 'USD'),
          ('ECB Press Conference', 'EUR'),
        ]) {
          final row = find
              .ancestor(of: find.text(name), matching: find.byType(Row))
              .first;
          final para = tester.renderObject<RenderParagraph>(find.text(name));
          final boxes = para.getBoxesForSelection(
            TextSelection(baseOffset: 0, extentOffset: name.length),
          );
          final inkRight = para
              .localToGlobal(
                Offset(boxes.map((b) => b.right).reduce(math.max), 0),
              )
              .dx;
          final code = tester.getRect(
            find.descendant(of: row, matching: find.text(currency)),
          );
          // The 6 to 8 dp gap after the currency (the row is right to left).
          expect(
            inkRight,
            inInclusiveRange(code.left - 9, code.left - 5),
            reason: name,
          );
        }
        await unmount(tester);
      },
    );

    testWidgets('ma:C11 an empty desk page says so', (tester) async {
      scriptMarket();
      fakeApi
        ..on('GET /routines', (_, _) => [])
        ..on('GET /market/calendar', (_, _) => []);
      await pumpWpf(tester, const MarketScreen(), locale: 'ar');
      await openDesk(tester, 'المراقبات');
      expect(find.text('لا شيء بعد.'), findsOneWidget);
      await openDesk(tester, 'التقويم الاقتصادي');
      expect(
        find.text('أضف مصدرًا للتقويم الاقتصادي في التكاملات لتحميل الأحداث.'),
        findsOneWidget,
      );
      await unmount(tester);
    });

    testWidgets('ma:C13 the account chip keeps its label to one line', (
      tester,
    ) async {
      scriptMarket();
      // Laid out narrower than the window: the label gives way, nothing overflows.
      await pumpWpf(
        tester,
        const Padding(
          padding: EdgeInsets.symmetric(horizontal: 60),
          child: MarketScreen(),
        ),
        locale: 'en',
      );
      final label = find.descendant(
        of: find.byType(MarketAccountChip),
        matching: find.textContaining('Lonora Sim'),
      );
      expect(tester.widget<Text>(label).maxLines, 1);
      expect(tester.takeException(), isNull);
      await unmount(tester);
    });

    testWidgets('Q7 a rise reads in the text-safe green', (tester) async {
      scriptMarket();
      await pumpWpf(tester, const MarketScreen(), locale: 'en');
      expect(
        tester.widget<Text>(find.text('+0.65%')).style!.color,
        LnPalette.light.positiveText,
      );
      await unmount(tester);
    });
  });
}
