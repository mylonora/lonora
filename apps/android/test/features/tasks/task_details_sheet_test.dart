// The task's details sheet (lonora-tasks-ui PATCHES §15): it drags, so its title row has no
// close button; Cancel in ⋮ asks inside the menu, and only «Cancel it» closes the ticket. The open
// task page follows the board: a newer ticket in the list makes it re-read its own.
import 'package:async_redux/async_redux.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:forui/forui.dart' show FIcons;
import 'package:lonora/app/services.dart';
import 'package:lonora/core/api/api_client.dart';
import 'package:lonora/features/tasks/tasks_data.dart';
import 'package:lonora/features/tasks/tasks_strings.dart';
import 'package:lonora/features/tasks/ui/task_details_sheet.dart';
import 'package:lonora/features/tasks/ui/task_page.dart';
import 'package:lonora/features/tasks/ui/tasks_cache.dart';
import 'package:lonora/features/tasks/ui/tasks_ui_strings.dart';
import 'package:lonora/l10n/l10n.dart';
import 'package:lonora/state/app_state.dart';

import '../../design/fonts.dart';
import '../cards/card_fixtures.dart' show FakeApi;
import '../rich/rich_harness.dart';

void main() {
  late L10n l10n;
  setUpAll(() async {
    await loadAppFonts();
    l10n = await loadTestL10n();
  });

  testWidgets('no close button; Cancel asks inline before closing the ticket', (
    tester,
  ) async {
    final api = FakeApi({
      'PATCH /board/tickets/LON-1': (_) => {
        'ref': 'LON-1',
        'status': 'closed',
        'title': 'Watch gold',
      },
    });
    await sl.reset();
    sl.registerSingleton<ApiClient>(api);
    registerTasksStrings(l10n);
    registerTasksUiStrings(l10n);
    final task = TaskView.fromTicket({
      'ref': 'LON-1',
      'status': 'doing',
      'title': 'Watch gold',
    });
    await tester.pumpWidget(
      richTestApp(
        l10n: l10n,
        store: Store<AppState>(initialState: signedInState()),
        child: Builder(
          builder: (context) => Center(
            child: GestureDetector(
              onTap: () =>
                  showTaskDetails(context, task, onRefresh: () async {}),
              child: const Text('open'),
            ),
          ),
        ),
      ),
    );
    await tester.tap(find.text('open'));
    await settle(tester);

    expect(find.text('Watch gold'), findsOneWidget);
    expect(find.byIcon(FIcons.x), findsNothing);

    await tester.tap(find.bySemanticsLabel(l10n.t('tku_more')));
    await settle(tester);
    await tester.tap(find.text(l10n.t('tku_stop')));
    await settle(tester);
    expect(find.text(l10n.t('tku_stopYes')), findsOneWidget);
    expect(api.calls, isEmpty);

    await tester.tap(find.text(l10n.t('tku_stopYes')));
    await settle(tester);
    expect(api.calls, ['PATCH /board/tickets/LON-1']);
    expect(api.bodies.single, {'status': 'closed'});
  });

  testWidgets(
    'an open task page re-reads its ticket when the board has a newer one',
    (tester) async {
      var version = 1;
      final api = FakeApi({
        'GET /board/tickets/LON-1': (_) => {
          'ref': 'LON-1',
          'status': 'doing',
          'title': 'Watch gold v$version',
          'version': version,
        },
      });
      await sl.reset();
      sl.registerSingleton<ApiClient>(api);
      TasksCache.instance.value = const [];
      await tester.pumpWidget(
        richTestApp(
          l10n: l10n,
          store: Store<AppState>(initialState: signedInState()),
          child: const TaskPage(taskId: 'LON-1'),
        ),
      );
      await settle(tester);
      expect(find.text('Watch gold v1'), findsOneWidget);

      version = 2;
      TasksCache.instance.put(
        TaskView.fromTicket({'ref': 'LON-1', 'status': 'doing', 'version': 2}),
      );
      await settle(tester);
      expect(api.calls, [
        'GET /board/tickets/LON-1',
        'GET /board/tickets/LON-1',
      ]);
      expect(find.text('Watch gold v2'), findsOneWidget);
    },
  );
}

/// The running ring spins for ever: pump a second of frames instead of settling.
Future<void> settle(WidgetTester tester) async {
  for (var i = 0; i < 10; i++) {
    await tester.pump(const Duration(milliseconds: 100));
  }
}
