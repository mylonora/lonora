// The safety pill of an agent's conversation and its sheet (apps/mobile components/safety-pill.tsx,
// apps/web conversation/sheets/AgentSheet.tsx): under the header of a trading agent's
// conversation (web ChatHeader.tsx `trading`: the trading template or an agent that shows a
// trading mode; Expo showed it on every agent, so a research agent read "No trading" there),
// one pill per agent thread while an operation's broker result is still unconfirmed; it says
// whether the agent can trade now or what stops it. Its sheet shows the agent's mandate (a tap
// opens its settings), the signed grants (the earlier Expo sheet's rows), then «بانتظار تأكيد
// الوسيط»: the operations awaiting the broker («حسم» opens the operation's own resolve card)
// and «التعطل والاستعادة» for their accounts; with several accounts every item names its
// account. The sheet closes with its conversation. Everything here renders the server's
// presentation-only projection (`GET /agents/{id}/state` `trading_readiness`): it reads, it
// never decides, settles or sends anything. The pill's read is its conversation's one read of
// the agent's live state, which the status line (agent_status_line.dart) shares.
import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;

import '../../app/services.dart';
import '../../core/broker_identity.dart';
import '../../core/json.dart';
import '../../core/models/models.dart';
import '../../core/realtime/lonora_event.dart';
import '../../design/design.dart';
import '../../l10n/l10n.dart';
import '../../state/realtime.dart';
import '../agents/profile/agent_data.dart'
    show agentTemplate, showsTradingControl;
import '../market/market_data.dart'
    show MarketConnection, fetchMarketConnections;
import '../settings/settings_common.dart' show WrapTile;
import '../trading/trading_strings.dart';
import 'conversation_strings.dart';

/// Whether [agent]'s conversation has the pill: a trading agent's (web ChatHeader.tsx
/// `trading`, the composer's trading commands).
bool hasSafetyPill(Agent agent) =>
    agentTemplate(agent) == 'trading' || showsTradingControl(agent);

/// One read of an agent's live state for its conversation's status line and, for a trading
/// agent, its pill: `GET /agents/{id}/state` now and every [every] while the conversation is on
/// screen with the app in the front (apps/mobile lib/agent-live-state.ts: one poll for both),
/// and again shortly after a trading, broker, card, agent, task or watch event. A failed read
/// keeps the last state for the pill and marks it [stale]. For a trading agent, once there is a
/// readiness, the owner's broker connections are read (`GET /trading/connections`) so that,
/// with several, every item names its account.
class AgentReadiness extends ChangeNotifier {
  AgentReadiness(
    this.agentId, {
    required this.trading,
    @visibleForTesting this.events,
  });

  final String agentId;

  /// The conversation has the pill ([hasSafetyPill]): only then does the readiness show and
  /// are the connections read.
  final bool trading;

  /// The owner's event feed (the app's realtime feed by default).
  final Stream<LonoraEvent>? events;

  static const every = Duration(seconds: 15);

  Json? _state;
  bool _stale = false;
  List<MarketConnection>? _accounts;
  bool _active = false;
  bool _disposed = false;
  bool _readingAccounts = false;
  int _reads = 0;
  Timer? _timer;
  Timer? _soon;
  StreamSubscription<LonoraEvent>? _feed;

  /// The open sheets that follow this readiness (their close).
  final Set<VoidCallback> _sheets = {};

  /// The agent's live state (AgentLiveState JSON), or null until read.
  Json? get state => _state;

  /// The last read failed: [state] is what an earlier read said.
  bool get stale => _stale;

  /// The agent's `trading_readiness`, or null (not read yet, or no trading projection).
  Json? get readiness {
    final value = _state?['trading_readiness'];
    return value is Map ? asJson(value) : null;
  }

  /// The pill is only a trading agent's uncertain state (A6): a settled mode has no capsule.
  bool get showsPill =>
      trading && (asInt(readiness?['unresolved_count']) ?? 0) > 0;

  /// The owner's broker connections, once read (empty until then, or after a failed read).
  List<MarketConnection> get accounts => _accounts ?? const [];

  /// Reads while true: the conversation is on screen, the app in the front, the owner signed in.
  bool get active => _active;
  set active(bool value) {
    if (value == _active || _disposed) return;
    _active = value;
    if (value) {
      try {
        _feed = (events ?? realtime.events).listen(_onEvent);
      } catch (_) {
        // No live feed (previews, tests): the 15 s read keeps the pill fresh.
      }
      unawaited(refresh());
    } else {
      _timer?.cancel();
      _soon?.cancel();
      unawaited(_feed?.cancel());
      _feed = null;
    }
  }

