// The agent's status line in a direct agent conversation: one line under the name capsule, from
// the conversation's one `GET /agents/{id}/state` read that the pill shares; while a trading
// agent's safety pill shows, the line gives way. With «حالة الوكيل التفصيلية» off (the default) it
// shows only for a problem, what waits for the owner and a running watch or task (not a device
// authorization on its own); on, always. A failed read takes it away until a read succeeds. Text
// only (no tone dot, no capsule), one line ellipsized, read by TalkBack as «الحالة: …» in a live
// region. Every agent's conversation reads it, a non-trading agent's without the pill and without
// its accounts; a group's and the inbox read nothing. The header's height, fade and loading
// placeholders make room for it. It only reads. English (LTR) and Arabic (RTL), 130 % and 200 %
// text, goldens of the line.
import 'dart:async';
import 'dart:io';

import 'package:async_redux/async_redux.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart' show RenderParagraph;
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/app/services.dart';
import 'package:lonora/core/api/api_client.dart';
import 'package:lonora/core/api/api_error.dart';
import 'package:lonora/core/json.dart';
import 'package:lonora/core/models/models.dart';
import 'package:lonora/core/storage/local_store.dart';
import 'package:lonora/design/design.dart';
import 'package:lonora/features/conversation/agent_status_line.dart';
import 'package:lonora/features/conversation/conversation_composer.dart';
import 'package:lonora/features/conversation/conversation_header.dart';
import 'package:lonora/features/conversation/conversation_screen.dart';
import 'package:lonora/features/conversation/conversation_strings.dart';
import 'package:lonora/features/conversation/safety_pill.dart';
import 'package:lonora/features/trading/trading_strings.dart';
import 'package:lonora/l10n/l10n.dart';
import 'package:lonora/state/app_state.dart';

import '../../design/fonts.dart';
import '../../design/harness.dart';
import 'conversation_harness.dart';

late L10n l10n;
late FakeApi fake;

const _statePath = '/agents/$agentId/state';

/// A research agent: no safety pill.
Agent _research() => Agent.fromJson({
  'id': agentId,
  'name': 'Atlas',
  'avatar': 'orb',
  'color': 'blue',
  'template': 'research',
});

/// A trading agent on account A that asks first: the pill's agent.
Agent _trader() => Agent.fromJson({
  'id': agentId,
  'name': 'Atlas',
  'avatar': 'orb',
  'color': 'blue',
  'trading_mode': 'ask',
  'trading_account_id': 'acc-a',
  'trading_symbol': 'XAUUSD',
});

/// A watch on XAUUSD, until [expires] when given.
Json _watch({String? expires}) => {
  'id': 'w-1',
  'kind': 'price',
  'symbol': 'XAUUSD',
  'condition': 'above',
  'level': '2400',
  'expires_at': expires,
};

/// AgentLiveState JSON: idle by default.
Json _live({
  String state = 'idle',
  String? phase,
  List<Json> watches = const [],
  int? watchCount,
  List<Json> tasks = const [],
  Json? readiness,
  List<Json> authorities = const [],
}) => {
  'agent_id': agentId,
  'observed_at': '2026-11-27T09:00:00+00:00',
  'state': state,
  'phase': phase ?? state,
  'pending_approval_count': 0,
  'watch_count': watchCount ?? watches.length,
  'watches': watches,
  'tasks': tasks,
  'health': <Json>[],
  'account_authorities': authorities,
  'trading_readiness': readiness,
};

/// The agent monitors XAUUSD (and [more] other markets).
Json _monitoring({String? expires, int more = 0}) => _live(
  state: 'waiting',
  phase: 'monitoring',
  watches: [_watch(expires: expires)],
  watchCount: 1 + more,
);

/// One unconfirmed buy: the pill shows.
Json _uncertain() => _live(
  state: 'action_required',
  phase: 'uncertain',
  readiness: {
    'presentation_only': true,
    'observed_at': '2026-11-27T09:00:00+00:00',
    'state': 'uncertain',
    'params': {'count': 1, 'symbol': 'XAUUSD'},
    'trading_mode': 'ask',
    'has_trading_account': true,
    'level': 'supervised',
    'grants': <Json>[],
    'unresolved_operations': [
      {
        'operation_id': 'op-1',
        'account_id': 'acc-a',
        'symbol': 'XAUUSD',
        'action': 'buy',
        'status': 'ambiguous',
        'submitted_at': '2026-11-27T09:00:00+00:00',
        'this_agent': true,
        'resolve_card': null,
      },
    ],
    'unresolved_count': 1,
  },
);

