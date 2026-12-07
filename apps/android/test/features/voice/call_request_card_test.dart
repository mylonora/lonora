// An agent's call request in the chat (11 §12.4): ringing with Answer and Decline, then what
// became of it (goldens, light/dark × ar/en), and Decline posting the server's word.
//
// Regenerate with: flutter test --update-goldens test/features/voice/call_request_card_test.dart
import 'package:async_redux/async_redux.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/app/services.dart';
import 'package:lonora/core/api/api_client.dart';
import 'package:lonora/core/models/models.dart';
import 'package:lonora/design/design.dart';
import 'package:lonora/features/voice/call_request_card.dart';
import 'package:lonora/l10n/l10n.dart';
import 'package:lonora/state/app_state.dart';

import '../../design/fonts.dart';
import '../../design/harness.dart';
import '../cards/card_fixtures.dart' show FakeApi;
import '../rich/rich_harness.dart';

final _now = DateTime.utc(2026, 12, 7, 9);

CallRequestBlock _call(String id, String status, {int expiresIn = 60}) =>
    CallRequestBlock({
      'kind': 'call_request',
      'call_id': id,
      'status': status,
      'reason': 'Gold hit your stop. Want to talk it through?',
      'expires_at': _now.add(Duration(seconds: expiresIn)).toIso8601String(),
    });

void main() {
  late L10n l10n;
  setUpAll(() async {
    await loadAppFonts();
    l10n = await loadTestL10n();
  });
  setUp(() async => sl.reset());

  Store<AppState> store() => Store<AppState>(initialState: signedInState());

  Widget view(List<CallRequestBlock> blocks) => ListView(
    padding: const EdgeInsets.all(LnSpace.lg),
    children: [
      for (final b in blocks) ...[
        CallRequestCard(
          block: b,
          threadId: 't1',
          agentId: 'a1',
          now: () => _now,
        ),
        const SizedBox(height: LnSpace.md),
      ],
    ],
  );

  final states = [
    _call('c1', 'ringing'),
    _call('c2', 'ringing', expiresIn: -5),
    _call('c3', 'declined'),
    _call('c4', 'answered'),
  ];

  for (final (brightness, locale) in goldenVariants) {
    final v = variantName(brightness, locale);
    testWidgets('call requests $v', (tester) async {
      setGoldenViewport(tester);
      await withRealShadows(() async {
        await tester.pumpWidget(
          richTestApp(
            l10n: l10n,
            store: store(),
            brightness: brightness,
            locale: locale,
            child: view(states),
          ),
        );
        await settle(tester);
        await expectLater(
          find.byType(MaterialApp),
          matchesGoldenFile('goldens/call_requests_$v.png'),
        );
      });
    });
  }

  testWidgets('only a ringing call has buttons; Decline posts it', (
    tester,
  ) async {
    final fake = FakeApi({'POST /calls/c1/decline': (_) => const {}});
    sl.registerSingleton<ApiClient>(fake);
    await tester.pumpWidget(
      richTestApp(
        l10n: l10n,
        store: store(),
        locale: 'en',
        child: view(states),
      ),
    );
    await settle(tester);
    expect(find.byType(BlockButton), findsNWidgets(2));
    expect(find.text(l10n.t('vc_missedCall')), findsOneWidget);
    await tester.tap(find.text(l10n.t('vc_decline')));
    await settle(tester);
    expect(fake.calls, ['POST /calls/c1/decline']);
  });
}
