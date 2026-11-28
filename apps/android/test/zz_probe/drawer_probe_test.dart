// PROBE (throwaway): drawer Back (both PopScopes on the shell route), a conversation pushed
// from a root page then go:market, Attention from a link then Back.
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
import 'package:lonora/features/chats/chat_drawer.dart';
import 'package:lonora/features/chats/chats_screen.dart';
import 'package:lonora/features/conversation/conversation_screen.dart';
import 'package:lonora/features/market/market_screen.dart';
import 'package:lonora/features/settings/running_screen.dart';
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
  late int routerNotifications;

  Future<GoRouter> pumpApp(WidgetTester tester, HomeMode mode) async {
    handles = [];
    left = [];
    routerNotifications = 0;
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
    router.routerDelegate.addListener(() => routerNotifications++);
    await tester.pumpWidget(featureApp(store: store, router: router));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 500));
    return router;
  }

  Future<void> settle(WidgetTester tester) async {
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 600));
  }

  String loc(GoRouter r) => r.routerDelegate.currentConfiguration.uri.toString();
  int on(Type t) => find.byType(t).evaluate().length;

  testWidgets('D1 last-chat home: drawer open, Back', (tester) async {
    _answerThread('market');
    final router = await pumpApp(tester, HomeMode.lastChat);
    router.go(Routes.home(_thread, around: 1));
    await settle(tester);
    final convState = tester.state(find.byType(ConversationScreen));
    await tester.tap(find.byType(MenuPillButton));
    await settle(tester);
    // ignore: avoid_print
    print('D1 open: ${loc(router)} drawer=${on(ChatDrawer)} '
        'handles.last=${handles.last}');
    final before = routerNotifications;
    await tester.binding.handlePopRoute();
    await settle(tester);
    // ignore: avoid_print
    print('D1 Back: ${loc(router)} drawer=${on(ChatDrawer)} '
        'routerNotifications+${routerNotifications - before} '
        'sameConvState=${identical(convState, tester.state(find.byType(ConversationScreen)))} '
        'handles.last=${handles.last} left=$left exc=${tester.takeException()}');
    await tester.binding.handlePopRoute();
    await settle(tester);
    // ignore: avoid_print
    print('D1 2nd Back: left=$left');
  });

  testWidgets('P6 conversation pushed from Running (root page), go:market, '
      'Back', (tester) async {
    _answerThread('market');
    final router = await pumpApp(tester, HomeMode.list);
    router.go(Routes.me);
    await settle(tester);
    router.push(Routes.settings);
    await settle(tester);
    router.push(Routes.running);
    await settle(tester);
    router.push(Routes.thread(_thread));
    await settle(tester);
    // ignore: avoid_print
    print('P6 pushed: ${loc(router)} conv=${on(ConversationScreen)} '
        'exc=${tester.takeException()}');
    if (on(ConversationScreen) == 1) {
      await tester.tap(find.text('GO_BUTTON'));
      await settle(tester);
      // ignore: avoid_print
      print('P6 button: ${loc(router)} market=${on(MarketScreen)} '
          'exc=${tester.takeException()}');
      await tester.binding.handlePopRoute();
      await settle(tester);
      // ignore: avoid_print
      print('P6 Back: ${loc(router)} list=${on(ChatsScreen)} '
          'conv=${on(ConversationScreen)} running=${on(RunningScreen)} '
          'left=$left exc=${tester.takeException()}');
    }
  });

  testWidgets('A1 link lands on Attention (cold, Chats never shown), Back', (
    tester,
  ) async {
    _answerThread('market');
    handles = [];
    final router = await pumpApp(tester, HomeMode.lastChat);
    router.go(Routes.attention);
    await settle(tester);
    // ignore: avoid_print
    print('A1 attention: ${loc(router)} handles.last=${handles.last}');
    await tester.binding.handlePopRoute();
    await settle(tester);
    // ignore: avoid_print
    print('A1 Back: ${loc(router)} conv=${on(ConversationScreen)} '
        'handles.last=${handles.last} left=$left');
    await tester.binding.handlePopRoute();
    await settle(tester);
    // ignore: avoid_print
    print('A1 2nd Back: left=$left');
  });
}
