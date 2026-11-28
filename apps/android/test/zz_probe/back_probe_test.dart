// PROBE (throwaway): what Android is told about Back (setFrameworkHandlesBack) on the real
// router and HomeShell, across tab switches and Back.
import 'package:async_redux/async_redux.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:lonora/app/router.dart';
import 'package:lonora/app/routes.dart';
import 'package:lonora/app/services.dart';
import 'package:lonora/core/json.dart';
import 'package:lonora/design/design.dart';
import 'package:lonora/features/conversation/conversation_screen.dart';
import 'package:lonora/features/market/market_screen.dart';
import 'package:lonora/features/chats/chats_screen.dart';
import 'package:lonora/state/app_state.dart';

import '../features/chats/harness.dart';

const _thread = 't-lonora';

Json _card(String route) => {
  'v': 2,
  'kind': 'form',
  'title': 'T',
  'sub': 'S',
  'icon': 'chart',
  'agent_id': 'a-lonora',
  'facts': <String, Object?>{},
  'state': <String, Object?>{},
  'calc': <String, Object?>{},
  'blocks': [
    {
      'type': 'Button',
      'label': 'GO_BUTTON',
      'action': {'do': 'go', 'route': route},
    },
  ],
  'why': 'w',
  'fallback': 'f',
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
      'content': 'x',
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

  late List<bool> handles;
  late List<String> left;

  Future<GoRouter> pumpApp(WidgetTester tester, HomeMode mode) async {
    handles = [];
    left = [];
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
    setGoldenViewport(tester);
    final base = fixtureState(working: false);
    final store = Store<AppState>(
      initialState: base.copyWith(prefs: base.prefs.copyWith(homeMode: mode)),
    );
    final router = buildRouter(store);
    addTearDown(router.dispose);
    await tester.pumpWidget(featureApp(store: store, router: router));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 500));
    return router;
  }

  Future<void> settle(WidgetTester tester) async {
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 600));
  }

  void tab(WidgetTester tester, int i) =>
      tester.widget<FloatingTabBar>(find.byType(FloatingTabBar)).onSelect(i);

  String loc(GoRouter r) => r.routerDelegate.currentConfiguration.uri.toString();

  testWidgets('P1 list home: conversation, Market tab, Back, then what Android '
      'is told', (tester) async {
    _answerThread('market');
    final router = await pumpApp(tester, HomeMode.list);
    // ignore: avoid_print
    print('P1 at list: ${loc(router)} handles=${handles.lastOrNull}');
    router.go(Routes.thread(_thread));
    await settle(tester);
    // ignore: avoid_print
    print('P1 conversation: ${loc(router)} handles=$handles');
    expect(find.byType(ConversationScreen), findsOneWidget);
    handles.clear();
    tab(tester, 1);
    await settle(tester);
    // ignore: avoid_print
    print('P1 market tab: ${loc(router)} handles=$handles');
    handles.clear();
    await tester.binding.handlePopRoute();
    await settle(tester);
    // ignore: avoid_print
    print('P1 after Back: ${loc(router)} handles=$handles '
        'conv=${find.byType(ConversationScreen).evaluate().length}');
    handles.clear();
    await tester.binding.handlePopRoute();
    await settle(tester);
    // ignore: avoid_print
    print('P1 after 2nd Back: ${loc(router)} handles=$handles left=$left');
  });

  testWidgets('P2 list home: conversation, Market tab, Chats tab tap', (
    tester,
  ) async {
    _answerThread('market');
    final router = await pumpApp(tester, HomeMode.list);
    router.go(Routes.thread(_thread));
    await settle(tester);
    handles.clear();
    tab(tester, 1);
    await settle(tester);
    // ignore: avoid_print
    print('P2 market tab: ${loc(router)} handles=$handles');
    handles.clear();
    tab(tester, 0);
    await settle(tester);
    // ignore: avoid_print
    print('P2 chats tab: ${loc(router)} handles=$handles '
        'conv=${find.byType(ConversationScreen).evaluate().length}');
  });

  testWidgets('P3 list home: GenUI market button from the pushed conversation, '
      'Back, Chats tab', (tester) async {
    _answerThread('market');
    final router = await pumpApp(tester, HomeMode.list);
    router.go(Routes.thread(_thread));
    await settle(tester);
    handles.clear();
    await tester.tap(find.text('GO_BUTTON'));
    await settle(tester);
    // ignore: avoid_print
    print('P3 button: ${loc(router)} handles=$handles '
        'market=${find.byType(MarketScreen).evaluate().length}');
    handles.clear();
    await tester.binding.handlePopRoute();
    await settle(tester);
    // ignore: avoid_print
    print('P3 Back: ${loc(router)} handles=$handles left=$left '
        'conv=${find.byType(ConversationScreen).evaluate().length}');
    // Chats tab tap while on the Chats branch with the conversation: goes to the list root.
    tab(tester, 0);
    await settle(tester);
    // ignore: avoid_print
    print('P3 Chats tab: ${loc(router)} '
        'conv=${find.byType(ConversationScreen).evaluate().length} '
        'list=${find.byType(ChatsScreen).evaluate().length}');
  });

  testWidgets('P4 last-chat home: GenUI market button, Back, Chats tab', (
    tester,
  ) async {
    _answerThread('market');
    final router = await pumpApp(tester, HomeMode.lastChat);
    router.go(Routes.thread(_thread));
    await settle(tester);
    // ignore: avoid_print
    print('P4 home: ${loc(router)} handles=${handles.lastOrNull}');
    handles.clear();
    await tester.tap(find.text('GO_BUTTON'));
    await settle(tester);
    // ignore: avoid_print
    print('P4 button: ${loc(router)} handles=$handles');
    handles.clear();
    await tester.binding.handlePopRoute();
    await settle(tester);
    // ignore: avoid_print
    print('P4 Back: ${loc(router)} handles=$handles left=$left '
        'conv=${find.byType(ConversationScreen).evaluate().length}');
    handles.clear();
    await tester.tap(find.text('GO_BUTTON'));
    await settle(tester);
    tab(tester, 0);
    await settle(tester);
    // ignore: avoid_print
    print('P4 button then Chats tab: ${loc(router)} handles=$handles '
        'conv=${find.byType(ConversationScreen).evaluate().length}');
  });

  testWidgets('P5 list home: market root cold, then Back x2', (tester) async {
    _answerThread('market');
    final router = await pumpApp(tester, HomeMode.list);
    handles.clear();
    tab(tester, 1);
    await settle(tester);
    // ignore: avoid_print
    print('P5 market tab: ${loc(router)} handles=$handles');
    handles.clear();
    await tester.binding.handlePopRoute();
    await settle(tester);
    // ignore: avoid_print
    print('P5 back: ${loc(router)} handles=$handles left=$left');
    handles.clear();
    tab(tester, 2);
    await settle(tester);
    // ignore: avoid_print
    print('P5 me tab: ${loc(router)} handles=$handles');
    tab(tester, 1);
    await settle(tester);
    // ignore: avoid_print
    print('P5 market again: ${loc(router)} handles=$handles');
  });
}
