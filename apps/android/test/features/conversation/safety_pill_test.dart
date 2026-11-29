// The safety pill of a trading agent's conversation and its sheet: shown only while an
// operation's broker result is unconfirmed, one per agent thread (never a group's nor a
// research agent's), read from `GET /agents/{id}/state` every 15 s while the conversation is
// on screen with the app in the front and again after a trading, task or watch event (a
// research agent's for its status line, without its accounts); a failed read keeps the last
// line. The sheet lists the signed grants and, under «بانتظار تأكيد الوسيط», the
// operations (each item named by its account when the owner has several); «حسم» rests this
// conversation on the card (its row or the message drawing it) or opens the card's own, and
// its rows lead to the account's outage page and the agent's mandate. The sheet closes with
// its conversation. It only reads: nothing is posted. English (LTR) and Arabic (RTL),
// semantics, 48 dp targets, goldens.
import 'dart:async';
import 'dart:io';

import 'package:async_redux/async_redux.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart' show RenderParagraph;
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:forui/forui.dart';
import 'package:go_router/go_router.dart';
import 'package:lonora/app/services.dart';
import 'package:lonora/core/api/api_client.dart';
import 'package:lonora/core/api/api_error.dart';
import 'package:lonora/core/json.dart';
import 'package:lonora/core/models/models.dart';
import 'package:lonora/core/realtime/lonora_event.dart';
import 'package:lonora/core/storage/local_store.dart';
import 'package:lonora/design/design.dart';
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

const _accountA = 'acc-a';
const _accountB = 'acc-b';
const _statePath = 'GET /agents/$agentId/state';

/// An agent that trades on account A and asks first.
Agent _trader() => Agent.fromJson({
  'id': agentId,
  'name': 'Atlas',
  'avatar': 'orb',
  'color': 'blue',
  'trading_mode': 'ask',
  'trading_account_id': _accountA,
  'trading_symbol': 'XAUUSD',
});

Json _operation(
  String id,
  String account, {
  String symbol = 'XAUUSD',
  String action = 'buy',
  String status = 'ambiguous',
  Json? card,
}) => {
  'operation_id': id,
  'account_id': account,
  'symbol': symbol,
  'action': action,
  'status': status,
  'submitted_at': '2026-11-27T09:00:00+00:00',
  'this_agent': true,
  'blocks': 'new_risk_on_this_symbol_or_ticket',
  'resolve_card': card,
};

Json _grant(String account, {List<String> symbols = const ['XAUUSD']}) => {
  'account_id': account,
  'symbol_scope': 'selected',
  'symbols': symbols,
  'actions': ['buy', 'sell', 'close_position'],
  'allow_manual_positions': false,
  'valid_until': null,
  'full_delegation': false,
};

Json _readiness({
  String state = 'uncertain',
  Json? params,
  List<Json> operations = const [],
  List<Json> grants = const [],
  int? count,
}) => {
  'presentation_only': true,
  'observed_at': '2026-11-27T09:00:00+00:00',
  'state': state,
  'params':
      params ??
      {
        'count': operations.length,
        'symbol': operations.isEmpty ? null : operations.first['symbol'],
      },
  'trading_mode': 'ask',
  'has_trading_account': true,
  'level': 'supervised',
  'grants': grants,
  'unresolved_operations': operations,
  'unresolved_count': count ?? operations.length,
};

Json _live(Json? readiness, {String agent = agentId}) => {
  'agent_id': agent,
  'observed_at': '2026-11-27T09:00:00+00:00',
  'state': 'idle',
  'phase': readiness == null ? 'idle' : 'uncertain',
  'pending_approval_count': 0,
  'watch_count': 0,
  'tasks': <Json>[],
  'health': <Json>[],
  'trading_readiness': readiness,
};

Json _connection(String id, String broker, String login) => {
  'id': id,
  'version': 1,
  'payload': {'provider': 'metaapi', 'enabled': true},
  'state': {
    'broker_identity': {
      'broker': broker,
      'login': login,
      'connection_version': 1,
    },
  },
};

/// One uncertain buy on account A (its card in thread t-2) and a grant on account B.
Json _twoAccounts() => _readiness(
  operations: [
    _operation(
      'op-1',
      _accountA,
      card: {
        'id': 'card-1',
        'thread_id': 't-2',
        'agent_id': agentId,
        'group_id': null,
        'timeline_seq': 7,
      },
    ),
  ],
  grants: [
    _grant(_accountB, symbols: ['EURUSD']),
  ],
);

