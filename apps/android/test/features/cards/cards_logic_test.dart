// Timeline placement of the fixed cards (packages/core/src/conversation-timeline.ts), the side
// reads, and the exact owner-tap payloads. Safety: only the card routes are ever called, and
// only by the tap; nothing touches trading execution, runs or webhooks.
import 'dart:async';

import 'package:async_redux/async_redux.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/app/services.dart';
import 'package:lonora/core/api/api_client.dart';
import 'package:lonora/core/api/api_error.dart';
import 'package:lonora/core/json.dart';
import 'package:lonora/features/cards/cards_actions.dart';
import 'package:lonora/features/cards/thread_cards.dart';
import 'package:lonora/state/app_state.dart';

import '../rich/rich_harness.dart';
import 'card_fixtures.dart';

void main() {
  group('timeline placement', () {
    final messages = [
      message(1),
      message(2),
      message(3),
      message(4),
      message(5),
    ];

    test(
      'server anchors: a card sits after the message before its timeline_seq',
      () {
        final anchors = cardAnchors(
          messages: messages,
          approvals: [approval(timelineSeq: 3)],
          receipts: [receipt(timelineSeq: 5)],
        );
        expect(anchors.map((a) => (a.key, a.seq)), [
          ('approval:appr-1', 2),
          ('receipt:op-1', 4),
        ]);
      },
    );

    test('legacy rows anchor by time, then after everything', () {
      final anchors = cardAnchors(
        messages: messages,
        approvals: [
          approval(
            id: 'old',
            timelineSeq: null,
            createdAt: '2026-11-27T09:02:00Z',
          ),
          approval(
            id: 'late',
            timelineSeq: null,
            createdAt: '2026-11-28T00:00:00Z',
          ),
        ],
        receipts: const [],
      );
      // Created before message 2 (09:02:30) → after message 1; later than all → after 5.
      expect(anchors.map((a) => (a.id, a.seq)), [('old', 1), ('late', 5)]);
    });

    test('ties: approval, receipt, then by time and id', () {
      final anchors = cardAnchors(
        messages: messages,
        approvals: [approval(timelineSeq: 4)],
        receipts: [receipt(timelineSeq: 4)],
      );
      expect(anchors.map((a) => a.kind), ['approval', 'receipt']);
    });

    test('duplicates are drawn once', () {
      final anchors = cardAnchors(
        messages: messages,
        approvals: [approval(), approval()],
        receipts: [receipt(), receipt()],
      );
      expect(anchors, hasLength(2));
    });
  });

  group('side reads and taps', () {
    late FakeApi fake;
    late Store<AppState> store;

    Future<void> setUpWith(
      Map<String, Object? Function(Object?)> routes,
    ) async {
      await sl.reset();
      fake = FakeApi(routes);
      sl.registerSingleton<ApiClient>(fake);
      store = Store<AppState>(initialState: signedInState());
    }

    test(
      'LoadThreadSideAction reads the three lists and the account providers',
      () async {
        await setUpWith({
          'GET /trading/approvals?thread_id=$threadId': (_) => [approval()],
          'GET /trading/receipts?thread_id=$threadId': (_) => [receipt()],
          'GET /peer-messages?thread_id=$threadId': (_) => <Object?>[],
          'GET /trading/connections': (_) => connections(),
        });
        await store.dispatchAndWait(LoadThreadSideAction(threadId));
        final t = store.state.thread(threadId);
        expect(sideList(t, SideKeys.approvals), hasLength(1));
        expect(sideList(t, SideKeys.receipts), hasLength(1));
        // Keyed by the connection id the request names, never the broker's number; only
        // the provider is kept.
        expect(
          asJsonList(sideList(t, SideKeys.approvals).single['requests'])
              .single['account_id'],
          accountId,
        );
        expect(t.side[SideKeys.accounts], {accountId: 'simulation'});
        expect('${t.side}', isNot(contains('never-kept')));
        expect('${t.side}', isNot(contains(brokerAccountNumber)));
        expect(fake.calls.every((c) => c.startsWith('GET ')), isTrue);
      },
    );

    test('a late pending read never brings a decided approval back', () async {
      await setUpWith({
        'GET /trading/approvals?thread_id=$threadId': (_) => [approval()],
        'GET /trading/receipts?thread_id=$threadId': (_) => <Object?>[],
        'GET /peer-messages?thread_id=$threadId': (_) => <Object?>[],
        'GET /trading/connections': (_) => connections(),
      });
      store = Store<AppState>(
        initialState: signedInState(
          threads: {
            threadId: ThreadState(
              threadId: threadId,
              side: {
                SideKeys.approvals: [approval(status: 'approved')],
              },
            ),
          },
        ),
      );
      await store.dispatchAndWait(LoadThreadSideAction(threadId));
      expect(
        sideList(
          store.state.thread(threadId),
          SideKeys.approvals,
        ).single['status'],
        'approved',
      );
      // A later state still wins.
      fake.routes['GET /trading/approvals?thread_id=$threadId'] = (_) => [
        approval(status: 'completed'),
      ];
      await store.dispatchAndWait(LoadThreadSideAction(threadId));
      expect(
        sideList(
          store.state.thread(threadId),
          SideKeys.approvals,
        ).single['status'],
        'completed',
      );
    });

    test(
      'a read that started before Approve and lands after it loses',
      () async {
        final read = Completer<Object?>();
        final post = Completer<Object?>();
        await setUpWith({
          'GET /trading/approvals?thread_id=$threadId': (_) => read.future,
          'GET /trading/receipts?thread_id=$threadId': (_) => <Object?>[],
          'GET /peer-messages?thread_id=$threadId': (_) => <Object?>[],
          'GET /trading/connections': (_) => connections(),
          'POST /trading/approvals/appr-1/decision': (_) => post.future,
        });
        store = Store<AppState>(
          initialState: signedInState(
            threads: {
              threadId: ThreadState(
                threadId: threadId,
                side: {
                  SideKeys.approvals: [approval()],
                },
              ),
            },
          ),
        );
        final loading = store.dispatchAndWait(LoadThreadSideAction(threadId));
        final deciding = store.dispatchAndWait(
          TradeApprovalDecisionAction(
            threadId: threadId,
            approvalId: 'appr-1',
            decision: 'approve',
          ),
        );
        post.complete(approval(status: 'approved'));
        await deciding;
        read.complete([approval()]);
        await loading;
        expect(
          sideList(
            store.state.thread(threadId),
            SideKeys.approvals,
          ).single['status'],
          'approved',
        );
      },
    );

    test('mergeApproval keeps the row with more results in the same state', () {
      final full = approval(
        status: 'completed',
        results: [
          {'operation_id': 'op-1', 'status': 'confirmed', 'details': {}},
        ],
      );
      expect(mergeApproval(full, approval(status: 'completed')), same(full));
      expect(mergeApproval(approval(), full), same(full));
      expect(
        mergeApproval(approval(status: 'expired'), approval())['status'],
        'expired',
      );
    });

    test('a failed read keeps what was there', () async {
      await setUpWith({});
      store = Store<AppState>(
        initialState: signedInState(
          threads: {
            threadId: ThreadState(
              threadId: threadId,
              side: {
                SideKeys.approvals: [approval()],
              },
            ),
          },
        ),
      );
      await store.dispatchAndWait(LoadThreadSideAction(threadId));
      expect(
        sideList(store.state.thread(threadId), SideKeys.approvals),
        hasLength(1),
      );
    });

    test(
      'Approve posts exactly {decision: approve} to the approval route',
      () async {
        await setUpWith({
          'POST /trading/approvals/appr-1/decision': (body) =>
              approval(status: 'approved'),
        });
        await store.dispatchAndWait(
          TradeApprovalDecisionAction(
            threadId: threadId,
            approvalId: 'appr-1',
            decision: 'approve',
          ),
        );
        expect(fake.calls, ['POST /trading/approvals/appr-1/decision']);
        expect(fake.bodies.single, {'decision': 'approve'});
        expect(
          sideList(
            store.state.thread(threadId),
            SideKeys.approvals,
          ).single['status'],
          'approved',
        );
      },
    );

    test('a refused decision is rethrown and the card is read again', () async {
      await setUpWith({
        'POST /trading/approvals/appr-1/decision': (_) =>
            ApiError(status: 409, code: 'trade_approval_expired'),
        'GET /trading/approvals?thread_id=$threadId': (_) => [
          approval(status: 'expired'),
        ],
      });
      Object? error;
      try {
        await store.dispatchAndWait(
          TradeApprovalDecisionAction(
            threadId: threadId,
            approvalId: 'appr-1',
            decision: 'reject',
          ),
        );
      } catch (e) {
        error = e;
      }
      expect((error as ApiError).code, 'trade_approval_expired');
      await Future<void>.delayed(Duration.zero);
      expect(
        sideList(
          store.state.thread(threadId),
          SideKeys.approvals,
        ).single['status'],
        'expired',
      );
      expect(fake.bodies.first, {'decision': 'reject'});
    });
  });
}
