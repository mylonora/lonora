// A finished reply's steps, folded above it: the line, and the list it opens into (goldens,
// light/dark × ar/en), repeats merged, the earlier ones counted, and the tools' own words.
//
// Regenerate with: flutter test --update-goldens test/features/conversation/finished_steps_test.dart
import 'package:async_redux/async_redux.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/core/models/models.dart';
import 'package:lonora/design/design.dart';
import 'package:lonora/features/conversation/conversation_strings.dart';
import 'package:lonora/features/conversation/finished_steps.dart';
import 'package:lonora/l10n/l10n.dart';
import 'package:lonora/state/app_state.dart';

import '../../design/fonts.dart';
import '../../design/harness.dart';
import '../rich/rich_harness.dart';

StepsBlock _block(List<(String, String)> steps, int ms) =>
    MessageBlock.fromJson({
      'kind': 'steps',
      'steps': [
        for (final (name, status) in steps) {'name': name, 'status': status},
      ],
      'duration_ms': ms,
    }) as StepsBlock;

final _many = _block([
  ('market_quote', 'ok'),
  ('web_search', 'ok'),
  ('web_search', 'ok'),
  ('web_fetch', 'failed'),
  ('remember', 'ok'),
  ('notion_search', 'ok'),
  ('schedule_create', 'ok'),
  ('market_candles', 'ok'),
], 9400);

void main() {
  late L10n l10n;
  setUpAll(() async {
    await loadAppFonts();
    l10n = await loadTestL10n();
    registerConversationStrings(l10n);
  });

  Widget view() => Padding(
    padding: const EdgeInsets.all(16),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        FinishedSteps(block: _block([('web_search', 'ok')], 3000)),
        const SizedBox(height: 16),
        FinishedSteps(block: _many),
        MessageBubble(
          sender: BubbleSender.agent,
          child: const Text('Gold is near 2,350.'),
        ),
      ],
    ),
  );

  for (final (brightness, locale) in goldenVariants) {
    final v = variantName(brightness, locale);
    testWidgets('finished steps $v', (tester) async {
      setGoldenViewport(tester);
      await withRealShadows(() async {
        await tester.pumpWidget(
          richTestApp(
            l10n: l10n,
            store: Store<AppState>(initialState: signedInState()),
            brightness: brightness,
            locale: locale,
            child: view(),
          ),
        );
        await settle(tester);
        await tester.tap(find.byType(FinishedSteps).last);
        await settle(tester);
        await expectLater(
          find.byType(MaterialApp),
          matchesGoldenFile('goldens/finished_steps_$v.png'),
        );
      });
    });
  }

  testWidgets('the line opens into the merged steps, the earlier ones counted', (
    tester,
  ) async {
    await tester.pumpWidget(
      richTestApp(
        l10n: l10n,
        store: Store<AppState>(initialState: signedInState()),
        child: FinishedSteps(block: _many),
      ),
    );
    await settle(tester);
    expect(
      find.text(
        '${l10n.t('conv_stepsDone')} · ${l10n.stepsWord(8)} · ${l10n.t('conv_stepsSeconds', [9])}',
      ),
      findsOneWidget,
    );
    expect(find.text(l10n.t('conv_stepWebSearch')), findsNothing);
    await tester.tap(find.byType(LnTappable));
    await settle(tester);
    expect(find.text(l10n.t('conv_stepWebSearch')), findsOneWidget);
    expect(find.text('×2'), findsOneWidget);
    expect(find.text('· ${l10n.t('conv_stepFailed')}'), findsOneWidget);
    expect(find.text('notion search'), findsOneWidget);
    // Seven lines after merging: the last six are shown.
    expect(find.text(l10n.t('conv_stepsEarlier', [1])), findsOneWidget);
    expect(find.text(l10n.t('conv_stepQuote')), findsNothing);
  });
}