AppState _state({Agent? agent}) => signedIn(
  conversationState(
    agent: agent ?? _trader(),
    messages: [
      message('m1', 1, 'user', 'How is gold?', at(0)),
      message('m2', 2, 'assistant', 'Gold opened flat.', at(1)),
    ],
  ),
);

void _serve({
  Object? Function(Object?)? state,
  List<Json> connections = const [],
}) {
  fake.answers[_statePath] = state ?? (_) => _live(_twoAccounts());
  fake.answers['GET /trading/connections'] = (_) => connections;
}

Future<Store<AppState>> _pump(
  WidgetTester tester, {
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

/// The conversation under a router, so the sheet's rows can open their pages; inside a
/// [ShellRoute] (as the app's tabs) with [shell], landed [around] a seq.
Future<GoRouter> _pumpRouted(
  WidgetTester tester, {
  AppState? state,
  bool shell = false,
  int? around,
}) async {
  setGoldenViewport(tester);
  final s = state ?? _state();
  serveThread(fake, s);
  final conversation = GoRoute(
    path: '/c',
    builder: (_, _) => ConversationScreen(threadId: threadId, around: around),
  );
  final other = GoRoute(path: '/other', builder: (_, _) => const Text('other'));
  final router = GoRouter(
    initialLocation: '/c',
    routes: [
      if (shell)
        ShellRoute(
          builder: (_, _, child) => child,
          routes: [conversation, other],
        )
      else
        conversation,
      GoRoute(
        path: '/settings/recovery',
        builder: (_, s) => Text('recovery ${s.uri.query}'),
      ),
      GoRoute(
        path: '/agent/:id/settings',
        builder: (_, s) => Text('settings ${s.pathParameters['id']}'),
      ),
      GoRoute(
        path: '/chats/thread/:id',
        builder: (_, s) =>
            Text('thread ${s.pathParameters['id']} ${s.uri.query}'),
      ),
    ],
  );
  l10n.setLocale(const Locale('en'));
  await tester.pumpWidget(
    StoreProvider<AppState>(
      store: Store<AppState>(initialState: s),
      child: MaterialApp.router(
        routerConfig: router,
        locale: const Locale('en'),
        supportedLocales: L10n.supportedLocales,
        localizationsDelegates: [
          l10n.delegate,
          GlobalMaterialLocalizations.delegate,
          GlobalWidgetsLocalizations.delegate,
          GlobalCupertinoLocalizations.delegate,
          ...FLocalizations.localizationsDelegates,
        ],
        builder: (context, app) => MediaQuery(
          data: MediaQuery.of(context).copyWith(disableAnimations: true),
          child: FTheme(
            data: lnForuiTheme(LnPalette.light),
            child: LnTheme(
              data: testTheme(Brightness.light),
              child: FToaster(child: app!),
            ),
          ),
        ),
      ),
    ),
  );
  await tester.pump(const Duration(milliseconds: 100));
  await tester.pump(const Duration(milliseconds: 400));
  return router;
}

Finder get _pill => find.byKey(const ValueKey('safety-pill'));

Future<void> _openSheet(WidgetTester tester) async {
  await tester.tap(_pill);
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 600));
}

int _stateReads() => fake.calls.where((c) => c.path.endsWith('/state')).length;

/// The pill and its sheet only read: the one write is the conversation's own read mark
/// (no order, run, webhook, decision or settlement).
void _expectReadsOnly() {
  for (final c in fake.calls) {
    if (c.method == 'POST' && c.path == '/threads/$threadId/read') continue;
    expect(c.method, 'GET', reason: '${c.method} ${c.path}');
  }
}

/// The app's lifecycle through [states], in order (Flutter checks each transition).
void _lifecycle(WidgetTester tester, List<AppLifecycleState> states) {
  for (final state in states) {
    tester.binding.handleAppLifecycleStateChanged(state);
  }
}

/// One uncertain buy on account A whose settle card is in this conversation.
Json _inThread({required int seq}) => _readiness(
  operations: [
    _operation(
      'op-1',
      _accountA,
      card: {
        'id': 'card-1',
        'thread_id': threadId,
        'agent_id': agentId,
        'group_id': null,
        'timeline_seq': seq,
      },
    ),
  ],
);

