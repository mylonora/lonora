// The agent's status line in a direct agent conversation (web AgentSheet.tsx `StatusLine`
// :78-88, which ChatHeader.tsx shows under the name; apps/mobile components/agent-live-status.tsx):
// one line under the name capsule, under the safety pill when it shows, from the agent's live
// state (`GET /agents/{id}/state`, agentStatusLine). The conversation's one [AgentReadiness]
// reads it, shared with a trading agent's pill; once a read fails the line goes until a read
// succeeds, so it never shows an older state as the current one (the web hid it while the
// network was not on). With «حالة الوكيل التفصيلية» on it always shows; off (the default) only
// for a problem, what waits for the owner and a running watch or task (agent-live-status.tsx
// `detailed`). Text only, with no tone dot and no capsule, so it never reads as the safety
// pill; it carries no device-authorization or grant line, and no controls.
import 'package:flutter/widgets.dart';

import '../../core/json.dart';
import '../../design/design.dart';
import '../../l10n/l10n.dart';
import 'safety_pill.dart' show AgentReadiness;

/// Whether the line of [state] (AgentLiveState JSON) shows: always when [detailed], else only
/// for a paused or degraded agent, one waiting for the owner (a decision, an approval, an
/// unconfirmed operation or an order at the broker: `action_required`), or a running watch or
/// task. This follows agent-live-status.tsx:29-39 with a paused agent added, and with runtime
/// waits, a failed read and a device authorization on its own left out.
bool agentStatusShown(Json state, {required bool detailed}) =>
    detailed ||
    asJsonList(state['watches']).isNotEmpty ||
    asJsonList(state['tasks']).isNotEmpty ||
    (const {'paused', 'degraded', 'action_required'}.contains(state['state']) &&
        !_onlyDeviceAuthorization(state));

/// The agent waits for the owner only to authorize a device, which he cannot do in this app:
/// the server ranks approvals and unsettled operations above it, and an owner card sets
/// `pending_card_id` (lonora_db/agent_state.py:525-599, :647).
bool _onlyDeviceAuthorization(Json state) =>
    state['reason_code'] == 'device_authorization_required' &&
    state['pending_card_id'] == null;

/// Lines of exactly 16 dp for the 12 dp text, whichever fonts the words fall back to (an
/// isolated market name), so the header's height holds.
const _strut = StrutStyle(
  fontSize: 12,
  height: 16 / 12,
  leadingDistribution: TextLeadingDistribution.even,
  forceStrutHeight: true,
);

/// The line: centred, one line ellipsized, in the pill's text size and ink. TalkBack reads
/// «الحالة: …» (AgentSheet.tsx:88's label), again when it changes (a live region).
class AgentStatusLine extends StatelessWidget {
  const AgentStatusLine({
    super.key,
    required this.controller,
    this.afterPill = false,
  });

  final AgentReadiness controller;

  /// The safety pill shows above it.
  final bool afterPill;

  /// The gap under the name capsule.
  static const double _gap = 6;

  /// The gap under the pill's band: a two-line capsule fills that band but for about 1 dp, so
  /// the line keeps about the name capsule's gap under it.
  static const double _pillGap = 4;

  /// One line of the small text at the owner's text size.
  static double lineHeight(BuildContext context) =>
      MediaQuery.textScalerOf(context).scale(12) * 16 / 12;

  /// What the line adds to the header: the gap and one line. Under the pill, the gap also has
  /// the 8 dp its band leaves under a one-line capsule, which [SafetyPill.extent] leaves out.
  static double extent(BuildContext context, {required bool afterPill}) =>
      (afterPill ? 8 + _pillGap : _gap) + lineHeight(context);

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: controller,
    builder: (context, _) {
      final state = controller.state;
      if (state == null) return const SizedBox.shrink();
      final ln = context.ln;
      final l10n = context.l10n;
      final line = agentStatusLine(state, l10n.lang, DateTime.now());
      return Padding(
        padding: EdgeInsetsDirectional.fromSTEB(
          LnSpace.pageGutter,
          afterPill ? _pillGap : _gap,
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
