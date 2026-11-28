// PROBE (throwaway): the Android predictive back gesture (flutter/backgesture) on the real
// router and HomeShell, with pages pushed in the offstage Chats branch.
import 'package:async_redux/async_redux.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:lonora/app/router.dart';
import 'package:lonora/app/routes.dart';
import 'package:lonora/app/services.dart';
import 'package:lonora/design/design.dart';
import 'package:lonora/features/chats/archived_screen.dart';
import 'package:lonora/features/chats/chats_screen.dart';
import 'package:lonora/features/market/market_screen.dart';
import 'package:lonora/features/me/me_screen.dart';
import 'package:lonora/features/settings/settings_screen.dart';
import 'package:lonora/features/conversation/conversation_screen.dart';
import 'package:lonora/state/app_state.dart';

import '../features/chats/harness.dart';

void main() {
  setUpAll(setUpFeatureHarness);
  setUp(() async {
    resetFakeApi();
    fakeApi.handlers['GET /runs'] = (_, _) => <Object>[];
    fakeApi.handlers['GET /threads/t-lonora'] = (_, _) => {
      'id': 't-lonora',
      'agent_id': 'a-lonora',
      'title': '',
    };
    fakeApi.handlers['GET /threads/t-lonora/messages'] = (_, _) => <Object>[];
    fakeApi.handlers['POST /threads/t-lonora/read'] = (_, _) =>
        <String, Object?>{};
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
    await tester.pump(const Duration(milliseconds: 600));
  }

  void tab(WidgetTester tester, int i) =>
      tester.widget<FloatingTabBar>(find.byType(FloatingTabBar)).onSelect(i);

  String loc(GoRouter r) => r.routerDelegate.currentConfiguration.uri.toString();

  Future<void> send(WidgetTester tester, String method, [Object? args]) async {
    await tester.binding.defaultBinaryMessenger.handlePlatformMessage(
      'flutter/backgesture',
      const StandardMethodCodec().encodeMethodCall(MethodCall(method, args)),
      (_) {},
    );
  }

  /// A swipe from the left edge far enough to commit.
  Future<void> swipeBack(WidgetTester tester) async {
    await send(tester, 'startBackGesture', <String, dynamic>{
      'touchOffset': <double>[5.0, 300.0],
      'progress': 0.0,
      'swipeEdge': 0,
    });
    await tester.pump();
    await send(tester, 'updateBackGestureProgress', <String, dynamic>{
      'touchOffset': <double>[200.0, 300.0],
      'progress': 0.8,
      'swipeEdge': 0,
    });
    await tester.pump();
    await send(tester, 'commitBackGesture');
    await settle(tester);
  }

  int n(Type t) => find.byType(t, skipOffstage: false).evaluate().length;
  int on(Type t) => find.byType(t).evaluate().length;

  testWidgets('G1 list home: Archived pushed in Chats, Market tab, swipe back',
      (tester) async {
    final router = await pumpApp(tester, HomeMode.list);
    router.push(Routes.archived);
    await settle(tester);
    // ignore: avoid_print
    print('G1 archived: ${loc(router)} onstage=${on(ArchivedScreen)}');
    tab(tester, 1);
    await settle(tester);
    // ignore: avoid_print
    print('G1 market: ${loc(router)} handles.last=${handles.last} '
        'market=${on(MarketScreen)} archivedAll=${n(ArchivedScreen)}');
    await swipeBack(tester);
    // ignore: avoid_print
    print('G1 after swipe: ${loc(router)} market=${on(MarketScreen)} '
        'archivedAll=${n(ArchivedScreen)} archivedOn=${on(ArchivedScreen)} '
        'exc=${tester.takeException()} handles.last=${handles.last}');
    await swipeBack(tester);
    // ignore: avoid_print
    print('G1 after 2nd swipe: ${loc(router)} market=${on(MarketScreen)} '
        'archivedAll=${n(ArchivedScreen)} list=${on(ChatsScreen)} '
        'left=$left exc=${tester.takeException()}');
    tab(tester, 1);
    await settle(tester);
    tab(tester, 0);
    await settle(tester);
    // ignore: avoid_print
    print('G1 market then chats tab: ${loc(router)} '
        'archivedOn=${on(ArchivedScreen)} list=${on(ChatsScreen)}');
  });

  testWidgets('G2 list home: Archived pushed in Chats, Market tab, button back',
      (tester) async {
    final router = await pumpApp(tester, HomeMode.list);
    router.push(Routes.archived);
    await settle(tester);
    tab(tester, 1);
    await settle(tester);
    await tester.binding.handlePopRoute();
    await settle(tester);
    // ignore: avoid_print
    print('G2 after button Back: ${loc(router)} market=${on(MarketScreen)} '
        'archivedOn=${on(ArchivedScreen)} exc=${tester.takeException()}');
  });

  testWidgets('G3 last-chat home: All chats pushed, Market tab, swipe back',
      (tester) async {
    final router = await pumpApp(tester, HomeMode.lastChat);
    router.push(Routes.chatList());
    await settle(tester);
    // ignore: avoid_print
    print('G3 all: ${loc(router)} onstage=${on(ChatsScreen)}');
    tab(tester, 1);
    await settle(tester);
    await swipeBack(tester);
    // ignore: avoid_print
    print('G3 after swipe: ${loc(router)} market=${on(MarketScreen)} '
        'chatsAll=${n(ChatsScreen)} chatsOn=${on(ChatsScreen)} '
        'exc=${tester.takeException()}');
  });

  testWidgets('G4 Me tab, Settings pushed on root, swipe back twice', (
    tester,
  ) async {
    final router = await pumpApp(tester, HomeMode.list);
    tab(tester, 2);
    await settle(tester);
    router.push(Routes.settings);
    await settle(tester);
    // ignore: avoid_print
    print('G4 settings: ${loc(router)} on=${on(SettingsScreen)}');
    await swipeBack(tester);
    // ignore: avoid_print
    print('G4 swipe 1: ${loc(router)} settings=${on(SettingsScreen)} '
        'me=${on(MeScreen)} handles.last=${handles.last}');
    await swipeBack(tester);
    // ignore: avoid_print
    print('G4 swipe 2: ${loc(router)} me=${on(MeScreen)} '
        'list=${on(ChatsScreen)} left=$left');
  });

  testWidgets('G5 list home: conversation, Market tab, swipe back', (
    tester,
  ) async {
    final router = await pumpApp(tester, HomeMode.list);
    router.go(Routes.thread('t-lonora'));
    await settle(tester);
    tab(tester, 1);
    await settle(tester);
    await swipeBack(tester);
    // ignore: avoid_print
    print('G5 after swipe: ${loc(router)} market=${on(MarketScreen)} '
        'conv=${on(ConversationScreen)} exc=${tester.takeException()}');
  });

  testWidgets('G6 which navigators take the swipe', (tester) async {
    final router = await pumpApp(tester, HomeMode.list);
    router.push(Routes.archived);
    await settle(tester);
    tab(tester, 1);
    await settle(tester);
    await send(tester, 'startBackGesture', <String, dynamic>{
      'touchOffset': <double>[5.0, 300.0],
      'progress': 0.0,
      'swipeEdge': 0,
    });
    await tester.pump();
    final navs = tester
        .stateList<NavigatorState>(find.byType(Navigator, skipOffstage: false))
        .map((n) => n.userGestureInProgress)
        .toList();
    // ignore: avoid_print
    print('G6 market+offstage archived: gesture in progress per navigator: $navs');
    await send(tester, 'cancelBackGesture');
    await settle(tester);
    tab(tester, 2);
    await settle(tester);
    router.push(Routes.settings);
    await settle(tester);
    await send(tester, 'startBackGesture', <String, dynamic>{
      'touchOffset': <double>[5.0, 300.0],
      'progress': 0.0,
      'swipeEdge': 0,
    });
    await tester.pump();
    final navs2 = tester
        .stateList<NavigatorState>(find.byType(Navigator, skipOffstage: false))
        .map((n) => n.userGestureInProgress)
        .toList();
    // ignore: avoid_print
    print('G6 settings over Me: gesture in progress per navigator: $navs2');
    await send(tester, 'cancelBackGesture');
    await settle(tester);
  });

  testWidgets('G7 debug the settings route', (tester) async {
    final router = await pumpApp(tester, HomeMode.list);
    tab(tester, 2);
    await settle(tester);
    router.push(Routes.settings);
    await settle(tester);
    final r = ModalRoute.of(tester.element(find.byType(SettingsScreen)))!;
    final ctx = tester.element(find.byType(SettingsScreen));
    // ignore: avoid_print
    print('G7 route=${r.runtimeType} isCurrent=${r.isCurrent} isFirst=${r.isFirst} '
        'popGestureEnabled=${r.popGestureEnabled} disp=${r.popDisposition} '
        'anim=${r.animation?.status} sec=${r.secondaryAnimation?.status} '
        'platform=${Theme.of(ctx).platform} '
        'builders=${Theme.of(ctx).pageTransitionsTheme.builders}');
  });
}