/// The operation's settle card (`GET /owner-actions?thread_id=`).
Json _settleCard({required int seq}) => {
  'id': 'card-1',
  'kind': 'settle_operation',
  'status': 'pending',
  'status_reason': null,
  'superseded_by': null,
  'source': 'system',
  'agent_id': agentId,
  'thread_id': threadId,
  'timeline_seq': seq,
  'facts': {
    'several_accounts': false,
    'operation': {
      'action': 'buy',
      'volume': '0.10',
      'symbol': 'XAUUSD',
      'by_agent_name': 'Atlas',
    },
  },
  'requires_passkey': false,
  'result': <String, Object?>{},
  'created_at': '2026-11-27T09:10:00Z',
  'updated_at': '2026-11-27T09:10:00Z',
};

/// The agent's message that draws the settle card as a trusted slot.
Message _slotMessage() => Message.fromJson({
  ...messageJson(
    id: 'm3',
    seq: 3,
    role: 'assistant',
    content: 'The broker has not confirmed the buy.',
    createdAt: at(3),
  ),
  'rich_content': {
    'version': 1,
    'parts': [
      {
        'type': 'ui',
        'document': {
          'v': 2,
          'kind': 'summary',
          'title': 'Unconfirmed',
          'facts': <String, Object?>{},
          'state': <String, Object?>{},
          'calc': <String, Object?>{},
          'blocks': [
            {'type': 'Slot', 'card': 'settle', 'record': 'card-1'},
          ],
          'fallback': 'Unconfirmed',
        },
      },
    ],
  },
});

/// Whether timeline row [key] is marked by the jump (its flash fill).
bool _flashed(WidgetTester tester, String key) {
  final row = find.byKey(ValueKey(key));
  final box = tester.widget<AnimatedContainer>(
    find.descendant(of: row, matching: find.byType(AnimatedContainer)).first,
  );
  final color = (box.decoration as BoxDecoration?)?.color;
  return color == tester.element(row).ln.colors.jumpFlash;
}

String _line(String locale, Json readiness, [String? Function(String)? name]) =>
    tradingReadinessLine(readiness, locale, DateTime.now(), name);

