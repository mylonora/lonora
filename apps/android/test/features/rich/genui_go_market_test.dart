// A card's go:market button («السوق» in the parity fixture) through the app's own router and
// shell: it switches to the Market tab (account, quotes, positions, watches), not the chart
// list, with the tab bar on Market, and system Back then returns to Chats and its conversation
// instead of leaving the app. Both Chats homes: the conversation as the tab's root (last
// conversation) and pushed over the list. Back on another tab's root also returns to Chats; on
// the Chats tab's root it leaves the app.
import 'package:async_redux/async_redux.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:lonora/app/router.dart';
import 'package:lonora/app/routes.dart';
import 'package:lonora/app/services.dart';
import 'package:lonora/core/json.dart';
import 'package:lonora/design/design.dart';
import 'package:lonora/features/charts/charts_screen.dart';
import 'package:lonora/features/conversation/conversation_screen.dart';
import 'package:lonora/features/market/market_screen.dart';
import 'package:lonora/state/app_state.dart';

import '../chats/harness.dart';

const _thread = 't-lonora';

Json _card(String route) => {
  'v': 2,
  'kind': 'form',
  'title': 'حجم الصفقة',
  'sub': 'جرّب الأرقام',
  'icon': 'chart',
  'agent_id': 'a-lonora',
  'facts': <String, Object?>{},
  'state': <String, Object?>{},
  'calc': <String, Object?>{},
  'blocks': [
    {
      'type': 'Button',
      'label': 'افتح السوق',
      'action': {'do': 'go', 'route': route},
    },
  ],
  'why': 'زر يفتح الشاشة.',
  'fallback': 'السوق',
};

void _answerThread(String route) {
  fakeApi.handlers['GET /threads/$_thread'] = (_, _) => {
    'id': _thread,
    'agent_id': 'a-lonora',
    'title': '',
  };
  fakeApi.handlers['GET /threads/$_thread/messages'] = (_, _) => [
    {
      'id': 'm1',
      'thread_id': _thread,
      'seq': 1,
      'role': 'assistant',
      'agent_id': 'a-lonora',
      'content': 'حجم الصفقة',
      'rich_content': {
        'version': 1,
        'parts': [
          {'type': 'ui', 'document': _card(route)},
        ],
      },
      'created_at': DateTime(2026, 11, 27, 10).toUtc().toIso8601String(),
    },
  ];
  fakeApi.handlers['GET /runs'] = (_, _) => <Object>[];
  fakeApi.handlers['POST /threads/$_thread/read'] = (_, _) =>
      <String, Object?>{};
}

void main() {
  setUpAll(setUpFeatureHarness);
  setUp(() async {
    resetFakeApi();
    await devicePrefs.clear();
  });

  /// The app with its own router, on the conversation; returns the calls by which system
  /// Back asked Android to leave the app.
  Future<List<String>> pumpApp(WidgetTester tester, HomeMode mode) async {
    final left = <String>[];
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
      SystemChannels.platform,
      (call) async {
        if (call.method == 'SystemNavigator.pop') left.add(call.method);
        return null;
      },
    );
    addTearDown(
      () => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
        SystemChannels.platform,
        null,
      ),
    );
    setGoldenViewport(tester);
    final base = fixtureState(working: false);
    final store = Store<AppState>(
      initialState: base.copyWith(prefs: base.prefs.copyWith(homeMode: mode)),
    );
    final router = buildRouter(store);
    addTearDown(router.dispose);
    await tester.pumpWidget(featureApp(store: store, router: router));
    await tester.pump();
    router.go(Routes.thread(_thread));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 500));
    return left;
  }

  Future<void> settle(WidgetTester tester) async {
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 600));
  }

  for (final mode in HomeMode.values) {
    testWidgets('go market switches to the Market tab; Back comes back to the '
        'conversation (${mode.name} home)', (tester) async {
      _answerThread('market');
      final left = await pumpApp(tester, mode);
      expect(find.byType(ConversationScreen), findsOneWidget);
      await tester.tap(find.text('افتح السوق'));
      await settle(tester);
      expect(find.byType(MarketScreen), findsOneWidget);
      expect(find.byType(ChartsScreen), findsNothing);
      expect(
        tester
            .widget<FloatingTabBar>(find.byType(FloatingTabBar))
            .selectedIndex,
        1,
      );
      await tester.binding.handlePopRoute();
      await settle(tester);
      expect(left, isEmpty);
      expect(find.byType(MarketScreen), findsNothing);
      expect(
        tester
            .widget<ConversationScreen>(find.byType(ConversationScreen))
            .threadId,
        _thread,
      );
    });
  }

  testWidgets(
    'Back on another tab\'s root returns to Chats; on Chats it leaves '
    'the app',
    (tester) async {
      _answerThread('market');
      final left = await pumpApp(tester, HomeMode.list);
      final router = GoRouter.of(
        tester.element(find.byType(ConversationScreen)),
      );
      router.go(Routes.chats);
      await settle(tester);
      for (final tab in [Routes.me, Routes.market, Routes.attention]) {
        router.go(tab);
        await settle(tester);
        await tester.binding.handlePopRoute();
        await settle(tester);
        expect(left, isEmpty, reason: tab);
        expect(
          router.routerDelegate.currentConfiguration.uri.path,
          Routes.chats,
          reason: tab,
        );
      }
      await tester.binding.handlePopRoute();
      await settle(tester);
      expect(left, ['SystemNavigator.pop']);
    },
  );

  testWidgets('another go route keeps its page over the conversation', (
    tester,
  ) async {
    _answerThread('agents');
    final left = await pumpApp(tester, HomeMode.lastChat);
    await tester.tap(find.text('افتح السوق'));
    await settle(tester);
    expect(find.byType(ConversationScreen), findsNothing);
    await tester.binding.handlePopRoute();
    await settle(tester);
    expect(left, isEmpty);
    expect(find.byType(ConversationScreen), findsOneWidget);
  });
}
