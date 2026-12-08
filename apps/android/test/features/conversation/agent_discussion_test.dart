// Agents talking among themselves: the chat folds the exchange into one row, and the row opens
// a read-only page that stays live and that chat search can land on.
import 'dart:io';

import 'package:async_redux/async_redux.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/app/services.dart';
import 'package:lonora/core/api/api_client.dart';
import 'package:lonora/core/models/models.dart';
import 'package:lonora/core/storage/local_store.dart';
import 'package:lonora/design/design.dart';
import 'package:lonora/features/conversation/agent_discussion.dart';
import 'package:lonora/features/conversation/chat_find.dart';
import 'package:lonora/features/conversation/conversation_composer.dart';
import 'package:lonora/features/conversation/conversation_screen.dart';
import 'package:lonora/features/conversation/conversation_timeline.dart';
import 'package:lonora/l10n/l10n.dart';
import 'package:lonora/state/app_state.dart';

import '../../design/fonts.dart';
import '../../design/harness.dart';
import 'conversation_harness.dart';

late L10n l10n;

const peerId = 'agent-2';

/// The chat's agent asks [peerId] (sent) or [peerId] writes to it (received).
Message agentMessage(
  String id,
  int seq, {
  required bool sent,
  required String text,
  String intent = 'request',
}) => Message.fromJson({
  'id': id,
  'thread_id': threadId,
  'role': sent ? 'agent' : 'user',
  'agent_id': agentId,
  'seq': seq,
  'content': text,
  'created_at': iso(at(seq)),
  'automated': true,
  'blocks': [
    sent
        ? {
            'kind': 'agent_message_sent',
            'to_agent_id': peerId,
            'to_name': 'Noor',
            'intent': intent,
            'text': text,
          }
        : {
            'kind': 'agent_message_received',
            'from_agent_id': peerId,
            'from_name': 'Noor',
            'intent': intent,
            'hop': 1,
            'text': text,
          },
  ],
});

final ask = agentMessage(
  'a1',
  2,
  sent: true,
  text: 'Noor, what are the latest support and resistance?',
);
final answer = agentMessage(
  'a2',
  4,
  sent: false,
  intent: 'result',
  text: 'Support 2305, resistance 2340.',
);

AppState discussionState(List<Message> messages) {
  final peer = Agent.fromJson({
    'id': peerId,
    'name': 'Noor',
    'avatar': 'orb',
    'color': 'green',
  });
  final state = conversationState(messages: messages);
  return state.copyWith(
    shell: ShellState(
      agents: {...state.shell.agents, peerId: peer},
      agentOrder: [agentId, peerId],
      loaded: true,
    ),
  );
}

Future<void> pumpChat(WidgetTester tester, Store<AppState> store) async {
  setGoldenViewport(tester);
  await tester.pumpWidget(
    conversationApp(
      store: store,
      l10n: l10n,
      child: const ConversationScreen(threadId: threadId),
    ),
  );
  await tester.pump(const Duration(milliseconds: 100));
  await tester.pump(const Duration(milliseconds: 400));
}

void main() {
  setUpAll(() async {
    await loadAppFonts();
    l10n = await L10n.load();
    if (!sl.isRegistered<LocalStore>()) {
      final dir = await Directory.systemTemp.createTemp('lonora_disc_test');
      sl.registerSingleton<LocalStore>(LocalStore.at(dir));
    }
  });
  setUp(registerFakeApi);
  tearDown(() async {
    if (sl.isRegistered<ApiClient>()) await sl.unregister<ApiClient>();
  });

  test(
    'an ask and its answer fold into one discussion, even with a reply between',
    () {
      final between = message('m3', 3, 'assistant', 'I asked Noor.', at(3));
      final items = buildTimeline(
        thread: ThreadState(
          threadId: threadId,
          messages: [ask, between, answer],
          loaded: true,
        ),
      );
      expect([for (final i in items) i.key], ['d:a1', 'm:m3']);
      final d = items.first as DiscussionItem;
      expect([for (final l in d.lines) l.message.id], ['a1', 'a2']);
      expect((d.askerId, d.helperId, d.answering), (agentId, peerId, null));
      // Search finds the message inside the discussion by its own key.
      expect(findHits(items, '2340'), ['m:a2']);

      final open = buildTimeline(
        thread: ThreadState(threadId: threadId, messages: [ask], loaded: true),
      );
      expect((open.single as DiscussionItem).answering, peerId);
    },
  );

  testWidgets('the row opens a read-only page that stays live, and back '
      'returns to the chat', (tester) async {
    final store = Store<AppState>(initialState: discussionState([ask]));
    await pumpChat(tester, store);
    expect(find.text(answer.content), findsNothing);
    expect(
      find.textContaining(
        'Discussion between Atlas and Noor  · Talking',
        findRichText: true,
      ),
      findsOneWidget,
    );

    await tester.tap(find.byType(AgentDiscussionRow));
    await tester.pumpAndSettle();
    expect(find.byType(AgentDiscussionPage), findsOneWidget);
    expect(find.text('Talking'), findsOneWidget);
    expect(find.text('Writing to Atlas…'), findsOneWidget);
    expect(
      find.descendant(
        of: find.byType(AgentDiscussionPage),
        matching: find.byType(ConversationComposer),
      ),
      findsNothing,
    );
    expect(
      find.text(
        'A discussion between the agents. You can read it, but not reply.',
      ),
      findsOneWidget,
    );

    // The answer arrives while the page is open.
    store.dispatch(_SetMessages([ask, answer]));
    await tester.pumpAndSettle();
    expect(find.text(answer.content), findsOneWidget);
    expect(find.text('2 messages · View only'), findsOneWidget);

    await tester.tap(
      find.descendant(
        of: find.byType(AgentDiscussionPage),
        matching: find.bySemanticsLabel('Back'),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.byType(AgentDiscussionPage), findsNothing);
    expect(find.byType(AgentDiscussionRow), findsOneWidget);
  });

  testWidgets('a search hit inside a discussion opens its page on that '
      'message', (tester) async {
    await pumpChat(
      tester,
      Store<AppState>(initialState: discussionState([ask, answer])),
    );
    await tester.tap(find.byType(TitleCapsule));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Search this conversation'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField).first, '2340');
    await tester.pumpAndSettle();
    expect(find.byType(AgentDiscussionPage), findsOneWidget);
    expect(find.text(answer.content), findsOneWidget);
  });
}

class _SetMessages extends ReduxAction<AppState> {
  _SetMessages(this.messages);
  final List<Message> messages;

  @override
  AppState reduce() => state.copyWith(
    threads: {threadId: state.threads[threadId]!.copyWith(messages: messages)},
  );
}
