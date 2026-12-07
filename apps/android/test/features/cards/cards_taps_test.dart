// The safety-critical taps of the conversation's fixed cards, driven through the widgets:
// drawing a card sends nothing; a double tap sends exactly one decision; Renew sends exactly
// what web sends.
import 'dart:async';

import 'package:async_redux/async_redux.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/app/services.dart';
import 'package:lonora/core/api/api_client.dart';
import 'package:lonora/core/models/models.dart';
import 'package:lonora/features/cards/cards_actions.dart';
import 'package:lonora/features/cards/thread_cards.dart';
import 'package:lonora/l10n/l10n.dart';
import 'package:lonora/state/app_state.dart';

import '../../design/fonts.dart';
import '../rich/rich_harness.dart';
import 'card_fixtures.dart';

class _Recorder implements ActionObserver<AppState> {
  final List<ReduxAction<AppState>> actions = [];

  @override
  void observe(
    ReduxAction<AppState> action,
    int dispatchCount, {
    required bool ini,
  }) {
    if (ini) actions.add(action);
  }
}

void main() {
  late L10n l10n;
  setUpAll(() async {
    await loadAppFonts();
    l10n = await loadTestL10n();
  });

  late FakeApi fake;
  late _Recorder recorder;

  setUp(() async {
    await sl.reset();
  });

  Store<AppState> storeWith(Map<String, Object?> side) {
    recorder = _Recorder();
    return Store<AppState>(
      initialState: signedInState(
        agents: {agentId: agent},
        threads: {
          threadId: ThreadState(
            threadId: threadId,
            thread: const Thread(id: threadId, agentId: agentId),
            messages: [message(1), message(2), message(3)],
            loaded: true,
            side: side,
          ),
        },
      ),
      actionObservers: [recorder],
    );
  }

  void serve(Map<String, Object? Function(Object?)> routes) {
    fake = FakeApi(routes);
    sl.registerSingleton<ApiClient>(fake);
  }

  Future<void> pumpCards(
    WidgetTester tester,
    Store<AppState> store, {
    String locale = 'en',
  }) async {
    await tester.pumpWidget(
      richTestApp(
        l10n: l10n,
        store: store,
        locale: locale,
        child: StoreConnector<AppState, ThreadState>(
          converter: (s) => s.state.thread(threadId),
          builder: (context, thread) => ListView(
            children: [
              for (final card in threadCards(context, thread))
                KeyedSubtree(
                  key: ValueKey(card.key),
                  child: Builder(builder: card.builder),
                ),
            ],
          ),
        ),
      ),
    );
    await settle(tester);
  }

  /// Taps the widget with [text], scrolling it into view first.
  Future<void> tapText(WidgetTester tester, String text) async {
    final finder = find.text(text);
    await tester.ensureVisible(finder);
    await tester.tap(finder, warnIfMissed: false);
  }

  testWidgets('drawing the cards sends nothing', (tester) async {
    serve({});
    final store = storeWith({
      SideKeys.approvals: [approval()],
      SideKeys.receipts: [receipt()],
    });
    await pumpCards(tester, store);
    await tester.pump(const Duration(seconds: 2));
    expect(fake.calls, isEmpty);
  });

  testWidgets('Approve: a double tap sends exactly one decision', (
    tester,
  ) async {
    final answer = Completer<Object?>();
    serve({'POST /trading/approvals/appr-1/decision': (_) => answer.future});
    final store = storeWith({
      SideKeys.approvals: [approval()],
    });
    await pumpCards(tester, store);
    final approve = l10n.t('approve');
    await tester.ensureVisible(find.text(approve));
    // Three taps inside one frame, then more once the card redrew busy.
    await tester.tap(find.text(approve));
    await tester.tap(find.text(approve));
    await tester.tap(find.text(l10n.t('reject')), warnIfMissed: false);
    await tester.pump();
    await tester.tap(find.text(l10n.t('reject')), warnIfMissed: false);
    await tester.pump();
    expect(fake.calls, ['POST /trading/approvals/appr-1/decision']);
    expect(fake.bodies.single, {'decision': 'approve'});
    answer.complete(approval(status: 'approved'));
    await settle(tester);
    expect(find.text(approve), findsNothing);
    expect(find.text(l10n.t('cards_approved')), findsOneWidget);
    expect(fake.calls, hasLength(1));
  });

  testWidgets('Renew on an expired approval asks for a new run', (
    tester,
  ) async {
    serve({
      'POST /trading/approvals/appr-1/renew': (_) => {
        'id': 'run-2',
        'thread_id': threadId,
        'agent_id': agentId,
        'status': 'queued',
      },
    });
    final store = storeWith({
      SideKeys.approvals: [approval(status: 'expired')],
    });
    await pumpCards(tester, store);
    await tapText(tester, ownerActionText('en').renew);
    await settle(tester);
    expect(fake.calls, ['POST /trading/approvals/appr-1/renew']);
    expect(fake.bodies, everyElement(<String, Object?>{}));
    expect(store.state.thread(threadId).runs.keys, contains('run-2'));
  });

  testWidgets('the account badge reads the connection the request names', (
    tester,
  ) async {
    serve({});
    final store = storeWith({
      SideKeys.approvals: [approval()],
      // Keyed by the connection id; the broker's own number never matches a request.
      SideKeys.accounts: {accountId: 'metaapi', brokerAccountNumber: 'x'},
    });
    await pumpCards(tester, store);
    expect(find.text(ownerActionText('en').brokerAccount), findsOneWidget);
  });

  testWidgets('the approval kicker keeps «· SYMBOL» with the word before it', (
    tester,
  ) async {
    serve({});
    await pumpCards(
      tester,
      storeWith({
        SideKeys.approvals: [approval()],
      }),
    );
    // cc:C11: no-break spaces on both sides of the dot, so a wrap never leaves it dangling.
    expect(
      find.text('Approval request\u00a0·\u00a0\u2066XAUUSD\u2069'),
      findsOneWidget,
    );
  });

  testWidgets('the receipt kicker keeps «· SYMBOL» with the word before it', (
    tester,
  ) async {
    serve({});
    await pumpCards(
      tester,
      storeWith({
        SideKeys.receipts: [receipt()],
      }),
    );
    // As the approval kicker (cc:C11): no-break spaces on both sides of the dot.
    expect(
      find.text('Execution receipt\u00a0·\u00a0\u2066XAUUSD\u2069'),
      findsOneWidget,
    );
  });

  testWidgets('a drifted approval ends on its status line, no stadium', (
    tester,
  ) async {
    serve({});
    final store = storeWith({
      SideKeys.approvals: [approval(status: 'drifted')],
    });
    await pumpCards(tester, store);
    expect(find.text(approvalStatusText('drifted', 'en')), findsOneWidget);
    expect(find.text(ownerActionText('en').statusCancelled), findsNothing);
    expect(find.text(l10n.t('approve')), findsNothing);
  });
}
