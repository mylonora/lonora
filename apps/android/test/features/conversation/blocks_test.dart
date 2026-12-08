// Protocol 2 blocks in a conversation: an approval card, a trade approval with its facts, a
// settle card and a billing notice (goldens, light/dark × ar/en), and the answer tap: Allow
// posts the action and waits; a billing hold puts the card back and says why.
//
// Regenerate with: flutter test --update-goldens test/features/conversation/blocks_test.dart
import 'package:async_redux/async_redux.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/app/services.dart';
import 'package:lonora/core/api/api_client.dart';
import 'package:lonora/core/api/api_error.dart';
import 'package:lonora/core/models/models.dart';
import 'package:lonora/design/design.dart';
import 'package:lonora/features/conversation/blocks/block_message.dart';
import 'package:lonora/features/conversation/blocks/blocks_strings.dart';
import 'package:lonora/l10n/l10n.dart';
import 'package:lonora/state/app_state.dart';

import '../../design/fonts.dart';
import '../../design/harness.dart';
import '../cards/card_fixtures.dart' show FakeApi;
import '../rich/rich_harness.dart';

const _thread = 't1';

Message _message(
  String id,
  List<Map<String, Object?>> blocks, {
  String role = 'agent',
}) => Message.fromJson({
  'id': id,
  'thread_id': _thread,
  'role': role,
  'run_id': 'r1',
  'seq': 1,
  'blocks': blocks,
});

final _approval = _message('m1', [
  {'kind': 'text', 'text': 'I need your OK first.'},
  {
    'kind': 'ask',
    'status': 'pending',
    'text': 'Send an email to sam@example.com?',
    'detail': 'Subject: Weekly numbers',
    'approval_effect_id': 'e1',
    'actions': [
      {'id': 'allow', 'label': 'Allow'},
      {'id': 'always', 'label': 'Always'},
      {'id': 'deny', 'label': 'Deny'},
    ],
  },
]);

final _trade = _message('m2', [
  {
    'kind': 'ask',
    'status': 'pending',
    'text': 'Open a trade?',
    'detail': 'Breakout above resistance.',
    'approval_effect_id': 'e2',
    'trade_order': {
      'account_label': 'Demo',
      'symbol': 'XAUUSD',
      'side': 'buy',
      'volume': '0.10',
      'order_type': 'market',
      'stop_loss': '2310',
      'take_profit': '2380',
      'simulation': true,
    },
    'actions': [
      {'id': 'allow', 'label': 'Allow'},
      {'id': 'deny', 'label': 'Deny'},
    ],
  },
]);

final _settle = _message('m3', [
  {
    'kind': 'ask',
    'status': 'answered',
    'answer': 'not_executed',
    'text': 'Did this close go through at the broker?',
    'settle_operation': {
      'operation_id': 'op1',
      'account_label': 'Demo',
      'summary': 'Close XAUUSD',
    },
    'actions': [
      {'id': 'executed', 'label': 'Executed'},
      {'id': 'not_executed', 'label': 'Not executed'},
      {'id': 'unknown', 'label': 'Unknown'},
    ],
  },
]);

final _notice = _message('m4', [
  {'kind': 'billing_notice', 'reason': 'balance', 'stopped': 'run'},
], role: 'system');