AppState _state({Agent? agent, bool detailed = false}) {
  final s = signedIn(
    conversationState(
      agent: agent ?? _research(),
      messages: [
        message('m1', 1, 'user', 'How is gold?', at(0)),
        message('m2', 2, 'assistant', 'Gold opened flat.', at(1)),
      ],
    ),
  );
  return s.copyWith(
    prefs: s.prefs.copyWith(chatPrefs: ChatPrefs(detailedStatus: detailed)),
  );
}

/// «حالة الوكيل التفصيلية» switched while the conversation is open.
class _Detailed extends ReduxAction<AppState> {
  _Detailed(this.on);
  final bool on;

  @override
  AppState reduce() => state.copyWith(
    prefs: state.prefs.copyWith(
      chatPrefs: state.prefs.chatPrefs.copyWith(detailedStatus: on),
    ),
  );
}

Future<Store<AppState>> _pump(
  WidgetTester tester, {
  required Object? Function() live,
  AppState? state,
  String locale = 'en',
  Brightness brightness = Brightness.light,
  double textScale = 1,
  Future<Object?>? messages,
}) async {
  setGoldenViewport(tester);
  final s = state ?? _state();
  serveThread(fake, s);
  if (messages != null) {
    fake.answers['GET /threads/$threadId/messages'] = (_) => messages;
  }
  fake.answers['GET $_statePath'] = (_) => live();
  final store = Store<AppState>(initialState: s);
  await tester.pumpWidget(
    conversationApp(
      store: store,
      l10n: l10n,
      locale: locale,
      brightness: brightness,
      textScale: textScale,
      child: const ConversationScreen(threadId: threadId),
    ),
  );
  await tester.pump(const Duration(milliseconds: 100));
  await tester.pump(const Duration(milliseconds: 400));
  return store;
}

Finder get _line => find.byKey(const ValueKey('agent-status-line'));
Finder get _pill => find.byKey(const ValueKey('safety-pill'));

int _stateReads() => fake.calls.where((c) => c.path == _statePath).length;

int _accountReads() =>
    fake.calls.where((c) => c.path == '/trading/connections').length;

/// The line only reads: the one write is the conversation's own read mark.
void _expectReadsOnly() {
  for (final c in fake.calls) {
    if (c.method == 'POST' && c.path == '/threads/$threadId/read') continue;
    expect(c.method, 'GET', reason: '${c.method} ${c.path}');
  }
}

/// The transcript's top padding (where the first message starts).
double _listTop(WidgetTester tester) =>
    (tester.widget<ListView>(find.byType(ListView)).padding! as EdgeInsets).top;

/// The line's text as drawn.
Text _text(WidgetTester tester) => tester.widget<Text>(
  find.descendant(of: _line, matching: find.byType(Text)),
);

