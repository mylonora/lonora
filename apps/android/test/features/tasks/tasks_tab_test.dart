// The Tasks tab (lonora-tasks-ui): the owner's tasks under the floating bar, goldens in
// light/dark × ar/en, and the board's ticket statuses read as the tab's task words.
//
// Regenerate with: flutter test --update-goldens test/features/tasks/tasks_tab_test.dart
import 'package:async_redux/async_redux.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/app/open_chat.dart';
import 'package:lonora/app/services.dart';
import 'package:lonora/avatar/src/avatar_painter.dart';
import 'package:lonora/core/api/api_client.dart';
import 'package:lonora/core/models/models.dart';
import 'package:lonora/features/tasks/tasks_data.dart';
import 'package:lonora/features/tasks/ui/task_extras.dart';
import 'package:lonora/features/tasks/ui/tasks_cache.dart';
import 'package:lonora/features/tasks/ui/tasks_tab_screen.dart';
import 'package:lonora/l10n/l10n.dart';
import 'package:lonora/state/app_state.dart';

import '../../design/fonts.dart';
import '../../design/harness.dart';
import '../cards/card_fixtures.dart' show FakeApi;
import '../rich/rich_harness.dart';

const _agents = {
  'a1': Agent(id: 'a1', name: 'Atlas'),
  'a2': Agent(id: 'a2', name: 'Nora'),
};

final _tasks = [
  {
    'ref': 't1',
    'agent_id': 'a1',
    'title': 'Watch gold before the Fed',
    'status': 'doing',
    'version': 2,
  },
  {
    'ref': 't2',
    'agent_id': 'a2',
    'title': 'Summarize this week\'s trades',
    'status': 'review',
    'version': 1,
  },
];

void main() {
  late L10n l10n;
  setUpAll(() async {
    await loadAppFonts();
    l10n = await loadTestL10n();
  });
  setUp(() async {
    await sl.reset();
    sl.registerSingleton<ApiClient>(
      FakeApi({
        'GET /board/tickets': (_) => {'tickets': _tasks},
      }),
    );
    TasksCache.instance.value = const [];
  });

  Store<AppState> store() =>
      Store<AppState>(initialState: signedInState(agents: _agents));

  for (final (brightness, locale) in goldenVariants) {
    final v = variantName(brightness, locale);
    testWidgets('tasks tab $v', (tester) async {
      setGoldenViewport(tester);
      await withRealShadows(() async {
        await tester.pumpWidget(
          richTestApp(
            l10n: l10n,
            store: store(),
            brightness: brightness,
            locale: locale,
            child: const TasksTabScreen(),
          ),
        );
        await settle(tester);
        // Capture the waiting expression at rest so the golden does not depend on the head spring.
        final avatar = tester
            .widgetList<CustomPaint>(find.byType(CustomPaint))
            .map((paint) => paint.painter)
            .whereType<AvatarPainter>()
            .single;
        avatar.motion.poster();
        await tester.pump();
        await expectLater(
          find.byType(MaterialApp),
          matchesGoldenFile('goldens/tasks_tab_$v.png'),
        );
      });
    });
  }

  testWidgets(
    'tasks follow the open chat: one agent alone, the main one shows everyone',
    (tester) async {
      final chat = Object();
      addTearDown(() => OpenChat.instance.hide(chat));
      await tester.pumpWidget(
        richTestApp(
          l10n: l10n,
          store: store(),
          locale: 'en',
          child: const TasksTabScreen(),
        ),
      );
      await settle(tester);
      // No chat open: everyone's tasks, each with its agent's name.
      expect(find.text('Watch gold before the Fed'), findsOneWidget);
      expect(find.text('Summarize this week\'s trades'), findsOneWidget);
      expect(find.text('Add a task…'), findsOneWidget);

      // Nora's chat (not the first in the order): only her tasks, and new ones go to her.
      OpenChat.instance.show(chat, 'a2');
      await settle(tester);
      expect(find.text('Watch gold before the Fed'), findsNothing);
      expect(find.text('Summarize this week\'s trades'), findsOneWidget);
      expect(find.text('Add a task for Nora…'), findsOneWidget);
      expect(TasksCache.instance.badgeCountFor('a2'), 1);

      // The main agent's chat: everyone again.
      OpenChat.instance.show(chat, 'a1');
      await settle(tester);
      expect(find.text('Watch gold before the Fed'), findsOneWidget);
      expect(find.text('Add a task…'), findsOneWidget);
    },
  );

  test('board tickets read as tasks: ref, status words, cancel only', () {
    TaskView ticket(String status) => TaskView.fromTicket({
      'id': 'uuid-1',
      'ref': 'LON-3',
      'title': 'Check the stop',
      'status': status,
      'agent_id': 'a1',
      'version': 4,
      'updated_at': '2026-12-07T09:00:00Z',
    });
    expect(
      {
        for (final s in [
          'todo',
          'doing',
          'review',
          'blocked',
          'done',
          'closed',
        ])
          s: ticket(s).status,
      },
      {
        'todo': 'queued',
        'doing': 'running',
        'review': 'waiting',
        'blocked': 'waiting',
        'done': 'completed',
        'closed': 'cancelled',
      },
    );
    final open = ticket('doing');
    expect(open.id, 'LON-3');
    expect(open.version, 4);
    expect(open.canCancel, isTrue);
    expect(ticket('done').canCancel, isFalse);
  });

  test(
    'a ticket snapshot\'s outputs and timeline; the fallback without one',
    () {
      final task = TaskView.fromTicket({
        'ref': 'LON-3',
        'title': 'Check the stop',
        'status': 'doing',
        'outputs': [
          {
            'id': 'page-1',
            'title': 'Stop report',
            'kind': 'page',
            'preview': '',
            'updated_at': '2026-12-07T09:05:00+00:00',
            'message_id': 'm1',
          },
        ],
        'timeline': [
          {'at': '2026-12-07T09:05:00+00:00', 'kind': 'approval_approved'},
          {'at': '2026-12-07T09:04:00+00:00', 'kind': 'something_new'},
          {
            'at': '2026-12-07T09:00:00+00:00',
            'kind': 'comment',
            'detail': 'Hi',
          },
        ],
      });
      expect(task.outputs.map((o) => (o.id, o.kind, o.messageId)), [
        ('page-1', 'page', 'm1'),
      ]);
      expect(task.timeline.map((e) => (e.key, e.detail)), [
        ('tku_evApproved', null),
        ('tku_evComment', 'Hi'),
      ]);
      final older = TaskView.fromTicket({
        'ref': 'LON-4',
        'status': 'blocked',
        'runs': [
          {'id': 'r1', 'status': 'failed', 'error_code': 'x'},
        ],
      });
      expect(older.timeline.map((e) => e.key), ['tku_evRunFailed']);
    },
  );

  test('rename sends the new title to the ticket', () async {
    final api = FakeApi({
      'PATCH /board/tickets/LON-3': (body) => {
        'ref': 'LON-3',
        'status': 'doing',
        'title': (body! as Map)['title'],
      },
    });
    await sl.reset();
    sl.registerSingleton<ApiClient>(api);
    final task = TaskView.fromTicket({'ref': 'LON-3', 'status': 'doing'});
    final renamed = await renameTask(task, 'Watch the stop');
    expect(renamed.title, 'Watch the stop');
    expect(api.bodies.single, {'title': 'Watch the stop'});
  });
}
