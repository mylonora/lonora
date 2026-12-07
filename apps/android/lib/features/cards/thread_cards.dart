import 'package:flutter/widgets.dart';

import '../../core/json.dart';
import '../../core/models/models.dart';
import '../../state/actions/base.dart';
import '../../state/app_state.dart';
import 'cards_actions.dart';
import 'execution_receipt_card.dart';
import 'trade_approval_card.dart';

/// A fixed card placed in the conversation timeline (trade approval, execution receipt). Ordered with messages by [seq] (after that message)
/// or by [at] when it has no message anchor.
///
/// [seq] is always set by [threadCards]: the card sits after the newest message whose seq is
/// <= [seq] (and before the next one). Cards with the same [seq] keep the list's order
/// (approval, receipt; then by time), so a stable sort by [seq] is correct.
class TimelineCard {
  const TimelineCard({
    required this.key,
    required this.at,
    required this.builder,
    this.seq,
  });
  final String key;
  final DateTime at;
  final int? seq;
  final WidgetBuilder builder;
}

/// One fixed card's place in the timeline, before it gets a widget (unit-tested).
class CardAnchor {
  const CardAnchor({
    required this.kind,
    required this.id,
    required this.seq,
    required this.at,
  });

  /// approval or receipt.
  final String kind;
  final String id;

  /// The message seq the card follows.
  final int seq;
  final DateTime at;

  String get key => '$kind:$id';
}

const Map<String, int> _kindOrder = {'approval': 0, 'receipt': 1};

/// Where each fixed card goes (packages/core/src/conversation-timeline.ts): server sequence
/// anchors (`timeline_seq`, the seq of the message that came next) win over fetch timing;
/// a legacy row without one goes before the first message created at or after it, else after
/// everything.
List<CardAnchor> cardAnchors({
  required List<Message> messages,
  required List<Json> approvals,
  required List<Json> receipts,
}) {
  final ordered = [...messages]..sort((a, b) => a.seq.compareTo(b.seq));
  final lastSeq = ordered.isEmpty ? 0 : ordered.last.seq;
  int anchor(Json row) {
    final timeline = asInt(row['timeline_seq']);
    if (timeline != null) return timeline - 1;
    final created = asDate(row['created_at']);
    if (created != null) {
      for (final m in ordered) {
        final at = m.createdAt;
        if (at != null && !at.isBefore(created)) return m.seq - 1;
      }
    }
    return lastSeq;
  }

  DateTime when(Json row) =>
      asDate(row['created_at']) ?? DateTime.fromMillisecondsSinceEpoch(0);

  final anchors = <CardAnchor>[];
  final seenApprovals = <String>{};
  for (final row in approvals) {
    final id = asStr(row['id']);
    if (id.isEmpty || !seenApprovals.add(id)) continue;
    anchors.add(
      CardAnchor(kind: 'approval', id: id, seq: anchor(row), at: when(row)),
    );
  }
  final seenReceipts = <String>{};
  for (final row in receipts) {
    final id = asStr(row['operation_id']);
    if (id.isEmpty || !seenReceipts.add(id)) continue;
    anchors.add(
      CardAnchor(kind: 'receipt', id: id, seq: anchor(row), at: when(row)),
    );
  }
  anchors.sort((a, b) {
    final bySeq = a.seq.compareTo(b.seq);
    if (bySeq != 0) return bySeq;
    final byKind = _kindOrder[a.kind]!.compareTo(_kindOrder[b.kind]!);
    if (byKind != 0) return byKind;
    final byTime = a.at.compareTo(b.at);
    return byTime != 0 ? byTime : a.key.compareTo(b.key);
  });
  return anchors;
}

/// Cards of a conversation, built from `ThreadState.side` reads. Each card reads its live
/// record from the store, so a decision anywhere redraws it in place.
List<TimelineCard> threadCards(BuildContext context, ThreadState thread) {
  final anchors = cardAnchors(
    messages: thread.messages,
    approvals: sideList(thread, SideKeys.approvals),
    receipts: sideList(thread, SideKeys.receipts),
  );
  final threadId = thread.threadId;
  return [
    for (final a in anchors)
      TimelineCard(
        key: a.key,
        at: a.at,
        seq: a.seq,
        builder: (context) => switch (a.kind) {
          'approval' => TradeApprovalCardView(
            threadId: threadId,
            approvalId: a.id,
          ),
          _ => ExecutionReceiptCardView(threadId: threadId, operationId: a.id),
        },
      ),
  ];
}

/// Loads the side reads cards need (`/trading/approvals?thread_id=`, `/trading/receipts?thread_id=`,
/// `/peer-messages?thread_id=`) into `ThreadState.side` (keys in [SideKeys]), plus the
/// providers of the accounts approvals name (`/trading/connections`, provider only) so a
/// simulation account is labelled. All reads are GETs; a read that fails keeps what was
/// there, and a late read never takes a decided card back to pending. Dispatched by the
/// conversation when it opens and after events.
class LoadThreadSideAction extends AppAction {
  LoadThreadSideAction(this.threadId);
  final String threadId;

  Future<Object?> _get(String path, [Map<String, Object?>? query]) => apiClient
      .get(path, query: query)
      .then<Object?>((v) => v)
      .catchError((Object _) => null);

  @override
  Future<AppState?> reduce() async {
    if (!signedIn) return null;
    final query = {'thread_id': threadId};
    final results = await Future.wait<Object?>([
      _get('/trading/approvals', query),
      _get('/trading/receipts', query),
      _get('/peer-messages', query),
    ]);
    final before = state.thread(threadId);
    final side = <String, Object?>{};
    if (results[0] is List) {
      side[SideKeys.approvals] = mergeSideRows(
        sideList(before, SideKeys.approvals),
        asJsonList(results[0]),
        merge: mergeApproval,
      );
    }
    if (results[1] is List) side[SideKeys.receipts] = asJsonList(results[1]);
    if (results[2] is List) {
      side[SideKeys.peerMessages] = asJsonList(results[2]);
    }
    // An approval request names its account by the trading connection's id (the same id
    // as an agent's trading_account_id), not by the broker's own account number.
    if (asJsonList(side[SideKeys.approvals]).isNotEmpty) {
      final connections = await _get('/trading/connections');
      if (connections is List) {
        side[SideKeys.accounts] = {
          for (final c in asJsonList(connections))
            ?asString(c['id']): asStr(asJson(c['payload'])['provider']),
        };
      }
    }
    if (side.isEmpty) return null;
    final t = state.thread(threadId);
    return state.withThread(t.copyWith(side: {...t.side, ...side}));
  }
}
