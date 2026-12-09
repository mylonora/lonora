// The agent's own words keep its voice and wear its mark (a bar in its colour, warm ink); the
// app's own words and the server's facts stay plain.
import 'package:async_redux/async_redux.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/core/models/models.dart';
import 'package:lonora/design/design.dart';
import 'package:lonora/features/conversation/blocks/block_message.dart';
import 'package:lonora/features/conversation/blocks/blocks_strings.dart';
import 'package:lonora/features/tasks/tasks_data.dart';
import 'package:lonora/features/tasks/ui/task_row.dart';
import 'package:lonora/l10n/l10n.dart';
import 'package:lonora/state/app_state.dart';

import '../../design/fonts.dart';
import '../rich/rich_harness.dart';

Message _message(String id, List<Map<String, Object?>> blocks) =>
    Message.fromJson({
      'id': id,
      'thread_id': 't1',
      'role': 'agent',
      'run_id': 'r1',
      'seq': 1,
      'blocks': blocks,
    });

/// The words drawn as [AgentWords].
List<String> _marked(WidgetTester tester) => [
  for (final w in tester.widgetList<AgentWords>(find.byType(AgentWords)))
    w.text,
];

void main() {
  late L10n l10n;
  setUpAll(() async {
    await loadAppFonts();
    l10n = await loadTestL10n();
    registerBlockStrings(l10n);
  });

  Widget app(Widget child) => richTestApp(
    l10n: l10n,
    store: Store<AppState>(initialState: signedInState()),
    locale: 'en',
    child: child,
  );

  testWidgets('AgentWords draws the bar in the agent colour and warm ink', (
    tester,
  ) async {
    const ink = Color(0xFF2E9E6B);
    await tester.pumpWidget(
      app(const Center(child: AgentWords('Watching the price', ink: ink))),
    );
    final bar = tester.widget<DecoratedBox>(
      find.descendant(
        of: find.byType(AgentWords),
        matching: find.byType(DecoratedBox),
      ),
    );
    expect((bar.decoration as BoxDecoration).color, ink);
    final words = tester.widget<Text>(find.text('Watching the price'));
    final context = tester.element(find.byType(AgentWords));
    expect(words.style?.color, context.ln.colors.fgWarm);
  });

  testWidgets('a task row marks its next step; a finished one has no mark', (
    tester,
  ) async {
    bool hasBar() {
      var found = false;
      for (final t in tester.widgetList<RichText>(find.byType(RichText))) {
        t.text.visitChildren((span) {
          if (span is WidgetSpan) found = true;
          return true;
        });
      }
      return found;
    }

    TaskView task(String status) => TaskView(
      id: 'k1',
      agentId: 'a1',
      title: 'Track gold',
      status: status,
      version: 1,
      raw: const {'waiting_reason': 'Waiting for the close'},
    );
    await tester.pumpWidget(app(TaskRow(task: task('running'), onTap: () {})));
    expect(hasBar(), isTrue);
    await tester.pumpWidget(
      app(TaskRow(task: task('completed'), onTap: () {})),
    );
    expect(hasBar(), isFalse);
  });

  testWidgets('the agent words in cards wear the mark, the server facts do '
      'not', (tester) async {
    await tester.pumpWidget(
      app(
        ListView(
          children: [
            BlockMessage(
              message: _message('m1', [
                {
                  'kind': 'subagent',
                  'name': 'Gold research',
                  'run_id': 'h1',
                  'status': 'completed',
                },
                {
                  'kind': 'handoff',
                  'to_agent_id': 'a2',
                  'to_name': 'Noor',
                  'text': 'Noor takes over the EUR/USD watch.',
                },
                {
                  'kind': 'ask',
                  'status': 'pending',
                  'text': 'Which account?',
                  'detail': 'The demo one is safer for this test.',
                  'actions': [
                    {'id': 'choice-1', 'label': 'Demo'},
                  ],
                },
                {
                  'kind': 'ask',
                  'status': 'pending',
                  'text': 'Send an email?',
                  'detail': 'Subject: Weekly numbers',
                  'approval_effect_id': 'e1',
                  'actions': [
                    {'id': 'allow', 'label': 'Allow'},
                  ],
                },
              ]),
              threadId: 't1',
              textBubble: (m) => Text(m.content),
            ),
          ],
        ),
      ),
    );
    await settle(tester);
    expect(_marked(tester), [
      'Gold research',
      'Noor takes over the EUR/USD watch.',
      'The demo one is safer for this test.',
    ]);
    expect(find.text('Subject: Weekly numbers'), findsOneWidget);
  });
}
