// «What is running» through the app's own router and shell: Profile › What is running, then a running
// task's row opens that task's conversation (both Chats homes), with no navigator error.
import 'package:async_redux/async_redux.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/app/router.dart';
import 'package:lonora/app/services.dart';
import 'package:lonora/design/design.dart';
import 'package:lonora/features/conversation/conversation_screen.dart';
import 'package:lonora/features/settings/running_screen.dart';
import 'package:lonora/state/app_state.dart';

import '../chats/harness.dart';

void main() {
  setUpAll(setUpFeatureHarness);
  setUp(() async {
    resetFakeApi();
    await devicePrefs.clear();
  });

  Future<void> settle(WidgetTester tester) async {
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 600));
  }

  for (final mode in HomeMode.values) {
    testWidgets('a running task\'s row opens its conversation (${mode.name} '
        'home)', (tester) async {
      fakeApi.handlers['GET /runs'] = (_, _) => [
        {
          'id': 'r1',
          'thread_id': 't-research',
          'agent_id': 'a-research',
          'status': 'running',
        },
      ];
      fakeApi.handlers['GET /workspace/running'] = (_, _) => {
        'processes': <Object>[],
      };
      setGoldenViewport(tester);
      final base = fixtureState();
      final store = Store<AppState>(
        initialState: base.copyWith(prefs: base.prefs.copyWith(homeMode: mode)),
      );
      final router = buildRouter(store);
      addTearDown(router.dispose);
      await tester.pumpWidget(
        featureApp(store: store, router: router, locale: 'en'),
      );
      await settle(tester);
      tester.widget<FloatingTabBar>(find.byType(FloatingTabBar)).onAction!();
      await settle(tester);
      await tester.tap(find.text('What is running'));
      await settle(tester);
      expect(find.byType(RunningScreen), findsOneWidget);
      expect(find.byType(ConversationScreen), findsNothing);

      await tester.tap(
        find.descendant(
          of: find.byType(RunningScreen),
          matching: find.textContaining('Research'),
        ),
      );
      await settle(tester);
      expect(tester.takeException(), isNull);
      expect(find.byType(RunningScreen), findsNothing);
      expect(
        tester
            .widget<ConversationScreen>(find.byType(ConversationScreen))
            .threadId,
        't-research',
      );
    });
  }
}