  void _onEvent(LonoraEvent e) {
    final k = e.kind;
    if (!(k.startsWith('trading.') ||
        k.startsWith('broker.') ||
        k == 'owner_action.updated' ||
        k == 'account_authority.updated' ||
        k == 'agent.updated' ||
        k == 'agent.model.updated' ||
        k == 'attention.updated' ||
        k.startsWith('task.') ||
        k.startsWith('watch.') ||
        k.startsWith('market_watches.'))) {
      return;
    }
    _soon?.cancel();
    _soon = Timer(
      const Duration(milliseconds: 800),
      () => unawaited(refresh()),
    );
  }

  /// Reads the state now (and a trading agent's connections once there is a readiness); the
  /// next read follows [every] later while [active].
  Future<void> refresh() async {
    if (_disposed || !_active) return;
    _timer?.cancel();
    final read = ++_reads;
    try {
      final next = asJson(
        await api.get('/agents/${Uri.encodeComponent(agentId)}/state'),
      );
      // Never another agent's state.
      if (!_disposed && read == _reads && next['agent_id'] == agentId) {
        _state = next;
        _stale = false;
        notifyListeners();
      }
    } catch (_) {
      // The last known state stays on the pill; the status line goes.
      if (!_disposed && read == _reads && !_stale) {
        _stale = true;
        notifyListeners();
      }
    }
    if (_disposed || !_active || read != _reads) return;
    _timer = Timer(every, () => unawaited(refresh()));
    if (trading && readiness != null && _accounts == null) {
      unawaited(readAccounts());
    }
  }

  /// The owner's connections, for the accounts' names; a failure keeps what was read.
  Future<void> readAccounts() async {
    if (_disposed || _readingAccounts) return;
    _readingAccounts = true;
    try {
      final rows = await fetchMarketConnections();
      if (!_disposed) {
        _accounts = rows;
        notifyListeners();
      }
    } catch (_) {
      // Items keep their place without the account's name.
    } finally {
      _readingAccounts = false;
    }
  }

  /// The name of account [id] when the owner has several, else null (safety-pill.tsx).
  String? accountName(L10n l10n, String id) {
    final rows = accounts;
    if (rows.length < 2) return null;
    final index = rows.indexWhere((row) => row.id == id);
    return index < 0 ? null : brokerAccountLabel(l10n, rows[index].raw, index);
  }

  /// Closes the sheets that follow this readiness: its conversation left the screen or its
  /// agent changed, so a sheet never shows a readiness that no longer reads, nor over another
  /// page. Called from a State's dispose or a build (the tree is locked): after this frame.
  void closeSheets() {
    if (_sheets.isEmpty) return;
    final close = [..._sheets];
    _sheets.clear();
    WidgetsBinding.instance
      ..addPostFrameCallback((_) {
        for (final sheet in close) {
          sheet();
        }
      })
      ..ensureVisualUpdate();
  }

  @override
  void dispose() {
    closeSheets();
    _disposed = true;
    _timer?.cancel();
    _soon?.cancel();
    unawaited(_feed?.cancel());
    super.dispose();
  }
}

/// The pill's line: whether the agent trades on its own or asks first, or the strongest thing
/// stopping it, naming the grant's account when the owner has several.
String safetyLine(L10n l10n, AgentReadiness controller, DateTime now) =>
    tradingReadinessLine(
      controller.readiness ?? const {},
      l10n.lang,
      now,
      (id) => controller.accountName(l10n, id),
    );

/// The centred capsule under the conversation's name: a tone dot and the readiness line (two
/// lines at most, so the held state is never cut at a phone's width), in a [slotHeight] band
/// whose capsule is the touch target. A tap opens [onTap] (the sheet).
class SafetyPill extends StatelessWidget {
  const SafetyPill({super.key, required this.controller, required this.onTap});

  final AgentReadiness controller;
  final VoidCallback onTap;

  /// The pill's band: its capsule of up to two 12 dp lines, at least [LnSize.minTouch].
  static double slotHeight(BuildContext context) {
    final line = MediaQuery.textScalerOf(context).scale(12) * 16 / 12;
    return math.max(LnSize.minTouch, 2 * line + 14);
  }

