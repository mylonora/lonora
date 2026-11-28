// PROBE (throwaway): AppLockGate over the real router and HomeShell: what Android is told
// about Back after the lock goes, on a non-Chats tab.
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:lonora/app/router.dart';
import 'package:lonora/app/routes.dart';
import 'package:lonora/design/design.dart';
import 'package:lonora/features/lock/app_lock.dart';
import 'package:lonora/features/lock/lock_strings.dart';

import '../features/settings_core/feature_harness.dart';
import '../features/lock/lock_harness.dart';

void main() {
  late DateTime now;
  late List<bool> handles;
  late List<String> left;

  setUpAll(() async {
    await setUpFeatureTests();
    registerLockStrings(testL10n);
  });

  setUp(() {
    FlutterSecureStorage.setMockInitialValues({});
    now = DateTime.utc(2026, 11, 28, 9);
  });

  Future<(AppLockController, GoRouter)> pumpApp(WidgetTester tester) async {
    final api = await setUpServices();
    api.on('GET /runs', (_) => const []);
    await storeLock('2580');
    final store = testStore(locale: 'en');
    final lock = testLock(clock: () => now, monotonic: () => Duration.zero);
    final router = buildRouter(store);
    addTearDown(router.dispose);
    setFeatureViewport(tester);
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
    await tester.pumpWidget(lockApp(store, lock, router));
    for (var i = 0; i < 10; i++) {
      await tester.pump(const Duration(milliseconds: 100));
    }
    return (lock, router);
  }

  Future<void> settle(WidgetTester tester) async {
    for (var i = 0; i < 8; i++) {
      await tester.pump(const Duration(milliseconds: 100));
    }
  }

  Future<void> type(WidgetTester tester, AppLockController lock) async {
    for (final d in '2580'.split('')) {
      lock.press(d);
      await tester.pump(const Duration(milliseconds: 50));
    }
    await settle(tester);
  }

  void leaveAndComeBack(WidgetTester tester) {
    for (final state in const [
      AppLifecycleState.inactive,
      AppLifecycleState.hidden,
      AppLifecycleState.paused,
    ]) {
      tester.binding.handleAppLifecycleStateChanged(state);
    }
    now = now.add(const Duration(hours: 2));
    for (final state in const [
      AppLifecycleState.hidden,
      AppLifecycleState.inactive,
      AppLifecycleState.resumed,
    ]) {
      tester.binding.handleAppLifecycleStateChanged(state);
    }
  }

  void tab(WidgetTester tester, int i) =>
      tester.widget<FloatingTabBar>(find.byType(FloatingTabBar)).onSelect(i);

  String loc(GoRouter r) => r.routerDelegate.currentConfiguration.uri.toString();

  testWidgets('L1 unlock on Market, Me and Attention; and on Chats', (
    tester,
  ) async {
    final (lock, router) = await pumpApp(tester);
    // ignore: avoid_print
    print('L1 launch: layer=${lock.layer} ${loc(router)} handles=$handles');
    await type(tester, lock);
    // ignore: avoid_print
    print('L1 unlocked: layer=${lock.layer} ${loc(router)} '
        'handles.last=${handles.lastOrNull}');
    for (final i in [1, 2, 3]) {
      if (i == 3) {
        tester
            .widget<FloatingTabBar>(find.byType(FloatingTabBar))
            .onAction!();
      } else {
        tab(tester, i);
      }
      await settle(tester);
      final before = handles.last;
      leaveAndComeBack(tester);
      await settle(tester);
      final locked = handles.last;
      final layer = lock.layer;
      await type(tester, lock);
      // ignore: avoid_print
      print('L1 tab $i ${loc(router)}: before=$before locked=$locked '
          'layer=$layer after unlock=${handles.last} layer=${lock.layer}');
      await tester.binding.handlePopRoute();
      await settle(tester);
      // ignore: avoid_print
      print('L1 tab $i Back: ${loc(router)} handles.last=${handles.last} '
          'left=$left');
      leaveAndComeBack(tester);
      await settle(tester);
      await type(tester, lock);
      // ignore: avoid_print
      print('L1 tab $i Chats relock/unlock: ${loc(router)} '
          'handles.last=${handles.last}');
    }
  });

  testWidgets('L2 locked on Chats; a notification opens Attention under the '
      'keypad; unlock; Back', (tester) async {
    final (lock, router) = await pumpApp(tester);
    await type(tester, lock);
    leaveAndComeBack(tester);
    await settle(tester);
    router.go(Routes.attention);
    await settle(tester);
    // ignore: avoid_print
    print('L2 under keypad: layer=${lock.layer} ${loc(router)} '
        'handles.last=${handles.last}');
    await type(tester, lock);
    // ignore: avoid_print
    print('L2 unlocked: ${loc(router)} handles.last=${handles.last}');
    await tester.binding.handlePopRoute();
    await settle(tester);
    // ignore: avoid_print
    print('L2 Back: ${loc(router)} handles.last=${handles.last} left=$left');
  });

  testWidgets('L3 Back on Market while the keypad is up', (tester) async {
    final (lock, router) = await pumpApp(tester);
    await type(tester, lock);
    tab(tester, 1);
    await settle(tester);
    leaveAndComeBack(tester);
    await settle(tester);
    // ignore: avoid_print
    print('L3 keypad: layer=${lock.layer} handles.last=${handles.last}');
    final handled = await tester.binding.handlePopRoute();
    await settle(tester);
    // ignore: avoid_print
    print('L3 Back under keypad: ${loc(router)} handled=$handled '
        'layer=${lock.layer} left=$left');
  });
}