void main() {
  late L10n l10n;
  setUpAll(() async {
    await loadAppFonts();
    l10n = await loadTestL10n();
    registerBlockStrings(l10n);
  });
  setUp(() async => sl.reset());

  Store<AppState> store() => Store<AppState>(initialState: signedInState());

  Widget view(List<Message> messages) => ListView(
    padding: BubbleGroup.gutter.copyWith(top: 12, bottom: 24),
    children: [
      for (final m in messages) ...[
        BlockMessage(
          message: m,
          threadId: _thread,
          textBubble: (m) =>
              MessageBubble(sender: BubbleSender.agent, child: Text(m.content)),
        ),
        const SizedBox(height: LnSpace.senderChangeGap),
      ],
    ],
  );

  for (final (brightness, locale) in goldenVariants) {
    final v = variantName(brightness, locale);
    testWidgets('blocks $v', (tester) async {
      setGoldenViewport(tester);
      await withRealShadows(() async {
        await tester.pumpWidget(
          richTestApp(
            l10n: l10n,
            store: store(),
            brightness: brightness,
            locale: locale,
            child: view([_approval, _trade, _settle, _notice]),
          ),
        );
        await settle(tester);
        await expectLater(
          find.byType(MaterialApp),
          matchesGoldenFile('goldens/blocks_$v.png'),
        );
      });
    });
  }

  testWidgets('Allow posts the action; a billing hold puts the card back', (
    tester,
  ) async {
    final fake = FakeApi({
      'POST /threads/$_thread/answer': (_) =>
          ApiError(status: 409, code: 'billing_hold'),
    });
    sl.registerSingleton<ApiClient>(fake);
    await tester.pumpWidget(
      richTestApp(
        l10n: l10n,
        store: store(),
        locale: 'en',
        child: view([_approval]),
      ),
    );
    await settle(tester);
    await tester.tap(find.text('Allow once'));
    await settle(tester);
    expect(fake.bodies.single, {
      'run_id': 'r1',
      'message_id': 'm1',
      'answer': 'allow',
    });
    expect(find.text(l10n.errorText('billing_hold')), findsOneWidget);
    // Still pending: Allow can be pressed again.
    final allow = tester.widget<BlockButton>(
      find.widgetWithText(BlockButton, 'Allow once'),
    );
    expect(allow.onPressed, isNotNull);
    expect(allow.loading, isFalse);
  });

  testWidgets('a settle ask answers without a run and stays open on unknown', (
    tester,
  ) async {
    final fake = FakeApi({
      'POST /threads/$_thread/answer': (_) => <String, Object?>{},
    });
    sl.registerSingleton<ApiClient>(fake);
    final pending = Message.fromJson({
      'id': 'm5',
      'thread_id': _thread,
      'role': 'system',
      'seq': 2,
      'blocks': [
        {
          'kind': 'ask',
          'status': 'pending',
          'text': 'Did this order go through?',
          'settle_operation': {
            'operation_id': 'op1',
            'account_label': 'Demo',
            'summary': 'Close XAUUSD',
          },
          'actions': [
            {'id': 'executed', 'label': 'Executed'},
            {'id': 'unknown', 'label': 'Unknown'},
          ],
        },
      ],
    });
    await tester.pumpWidget(
      richTestApp(
        l10n: l10n,
        store: store(),
        locale: 'en',
        child: view([pending]),
      ),
    );
    await settle(tester);
    expect(find.text('Close XAUUSD'), findsOneWidget);
    await tester.tap(find.text(l10n.t('blk_unknown')));
    await settle(tester);
    expect(fake.bodies.single, {'message_id': 'm5', 'answer': 'unknown'});
    final unknown = tester.widget<BlockButton>(
      find.widgetWithText(BlockButton, l10n.t('blk_unknown')),
    );
    expect(unknown.onPressed, isNotNull);
    expect(unknown.loading, isFalse);
  });

  testWidgets('a trade_receipt block draws the receipt with the broker facts', (
    tester,
  ) async {
    final receipt = _message('m6', [
      {
        'kind': 'trade_receipt',
        'operation_id': 'op1',
        'account_label': 'Demo',
        'symbol': 'XAUUSD',
        'action': 'open',
        'volume': 0.1,
        'price': 2650.5,
        'broker_ticket': '12345',
        'simulation': true,
      },
    ], role: 'system');
    await tester.pumpWidget(
      richTestApp(
        l10n: l10n,
        store: store(),
        locale: 'en',
        child: view([receipt]),
      ),
    );
    await settle(tester);
    expect(find.textContaining('12345'), findsOneWidget);
    expect(find.textContaining('2650.5'), findsOneWidget);
    expect(find.byType(BlockButton), findsNothing);
  });

  testWidgets('a running helper offers Stop, a finished one does not', (
    tester,
  ) async {
    final fake = FakeApi({'POST /runs/h1/cancel': (_) => <String, Object?>{}});
    sl.registerSingleton<ApiClient>(fake);
    Widget helper(String status) => richTestApp(
      l10n: l10n,
      store: store(),
      locale: 'en',
      child: view([
        _message('m9', [
          {
            'kind': 'subagent',
            'name': 'Gold research',
            'run_id': 'h1',
            'status': status,
          },
        ]),
      ]),
    );
    await tester.pumpWidget(helper('running'));
    await settle(tester);
    expect(find.text('Working'), findsOneWidget);
    await tester.tap(find.text('Stop'));
    await settle(tester);
    expect(fake.calls, contains('POST /runs/h1/cancel'));

    await tester.pumpWidget(helper('completed'));
    await settle(tester);
    expect(find.text('Done'), findsOneWidget);
    expect(find.text('Stop'), findsNothing);
  });
}