  /// What the pill adds to the header: the band and a 2 dp gap above it, less the 8 dp of the
  /// band under a one-line capsule (the transcript starts 22 dp under that capsule).
  static double extent(BuildContext context) => slotHeight(context) - 6;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: controller,
    builder: (context, _) {
      final readiness = controller.readiness;
      if (readiness == null || !controller.showsPill) {
        return const SizedBox.shrink();
      }
      final ln = context.ln;
      final c = ln.colors;
      final l10n = context.l10n;
      final text = tradingSafetyText(l10n.lang);
      final line = safetyLine(l10n, controller, DateTime.now());
      final tint = switch (tradingReadinessTone(readiness)) {
        'ready' => c.success,
        'held' => c.warning,
        _ => c.fgMuted,
      };
      final slot = slotHeight(context);
      return Padding(
        padding: const EdgeInsetsDirectional.fromSTEB(
          LnSpace.pageGutter,
          2,
          LnSpace.pageGutter,
          0,
        ),
        child: SizedBox(
          height: slot,
          child: Center(
            child: LnTappable(
              key: const ValueKey('safety-pill'),
              onTap: onTap,
              haptic: true,
              semanticLabel: '${text.open}: $line',
              excludeChildSemantics: true,
              child: SizedBox(
                height: slot,
                child: Center(
                  widthFactor: 1,
                  child: Container(
                    constraints: const BoxConstraints(
                      minHeight: LnSize.chipHeight,
                    ),
                    padding: const EdgeInsetsDirectional.fromSTEB(10, 6, 12, 6),
                    decoration: ShapeDecoration(
                      color: c.chromeCircle,
                      shape: StadiumBorder(
                        side: BorderSide(color: tint.withValues(alpha: 0.45)),
                      ),
                      shadows: ln.chromeShadow,
                    ),
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Container(
                          width: 6,
                          height: 6,
                          decoration: BoxDecoration(
                            color: tint,
                            shape: BoxShape.circle,
                          ),
                        ),
                        const SizedBox(width: 6),
                        Flexible(
                          child: Text(
                            line,
                            maxLines: 2,
                            overflow: TextOverflow.ellipsis,
                            style: ln.text.small.copyWith(color: c.fg),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            ),
          ),
        ),
      );
    },
  );
}

/// The operation's own resolve card (`resolve_card`: id, thread_id, timeline_seq…).
typedef ResolveCard = Json;

/// «أمان التداول» (safety-pill.tsx): the readiness line, the agent's mandate (a tap opens its
/// settings, where the mandate is set), the signed grants, then «بانتظار تأكيد الوسيط»: the
/// operations awaiting the broker («حسم» opens [onResolve] with the operation's resolve card)
/// and «التعطل والاستعادة» for each of their accounts ([onRecovery]), with the hint. With
/// several accounts every grant, operation and recovery row names its account. The sheet
/// closes before any of them runs, and when [controller] closes its sheets (the conversation
/// left the screen). It follows [controller] while open, and reads the connections again for
/// the accounts' names.
Future<void> showSafetySheet(
  BuildContext context, {
  required AgentReadiness controller,
  Agent? agent,
  required VoidCallback onMandate,
  required void Function(String accountId) onRecovery,
  required void Function(ResolveCard card) onResolve,
}) {
  registerConversationStrings(context.l10n);
  registerTradingStrings(context.l10n);
  unawaited(controller.readAccounts());
  return showLnSheet<void>(
    context,
    title: tradingSafetyText(context.l10n.lang).title,
    padding: const EdgeInsetsDirectional.fromSTEB(0, 0, 0, 16),
    builder: (_) => _SafetySheet(
      controller: controller,
      agent: agent,
      onMandate: onMandate,
      onRecovery: onRecovery,
      onResolve: onResolve,
    ),
  );
}

/// The open sheet: it follows [controller] and closes when the controller closes its sheets.
class _SafetySheet extends StatefulWidget {
  const _SafetySheet({
    required this.controller,
    required this.agent,
    required this.onMandate,
    required this.onRecovery,
    required this.onResolve,
  });

  final AgentReadiness controller;
  final Agent? agent;
  final VoidCallback onMandate;
  final void Function(String accountId) onRecovery;
  final void Function(ResolveCard card) onResolve;

  @override
  State<_SafetySheet> createState() => _SafetySheetState();
}

class _SafetySheetState extends State<_SafetySheet> {
  ModalRoute<Object?>? _route;

  @override
  void initState() {
    super.initState();
    widget.controller._sheets.add(_close);
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _route = ModalRoute.of(context);
  }

  @override
  void dispose() {
    widget.controller._sheets.remove(_close);
    super.dispose();
  }

  void _close() {
    final route = _route;
    if (mounted && route != null && route.isActive) {
      route.navigator?.removeRoute(route);
    }
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: widget.controller,
    builder: (context, _) => _SafetySheetBody(
      controller: widget.controller,
      agent: widget.agent,
      then: (run) {
        Navigator.of(context).pop();
        run();
      },
      onMandate: widget.onMandate,
      onRecovery: widget.onRecovery,
      onResolve: widget.onResolve,
    ),
  );
}

class _SafetySheetBody extends StatelessWidget {
  const _SafetySheetBody({
    required this.controller,
    required this.agent,
    required this.then,
    required this.onMandate,
    required this.onRecovery,
    required this.onResolve,
  });

  final AgentReadiness controller;
  final Agent? agent;

  /// Closes the sheet, then runs the row's action.
  final void Function(VoidCallback run) then;
  final VoidCallback onMandate;
  final void Function(String accountId) onRecovery;
  final void Function(ResolveCard card) onResolve;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    final l10n = context.l10n;
    final lang = l10n.lang;
    final text = tradingSafetyText(lang);
    final now = DateTime.now();
    final readiness = controller.readiness ?? const <String, Object?>{};
    final grants = asJsonList(readiness['grants']);
    final operations = asJsonList(readiness['unresolved_operations']);
    final a = agent;
    final hasMode =
        a != null &&
        showsTradingControl(
          a,
          hasTradingAccount: readiness['has_trading_account'] is bool
              ? readiness['has_trading_account'] as bool
              : null,
        );
    final mandate = hasMode ? mandateLine(a.tradingMode, lang) : null;
    // The accounts with an operation waiting, in the operations' order.
    final waiting = {
      for (final o in operations)
        if (asStr(o['account_id']).isNotEmpty) asStr(o['account_id']),
    };
    return SingleChildScrollView(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsetsDirectional.symmetric(
              horizontal: LnSpace.pageGutter,
            ),
            child: Text(
              safetyLine(l10n, controller, now),
              style: ln.text.body.copyWith(color: c.fg),
            ),
          ),
          if (mandate != null) ...[
            const SizedBox(height: LnSpace.md),
            LnSection(
              children: [
                LnListTile(
                  icon: a!.tradingMode == 'full'
                      ? FIcons.triangleAlert
                      : FIcons.shieldCheck,
                  title: mandate,
                  onTap: () => then(onMandate),
                ),
              ],
            ),
          ],
          if (grants.isNotEmpty) ...[
            const SizedBox(height: LnSpace.md),
            LnSection(
              children: [
                for (final g in grants)
                  WrapTile(
                    icon: FIcons.signature,
                    title: text.grants,
                    subtitle: _named(
                      l10n,
                      asStr(g['account_id']),
                      readinessGrantLine(g, lang, now),
                    ),
                  ),
              ],
            ),
          ],
          if (operations.isNotEmpty) ...[
            const SizedBox(height: LnSpace.md),
            LnSection(
              title: text.unresolved,
              footer: text.uncertainHint,
              children: [
                for (final o in operations) _operation(context, o),
                for (final account in waiting)
                  LnListTile(
                    icon: FIcons.lifeBuoy,
                    title: l10n.t('rc_title'),
                    subtitle: controller.accountName(l10n, account),
                    onTap: () => then(() => onRecovery(account)),
                  ),
              ],
            ),
          ] else
            Padding(
              padding: const EdgeInsetsDirectional.fromSTEB(
                LnSpace.pageGutter + 4,
                LnSpace.md,
                LnSpace.pageGutter + 4,
                0,
              ),
              child: Text(
                text.noUnresolved,
                style: ln.text.footnote.copyWith(color: c.fgMuted),
              ),
            ),
        ],
      ),
    );
  }

