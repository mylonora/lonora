// «يحتاج ردك»: the chats where the protocol 2 inbox says a question waits on the owner.
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/core/models/models.dart';
import 'package:lonora/features/chats/chat_rows.dart';

ChatRow _row(String id, {bool? pendingAsk}) => ChatRow(
  key: rowKey(ChatRowKind.agent, id),
  kind: ChatRowKind.agent,
  id: id,
  name: id,
  threadId: 't-$id',
  entry: InboxEntry.fromJson({
    'thread_id': 't-$id',
    'pending_ask': ?pendingAsk,
  }),
);

void main() {
  test('only the chats with a pending ask', () {
    final rows = [
      _row('a', pendingAsk: true),
      _row('b', pendingAsk: false),
      _row('c'),
    ];
    expect(filterRows(rows, 'needsYou').map((r) => r.id), ['a']);
  });
}
