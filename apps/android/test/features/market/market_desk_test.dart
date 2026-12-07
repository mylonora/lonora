// The Market desk (lonora-tasks-ui §17): four pages in one card, turned by a tap or a drag; past
// its last page the drag goes on to the section swipe. And how far a price is from a quote.
import 'package:async_redux/async_redux.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/features/market/market_data.dart';
import 'package:lonora/features/market/market_desk.dart';
import 'package:lonora/l10n/l10n.dart';
import 'package:lonora/state/app_state.dart';

import '../../design/fonts.dart';
import '../rich/rich_harness.dart';

MarketDeskPage _page(String name, double height) => MarketDeskPage(
  label: name,
  child: SizedBox(
    height: height,
    child: Center(child: Text('$name body')),
  ),
);

void main() {
  late L10n l10n;
  setUpAll(() async {
    await loadAppFonts();
    l10n = await loadTestL10n();
  });

  Future<MarketDeskController> pump(
    WidgetTester tester, {
    VoidCallback? outer,
  }) async {
    final controller = MarketDeskController();
    addTearDown(controller.dispose);
    await tester.pumpWidget(
      richTestApp(
        l10n: l10n,
        store: Store<AppState>(initialState: signedInState()),
        locale: 'en',
        child: GestureDetector(
          onHorizontalDragEnd: (_) => outer?.call(),
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(16),
            // As on the Market screen: the desk sits in a scroll view and takes its own height.
            child: MarketDesk(
              controller: controller,
              pages: [
                _page('Orders', 100),
                _page('Opportunities', 140),
                _page('Watches', 180),
                _page('Calendar', 120),
              ],
            ),
          ),
        ),
      ),
    );
    await settle(tester);
    return controller;
  }

  bool shows(WidgetTester tester, String name) {
    final found = find.text('$name body');
    if (found.evaluate().isEmpty) return false; // its page is offstage
    final box = tester.getRect(find.byType(MarketDesk));
    final body = tester.getRect(found);
    return body.center.dx > box.left && body.center.dx < box.right;
  }

  testWidgets(
    'a tap on a name turns to its page and the card takes its height',
    (tester) async {
      await pump(tester);
      expect(shows(tester, 'Orders'), isTrue);
      final before = tester.getSize(find.byType(MarketDesk)).height;
      await tester.tap(find.text('Watches'));
      await tester.pumpAndSettle();
      expect(shows(tester, 'Watches'), isTrue);
      expect(shows(tester, 'Orders'), isFalse);
      expect(tester.getSize(find.byType(MarketDesk)).height - before, 80);
    },
  );

  testWidgets('a long drag moves on, a short one springs back', (tester) async {
    await pump(tester);
    final width = tester.getSize(find.byType(MarketDesk)).width;
    final at = tester.getCenter(find.text('Orders body'));
    await tester.timedDragFrom(
      at,
      Offset(-width * 0.2, 0),
      const Duration(milliseconds: 800),
    );
    await settle(tester);
    expect(shows(tester, 'Orders'), isTrue);
    await tester.timedDragFrom(
      at,
      Offset(-width * 0.4, 0),
      const Duration(milliseconds: 800),
    );
    await settle(tester);
    expect(shows(tester, 'Opportunities'), isTrue);
  });

  testWidgets('past the last page the drag goes to the section swipe', (
    tester,
  ) async {
    var outer = 0;
    final controller = await pump(tester, outer: () => outer++);
    controller.show(3);
    await settle(tester);
    expect(shows(tester, 'Calendar'), isTrue);
    await tester.drag(
      find.text('Calendar body'),
      const Offset(-200, 0),
      kind: PointerDeviceKind.touch,
    );
    await settle(tester);
    expect(shows(tester, 'Calendar'), isTrue);
    expect(outer, 1);
  });

  test('awayPercent: none without a price or quote; commas are read', () {
    const quote = MarketQuote(symbol: 'XAUUSD', bid: '1,999', ask: '2,001');
    expect(awayPercent(null, quote), isNull);
    expect(awayPercent('2,000', null), isNull);
    expect(awayPercent('1,990', quote), closeTo(0.5, 1e-9));
  });
}
