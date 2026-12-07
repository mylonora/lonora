// The Billing screen (11 §11.6.3): the transfer id and wallet rules, the usage sums, the
// payment sheet's steps and errors, the hold banner, and goldens.
//
// Regenerate goldens with: flutter test --update-goldens test/features/billing
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:lonora/core/api/api_error.dart';
import 'package:lonora/features/billing/billing_api.dart';
import 'package:lonora/features/billing/billing_screen.dart';
import 'package:lonora/features/billing/billing_strings.dart';
import 'package:lonora/features/billing/hold_banner.dart';
import 'package:lonora/features/billing/payment_sheet.dart';

import '../../design/harness.dart';
import '../settings_core/feature_harness.dart';

const _wallet = 'TQn9Y2khEsLJW1ChVWFMSMeRDow5KcbLSE';
final _tx = 'AB${'c' * 62}';

Map<String, Object?> _state({
  String? hold,
  String? wallet = _wallet,
  List<Map<String, Object?>> payments = const [],
}) => {
  'subscription': {
    'status': hold == 'subscription' ? 'expired' : 'active',
    'current_period_end': '2099-12-31T00:00:00Z',
    'price_usd': '20.00',
  },
  'balance': {
    'available_usd': '12.5',
    'held_usd': '0.40',
    'hold_reason': hold,
    'hold_since': null,
  },
  'model': {'display_name': 'Lonora Pro'},
  'topups': [
    {'id': 't10', 'price_usd': '10.00', 'credit_usd': '10.00'},
    {'id': 't50', 'price_usd': '50.00', 'credit_usd': '52.00'},
  ],
  'payment': wallet == null
      ? null
      : {'wallet': wallet, 'network': 'TRON (TRC-20)'},
  'payments': payments,
  'config_version': 3,
  'last_sync_at': '2026-12-06T10:00:00Z',
};

final _payments = [
  {
    'id': 'p1',
    'kind': 'topup',
    'option_id': 't10',
    'price_usd': '10.00',
    'credit_usd': '10.00',
    'tx': 'a' * 64,
    'status': 'verified',
    'reason': null,
    'submitted_at': '2026-12-01T09:00:00Z',
    'decided_at': '2026-12-01T12:00:00Z',
  },
  {
    'id': 'p2',
    'kind': 'subscription',
    'option_id': null,
    'price_usd': '20.00',
    'credit_usd': null,
    'tx': 'b' * 64,
    'status': 'rejected',
    'reason': 'Amount too low',
    'submitted_at': '2026-12-05T09:00:00Z',
    'decided_at': '2026-12-05T11:00:00Z',
  },
];

late ScriptedApi _fake;

Future<void> _pump(
  WidgetTester tester,
  Widget screen, {
  String locale = 'en',
}) async {
  setFeatureViewport(tester);
  await tester.pumpWidget(
    featureApp(
      testStore(locale: locale),
      GoRouter(
        initialLocation: '/home',
        routes: [
          GoRoute(path: '/home', builder: (_, _) => screen),
          GoRoute(
            path: '/settings/billing',
            builder: (_, s) => StubPage(location: s.uri.toString()),
          ),
        ],
      ),
    ),
  );
  await tester.pumpAndSettle();
}