void main() {
  setUpAll(() async {
    await loadAppFonts();
    l10n = await L10n.load();
    registerConversationStrings(l10n);
    registerTradingStrings(l10n);
    if (!sl.isRegistered<LocalStore>()) {
      final dir = await Directory.systemTemp.createTemp('lonora_status_test');
      sl.registerSingleton<LocalStore>(LocalStore.at(dir));
    }
  });
  setUp(() => fake = registerFakeApi());
  tearDown(() async {
    if (sl.isRegistered<ApiClient>()) await sl.unregister<ApiClient>();
    ConversationComposerState.clearDrafts();
  });

  group('when it shows', () {
    test('on: always', () {
      for (final state in ['idle', 'working', 'waiting']) {
        expect(agentStatusShown(_live(state: state), detailed: true), isTrue);
      }
    });

    test('off: a problem, what waits for the owner, a running watch or '
        'task; never a bare state nor a grant on its own', () {
      bool off(Json state) => agentStatusShown(state, detailed: false);
      for (final state in ['paused', 'degraded', 'action_required']) {
        expect(off(_live(state: state)), isTrue, reason: state);
      }
      expect(off(_uncertain()), isTrue);
      expect(off(_monitoring()), isTrue);
      expect(
        off(
          _live(
            state: 'working',
            tasks: [
              {'id': 'task-1', 'title': 'Weekly report', 'status': 'running'},
            ],
          ),
        ),
        isTrue,
      );
      for (final state in ['idle', 'working', 'waiting']) {
        expect(off(_live(state: state)), isFalse, reason: state);
      }
      expect(
        off(
          _live(
            authorities: [
              {'account_id': 'acc-a', 'review_status': 'failed'},
            ],
          ),
        ),
        isFalse,
        reason: 'no grant line',
      );
    });

    test('a device authorization on its own never has one, on or off; with a '
        'card, or a task that waits on the owner, it shows', () {
      // The server's state when the agent waits only for a device authorization, which the
      // owner cannot settle in this app.
      final device = {
        ..._live(state: 'action_required'),
        'reason_code': 'device_authorization_required',
        'pending_authorization_count': 1,
        'pending_card_id': null,
      };
      for (final detailed in [false, true]) {
        bool shown(Json state) => agentStatusShown(state, detailed: detailed);
        expect(shown(device), isFalse, reason: 'detailed: $detailed');
        expect(
          shown({
            ...device,
            'watches': [_watch()],
            'watch_count': 1,
          }),
          isFalse,
          reason: 'detailed: $detailed',
        );
        // A failed task the agent reconciles itself.
        expect(
          shown({
            ...device,
            'tasks': [
              {
                'id': 'task-1',
                'title': 'Weekly report',
                'status': 'failed',
                'recovery': 'reconcile',
              },
            ],
          }),
          isFalse,
          reason: 'detailed: $detailed',
        );
        // Held for the owner's direction, or failed and waiting on him: ranked below the
        // device authorization by the server, still his to decide here.
        for (final task in [
          {'status': 'waiting', 'waiting_reason': 'owner_attention'},
          {'status': 'failed', 'recovery': 'owner'},
          {'status': 'failed', 'recovery': 'modify_plan'},
        ]) {
          expect(
            shown({
              ...device,
              'tasks': [
                {'id': 'task-1', 'title': 'Weekly report', ...task},
              ],
            }),
            isTrue,
            reason: 'detailed: $detailed, $task',
          );
        }
        expect(
          shown({...device, 'pending_card_id': 'card-1'}),
          isTrue,
          reason: 'detailed: $detailed',
        );
        expect(
          shown({
            ..._live(state: 'action_required'),
            'reason_code': 'owner_card_required',
            'pending_card_id': 'card-1',
          }),
          isTrue,
          reason: 'detailed: $detailed',
        );
      }
    });
  });

  group('line', () {
    for (final locale in ['en', 'ar']) {
      testWidgets(
        'a research agent: the line under the name, no pill, no accounts read '
        '($locale)',
        (tester) async {
          final handle = tester.ensureSemantics();
          final now = DateTime.now();
          final expires = DateTime(now.year, now.month, now.day, 23, 59);
          final live = _monitoring(expires: expires.toIso8601String());
          await _pump(tester, live: () => live, locale: locale);
          expect(_stateReads(), 1);
          expect(_line, findsOneWidget);
          final line = agentStatusLine(live, locale, DateTime.now());
          expect(
            line,
            locale == 'en'
                ? startsWith('Monitoring ${isolate('XAUUSD')} until ')
                : startsWith('يراقب ${isolate('XAUUSD')} حتى '),
          );
          if (locale == 'ar') expect(line, contains('١١:٥٩'));
          expect(_text(tester).data, line);
          expect(_pill, findsNothing);
          // Under the name capsule, centred, in the line's direction.
          final capsule = tester.getRect(find.byType(TitleCapsule));
          final rect = tester.getRect(_line);
          expect(rect.top, greaterThanOrEqualTo(capsule.bottom));
          expect(rect.center.dx, closeTo(capsule.center.dx, 1));
          expect(
            Directionality.of(tester.element(_line)),
            locale == 'ar' ? TextDirection.rtl : TextDirection.ltr,
          );
          // TalkBack: «الحالة: …», announced again when it changes; the text is not read twice.
          final label = l10n.t('conv_status', [line]);
          expect(label, locale == 'en' ? 'Status: $line' : 'الحالة: $line');
          expect(
            find.semantics.byLabel(label).evaluate().single.getSemanticsData(),
            isSemantics(label: label, isLiveRegion: true),
          );
          expect(find.bySemanticsLabel(line), findsNothing);
          await tester.pump(AgentReadiness.every);
          expect(_stateReads(), 2);
          expect(_accountReads(), 0, reason: 'no pill: no accounts');
          _expectReadsOnly();
          handle.dispose();
        },
      );
    }

    testWidgets('plain text as readable as the pill\'s: no dot, no capsule', (
      tester,
    ) async {
      await _pump(tester, live: _monitoring);
      final style = _text(tester).style!;
      final c = tester.element(_line).ln.colors;
      expect(style.fontSize, greaterThanOrEqualTo(12));
      expect(style.color, c.fg);
      expect(_text(tester).maxLines, 1);
      expect(_text(tester).overflow, TextOverflow.ellipsis);
      // Its band holds the text alone: no dot, no fill, no border.
      final band = find.ancestor(of: _line, matching: find.byType(Padding));
      for (final type in [DecoratedBox, Container, Icon]) {
        expect(
          find.descendant(of: band.first, matching: find.byType(type)),
          findsNothing,
          reason: '$type',
        );
      }
    });

    testWidgets(
      'a trading agent: while the pill shows the line gives way; once '
      'it goes the line shows, from one read',
      (tester) async {
        var live = _uncertain;
        await _pump(
          tester,
          state: _state(agent: _trader()),
          live: () => live(),
        );
        expect(_pill, findsOneWidget);
        expect(_line, findsNothing);
        final context = tester.element(find.byType(ConversationScreen));
        expect(
          _listTop(tester),
          conversationHeaderExtent(context, safety: true, status: false),
        );
        expect(_stateReads(), 1);
        expect(_accountReads(), 1);
        live = () => _monitoring();
        await tester.pump(AgentReadiness.every);
        await tester.pump(const Duration(milliseconds: 100));
        expect(_stateReads(), 2, reason: 'one read for the pill and the line');
        expect(_pill, findsNothing);
        expect(_line, findsOneWidget);
        expect(
          _listTop(tester),
          conversationHeaderExtent(context, safety: false, status: true),
        );
        _expectReadsOnly();
      },
    );

    testWidgets('a failed read takes the line away until a read succeeds', (
      tester,
    ) async {
      var fail = false;
      await _pump(
        tester,
        live: () => fail ? throw ApiError.network() : _monitoring(),
      );
      final context = tester.element(find.byType(ConversationScreen));
      expect(_line, findsOneWidget);

      fail = true;
      await tester.pump(AgentReadiness.every);
      await tester.pump();
      expect(_stateReads(), 2);
      expect(_line, findsNothing);
      expect(_listTop(tester), conversationHeaderExtent(context));

      fail = false;
      await tester.pump(AgentReadiness.every);
      await tester.pump();
      expect(_stateReads(), 3);
      expect(_line, findsOneWidget);
      expect(_listTop(tester), conversationHeaderExtent(context, status: true));
      _expectReadsOnly();
    });

    testWidgets('off, an idle agent has none and a paused one has its line; '
        'on, it always shows', (tester) async {
      var live = _live();
      final store = await _pump(tester, live: () => live);
      final context = tester.element(find.byType(ConversationScreen));
      expect(_stateReads(), 1);
      expect(_line, findsNothing);
      expect(_listTop(tester), conversationHeaderExtent(context));

      live = _live(state: 'paused');
      await tester.pump(AgentReadiness.every);
      await tester.pump();
      expect(_line, findsOneWidget);
      expect(_text(tester).data, agentStatusText('en').paused);
      expect(_listTop(tester), conversationHeaderExtent(context, status: true));

      live = _live();
      await tester.pump(AgentReadiness.every);
      await tester.pump();
      expect(_line, findsNothing);
      expect(_listTop(tester), conversationHeaderExtent(context));

      await store.dispatchAndWait(_Detailed(true));
      await tester.pump();
      expect(_line, findsOneWidget);
      expect(_text(tester).data, agentStatusText('en').idle);
      expect(_listTop(tester), conversationHeaderExtent(context, status: true));
      expect(_stateReads(), 3, reason: 'the switch reads nothing more');
    });

    for (final scale in [1.3, 2.0]) {
      testWidgets('one line that fits at ${(scale * 100).round()} % text, and '
          'the transcript starts under it', (tester) async {
        for (final locale in ['en', 'ar']) {
          await _pump(
            tester,
            live: () => _monitoring(expires: '2026-12-31T17:00:00', more: 2),
            locale: locale,
            textScale: scale,
          );
          expect(tester.takeException(), isNull);
          final context = tester.element(_line);
          final rect = tester.getRect(_line);
          // One line of the small text at this size (the text engine rounds it to whole dp),
          // whichever fonts its words fall back to.
          expect(
            rect.height,
            closeTo(AgentStatusLine.lineHeight(context), 0.5),
          );
          expect(rect.left, greaterThanOrEqualTo(LnSpace.pageGutter));
          expect(
            rect.right,
            lessThanOrEqualTo(goldenSize.width - LnSpace.pageGutter),
          );
          expect(
            rect.top,
            greaterThanOrEqualTo(
              tester.getRect(find.byType(TitleCapsule)).bottom,
            ),
          );
          final paragraph = tester.renderObject<RenderParagraph>(
            find.descendant(of: _line, matching: find.byType(RichText)),
          );
          if (scale == 2) {
            expect(
              paragraph.didExceedMaxLines,
              isTrue,
              reason: 'long at 200 %',
            );
          }
          expect(
            _listTop(tester),
            conversationHeaderExtent(context, status: true),
          );
          expect(_listTop(tester), closeTo(rect.bottom + 22, 0.5));
          await tester.pumpWidget(const SizedBox());
        }
      });
    }

    testWidgets('the header hides the transcript down to the line', (
      tester,
    ) async {
      await _pump(tester, live: _monitoring);
      final fade = find.descendant(
        of: find.byType(ConversationHeader),
        matching: find.byWidgetPredicate(
          (w) =>
              w is DecoratedBox &&
              w.decoration is BoxDecoration &&
              (w.decoration as BoxDecoration).gradient is LinearGradient,
        ),
      );
      final box = tester.getRect(fade);
      final gradient =
          (tester.widget<DecoratedBox>(fade).decoration as BoxDecoration)
                  .gradient!
              as LinearGradient;
      final line = tester.getRect(_line);
      expect(box.top, 0);
      expect(box.height, closeTo(line.bottom + 64, 0.01));
      expect(gradient.stops![1] * box.height, closeTo(line.bottom, 0.01));
    });

    testWidgets('the loading placeholders start under the line', (
      tester,
    ) async {
      final base = _state();
      final loading = base.withThread(
        base.thread(threadId).copyWith(messages: const [], loaded: false),
      );
      // The snapshot is still on its way when the state read lands.
      await _pump(
        tester,
        state: loading,
        live: _monitoring,
        messages: Completer<Object?>().future,
      );
      expect(_line, findsOneWidget);
      final first = find.byWidgetPredicate(
        (w) =>
            w is Container &&
            w.constraints ==
                const BoxConstraints.tightFor(width: 200, height: 44),
      );
      expect(first, findsOneWidget);
      expect(
        tester.getRect(first).top,
        closeTo(tester.getRect(_line).bottom + 22, 0.01),
      );
    });

    testWidgets('the inbox reads no agent state', (tester) async {
      final base = _state();
      final inbox = base.withThread(
        base
            .thread(threadId)
            .copyWith(
              thread: Thread.fromJson({
                'id': threadId,
                'title': '',
                'options': {'web_search': false},
              }),
            ),
      );
      await _pump(tester, state: inbox, live: _monitoring);
      await tester.pump(AgentReadiness.every);
      expect(_line, findsNothing);
      expect(fake.calls.where((c) => c.path.endsWith('/state')), isEmpty);
    });
  });

  group('goldens', () {
    for (final (brightness, locale) in [
      (Brightness.light, 'ar'),
      (Brightness.dark, 'ar'),
      (Brightness.light, 'en'),
      (Brightness.dark, 'en'),
    ]) {
      final name = '${brightness.name}_$locale';
      testWidgets('line $name', (tester) async {
        await withRealShadows(() async {
          await _pump(
            tester,
            live: () => _monitoring(more: 1),
            locale: locale,
            brightness: brightness,
          );
          await expectLater(
            find.byType(MaterialApp),
            matchesGoldenFile('goldens/status_line_$name.png'),
          );
        });
      });
    }
  });
}
