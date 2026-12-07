// The Tasks tab (lonora-tasks-ui): the owner's tasks under the floating bar, goldens in
// light/dark × ar/en, and the board's ticket statuses read as the tab's task words.
//
// Regenerate with: flutter test --update-goldens test/features/tasks/tasks_tab_test.dart
import 'package:async_redux/async_redux.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/app/services.dart';
import 'package:lonora/core/api/api_client.dart';
import 'package:lonora/core/models/models.dart';
import 'package:lonora/features/tasks/tasks_data.dart';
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
    'id': 't1',
    'agent_id': 'a1',
    'title': 'Watch gold before the Fed',
    'status': 'running',
    'version': 2,
    'steps': [
      {'id': 's1', 'title': 'Read the calendar', 'state': 'completed'},
      {
        'id': 's2',
        'title': 'Check the price every 5 minutes',
        'state': 'running',
      },
    ],
  },
  {
    'id': 't2',
    'agent_id': 'a2',
    'title': 'Summarize this week\'s trades',
    'status': 'waiting',
    'version': 1,
    'waiting_reason': 'Which account should I use?',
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
    sl.registerSingleton<ApiClient>(FakeApi({'GET /tasks': (_) => _tasks}));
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
        await expectLater(
          find.byType(MaterialApp),
          matchesGoldenFile('goldens/tasks_tab_$v.png'),
        );
      });
    });
  }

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
    expect(
      [open.canCancel, open.canPause, open.canResume],
      [true, false, false],
    );
    expect(ticket('done').canCancel, isFalse);
  });
}
