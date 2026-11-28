// The call page's «Transcript» (apps/web useVoice.ts / CallCard): when it shows, what it does,
// both reading directions, semantics, targets and goldens.
//
// Regenerate goldens with: flutter test --update-goldens test/features/voice
import 'dart:async';
import 'dart:ui' show Tristate;

import 'package:async_redux/async_redux.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:forui/forui.dart';
import 'package:lonora/app/router.dart' show rootNavigatorKey;
import 'package:lonora/core/realtime/lonora_event.dart';
import 'package:lonora/design/design.dart';
import 'package:lonora/features/voice/call_overlay.dart';
import 'package:lonora/features/voice/call_transcript.dart';
import 'package:lonora/features/voice/voice_api.dart';
import 'package:lonora/l10n/l10n.dart';
import 'package:lonora/state/app_state.dart';

import '../../design/harness.dart';
import '../../platform/platform_harness.dart';
import 'voice_fakes.dart';

final now = DateTime.utc(2026, 11, 27, 10, 0, 0);

List<VoiceExchange> exchanges(String locale) => locale == 'ar'
    ? const [
        VoiceExchange(
          id: 'input:i1',
          side: VoiceSide.input,
          text: 'كيف حال الذهب اليوم؟',
        ),
        VoiceExchange(
          id: 'output:o1',
          side: VoiceSide.output,
          text: 'ارتفع الذهب 1% إلى 2,400 دولار، والأمر المعلّق ما زال ينتظر قرارك.',
        ),
        VoiceExchange(
          id: 'input:i2',
          side: VoiceSide.input,
          text: 'And the EURUSD position?',
        ),
      ]
    : const [
        VoiceExchange(
          id: 'input:i1',
          side: VoiceSide.input,
          text: 'How is gold doing today?',
        ),
        VoiceExchange(
          id: 'output:o1',
          side: VoiceSide.output,
          text: 'Gold is up 1% at 2,400, and the pending order still waits for you.',
        ),
        VoiceExchange(
          id: 'input:i2',
          side: VoiceSide.input,
          text: 'وماذا عن صفقة اليورو؟',
        ),
      ];

VoiceCallState talking(String locale) => VoiceCallState(
  phase: CallPhase.connected,
  agentId: 'a-sara',
  threadId: 't-sara',
  startedAt: now.subtract(const Duration(seconds: 80)),
  connectedAt: now.subtract(const Duration(seconds: 72)),
  speaking: true,
  level: 0.55,
  transcript: exchanges(locale),
);

