// «What is running»: what it reads, what they write, live updates, and the
// goldens (light/dark × ar/en at 393×852, DPR 2).
//
// Regenerate goldens with: flutter test --update-goldens test/features/settings_ext
import 'dart:async';

import 'package:flutter/semantics.dart' show SemanticsAction;
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:forui/forui.dart' show FTheme, FTile;
import 'package:go_router/go_router.dart';
import 'package:lonora/app/routes.dart';
import 'package:lonora/core/api/api_error.dart';
import 'package:lonora/core/json.dart';
import 'package:lonora/core/realtime/lonora_event.dart';
import 'package:lonora/design/design.dart' show BlockButton, LnSize, LnSpace;
import 'package:lonora/features/settings/integrations/ext_common.dart'
    show PillButton;
import 'package:lonora/features/settings/running_screen.dart';
import 'package:lonora/l10n/l10n.dart' show formatDate;
import 'package:lonora/state/app_state.dart';
import 'package:lonora/state/realtime.dart' show ApplyEventAction;

import '../../design/harness.dart';
import 'ext_harness.dart';
import 'fixtures.dart';

void main() {
  setUpAll(setUpExtTests);

  Future<void> flushToasts(WidgetTester tester) async {
    await tester.pump(const Duration(seconds: 3));
    await tester.pumpAndSettle();
  }

  BlockButton blockButton(WidgetTester tester, String label) =>
      tester.widget<BlockButton>(find.widgetWithText(BlockButton, label));

  /// Pulls the page down past the refresh trigger and lets the reads finish.
  Future<void> pullToRefresh(WidgetTester tester) async {
    await tester.fling(pageScrollable, const Offset(0, 400), 1000);
    await tester.pumpAndSettle();
  }

  group('what is running', () {
    Future<(QueryApi, dynamic)> pumpRunning(
      WidgetTester tester, {
      String locale = 'en',
      AppThemeMode theme = AppThemeMode.light,
      Json? running,
      List<Json>? runs,
      void Function(QueryApi api)? routes,
    }) async {
      final runList = runs ?? [for (final r in activeRuns()) r.raw];
      final api = await setUpExtServices((api) {
        api
          ..on('GET /workspace/running', (_) => running ?? runningJson)
          ..on('GET /runs', (_) => runList);
        routes?.call(api);
      });
      final store = extStore(
        locale: locale,
        theme: theme,
        agents: agents,
        runs: activeRuns(),
      );
      await pumpExt(tester, store, const RunningScreen());
      return (api, store);
    }

    testWidgets('lists the agents at work and the workspace processes', (
      tester,
    ) async {
      final (api, _) = await pumpRunning(tester);
      // Two runs in progress (the child of r-2 and the finished run are left out).
      expect(find.textContaining('متداول الذهب'), findsWidgets);
      expect(find.textContaining('Waiting for your reply'), findsOneWidget);
      expect(find.textContaining('Research Desk'), findsWidgets);
      expect(find.text('Stopping…'), findsOneWidget);
      await scrollTo(tester, find.textContaining('backtest.py'));
      expect(find.textContaining('python backtest.py'), findsOneWidget);
      expect(api.callsTo('GET', '/runs'), hasLength(1));
    });

    for (final locale in ['en', 'ar']) {
      testWidgets('ms:C15 a process started today shows the time alone, in '
          'the date digits ($locale)', (tester) async {
        final now = DateTime.now();
        await pumpRunning(
          tester,
          locale: locale,
          running: {
            ...runningJson,
            'processes': [
              {
                ...asJsonList(runningJson['processes']).first,
                'started_at': now.toUtc().toIso8601String(),
              },
            ],
          },
        );
        await scrollTo(tester, find.textContaining('backtest.py'));
        final time = formatDate('jm', locale, now);
        final line = locale == 'en' ? 'Started $time' : 'بدأت $time';
        expect(find.text(line), findsOneWidget);
        expect(find.textContaining(RegExp('[Tt]oday|اليوم')), findsNothing);
        // One digit system per label: Latin in English, Arabic-Indic in Arabic.
        expect(RegExp('[0-9]').hasMatch(line), locale == 'en', reason: line);
      });
    }

    testWidgets('ms:C12 the closing note is in the section footers\' style', (
      tester,
    ) async {
      await pumpRunning(tester);
      final note = find.text(
        'Every process your agents run in the workspace, with the agent that '
        'started it.',
      );
      await scrollTo(tester, note);
      final footer = FTheme.of(tester.element(note))
          .tileGroupStyle
          .descriptionTextStyle
          .resolve(const {});
      expect(tester.widget<Text>(note).style, footer);
      // In from the page edge as far as the footers, 16 dp inside the cards.
      final page = tester.getRect(find.byType(RunningScreen));
      expect(
        tester.getRect(note).left - page.left,
        LnSpace.pageGutter + LnSpace.md,
      );
    });

    testWidgets('every run and process row is at least 48 dp', (tester) async {
      await pumpRunning(tester);
      Future<void> expectRows() async {
        final rows = find.byType(FTile);
        expect(rows, findsWidgets);
        for (var i = 0; i < rows.evaluate().length; i++) {
          expect(
            tester.getSize(rows.at(i)).height,
            greaterThanOrEqualTo(LnSize.minTouch),
          );
        }
      }

      await expectRows();
      await scrollTo(tester, find.textContaining('backtest.py'));
      await expectRows();
    });

    testWidgets('Stop is its own button with the tap action', (tester) async {
      final (api, _) = await pumpRunning(
        tester,
        routes: (api) => api.on(
          'POST /runs/r-1/cancel',
          (_) => {...activeRuns().first.raw, 'status': 'cancelled'},
        ),
      );
      final semantics = tester.ensureSemantics();
      final stop = find.semantics.byLabel(RegExp('^Stop .*متداول الذهب'));
      expect(stop, findsOne);
      expect(
        stop.evaluate().single.getSemanticsData(),
        isSemantics(isButton: true, isEnabled: true, hasTapAction: true),
      );
      // Stop is offered once: no row carries it again as a custom action.
      final custom = find.semantics.byAction(SemanticsAction.customAction);
      expect(custom, findsNothing);
      tester.semantics.tap(stop);
      await tester.pumpAndSettle();
      expect(api.callsTo('POST', '/runs/r-1/cancel'), hasLength(1));
      expect(api.callsTo('POST', '/runs'), isEmpty);
      semantics.dispose();
      await flushToasts(tester);
    });

    testWidgets('a process stops with its pid and agent', (tester) async {
      final (api, _) = await pumpRunning(tester);
      await scrollTo(tester, find.textContaining('backtest.py'));
      // Two runs come first; then this process (the next one is already stopping).
      final stop = find.text('Stop').at(2);
      await tapAndSettle(tester, stop);
      expect(api.callsTo('POST', '/workspace/running/stop').single.body, {
        'pid': 4121,
        'agent_id': 'a-gold',
      });
      await flushToasts(tester);
    });

    testWidgets('a run stops with the conversation Stop endpoint', (
      tester,
    ) async {
      final (api, _) = await pumpRunning(
        tester,
        routes: (api) => api.on(
          'POST /runs/r-1/cancel',
          (_) => {...activeRuns().first.raw, 'status': 'cancelled'},
        ),
      );
      final goldRun = find.byWidgetPredicate(
        (w) =>
            w is PillButton &&
            (w.semanticLabel ?? '').contains('متداول الذهب') &&
            !(w.semanticLabel ?? '').contains('python'),
      );
      expect(goldRun, findsOneWidget);
      await tapAndSettle(tester, find.text('Stop').first);
      expect(api.callsTo('POST', '/runs/r-1/cancel'), hasLength(1));
      // Never a run creation.
      expect(api.callsTo('POST', '/runs'), isEmpty);
      // The stopped run leaves the list; the other one stays.
      expect(goldRun, findsNothing);
      expect(find.textContaining('Waiting for your reply'), findsOneWidget);
      expect(find.text('Stop'), findsWidgets);
    });

    testWidgets('stop all asks first', (tester) async {
      final (api, _) = await pumpRunning(tester);
      await scrollTo(tester, find.text('Stop all'));
      await tapAndSettle(tester, find.text('Stop all'));
      expect(find.text('Stop every process?'), findsOneWidget);
      await tapAndSettle(tester, find.text('Stop all').last);
      expect(api.callsTo('POST', '/workspace/running/stop-all'), hasLength(1));
      await flushToasts(tester);
    });

    testWidgets('a stale list takes no stop', (tester) async {
      await pumpRunning(tester, running: {...runningJson, 'stale': true});
      await scrollTo(tester, find.textContaining('may be out of date'));
      expect(find.textContaining('may be out of date'), findsOneWidget);
      await scrollTo(tester, find.text('Stop all'));
      final processStops = tester
          .widgetList<PillButton>(find.byType(PillButton))
          .where((b) => (b.semanticLabel ?? '').contains(' '))
          .where(
            (b) =>
                (b.semanticLabel ?? '').contains('python') ||
                (b.semanticLabel ?? '').contains('node'),
          );
      expect(processStops, hasLength(2));
      expect(processStops.every((b) => b.onTap == null), isTrue);
      expect(blockButton(tester, 'Stop all').onPressed, isNull);
    });

    testWidgets('the list is read every 4 s only while the page is on top', (
      tester,
    ) async {
      final (api, _) = await pumpRunning(tester);
      int reads() => api.callsTo('GET', '/workspace/running').length;
      final first = reads();
      await tester.pump(RunningScreen.refreshEvery);
      await tester.pump();
      expect(reads(), first + 1);
      // Another page over this one: the polling pauses.
      unawaited(tester.element(find.byType(RunningScreen)).push(Routes.agents));
      await tester.pumpAndSettle();
      expect(find.text('stub:${Routes.agents}'), findsOneWidget);
      final covered = reads();
      await tester.pump(RunningScreen.refreshEvery * 3);
      await tester.pump();
      expect(reads(), covered);
      // Back on the page: read at once, then every 4 s again.
      Navigator.of(tester.element(find.byType(StubPage))).pop();
      await tester.pumpAndSettle();
      expect(reads(), covered + 1);
      await tester.pump(RunningScreen.refreshEvery);
      await tester.pump();
      expect(reads(), covered + 2);
    });

    testWidgets('a failed pull keeps the list and says so', (tester) async {
      var fail = false;
      await pumpRunning(
        tester,
        routes: (api) => api.on('GET /workspace/running', (_) {
          if (fail) throw ApiError.network();
          return runningJson;
        }),
      );
      fail = true;
      await pullToRefresh(tester);
      expect(find.textContaining('Could not connect'), findsOneWidget);
      await scrollTo(tester, find.textContaining('backtest.py'));
      expect(find.textContaining('backtest.py'), findsOneWidget);
      await flushToasts(tester);
    });

    testWidgets('a run started elsewhere appears live', (tester) async {
      final (_, store) = await pumpRunning(tester, runs: const []);
      expect(find.text('No agent is working right now.'), findsOneWidget);
      store.dispatch(
        ApplyEventAction(
          LonoraEvent(
            cursor: 9,
            kind: 'run.queued',
            threadId: 't-research',
            runId: 'r-new',
            payload: {
              'run': {
                'id': 'r-new',
                'thread_id': 't-research',
                'agent_id': 'a-research',
                'status': 'queued',
                'created_at': '2026-11-27T11:31:00+00:00',
              },
            },
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('No agent is working right now.'), findsNothing);
      expect(find.textContaining('Queued'), findsOneWidget);
      // The debounced refetch of the latest runs is not due yet.
      await tester.pump(const Duration(seconds: 1));
    });

    testWidgets('nothing running reads as such', (tester) async {
      await pumpRunning(
        tester,
        runs: const [],
        running: {
          'listed_at': '2026-11-27T11:29:50+00:00',
          'stale': false,
          'stopping_all': false,
          'processes': <Json>[],
        },
      );
      expect(find.text('No agent is working right now.'), findsOneWidget);
      expect(find.text('Nothing is running in the workspace.'), findsOneWidget);
    });

    for (final v in goldenVariants) {
      testWidgets('golden ${v.name}', (tester) async {
        await withRealShadows(() async {
          await pumpRunning(tester, locale: v.locale, theme: v.theme);
          await expectLater(
            find.byType(WidgetsApp),
            matchesGoldenFile('goldens/running_${v.name}.png'),
          );
        });
      });
    }
  });
}