  /// [rest], led by account [id]'s name when the owner has several (safety-pill.tsx),
  /// isolated so a Latin name keeps its order in Arabic text.
  String _named(L10n l10n, String id, String rest) {
    final name = controller.accountName(l10n, id);
    return name == null ? rest : '${isolate(name)}$dotSeparator$rest';
  }

  /// One operation awaiting the broker: what was asked and on which market, its account and
  /// status, and «حسم» when its resolve card is live in a conversation.
  WrapTile _operation(BuildContext context, Json o) {
    final l10n = context.l10n;
    final action = orderLineAction({'action': o['action']}, l10n.lang).label;
    final symbol = asStr(o['symbol']);
    final title = [action, if (symbol.isNotEmpty) isolate(symbol)].join(' ');
    final card = asJson(o['resolve_card']);
    final resolvable = asStr(card['thread_id']).isNotEmpty;
    void resolve() => then(() => onResolve(card));
    return WrapTile(
      icon: FIcons.hourglass,
      title: title,
      subtitle: _named(
        l10n,
        asStr(o['account_id']),
        operationStatusText(asStr(o['status']), const {}, l10n.lang),
      ),
      // The visible «حسم» names its operation for TalkBack (one node: the kit button's own
      // label would be read after it).
      trailing: resolvable
          ? Semantics(
              container: true,
              button: true,
              enabled: true,
              label: l10n.t('conv_resolveOp', [title]),
              onTap: resolve,
              excludeSemantics: true,
              child: BlockButton(
                label: l10n.t('conv_resolve'),
                expand: false,
                variant: BlockButtonVariant.secondary,
                onPressed: resolve,
              ),
            )
          : null,
    );
  }
}