void main() {
  setUpAll(setUpPlatformTests);

  Future<void> pumpView(
    WidgetTester tester, {
    required VoiceCallState state,
    String locale = 'en',
    bool dark = false,
    bool open = false,
    VoidCallback? onTranscript,
  }) async {
    setPlatformViewport(tester);
    final store = voiceStore();
    await tester.pumpWidget(
      platformApp(
        store: store,
        dark: dark,
        locale: locale,
        home: VoiceCallView(
          state: state,
          agent: store.state.shell.agents['a-sara'],
          now: now,
          animate: false,
          transcriptOpen: open,
          onTranscript: onTranscript,
        ),
      ),
    );
    await tester.pump(const Duration(milliseconds: 400));
  }

  for (final v in platformVariants) {
    testWidgets('golden: the transcript open ${v.name}', (tester) async {
      await withRealShadows(() async {
        await pumpView(
          tester,
          state: talking(v.locale),
          locale: v.locale,
          dark: v.dark,
          open: true,
          onTranscript: () {},
        );
        await expectLater(
          find.byType(WidgetsApp),
          matchesGoldenFile('goldens/call_transcript_${v.name}.png'),
        );
      });
    });
  }

  testWidgets('no «Transcript» before anything was said', (tester) async {
    await pumpView(tester, state: talking('en').copyWith(transcript: const []));
    expect(find.text('Transcript'), findsNothing);
  });

  for (final locale in ['ar', 'en']) {
    testWidgets('«Transcript» opens to who said what, each line in its own '
        'direction ($locale)', (tester) async {
      final semantics = tester.ensureSemantics();
      var toggles = 0;
      final l10n = platformL10n..setLocale(Locale(locale));
      final title = l10n.t('vc_transcript');
      await pumpView(
        tester,
        state: talking(locale),
        locale: locale,
        onTranscript: () => toggles++,
      );
      // Closed: the row alone, a button that says it is collapsed.
      expect(find.text(exchanges(locale).first.text), findsNothing);
      final row = find.bySemanticsLabel(title);
      expect(
        tester.getSemantics(row).flagsCollection.isExpanded,
        Tristate.isFalse,
      );
      expect(tester.getSize(row).height, greaterThanOrEqualTo(48));
      await tester.tap(row);
      expect(toggles, 1);

      await pumpView(
        tester,
        state: talking(locale),
        locale: locale,
        open: true,
        onTranscript: () => toggles++,
      );
      expect(
        tester
            .getSemantics(find.bySemanticsLabel(title))
            .flagsCollection
            .isExpanded,
        Tristate.isTrue,
      );
      final all = exchanges(locale);
      for (final e in all) {
        final text = tester.widget<Text>(find.text(e.text));
        // Arabic reads right to left, English left to right, whatever the interface.
        expect(
          text.textDirection,
          isRtlText(e.text) ? TextDirection.rtl : TextDirection.ltr,
          reason: e.text,
        );
      }
      expect(find.text(l10n.t('you')), findsNWidgets(2));
      expect(
        find.text('Sara'),
        findsNWidgets(2),
      ); // the name under the avatar, and the line
      await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
      await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
      semantics.dispose();
    });
  }

  testWidgets('text at 1.3×: the open transcript fits', (tester) async {
    tester.platformDispatcher.textScaleFactorTestValue = 1.3;
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
    for (final locale in ['ar', 'en']) {
      await pumpView(
        tester,
        state: talking(locale),
        locale: locale,
        open: true,
      );
      expect(tester.takeException(), isNull);
    }
  });

  testWidgets('the call page: the transcript arrives live and opens', (
    tester,
  ) async {
    setPlatformViewport(tester);
    final store = voiceStore();
    late FakeTransport transport;
    final feed = StreamController<LonoraEvent>.broadcast();
    addTearDown(feed.close);
    final api = FakeApi()
      ..on('GET /voice/status', (_) => {'transport_configured': true})
      ..on('GET /trading/approvals', (_) => const []);
    final controller = VoiceCallController(
      api: () => api,
      store: () => store,
      transport: (callbacks, client) =>
          transport = FakeTransport(callbacks, client),
      microphone: () async => MicPermission.granted,
      keepAwake: (_) async {},
      showOngoing: (_) async {},
      hideOngoing: () async {},
      proximity: (_) async {},
      events: () => feed.stream,
      endedLinger: const Duration(milliseconds: 100),
      approvalsEvery: const Duration(hours: 1),
      snapshotEvery: const Duration(hours: 1),
    );
    platformL10n.setLocale(const Locale('en'));
    await tester.pumpWidget(
      StoreProvider<AppState>(
        store: store,
        child: MaterialApp(
          navigatorKey: rootNavigatorKey,
          locale: const Locale('en'),
          supportedLocales: L10n.supportedLocales,
          localizationsDelegates: [
            platformL10n.delegate,
            GlobalMaterialLocalizations.delegate,
            GlobalWidgetsLocalizations.delegate,
            GlobalCupertinoLocalizations.delegate,
            ...FLocalizations.localizationsDelegates,
          ],
          theme: lnMaterialTheme(
            LnPalette.light,
            fontFamily: testFontFamily,
            fontFamilyFallback: testFontFallback,
          ),
          builder: (context, child) => LnTheme(
            data: testTheme(Brightness.light),
            child: FTheme(
              data: lnForuiTheme(LnPalette.light),
              child: FToaster(
                child: Stack(
                  fit: StackFit.expand,
                  children: [
                    child!,
                    CallPresenter(controller: controller),
                  ],
                ),
              ),
            ),
          ),
          home: const Center(child: Text('conversation')),
        ),
      ),
    );
    await controller.start(agentId: 'a-sara', threadId: 't-sara');
    transport.sessionId = 's1';
    transport.callbacks.onConnected();
    await settle(tester);
    expect(find.text('Transcript'), findsNothing);

    feed.add(
      const LonoraEvent(
        cursor: 7,
        kind: 'voice.transcript',
        payload: {
          'session_id': 's1',
          'channel': 'output',
          'event_id': 'o1',
          'start_ms': 10,
          'end_ms': 90,
          'delta': 'Gold is up 1%.',
        },
      ),
    );
    await settle(tester);
    await tester.tap(find.text('Transcript'));
    await settle(tester);
    expect(find.text('Gold is up 1%.'), findsOneWidget);

    await tester.tap(find.bySemanticsLabel(platformL10n.t('endCall')));
    await settle(tester);
    await tester.pump(const Duration(seconds: 3));
    await settle(tester);
    controller.dispose();
  });
}

/// The call page's avatar animates for ever: let transitions finish instead of settling.
Future<void> settle(WidgetTester tester) async {
  for (var i = 0; i < 4; i++) {
    await tester.pump(const Duration(milliseconds: 200));
  }
}
