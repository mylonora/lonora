// The agent's status line in a direct agent conversation (web AgentSheet.tsx `StatusLine`
// :78-88, which ChatHeader.tsx shows under the name; apps/mobile components/agent-live-status.tsx):
// one line under the name capsule from the agent's live state (`GET /agents/{id}/state`,
// agentStatusLine). The conversation's one [AgentLiveState] reads it; once a read fails the
// line goes until a read succeeds, so it never shows an older state as the current one (the web hid it while the
// network was not on). With «حالة الوكيل التفصيلية» on it always shows; off (the default) only
// for a problem, what waits for the owner and a running watch or task (agent-live-status.tsx
// `detailed`). A wait for a device authorization alone, which the owner cannot settle in this
// app, never shows. Text only, with no tone dot, no capsule and no controls.
import 'dart:async';

import 'package:flutter/widgets.dart';

import '../../app/services.dart';
import '../../core/json.dart';
import '../../core/realtime/lonora_event.dart';
import '../../design/design.dart';
import '../../l10n/l10n.dart';
import '../settings/integrations/integrations_data.dart';
import '../../state/realtime.dart';
import '../settings/integrations/provider_usage_view.dart';

/// One read of an agent's live state for its conversation's status line: `GET /agents/{id}/state`
/// now and every [every] while the conversation is on screen with the app in the front
/// (apps/mobile lib/agent-live-state.ts), and again shortly after a trading, broker, agent, task
/// or watch event. A failed read keeps the last state and marks it [stale].
class AgentLiveState extends ChangeNotifier {
  AgentLiveState(this.agentId, {@visibleForTesting this.events});

  final String agentId;

  /// The owner's event feed (the app's realtime feed by default).
  final Stream<LonoraEvent>? events;

  static const every = Duration(seconds: 15);

  Json? _state;
  bool _stale = false;
  bool _active = false;
  bool _disposed = false;
  int _reads = 0;
  Timer? _timer;
  Timer? _soon;
  StreamSubscription<LonoraEvent>? _feed;

  /// The agent's live state (AgentLiveState JSON), or null until read.
  Json? get state => _state;

  /// The last read failed: [state] is what an earlier read said.
  bool get stale => _stale;

  /// Reads while true: the conversation is on screen, the app in the front, the owner signed in.
  bool get active => _active;
  set active(bool value) {
    if (value == _active || _disposed) return;
    _active = value;
    if (value) {
      try {
        _feed = (events ?? realtime.events).listen(_onEvent);
      } catch (_) {
        // No live feed (previews, tests): the 15 s read keeps the line fresh.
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
        k == 'agent.updated' ||
        k == 'agent.model.updated' ||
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

  /// Reads the state now; the next read follows [every] later while [active].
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
      // The status line goes until a read succeeds.
      if (!_disposed && read == _reads && !_stale) {
        _stale = true;
        notifyListeners();
      }
    }
    if (_disposed || !_active || read != _reads) return;
    _timer = Timer(every, () => unawaited(refresh()));
  }

  @override
  void dispose() {
    _disposed = true;
    _timer?.cancel();
    _soon?.cancel();
    unawaited(_feed?.cancel());
    super.dispose();
  }
}

/// Whether the line of [state] (AgentLiveState JSON) shows: never while the agent waits only
/// for a device authorization; otherwise always when [detailed], else only for a paused or
/// degraded agent, one waiting for the owner (a decision, an approval, an unconfirmed
/// operation or an order at the broker: `action_required`), or a running watch or task. This
/// follows agent-live-status.tsx:29-39 with a paused agent added, and with runtime waits, a
/// failed read and a device authorization on its own left out.
bool agentStatusShown(Json state, {required bool detailed}) =>
    !_onlyDeviceAuthorization(state) &&
    (detailed ||
        asJson(state['provider_limit']).isNotEmpty ||
        asJsonList(state['watches']).isNotEmpty ||
        asJsonList(state['tasks']).isNotEmpty ||
        const {
          'paused',
          'degraded',
          'action_required',
        }.contains(state['state']));

/// The agent waits for the owner only to authorize a device, which he cannot do in this app:
/// the server ranks approvals and unsettled operations above it, and an owner card sets
/// `pending_card_id` (lonora_db/agent_state.py:525-599, :647). A task held for the owner's
/// direction, or a failed one that waits on him (recovery `owner` or `modify_plan`), ranks below
/// it and still keeps the line (agent_state.py:57-59, :535-540).
bool _onlyDeviceAuthorization(Json state) =>
    state['reason_code'] == 'device_authorization_required' &&
    state['pending_card_id'] == null &&
    !asJsonList(state['tasks']).any(
      (task) =>
          (task['status'] == 'waiting' &&
              task['waiting_reason'] == 'owner_attention') ||
          (task['status'] == 'failed' &&
              const {'owner', 'modify_plan'}.contains(task['recovery'])),
    );

/// Lines of exactly 16 dp for the 12 dp text, whichever fonts the words fall back to (an
/// isolated market name), so the header's height holds.
const _strut = StrutStyle(
  fontSize: 12,
  height: 16 / 12,
  leadingDistribution: TextLeadingDistribution.even,
  forceStrutHeight: true,
);

/// The line: centred, one line ellipsized, in the small text size and ink. TalkBack reads
/// «الحالة: …» (AgentSheet.tsx:88's label), again when it changes (a live region).
class AgentStatusLine extends StatelessWidget {
  const AgentStatusLine({super.key, required this.controller});

  final AgentLiveState controller;

  /// The gap under the name capsule.
  static const double _gap = 6;

  /// One line of the small text at the owner's text size.
  static double lineHeight(BuildContext context) =>
      MediaQuery.textScalerOf(context).scale(12) * 16 / 12;

  /// What the line adds to the header: the gap and one line.
  static double extent(BuildContext context) => _gap + lineHeight(context);

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: controller,
    builder: (context, _) {
      final state = controller.state;
      if (state == null) return const SizedBox.shrink();
      final ln = context.ln;
      final l10n = context.l10n;
      final limit = asJson(state['provider_limit']);
      final backup = asString(asJson(limit['using'])['model']);
      final line =
          limit.isNotEmpty &&
              !const {'paused', 'action_required'}.contains(state['state'])
          ? [
              context.t(
                limit['reason'] == 'billing'
                    ? 'providerBalanceSpent'
                    : 'providerLimitReached',
                [isolate(providerName(asStr(limit['provider'])))],
              ),
              if (limit['reset_at'] != null)
                context.t('providerUsageReset', [
                  providerReset(context, limit['reset_at']),
                ]),
              if (backup != null)
                context.t('providerBackupInUse', [isolate(backup)]),
            ].join(dotSeparator)
          : agentStatusLine(state, l10n.lang, DateTime.now());
      return Padding(
        padding: EdgeInsetsDirectional.fromSTEB(
          LnSpace.pageGutter,
          _gap,
          LnSpace.pageGutter,
          0,
        ),
        child: Semantics(
          key: const ValueKey('agent-status-line'),
          container: true,
          liveRegion: true,
          label: l10n.t('conv_status', [line]),
          child: ExcludeSemantics(
            child: Text(
              line,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              textAlign: TextAlign.center,
              strutStyle: _strut,
              style: ln.text.small.copyWith(color: ln.colors.fg),
            ),
          ),
        ),
      );
    },
  );
}
