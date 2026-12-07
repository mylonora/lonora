// The list's selection ends when another tab covers the Chats tab, through the app's own router
// and shell (list home): system Back from the Market tab's root returns to the list without it,
// Android is told Back is no longer the framework's, and the next Back leaves the app.
import 'package:async_redux/async_redux.dart';
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart' show AppLifecycleState;
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/app/router.dart';
import 'package:lonora/app/routes.dart';
import 'package:lonora/app/services.dart';
import 'package:lonora/design/design.dart';
import 'package:lonora/features/market/market_screen.dart';
import 'package:lonora/state/app_state.dart';

import 'harness.dart';

void main() {
  setUpAll(setUpFeatureHarness);
  setUp(() async {
    resetFakeApi();
    await devicePrefs.clear();
  });

  Future<void> settle(WidgetTester tester) async {
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 600));
  }

  testWidgets('a tab switch ends the selection; Back returns to the list and '
      'the next Back leaves the app', (tester) async {
    final left = <String>[];
    final handles = <bool>[];
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
      SystemChannels.platform,
      (call) async {
        if (call.method == 'SystemNavigator.pop') left.add(call.method);
        if (call.method == 'SystemNavigator.setFrameworkHandlesBack') {
          handles.add(call.arguments as bool);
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
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    fakeApi.handlers['GET /runs'] = (_, _) => <Object>[];
    setGoldenViewport(tester);
    final base = fixtureState(working: false);
    final store = Store<AppState>(
      initialState: base.copyWith(
        prefs: base.prefs.copyWith(homeMode: HomeMode.list),
      ),
    );
    final router = buildRouter(store);
    addTearDown(router.dispose);
    await tester.pumpWidget(
      featureApp(store: store, router: router, locale: 'en'),
    );
    await settle(tester);
    await tester.longPress(find.text('Gold desk'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Select'));
    await tester.pumpAndSettle();
    expect(find.bySemanticsLabel('Cancel the selection'), findsOneWidget);
    expect(handles.last, isTrue);

    tester.widget<FloatingTabBar>(find.byType(FloatingTabBar)).onSelect(2);
    await settle(tester);
    expect(find.byType(MarketScreen), findsOneWidget);
    await tester.binding.handlePopRoute();
    await settle(tester);
    expect(left, isEmpty);
    expect(router.routerDelegate.currentConfiguration.uri.path, Routes.chats);
    expect(find.byType(MarketScreen), findsNothing);
    expect(find.bySemanticsLabel('Cancel the selection'), findsNothing);
    expect(handles.last, isFalse);

    await tester.binding.handlePopRoute();
    await settle(tester);
    expect(left, ['SystemNavigator.pop']);
  });
}