void main() {
  setUpAll(() async {
    await setUpFeatureTests();
    registerBillingStrings(testL10n);
  });

  setUp(() async {
    _fake = ScriptedApi();
    await setUpServices(scripted: _fake);
    billingStore.reset();
  });

  test(
    'a transfer id is trimmed and lower-cased, and must be 64 hex digits',
    () {
      expect(normalizeTx('  $_tx \n'), _tx.toLowerCase());
      expect(normalizeTx('c' * 63), isNull);
      expect(normalizeTx('${'c' * 63}g'), isNull);
      expect(shortTx('0123456789abcdef' * 4), '01234567…abcdef');
    },
  );

  test('only a TRON-shaped wallet is shown; payments are newest first', () {
    expect(BillingState(_state()).wallet, _wallet);
    expect(BillingState(_state(wallet: '0xabc')).wallet, isNull);
    expect(BillingState(_state(wallet: null)).wallet, isNull);
    final ids = BillingState(_state(payments: _payments)).payments
        .map((p) => p.id);
    expect(ids, ['p2', 'p1']);
  });

  test('usage sums by day, agent and operation over the whole range', () {
    final report = UsageReport(
      rows: [
        for (final r in [
          ('2026-12-01', 'a1', 'answer', '1.50'),
          ('2026-12-01', 'a2', 'answer', '0.50'),
          ('2026-12-03', 'a1', 'compaction', '0.25'),
          ('2026-12-03', null, 'setup', null),
        ])
          UsageRow({
            'day': r.$1,
            'agent_id': r.$2,
            'operation_kind': r.$3,
            'cost_usd': r.$4,
          }),
      ],
      totalUsd: 2.25,
    );
    final days = usageDays(
      DateTime.utc(2026, 12, 1),
      DateTime.utc(2026, 12, 3),
    );
    expect(days, ['2026-12-01', '2026-12-02', '2026-12-03']);
    expect(report.byDay(days), [2.0, 0, 0.25]);
    expect(report.by((r) => r.agentId), [
      ('a1', 1.75),
      ('a2', 0.5),
      (null, 0.0),
    ]);
    expect(report.by((r) => r.operationKind).first, ('answer', 2.0));
  });

  testWidgets('the sheet takes a transfer id only once it is valid', (
    tester,
  ) async {
    Object? sent;
    _fake.on('POST /billing/payments', (body) {
      sent = body;
      return {
        'payment': {..._payments.first, 'status': 'submitted'},
      };
    });
    BillingPayment? result;
    await _pump(
      tester,
      Builder(
        builder: (context) => Center(
          child: GestureDetector(
            onTap: () async => result = await showPaymentSheet(
              context,
              BillingState(_state()),
              option: const TopUpOption(
                id: 't50',
                priceUsd: '50.00',
                creditUsd: '52.00',
              ),
            ),
            child: const Text('open'),
          ),
        ),
      ),
    );
    await tester.tap(find.text('open'));
    await tester.pumpAndSettle();
    expect(find.textContaining('50.00 USDT'), findsOneWidget);
    expect(find.textContaining('USD is added'), findsOneWidget);

    await tester.tap(find.text('Next'));
    await tester.pumpAndSettle();
    expect(find.text(_wallet), findsOneWidget);
    expect(find.byType(WalletQr), findsOneWidget);
    expect(
      find.text('Send USDT on the TRON (TRC-20) network only'),
      findsOneWidget,
    );

    await tester.tap(find.text('Next'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(EditableText), 'c' * 63);
    await tester.pump();
    await tester.tap(find.text('Submit'));
    await tester.pump();
    expect(_fake.callsTo('POST', '/billing/payments'), isEmpty);

    await tester.enterText(find.byType(EditableText), ' $_tx ');
    await tester.pump();
    await tester.tap(find.text('Submit'));
    await tester.pumpAndSettle();
    expect(sent, {
      'kind': 'topup',
      'option_id': 't50',
      'tx': _tx.toLowerCase(),
    });
    expect(result?.id, 'p1');
  });

  testWidgets('a used transfer id is said inline and the sheet stays', (
    tester,
  ) async {
    _fake.on(
      'POST /billing/payments',
      (_) => throw ApiError(status: 409, code: 'tx_used'),
    );
    await _pump(
      tester,
      Builder(
        builder: (context) => Center(
          child: GestureDetector(
            onTap: () => showPaymentSheet(context, BillingState(_state())),
            child: const Text('open'),
          ),
        ),
      ),
    );
    await tester.tap(find.text('open'));
    await tester.pumpAndSettle();
    expect(find.text('One month subscription'), findsOneWidget);
    expect(find.textContaining('20.00 USDT'), findsOneWidget);
    await tester.tap(find.text('Next'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Next'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(EditableText), _tx);
    await tester.pump();
    await tester.tap(find.text('Submit'));
    await tester.pumpAndSettle();
    expect(_fake.callsTo('POST', '/billing/payments').single.body, {
      'kind': 'subscription',
      'tx': _tx.toLowerCase(),
    });
    expect(find.text('This transfer id was already used'), findsOneWidget);
  });

  testWidgets('a missing wallet hides the address and says payment is off', (
    tester,
  ) async {
    await _pump(
      tester,
      Builder(
        builder: (context) => Center(
          child: GestureDetector(
            onTap: () =>
                showPaymentSheet(context, BillingState(_state(wallet: 'bad'))),
            child: const Text('open'),
          ),
        ),
      ),
    );
    await tester.tap(find.text('open'));
    await tester.pumpAndSettle();
    expect(find.text('Payment is not available right now'), findsOneWidget);
    expect(find.text('Next'), findsNothing);
  });

  testWidgets('the banner shows only during a hold and opens billing', (
    tester,
  ) async {
    _fake.on('GET /billing', (_) => _state(hold: 'balance'));
    await _pump(tester, const HoldBannerFrame(child: Text('chats')));
    expect(
      find.text('Lonora is paused: your prepaid balance is used up'),
      findsOneWidget,
    );
    expect(find.text('chats'), findsOneWidget);
    billingStore.state.value = BillingState(_state());
    await tester.pumpAndSettle();
    expect(find.text('Top up'), findsNothing);
    expect(find.text('chats'), findsOneWidget);

    billingStore.state.value = BillingState(_state(hold: 'balance'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Top up'));
    await tester.pumpAndSettle();
    expect(find.text('stub:/settings/billing'), findsOneWidget);
  });

  testWidgets('payments list kind, status and the staff reason', (
    tester,
  ) async {
    _fake.on('GET /billing', (_) => _state(payments: _payments));
    await _pump(tester, const BillingScreen(tab: BillingTab.payments));
    expect(find.text('Verified'), findsOneWidget);
    expect(find.text('Rejected'), findsOneWidget);
    expect(find.textContaining('Amount too low'), findsOneWidget);
    expect(find.textContaining('bbbbbbbb…bbbbbb'), findsOneWidget);
  });

  for (final tab in [BillingTab.overview, BillingTab.payments]) {
    testWidgets('golden ${tab.name} light_ar', (tester) async {
      _fake.on('GET /billing', (_) => _state(payments: _payments));
      await withRealShadows(() async {
        await _pump(tester, BillingScreen(tab: tab), locale: 'ar');
        await expectLater(
          find.byType(MaterialApp),
          matchesGoldenFile('goldens/billing_${tab.name}_light_ar.png'),
        );
      });
    });
  }

  testWidgets('usage reads the range and sums by agent and operation', (
    tester,
  ) async {
    _fake
      ..on('GET /billing', (_) => _state())
      ..on(
        'GET /usage',
        (_) => {
          'rows': [
            for (var d = 1; d <= 6; d++)
              {
                'day': '2026-12-0$d',
                'agent_id': 'agent-1',
                'operation_kind': d.isEven ? 'answer' : 'compaction',
                'calls': 3,
                'input_tokens': 100,
                'output_tokens': 50,
                'cost_usd': (d * 0.5).toStringAsFixed(2),
                'legacy_estimate_usd': null,
              },
          ],
          'total_usd': '10.50',
        },
      );
    await _pump(tester, const BillingScreen(tab: BillingTab.usage));
    expect(find.textContaining('\$10.50'), findsWidgets);
    expect(find.text('Answers'), findsOneWidget);
    expect(find.textContaining('\$6.00'), findsOneWidget);
    expect(find.text('Conversation summaries'), findsOneWidget);
    expect(find.textContaining('\$4.50'), findsOneWidget);
    expect(find.text('Export CSV'), findsOneWidget);
  });

  testWidgets('golden hold banner light_ar', (tester) async {
    _fake.on('GET /billing', (_) => _state(hold: 'subscription'));
    await withRealShadows(() async {
      await _pump(
        tester,
        const HoldBannerFrame(child: ColoredBox(color: Color(0xFFF5F5F5))),
        locale: 'ar',
      );
      await expectLater(
        find.byType(MaterialApp),
        matchesGoldenFile('goldens/billing_hold_light_ar.png'),
      );
    });
  });
}
