// The agent's status line in a direct agent conversation (web AgentSheet.tsx `StatusLine`
// :78-88, which ChatHeader.tsx shows under the name; apps/mobile components/agent-live-status.tsx):
// one line under the name capsule from the agent's live state (`GET /agents/{id}/state`,
// agentStatusLine); while a trading agent's safety pill shows, the pill says it and the line
// gives way. The conversation's one [AgentReadiness] reads it, shared with that pill; once a
// read fails the line goes until a read
// succeeds, so it never shows an older state as the current one (the web hid it while the
// network was not on). With «حالة الوكيل التفصيلية» on it always shows; off (the default) only
// for a problem, what waits for the owner and a running watch or task (agent-live-status.tsx
// `detailed`). A wait for a device authorization alone, which the owner cannot settle in this
// app, never shows. Text only, with no tone dot and no capsule, so it never reads as the safety
// pill; it carries no grant line, and no controls.
import 'package:flutter/widgets.dart';

import '../../core/json.dart';
import '../../design/design.dart';
import '../../l10n/l10n.dart';
import '../settings/integrations/integrations_data.dart';
import '../settings/integrations/provider_usage_view.dart';
import 'safety_pill.dart' show AgentReadiness;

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

/// The line: centred, one line ellipsized, in the pill's text size and ink. TalkBack reads
/// «الحالة: …» (AgentSheet.tsx:88's label), again when it changes (a live region).
class AgentStatusLine extends StatelessWidget {
  const AgentStatusLine({super.key, required this.controller});

  final AgentReadiness controller;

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