void main() {
  setUpAll(() async {
    await loadAppFonts();
    l10n = await L10n.load();
    registerConversationStrings(l10n);
    registerTradingStrings(l10n);
    if (!sl.isRegistered<LocalStore>()) {
      final dir = await Directory.systemTemp.createTemp('lonora_safety_test');
      sl.registerSingleton<LocalStore>(LocalStore.at(dir));
    }
  });
  setUp(() => fake = registerFakeApi());
  tearDown(() async {
    if (sl.isRegistered<ApiClient>()) await sl.unregister<ApiClient>();
    ConversationComposerState.clearDrafts();
  });

  group('pill', () {
    for (final locale in ['en', 'ar']) {
      testWidgets(
        'under the name only while an operation is unconfirmed ($locale)',
        (tester) async {
          var live = _live(_readiness(state: 'ask_me', params: const {}));
          _serve(state: (_) => live);
          await _pump(tester, locale: locale);
          expect(_stateReads(), 1);
          expect(_pill, findsNothing, reason: 'a settled mode has no pill');

          live = _live(_twoAccounts());
          await tester.pump(AgentReadiness.every);
          await tester.pump();
          expect(_pill, findsOneWidget);
          final line = _line(locale, _twoAccounts());
          expect(
            line,
            locale == 'en'
                ? contains('1 operation awaiting broker confirmation')
                : contains('عملية بانتظار تأكيد الوسيط'),
          );
          expect(
            find.descendant(of: _pill, matching: find.text(line)),
            findsOneWidget,
          );
          expect(
            Directionality.of(tester.element(_pill)),
            locale == 'ar' ? TextDirection.rtl : TextDirection.ltr,
          );
          // Under the name capsule, centred.
          final capsule = tester.getRect(find.byType(TitleCapsule));
          final pill = tester.getRect(_pill);
          expect(pill.top, greaterThanOrEqualTo(capsule.bottom));
          expect(pill.center.dx, closeTo(capsule.center.dx, 1));
          _expectReadsOnly();
        },
      );
    }

    testWidgets('a 48 dp button that says what it opens', (tester) async {
      final handle = tester.ensureSemantics();
      _serve();
      await _pump(tester);
      final size = tester.getSize(_pill);
      expect(size.height, greaterThanOrEqualTo(48));
      expect(size.width, greaterThanOrEqualTo(48));
      final text = tradingSafetyText('en');
      final label = '${text.open}: ${_line('en', _twoAccounts())}';
      final node = find.semantics.byLabel(label);
      expect(
        node.evaluate().single.getSemanticsData(),
        isSemantics(
          label: label,
          isButton: true,
          isFocusable: true,
          hasTapAction: true,
          hasFocusAction: true,
        ),
      );
      // The line is read once, as the button's label.
      expect(find.bySemanticsLabel(_line('en', _twoAccounts())), findsNothing);
      tester.semantics.tap(node);
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 600));
      expect(find.text(text.title), findsOneWidget);
      handle.dispose();
    });

    testWidgets(
      'two lines at most at 200 % text, and the transcript starts under it',
      (tester) async {
        _serve();
        await _pump(tester, textScale: 2);
        expect(tester.takeException(), isNull);
        final context = tester.element(_pill);
        final slot = SafetyPill.slotHeight(context);
        expect(tester.getSize(_pill).height, slot);
        expect(slot, greaterThan(48));
        // The line wraps to two lines at most, and its capsule fits inside the slot.
        final text = tester.widget<Text>(
          find.descendant(of: _pill, matching: find.byType(Text)),
        );
        expect(text.maxLines, 2);
        final paragraph = tester.renderObject<RenderParagraph>(
          find.descendant(of: _pill, matching: find.byType(RichText)),
        );
        expect(paragraph.didExceedMaxLines, isTrue, reason: 'long at 200 %');
        final capsule = tester.getRect(
          find
              .descendant(
                of: _pill,
                matching: find.byWidgetPredicate(
                  (w) => w is Container && w.decoration is ShapeDecoration,
                ),
              )
              .first,
        );
        final band = tester.getRect(_pill);
        expect(capsule.top, greaterThanOrEqualTo(band.top));
        expect(capsule.bottom, lessThanOrEqualTo(band.bottom));
        expect(capsule.left, greaterThanOrEqualTo(0));
        expect(
          capsule.right,
          lessThanOrEqualTo(tester.view.physicalSize.width),
        );
        final list = tester.widget<ListView>(find.byType(ListView));
        expect(
          (list.padding! as EdgeInsets).top,
          conversationHeaderExtent(context) + SafetyPill.extent(context),
        );
      },
    );

    testWidgets('a group conversation has none and reads no agent state', (
      tester,
    ) async {
      _serve();
      final base = _state();
      final group = Group.fromJson({
        'id': 'group-1',
        'version': 1,
        'payload': {
          'name': 'Desk',
          'member_ids': [agentId],
        },
      });
      final state = base
          .copyWith(shell: base.shell.copyWith(groups: {group.id: group}))
          .withThread(
            base
                .thread(threadId)
                .copyWith(
                  thread: Thread.fromJson({
                    'id': threadId,
                    'group_id': group.id,
                    'options': {'web_search': false},
                  }),
                ),
          );
      await _pump(tester, state: state);
      await tester.pump(AgentReadiness.every);
      expect(_pill, findsNothing);
      expect(_stateReads(), 0);
    });

    testWidgets(
      'a research agent\'s conversation has none and reads no accounts',
      (tester) async {
        // Its state (read for its status line) has an unconfirmed operation all the same.
        _serve();
        final research = Agent.fromJson({
          'id': agentId,
          'name': 'Atlas',
          'avatar': 'orb',
          'color': 'blue',
          'template': 'research',
        });
        await _pump(tester, state: _state(agent: research));
        await tester.pump(AgentReadiness.every);
        expect(_pill, findsNothing);
        expect(_stateReads(), 2);
        expect(
          fake.calls.where((c) => c.path == '/trading/connections'),
          isEmpty,
        );
        _expectReadsOnly();
      },
    );

    testWidgets('the loading placeholders start under the pill', (
      tester,
    ) async {
      _serve();
      final base = _state();
      final loading = base.withThread(
        base.thread(threadId).copyWith(messages: const [], loaded: false),
      );
      // The snapshot is still on its way when the state read lands.
      await _pump(
        tester,
        state: loading,
        messages: Completer<Object?>().future,
      );
      expect(_pill, findsOneWidget);
      final first = find.byWidgetPredicate(
        (w) =>
            w is Container &&
            w.constraints ==
                const BoxConstraints.tightFor(width: 200, height: 44),
      );
      expect(first, findsOneWidget);
      expect(
        tester.getRect(first).top,
        greaterThanOrEqualTo(tester.getRect(_pill).bottom),
      );
    });

    testWidgets('never another agent\'s state', (tester) async {
      _serve(state: (_) => _live(_twoAccounts(), agent: 'agent-2'));
      await _pump(tester);
      expect(_stateReads(), 1);
      expect(_pill, findsNothing);
    });

    testWidgets('offline from the start: no pill, nothing shown', (
      tester,
    ) async {
      _serve(state: (_) => throw ApiError.network());
      await _pump(tester);
      expect(_pill, findsNothing);
      expect(find.text(l10n.t('network')), findsNothing);
      expect(tester.takeException(), isNull);
    });

    testWidgets('a failed read keeps the last line', (tester) async {
      var fail = false;
      _serve(
        state: (_) => fail ? throw ApiError.network() : _live(_twoAccounts()),
      );
      await _pump(tester);
      expect(_pill, findsOneWidget);
      fail = true;
      await tester.pump(AgentReadiness.every);
      await tester.pump();
      expect(_stateReads(), 2);
      expect(_pill, findsOneWidget);
    });

    testWidgets('reads every 15 s only while the app is in the front', (
      tester,
    ) async {
      _serve();
      await _pump(tester);
      expect(_stateReads(), 1);
      await tester.pump(AgentReadiness.every);
      expect(_stateReads(), 2);

      _lifecycle(tester, const [
        AppLifecycleState.inactive,
        AppLifecycleState.hidden,
        AppLifecycleState.paused,
      ]);
      await tester.pump(AgentReadiness.every * 3);
      expect(_stateReads(), 2, reason: 'no reads in the background');

      _lifecycle(tester, const [
        AppLifecycleState.hidden,
        AppLifecycleState.inactive,
        AppLifecycleState.resumed,
      ]);
      await tester.pump();
      await tester.pump();
      expect(_stateReads(), 3, reason: 'read again at once on return');
    });

    testWidgets('the names of several accounts come from the connections', (
      tester,
    ) async {
      _serve(
        state: (_) => _live(
          _readiness(
            state: 'on_its_own',
            params: const {
              'symbol_scope': 'selected',
              'symbols': ['XAUUSD'],
              'account_count': 1,
              'account_id': _accountB,
            },
            operations: [_operation('op-1', _accountA)],
          ),
        ),
        connections: [
          _connection(_accountA, 'Demo Broker', '1001'),
          _connection(_accountB, 'Demo Broker', '2002'),
        ],
      );
      await _pump(tester);
      final calls = fake.calls.map((c) => '${c.method} ${c.path}').toList();
      expect(calls, contains('GET /trading/connections'));
      expect(
        find.descendant(of: _pill, matching: find.textContaining('2002')),
        findsOneWidget,
        reason: 'the grant\'s account is named on the line',
      );
    });
  });

  group('sheet', () {
    for (final locale in ['en', 'ar']) {
      testWidgets('mandate, grants, then the operations awaiting the broker with «حسم» and '
          'recovery, each named by its account; the hint ($locale)', (tester) async {
        final handle = tester.ensureSemantics();
        _serve(
          connections: [
            _connection(_accountA, 'Demo Broker', '1001'),
            _connection(_accountB, 'Demo Broker', '2002'),
          ],
        );
        await _pump(tester, locale: locale);
        await _openSheet(tester);
        final text = tradingSafetyText(locale);
        expect(find.text(text.title), findsOneWidget);
        const a = 'Demo Broker · 1001';
        const b = 'Demo Broker · 2002';
        // The mandate, account B's grant, then «بانتظار تأكيد الوسيط» and account A's
        // operation (safety-pill.tsx).
        final mandate = find.text(mandateLine('ask', locale)!);
        final grant = find.text(
          '${isolate(b)}$dotSeparator${readinessGrantLine(_grant(_accountB, symbols: ['EURUSD']), locale, DateTime.now())}',
        );
        final heading = find.text(text.unresolved);
        final status = find.text(
          '${isolate(a)}$dotSeparator${operationStatusText('ambiguous', const {}, locale)}',
        );
        for (final f in [mandate, grant, heading, status]) {
          expect(f, findsOneWidget);
        }
        expect(find.text(text.grants), findsOneWidget);
        double top(Finder f) => tester.getTopLeft(f).dy;
        expect(top(mandate), lessThan(top(grant)));
        expect(top(grant), lessThan(top(heading)));
        expect(top(heading), lessThan(top(status)));
        final buy = locale == 'en' ? 'Buy' : 'شراء';
        expect(find.textContaining(buy), findsOneWidget);
        // Recovery for the account with an operation only, named.
        final recovery = find.text(l10n.t('rc_title'));
        expect(recovery, findsOneWidget);
        expect(top(status), lessThan(top(recovery)));
        expect(find.text(a), findsOneWidget, reason: 'recovery names A');
        expect(find.text(b), findsNothing, reason: 'B has nothing waiting');
        expect(find.text(text.uncertainHint), findsOneWidget);
        // «حسم» is a 48 dp button of its own that names its operation.
        final resolve = find.ancestor(
          of: find.text(l10n.t('conv_resolve')),
          matching: find.byType(FButton),
        );
        expect(resolve, findsOneWidget);
        expect(tester.getSize(resolve).height, greaterThanOrEqualTo(48));
        final title = '$buy ${isolate('XAUUSD')}';
        final spoken = l10n.t('conv_resolveOp', [title]);
        expect(
          spoken,
          locale == 'en'
              ? 'Resolve: Buy ${isolate('XAUUSD')}'
              : 'حسم: شراء ${isolate('XAUUSD')}',
        );
        final node = find.semantics.byLabel(spoken);
        expect(
          node.evaluate().single.getSemanticsData(),
          isSemantics(
            label: spoken,
            isButton: true,
            hasTapAction: true,
            hasEnabledState: true,
            isEnabled: true,
          ),
        );
        // «حسم» alone is not read again.
        expect(find.semantics.byLabel(l10n.t('conv_resolve')), findsNothing);
        expect(
          Directionality.of(tester.element(heading)),
          locale == 'ar' ? TextDirection.rtl : TextDirection.ltr,
        );
        handle.dispose();
        _expectReadsOnly();
      });
    }

    testWidgets('one account: no account names; nothing waiting says so', (
      tester,
    ) async {
      var live = _live(
        _readiness(
          operations: [_operation('op-1', _accountA)],
          grants: [_grant(_accountA)],
        ),
      );
      _serve(
        state: (_) => live,
        connections: [_connection(_accountA, 'Demo Broker', '1001')],
      );
      await _pump(tester);
      await _openSheet(tester);
      expect(find.textContaining('Demo Broker'), findsNothing);
      expect(find.text(tradingSafetyText('en').grants), findsOneWidget);
      expect(find.text(tradingSafetyText('en').unresolved), findsOneWidget);
      // No resolve card: no «حسم».
      expect(find.text(l10n.t('conv_resolve')), findsNothing);

      // The operation settles while the sheet is open: it follows the state.
      live = _live(_readiness(state: 'ask_me', params: const {}));
      await tester.pump(AgentReadiness.every);
      await tester.pump();
      expect(find.text(tradingSafetyText('en').noUnresolved), findsOneWidget);
      expect(find.text(tradingSafetyText('en').unresolved), findsNothing);
      expect(find.text(l10n.t('rc_title')), findsNothing);
    });

    testWidgets('connections that cannot be read: items without names', (
      tester,
    ) async {
      _serve();
      fake.answers['GET /trading/connections'] = (_) =>
          throw ApiError.network();
      await _pump(tester);
      await _openSheet(tester);
      expect(find.text(tradingSafetyText('en').title), findsOneWidget);
      expect(find.text(tradingSafetyText('en').grants), findsOneWidget);
      expect(tester.takeException(), isNull);
    });

    testWidgets('«التعطل والاستعادة» opens the account\'s page', (
      tester,
    ) async {
      _serve();
      final router = await _pumpRouted(tester);
      await _openSheet(tester);
      await tester.tap(find.text(l10n.t('rc_title')));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 600));
      expect(router.state.uri.toString(), '/settings/recovery?account=acc-a');
      expect(find.text(tradingSafetyText('en').title), findsNothing);
      _expectReadsOnly();
    });

    testWidgets('the mandate row opens the agent\'s settings', (tester) async {
      _serve();
      final router = await _pumpRouted(tester);
      await _openSheet(tester);
      await tester.tap(find.text(mandateLine('ask', 'en')!));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 600));
      expect(router.state.uri.toString(), '/agent/$agentId/settings');
      _expectReadsOnly();
    });

    testWidgets('«حسم» opens the card\'s own conversation around it', (
      tester,
    ) async {
      _serve();
      final router = await _pumpRouted(tester);
      await _openSheet(tester);
      await tester.tap(find.text(l10n.t('conv_resolve')));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 600));
      expect(router.state.uri.toString(), '/chats/thread/t-2?around=7');
      _expectReadsOnly();
    });

    testWidgets('«حسم» rests this conversation on the card\'s own row', (
      tester,
    ) async {
      _serve(state: (_) => _live(_inThread(seq: 2)));
      fake.answers['GET /owner-actions'] = (_) => [_settleCard(seq: 2)];
      final router = await _pumpRouted(tester);
      expect(find.byKey(const ValueKey('c:owner_action:card-1')), findsOne);
      await _openSheet(tester);
      await tester.tap(find.text(l10n.t('conv_resolve')));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 600));
      expect(router.state.uri.toString(), '/c');
      expect(find.text(tradingSafetyText('en').title), findsNothing);
      expect(_flashed(tester, 'c:owner_action:card-1'), isTrue);
      expect(find.text(l10n.t('messageGone')), findsNothing);
      _expectReadsOnly();
    });

    testWidgets('«حسم» rests on the agent\'s message that draws the card', (
      tester,
    ) async {
      _serve(state: (_) => _live(_inThread(seq: 3)));
      fake.answers['GET /owner-actions'] = (_) => [_settleCard(seq: 3)];
      final base = _state();
      final state = base.withThread(
        base
            .thread(threadId)
            .copyWith(
              messages: [...base.thread(threadId).messages, _slotMessage()],
            ),
      );
      final router = await _pumpRouted(tester, state: state);
      // The slot is the card's place: no row of its own.
      expect(find.byKey(const ValueKey('c:owner_action:card-1')), findsNothing);
      await _openSheet(tester);
      await tester.tap(find.text(l10n.t('conv_resolve')));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 600));
      expect(router.state.uri.toString(), '/c');
      expect(_flashed(tester, 'm:m3'), isTrue);
      expect(find.text(l10n.t('messageGone')), findsNothing);
      _expectReadsOnly();
    });

    testWidgets('«حسم» on a card outside the loaded page lands around it again, even when '
        'the conversation is already opened around it', (tester) async {
      _serve(state: (_) => _live(_inThread(seq: 9)));
      final base = _state();
      final state = base.withThread(
        base
            .thread(threadId)
            .copyWith(
              messages: [
                ...base.thread(threadId).messages,
                message('m9', 9, 'assistant', 'Still waiting.', at(9)),
              ],
            ),
      );
      final router = await _pumpRouted(tester, state: state, around: 9);
      int landings() => fake.calls
          .where(
            (c) =>
                c.path == '/threads/$threadId/messages' &&
                (c.body as Map?)?['around'] == 9,
          )
          .length;
      expect(landings(), 1);
      await tester.pump(const Duration(seconds: 2));
      expect(
        _flashed(tester, 'm:m9'),
        isFalse,
        reason: 'the first flash ended',
      );
      await _openSheet(tester);
      await tester.tap(find.text(l10n.t('conv_resolve')));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 600));
      expect(router.state.uri.toString(), '/c');
      expect(landings(), 2, reason: 'read around the card again');
      expect(_flashed(tester, 'm:m9'), isTrue);
      _expectReadsOnly();
    });

    testWidgets('the sheet closes with its conversation', (tester) async {
      _serve();
      final router = await _pumpRouted(tester, shell: true);
      await _openSheet(tester);
      expect(find.text(tradingSafetyText('en').title), findsOneWidget);
      // A notification or banner tap goes elsewhere while the sheet is open.
      router.go('/other');
      await tester.pump();
      // The conversation leaves with its page's transition; the sheet closes with it.
      await tester.pump(const Duration(milliseconds: 600));
      await tester.pump();
      expect(find.text('other'), findsOneWidget);
      expect(
        find.byType(ConversationScreen, skipOffstage: false),
        findsNothing,
      );
      expect(find.text(tradingSafetyText('en').title), findsNothing);
      expect(find.text(l10n.t('rc_title')), findsNothing);
      expect(tester.takeException(), isNull);
      expect(router.state.uri.toString(), '/other');
    });

    testWidgets('a readiness that is disposed closes its sheet', (
      tester,
    ) async {
      _serve();
      await _pump(tester);
      final controller = AgentReadiness(
        agentId,
        trading: true,
        events: const Stream.empty(),
      )..active = true;
      await tester.pump();
      unawaited(
        showSafetySheet(
          tester.element(find.byType(ConversationScreen)),
          controller: controller,
          onMandate: () {},
          onRecovery: (_) {},
          onResolve: (_) {},
        ),
      );
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 600));
      expect(find.text(tradingSafetyText('en').title), findsOneWidget);
      controller.dispose();
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 600));
      expect(find.text(tradingSafetyText('en').title), findsNothing);
      expect(tester.takeException(), isNull);
    });
  });

  group('reads', () {
    testWidgets('a trading event reads the state again at once', (
      tester,
    ) async {
      final feed = StreamController<LonoraEvent>.broadcast();
      addTearDown(feed.close);
      final readiness = AgentReadiness(
        agentId,
        trading: true,
        events: feed.stream,
      );
      addTearDown(readiness.dispose);
      _serve();
      readiness.active = true;
      await tester.pump();
      expect(_stateReads(), 1);
      feed.add(const LonoraEvent(cursor: 1, kind: 'message.created'));
      await tester.pump(const Duration(seconds: 1));
      expect(_stateReads(), 1, reason: 'not every event');
      feed.add(const LonoraEvent(cursor: 2, kind: 'trading.operation_updated'));
      feed.add(const LonoraEvent(cursor: 3, kind: 'owner_action.updated'));
      await tester.pump(const Duration(seconds: 1));
      expect(_stateReads(), 2, reason: 'one read for a burst');
      readiness.active = false;
      feed.add(const LonoraEvent(cursor: 4, kind: 'broker.degraded'));
      await tester.pump(AgentReadiness.every * 2);
      expect(_stateReads(), 2, reason: 'nothing while inactive');
    });

    testWidgets('a task or watch event reads the state again 800 ms later', (
      tester,
    ) async {
      final feed = StreamController<LonoraEvent>.broadcast();
      addTearDown(feed.close);
      final readiness = AgentReadiness(
        agentId,
        trading: false,
        events: feed.stream,
      );
      addTearDown(readiness.dispose);
      _serve();
      readiness.active = true;
      await tester.pump();
      expect(_stateReads(), 1);
      for (final (i, kind) in const [
        'task.updated',
        'watch.confirmed',
        'market_watches.updated',
      ].indexed) {
        feed.add(LonoraEvent(cursor: i + 1, kind: kind));
        await tester.pump(const Duration(milliseconds: 700));
        expect(_stateReads(), i + 1, reason: '$kind: not before 800 ms');
        await tester.pump(const Duration(milliseconds: 200));
        expect(_stateReads(), i + 2, reason: '$kind: read again');
      }
      feed
        ..add(const LonoraEvent(cursor: 10, kind: 'task.created'))
        ..add(const LonoraEvent(cursor: 11, kind: 'watch.expired'))
        ..add(const LonoraEvent(cursor: 12, kind: 'task.failed'));
      await tester.pump(const Duration(seconds: 1));
      expect(_stateReads(), 5, reason: 'one read for a burst');
      expect(
        fake.calls.where((c) => c.path == '/trading/connections'),
        isEmpty,
        reason: 'no pill: no accounts',
      );
      readiness.active = false;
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
      testWidgets('pill $name', (tester) async {
        await withRealShadows(() async {
          _serve(
            connections: [
              _connection(_accountA, 'Demo Broker', '1001'),
              _connection(_accountB, 'Demo Broker', '2002'),
            ],
          );
          await _pump(tester, locale: locale, brightness: brightness);
          await expectLater(
            find.byType(MaterialApp),
            matchesGoldenFile('goldens/safety_pill_$name.png'),
          );
        });
      });

      testWidgets('sheet $name', (tester) async {
        await withRealShadows(() async {
          _serve(
            connections: [
              _connection(_accountA, 'Demo Broker', '1001'),
              _connection(_accountB, 'Demo Broker', '2002'),
            ],
          );
          await _pump(tester, locale: locale, brightness: brightness);
          await _openSheet(tester);
          await expectLater(
            find.byType(MaterialApp),
            matchesGoldenFile('goldens/safety_sheet_$name.png'),
          );
        });
      });
    }
  });
  // The added languages (plan Phase 4): Hebrew, Japanese and German, proving nothing overflows.
  for (final lang in ['he', 'ja', 'de']) {
    for (final open in [false, true]) {
      final name = '${open ? 'sheet' : 'pill'}_light_$lang';
      testWidgets('golden $name', (tester) async {
        await tester.runAsync(() => l10n.useLanguage(lang));
        await withRealShadows(() async {
          _serve(
            connections: [
              _connection(_accountA, 'Demo Broker', '1001'),
              _connection(_accountB, 'Demo Broker', '2002'),
            ],
          );
          await _pump(tester, locale: lang);
          if (open) await _openSheet(tester);
          await expectLater(
            find.byType(MaterialApp),
            matchesGoldenFile('goldens/safety_$name.png'),
          );
        });
      });
    }
  }
}
