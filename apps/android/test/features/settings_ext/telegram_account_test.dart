// «حساب Telegram» (VISION Amendment 6): linking in three fixed steps, choosing the channels
// agents read, unlinking after a confirmation; the code and password are sent once and never shown.
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/core/json.dart';
import 'package:lonora/design/design.dart' show BlockButton;
import 'package:lonora/features/settings/integrations/telegram_account_page.dart';

import '../../design/harness.dart';
import 'ext_harness.dart';

void main() {
  setUpAll(setUpExtTests);

  Future<QueryApi> pump(
    WidgetTester tester, {
    required bool linked,
    String locale = 'en',
  }) async {
    var isLinked = linked;
    var chosen = <String>[];
    final api = await setUpExtServices((api) {
      api
        ..on(
          'GET /telegram-account',
          (_) => {
            'available': true,
            'linked': isLinked,
            'channels': <Object?>[],
            'signing_in': null,
          },
        )
        ..on('POST /telegram-account/start', (_) => {'next': 'code'})
        ..on('POST /telegram-account/code', (_) => {'next': 'password'})
        ..on('POST /telegram-account/password', (_) {
          isLinked = true;
          return {'linked': true};
        })
        ..on(
          'GET /telegram-account/channels',
          (_) => [
            {
              'id': '1001',
              'title': 'Gold signals',
              'chosen': chosen.contains('1001'),
            },
            {
              'id': '1002',
              'title': 'Silver desk',
              'chosen': chosen.contains('1002'),
            },
          ],
        )
        ..on('PUT /telegram-account/channels', (body) {
          chosen = asStringList(asJson(body)['ids']);
          return {'channels': chosen};
        })
        ..on('DELETE /telegram-account', (_) {
          isLinked = false;
          return {'unlinked': true};
        });
    });
    await pumpExt(
      tester,
      extStore(locale: locale),
      const TelegramAccountPage(),
    );
    return api;
  }

  testWidgets('linking takes the phone, the code and the two-step password', (
    tester,
  ) async {
    final api = await pump(tester, linked: false);
    expect(
      find.textContaining('only reads the channels you choose'),
      findsOneWidget,
    );
    await tester.enterText(find.byType(EditableText), '+971500000000');
    await tester.pump();
    await tapAndSettle(tester, find.byType(BlockButton));
    await tester.enterText(find.byType(EditableText), '24680');
    await tester.pump();
    await tapAndSettle(tester, find.byType(BlockButton));
    await tester.enterText(find.byType(EditableText), 'two-step-secret');
    await tester.pump();
    await tapAndSettle(tester, find.byType(BlockButton));
    expect(api.callsTo('POST', '/telegram-account/start').single.body, {
      'phone': '+971500000000',
    });
    expect(api.callsTo('POST', '/telegram-account/code').single.body, {
      'code': '24680',
    });
    expect(api.callsTo('POST', '/telegram-account/password').single.body, {
      'password': 'two-step-secret',
    });
    expect(find.text('Gold signals'), findsOneWidget);
    expect(find.text('two-step-secret'), findsNothing);
  });

  testWidgets('a channel is chosen with a tap; unlinking asks first', (
    tester,
  ) async {
    final api = await pump(tester, linked: true);
    await tapAndSettle(tester, find.text('Gold signals'));
    expect(
      asJson(api.callsTo('PUT', '/telegram-account/channels').single.body),
      {
        'ids': ['1001'],
      },
    );
    await tapAndSettle(tester, find.text('Unlink Telegram account'));
    expect(api.callsTo('DELETE', '/telegram-account'), isEmpty);
    await tapAndSettle(tester, find.text('Unlink').last);
    expect(api.callsTo('DELETE', '/telegram-account'), hasLength(1));
  });

  testWidgets('golden linking light_ar', (tester) async {
    await withRealShadows(() async {
      await pump(tester, linked: false, locale: 'ar');
      await expectLater(
        find.byType(WidgetsApp),
        matchesGoldenFile('goldens/telegram_account_light_ar.png'),
      );
    });
  });
}
