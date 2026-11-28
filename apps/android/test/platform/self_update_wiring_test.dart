// The automatic update inside the app: PlatformServices starts it (an update verified before the
// start installs at the first background) and hands it the lifecycle (hidden and paused are «the
// background», back in sight is the foreground before the window's focus); its
// fallback is today's notice, announced once and kept as the About screen's update; the trading
// sheets hold the install guard while they are open; the update sheet says when Lonora installs
// the update by itself, and Lonora's explanation comes before Android's «install unknown apps».
import 'dart:async';
import 'dart:convert' show jsonEncode;
import 'dart:io';

import 'package:async_redux/async_redux.dart';
import 'package:connectivity_plus/connectivity_plus.dart';
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/app/services.dart';
import 'package:lonora/features/market/market_data.dart';
import 'package:lonora/features/trading/trade_flows.dart';
import 'package:lonora/features/trading/trade_sheets.dart';
import 'package:lonora/platform/heads_up.dart';
import 'package:lonora/platform/install_guard.dart';
import 'package:lonora/platform/updates/self_update.dart';
import 'package:lonora/platform/updates/update_service.dart';
import 'package:lonora/platform/updates/update_sheet.dart';
import 'package:lonora/platform/updates/update_strings.dart';
import 'package:lonora/state/app_state.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../design/harness.dart' show withRealShadows;
import 'platform_harness.dart';
import 'self_update_fakes.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUpAll(() async {
    await setUpPlatformTests();
    registerUpdateStrings(platformL10n);
  });

  final auto = SelfUpdate.instance;
  final messenger =
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;

  group('PlatformServices', () {
    late FakeAndroid android;
    late Directory root;
    final binding = TestWidgetsFlutterBinding.instance;

    setUp(() async {
      SharedPreferences.setMockInitialValues({});
      await sl.reset();
      sl
        ..registerSingleton<SharedPreferences>(
          await SharedPreferences.getInstance(),
        )
        ..registerSingleton<Store<AppState>>(
          Store<AppState>(initialState: const AppState()),
        );
      root = Directory.systemTemp.createTempSync('lonora_self_update_app');
      android = FakeAndroid();
      messenger.setMockMethodCallHandler(UpdateChannel.channel, android.handle);
      UpdateService.instance.resetForTest();
      await auto.resetForTest();
      auto
        ..playBuild = false
        ..directory = (() async => Directory('${root.path}/updates'))
        ..current = (() => (build: 11, package: pkg))
        ..network = (() async => [ConnectivityResult.wifi])
        ..networkChanges = (() => const Stream.empty())
        ..download = (url, part) => part.writeAsBytes(apkBytes);
    });

    tearDown(() async {
      if (android.installAnswer != null || android.installs.isEmpty) {
        await auto.idle;
      }
      await PlatformServices.resetForTest();
      await auto.resetForTest();
      UpdateService.instance.resetForTest();
      messenger.setMockMethodCallHandler(UpdateChannel.channel, null);
      root.deleteSync(recursive: true);
    });

    /// As Android's lifecycle channel sends [state]: the framework fills in the states between.
    Future<void> lifecycle(AppLifecycleState state) =>
        messenger.handlePlatformMessage(
          SystemChannels.lifecycle.name,
          SystemChannels.lifecycle.codec.encodeMessage(state.toString()),
          (_) {},
        );

    Future<void> verified() async {
      expect(await auto.offer(release()), isTrue);
      await until(
        () =>
            devicePrefs
                .getString('lonora.update.auto')
                ?.contains('"verified":true') ??
            false,
      );
      await auto.idle;
    }

    test('an update verified before the start installs at the first background, not while the '
        'owner is in front', () async {
      await verified();
      await PlatformServices.init();
      await lifecycle(AppLifecycleState.resumed);
      await auto.idle;
      await settle();
      expect(android.installs, isEmpty);
      await lifecycle(AppLifecycleState.paused);
      await until(() => android.installs.isNotEmpty);
    });

    test('back in sight before the window has the focus (hidden → inactive) is the foreground: '
        'a verification that ends then installs nothing', () async {
      await PlatformServices.init();
      await lifecycle(AppLifecycleState.resumed);
      await lifecycle(AppLifecycleState.paused);
      android.inspecting = Completer<void>();
      expect(await auto.offer(release()), isTrue);
      await until(() => android.count('inspectApk') == 1);
      await lifecycle(AppLifecycleState.inactive);
      android.inspecting!.complete();
      await until(
        () =>
            devicePrefs
                .getString('lonora.update.auto')
                ?.contains('"verified":true') ??
            false,
      );
      await auto.idle;
      await settle();
      expect(android.installs, isEmpty);
      await lifecycle(AppLifecycleState.hidden);
      await until(() => android.installs.isNotEmpty);
    });

    for (final state in [AppLifecycleState.hidden, AppLifecycleState.paused]) {
      test(
        '${state.name} is the background: the verified update installs',
        () async {
          await PlatformServices.init();
          binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
          await verified();
          await settle();
          expect(android.installs, isEmpty, reason: 'not in front');
          binding.handleAppLifecycleStateChanged(state);
          await until(() => android.installs.isNotEmpty);
        },
      );
    }

    test('an install Android refuses is today\'s notice, announced once and kept for About', () async {
      await PlatformServices.init();
      binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      android.installAnswer = 'failure';
      await verified();
      binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
      await until(() => devicePrefs.getInt('lonora.update.announced') == 12);
      expect(UpdateService.instance.available.value?.versionCode, 12);
      expect(
        UpdateService.instance.available.value?.downloadUrl,
        apkUrl,
        reason: '«تنزيل» opens it',
      );
    });
  });

  group('the guard and the sheets', () {
    tearDown(() async {
      await auto.resetForTest();
      UpdateService.instance.resetForTest();
    });

    Future<BuildContext> pumpPage(
      WidgetTester tester, {
      bool dark = false,
      String locale = 'ar',
    }) async {
      setPlatformViewport(tester);
      late BuildContext page;
      await tester.pumpWidget(
        platformApp(
          store: Store<AppState>(initialState: const AppState()),
          dark: dark,
          locale: locale,
          home: Builder(
            builder: (context) {
              page = context;
              return const BackdropPage(children: []);
            },
          ),
        ),
      );
      return page;
    }

    testWidgets('an order\'s review and its stop-and-target form hold the install guard while '
        'open', (tester) async {
      final page = await pumpPage(tester, locale: 'en');
      expect(InstallGuard.active, isFalse);

      final review = showOrderReview(
        page,
        title: 'Review',
        facts: const [],
        live: false,
        confirmLabel: 'Send',
      );
      await tester.pumpAndSettle();
      expect(InstallGuard.active, isTrue);
      Navigator.of(page).pop();
      await tester.pumpAndSettle();
      expect(await review, isFalse);
      expect(InstallGuard.active, isFalse);

      final form = showModifySheet(
        page,
        account: const TradeAccount(
          scope: 'owner-1',
          id: 'acc-1',
          label: 'Demo',
          simulation: true,
        ),
        position: const MarketPosition({
          'id': 'p-1',
          'symbol': 'XAUUSD',
          'side': 'buy',
          'volume': '0.10',
          'open_price': '2350.00',
        }),
      );
      await tester.pumpAndSettle();
      expect(InstallGuard.active, isTrue);
      Navigator.of(page).pop();
      await tester.pumpAndSettle();
      expect(await form, isNull);
      expect(InstallGuard.active, isFalse);
    });

    testWidgets(
      'the update sheet says when Lonora installs it by itself; «تنزيل» stays',
      (tester) async {
        SharedPreferences.setMockInitialValues({
          'lonora.update.auto': jsonEncode({
            'code': 12,
            'name': '1.2.0',
            'url': '$apkUrl',
            'sha256': apkSha,
            'seen_at': 0,
          }),
        });
        final prefs = await SharedPreferences.getInstance();
        auto.prefs = () => prefs;
        final page = await pumpPage(tester);
        unawaited(showUpdateSheet(page, release()));
        await tester.pumpAndSettle();
        expect(find.text(platformL10n.t('pf_updateAutoHint')), findsOneWidget);
        expect(
          find.text(platformL10n.t('pf_updateDownloadHint')),
          findsNothing,
        );
        expect(find.text(platformL10n.t('download')), findsOneWidget);
        await tester.tap(find.text(platformL10n.t('pf_updateLater')));
        await tester.pumpAndSettle();

        // Another version is not the one being installed: the sheet is today's.
        unawaited(showUpdateSheet(page, release(code: 13)));
        await tester.pumpAndSettle();
        expect(
          find.text(platformL10n.t('pf_updateDownloadHint')),
          findsOneWidget,
        );
        await tester.tap(find.text(platformL10n.t('pf_updateLater')));
        await tester.pumpAndSettle();
      },
    );

    for (final v in [(dark: false, locale: 'ar'), (dark: true, locale: 'en')]) {
      testWidgets('Lonora\'s explanation of «install unknown apps» '
          '(${v.dark ? 'dark' : 'light'}_${v.locale})', (tester) async {
        late BuildContext page;
        await withRealShadows(() async {
          page = await pumpPage(tester, dark: v.dark, locale: v.locale);
          final allowed = showInstallPermissionSheet(page);
          await tester.pumpAndSettle();
          expect(
            find.text(platformL10n.t('pf_autoUpdateTitle')),
            findsOneWidget,
          );
          await expectLater(
            find.byType(WidgetsApp),
            matchesGoldenFile(
              'goldens/install_permission_${v.dark ? 'dark' : 'light'}_${v.locale}.png',
            ),
          );
          await tester.tap(find.text(platformL10n.t('pf_autoUpdateAllow')));
          await tester.pumpAndSettle();
          expect(await allowed, isTrue);
        });

        final refused = showInstallPermissionSheet(page);
        await tester.pumpAndSettle();
        await tester.tap(find.text(platformL10n.t('connectCancel')));
        await tester.pumpAndSettle();
        expect(await refused, isFalse);
      });
    }
  });
}
