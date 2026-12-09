// A cleared conversation's hidden history never comes back from the cached window or the
// phone's cache.
import 'package:async_redux/async_redux.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/app/services.dart';
import 'package:lonora/core/api/api_client.dart';
import 'package:lonora/core/api/api_error.dart';
import 'package:lonora/core/models/models.dart';
import 'package:lonora/core/storage/local_store.dart';
import 'package:lonora/features/conversation/conversation_actions.dart';
import 'package:lonora/state/actions/thread_actions.dart';
import 'package:lonora/state/app_state.dart';

import '../features/conversation/conversation_harness.dart';

class _MemoryStore implements LocalStore {
  final Map<String, Object?> docs = {};

  @override
  Future<Object?> read(String scope, String name) async => docs['$scope/$name'];

  @override
  Future<void> write(String scope, String name, Object? value) async =>
      value == null
      ? docs.remove('$scope/$name')
      : docs['$scope/$name'] = value;

  @override
  Future<void> clearScope(String scope) async =>
      docs.removeWhere((key, _) => key.startsWith('$scope/'));
}

InboxEntry entry({
  bool marked = false,
  int unread = 0,
  int read = 0,
  int hidden = 0,
}) => InboxEntry.fromJson({
  'thread_id': threadId,
  'agent_id': agentId,
  'last_message': {'id': 'm5', 'seq': 5},
  'unread_count': unread,
  'last_read_seq': read,
  'marked_unread': marked,
  'hidden_before_seq': hidden,
});

void main() {
  late FakeApi fake;
  late _MemoryStore local;

  setUp(() {
    fake = registerFakeApi();
    local = _MemoryStore();
    if (sl.isRegistered<LocalStore>()) sl.unregister<LocalStore>();
    sl.registerSingleton<LocalStore>(local);
  });

  tearDown(() async {
    if (sl.isRegistered<ApiClient>()) await sl.unregister<ApiClient>();
  });

  group('cleared history', () {
    AppState cleared() {
      final base = signedIn(
        conversationState(
          messages: [
            for (var i = 1; i <= 5; i++)
              message(
                'm$i',
                i,
                i.isOdd ? 'user' : 'assistant',
                'text $i',
                at(i),
              ),
          ],
        ),
      );
      return base.copyWith(
        shell: base.shell.copyWith(inbox: [entry(read: 5, hidden: 5)]),
      );
    }

    testWidgets('an empty newest page leaves nothing of the cleared window', (
      tester,
    ) async {
      final state = cleared();
      fake.answers['GET /threads/$threadId'] = (_) =>
          state.thread(threadId).thread!.raw;
      fake.answers['GET /threads/$threadId/messages'] = (_) => <Object?>[];
      final store = Store<AppState>(initialState: state);
      await store.dispatchAndWait(LoadThreadAction(threadId));
      expect(store.state.thread(threadId).messages, isEmpty);
    });

    testWidgets('a newer message stays; the cached tail never brings the old '
        'ones back', (tester) async {
      final state = cleared();
      fake.answers['GET /threads/$threadId'] = (_) =>
          state.thread(threadId).thread!.raw;
      fake.answers['GET /threads/$threadId/messages'] = (_) => [
        message('m6', 6, 'assistant', 'after the clear', at(7)).raw,
      ];
      final store = Store<AppState>(initialState: state);
      await store.dispatchAndWait(LoadThreadAction(threadId));
      expect(store.state.thread(threadId).messages.map((m) => m.id), ['m6']);

      // The phone's cache of the conversation still holds the old tail.
      final scope = LocalStore.scope('http://127.0.0.1:1', 'owner-1');
      local.docs['$scope/thread_$threadId'] = {
        'thread': state.thread(threadId).thread!.raw,
        'messages': [for (final m in state.thread(threadId).messages) m.raw],
      };
      final fresh = Store<AppState>(
        initialState: state.copyWith(threads: const {}),
      );
      await fresh.dispatchAndWait(RestoreThreadCacheAction(threadId));
      expect(fresh.state.thread(threadId).messages, isEmpty);
    });
  });

  group('collaboration', () {
    testWidgets(
      'the open session is kept; a failed read keeps the last answer',
      (tester) async {
        final store = Store<AppState>(
          initialState: signedIn(conversationState()),
        );
        fake.answers['GET /threads/$threadId/collaboration'] = (_) => {
          'id': 's1',
          'state': {'status': 'collaborating'},
        };
        await store.dispatchAndWait(LoadCollaborationAction(threadId));
        expect(collaborationSessionOf(store.state.thread(threadId)), 's1');
        fake.answers['GET /threads/$threadId/collaboration'] = (_) =>
            throw ApiError.network();
        await store.dispatchAndWait(LoadCollaborationAction(threadId));
        expect(collaborationSessionOf(store.state.thread(threadId)), 's1');
        fake.answers['GET /threads/$threadId/collaboration'] = (_) => null;
        await store.dispatchAndWait(LoadCollaborationAction(threadId));
        expect(collaborationSessionOf(store.state.thread(threadId)), isNull);
      },
    );

    testWidgets('a group conversation is never asked', (tester) async {
      final base = signedIn(conversationState());
      final t = base.thread(threadId);
      final store = Store<AppState>(
        initialState: base.withThread(
          t.copyWith(
            thread: Thread.fromJson({'id': threadId, 'group_id': 'g1'}),
          ),
        ),
      );
      await store.dispatchAndWait(LoadCollaborationAction(threadId));
      expect(fake.calls, isEmpty);
    });
  });
}
