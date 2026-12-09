import 'dart:async';

import 'package:flutter/widgets.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/platform/navigation.dart';
import 'package:lonora/platform/notifications/local_notifications.dart';
import 'package:lonora/platform/notifications/notification_payload.dart';
import 'package:lonora/platform/updates/update_service.dart';
import 'package:lonora/platform/updates/update_sheet.dart';

import '../design/harness.dart';
import '../features/voice/voice_fakes.dart';
import 'platform_harness.dart';

void main() {
  setUpAll(setUpPlatformTests);

  group('notification taps', () {
    tearDown(LnNotifications.reset);

    test('a conversation tap opens its route; the call tap and «End call» reach the call', () {
      final opened = <NotificationPayload>[];
      var hangUps = 0, callTaps = 0;
      LnNotifications.onOpen = opened.add;
      LnNotifications.onHangUp = () => hangUps++;
      LnNotifications.onCallTap = () => callTaps++;
      LnNotifications.handleForTest(
        NotificationResponse(
          notificationResponseType:
              NotificationResponseType.selectedNotification,
          payload: const NotificationPayload.thread('t1', around: 4).encode(),
        ),
      );
      LnNotifications.handleForTest(
        NotificationResponse(
          notificationResponseType:
              NotificationResponseType.selectedNotification,
          payload: const NotificationPayload.call().encode(),
        ),
      );
      LnNotifications.handleForTest(
        const NotificationResponse(
          notificationResponseType:
              NotificationResponseType.selectedNotificationAction,
          actionId: hangUpActionId,
        ),
      );
      LnNotifications.handleForTest(
        const NotificationResponse(
          notificationResponseType:
              NotificationResponseType.selectedNotification,
          payload: '{"t":"thread","id":"../x"}',
        ),
      );
      expect(opened, [const NotificationPayload.thread('t1', around: 4)]);
      expect(opened.single.location, '/chats/thread/t1?around=4');
      expect((hangUps, callTaps), (1, 1));
    });
  });

  group('PlatformNavigation', () {
    tearDown(() {
      PlatformNavigation.override = null;
      PlatformNavigation.ready = () => true;
      PlatformNavigation.clear();
    });

    test('a location waits until the owner is signed in', () {
      final opened = <String>[];
      var signedIn = false;
      PlatformNavigation.override = opened.add;
      PlatformNavigation.ready = () => signedIn;
      PlatformNavigation.open('/chats/thread/t1');
      expect(opened, isEmpty);
      expect(PlatformNavigation.pending, '/chats/thread/t1');
      signedIn = true;
      expect(PlatformNavigation.flush(), isTrue);
      expect(opened, ['/chats/thread/t1']);
      expect(PlatformNavigation.pending, isNull);
      expect(PlatformNavigation.flush(), isFalse);
    });
  });

  testWidgets('«Check for updates»: the sheet, or why there is none', (
    tester,
  ) async {
    setPlatformViewport(tester);
    final service = UpdateService.instance..resetForTest();
    addTearDown(() {
      service
        ..resetForTest()
        ..isAndroid = (() => false);
    });
    final play = _Play();
    service
      ..isAndroid = (() => true)
      ..installer = (() async => 'com.android.vending')
      ..play = play;
    late BuildContext page;
    await tester.pumpWidget(
      platformApp(
        store: voiceStore(),
        locale: 'en',
        home: Builder(
          builder: (context) {
            page = context;
            return const BackdropPage(children: []);
          },
        ),
      ),
    );
    unawaited(checkForUpdates(page));
    await tester.pumpAndSettle();
    expect(find.text(platformL10n.t('pf_upToDate')), findsOneWidget);
    await tester.pump(const Duration(seconds: 3));
    await tester.pumpAndSettle();

    play.next = const UpdateInfo(
      versionName: '',
      versionCode: 14,
      viaStore: true,
    );
    unawaited(checkForUpdates(page));
    await tester.pumpAndSettle();
    expect(find.text(platformL10n.t('pf_updateAvailable')), findsOneWidget);
    // «Update» hands over to Play and closes the sheet; nothing installs.
    await tester.tap(find.text(platformL10n.t('pf_update')));
    await tester.pumpAndSettle();
    expect(find.text(platformL10n.t('pf_updateAvailable')), findsNothing);
    expect(play.downloads, 1);
    expect(play.restarts, 0);
    await tester.pump(const Duration(seconds: 3));
    await tester.pumpAndSettle();
  });

  for (final v in [
    (dark: false, locale: 'ar', store: false, ready: false),
    (dark: true, locale: 'en', store: true, ready: false),
    (dark: false, locale: 'en', store: true, ready: true),
  ]) {
    testWidgets('update sheet ${v.locale}${v.ready ? ' (downloaded)' : ''}', (
      tester,
    ) async {
      setPlatformViewport(tester);
      UpdateService.instance.resetForTest();
      addTearDown(UpdateService.instance.resetForTest);
      late BuildContext page;
      await withRealShadows(() async {
        await tester.pumpWidget(
          platformApp(
            store: voiceStore(),
            dark: v.dark,
            locale: v.locale,
            home: Builder(
              builder: (context) {
                page = context;
                return const BackdropPage(children: []);
              },
            ),
          ),
        );
        // The real sheet, title included, as the notification's tap opens it.
        unawaited(
          showUpdateSheet(
            page,
            UpdateInfo(
              versionName: v.store ? '' : '1.2.0',
              versionCode: 12,
              viaStore: v.store,
              downloaded: v.ready,
              notes: v.store
                  ? null
                  : 'مكالمات أوضح، وإشعارات الخلفية، وإصلاحات.',
              downloadUrl: v.store
                  ? null
                  : Uri.parse('https://releases.example.com/l.apk'),
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text(platformL10n.t('pf_updateAvailable')), findsOneWidget);
        expect(
          find.text(
            platformL10n.t(
              !v.store
                  ? 'download'
                  : v.ready
                  ? 'pf_restart'
                  : 'pf_update',
            ),
          ),
          findsOneWidget,
        );
        await expectLater(
          find.byType(WidgetsApp),
          matchesGoldenFile(
            v.ready
                ? 'goldens/update_sheet_ready_light_en.png'
                : 'goldens/update_sheet_${v.dark ? 'dark' : 'light'}_${v.locale}.png',
          ),
        );
        await tester.tap(find.text(platformL10n.t('pf_updateLater')));
        await tester.pumpAndSettle();
        expect(find.text(platformL10n.t('pf_updateAvailable')), findsNothing);
      });
    });
  }
}

class _Play implements PlayUpdates {
  UpdateInfo? next;
  int downloads = 0;
  int restarts = 0;
  @override
  Future<UpdateInfo?> check() async => next;
  @override
  Future<bool> download() {
    downloads++;
    return Completer<bool>().future;
  }

  @override
  Future<void> restart() async => restarts++;
}
