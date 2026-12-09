// Agent info: pulled up from the bottom of a direct chat (the design's "pull up from the bottom
// → agent info"). The agent's face and name, three actions (message, call, settings) and the
// rows charts, scheduled tasks, files and chat preferences, each opening the screen the app
// already has.
import 'package:flutter/foundation.dart' show ValueListenable;
import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;
import 'package:go_router/go_router.dart';

import '../../app/routes.dart';
import '../../avatar/avatar.dart';
import '../../core/models/models.dart';
import '../../design/design.dart';
import '../../l10n/l10n.dart';
import '../voice/call_overlay.dart' show CallPresenter;
import '../voice/voice_api.dart';
import 'conversation_header.dart' show showChatPrefsSheet;
import 'conversation_strings.dart';

/// How far the owner pulls past the last message to open the sheet (the design's PULL_FULL).
const double agentInfoPullFull = 120;

Future<void> showAgentInfoSheet(
  BuildContext context, {
  required Agent agent,
  required String threadId,
  required bool callable,
  required LonoraAvatarState state,
  required VoidCallback onMessage,
}) {
  final l10n = context.l10n;
  registerConversationStrings(l10n);
  // The screens open from the conversation, not from the sheet's own route.
  void open(String location) => context.push(location);
  return showLnSheet<void>(
    context,
    builder: (sheet) {
      final ln = sheet.ln;
      void then(VoidCallback action) {
        Navigator.of(sheet).pop();
        action();
      }

      Widget hub(IconData icon, String label, VoidCallback? onTap) => Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          CircleIconButton(
            icon: Icon(icon),
            semanticLabel: label,
            onTap: onTap,
          ),
          const SizedBox(height: LnSpace.xs),
          Text(label, style: ln.text.small.copyWith(color: ln.colors.fgMuted)),
        ],
      );

      return SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            LonoraAvatar(
              agentId: agent.id,
              face: agent.avatar,
              color: agent.color,
              tradesOnItsOwn: agent.tradesOnItsOwn,
              state: state,
              size: 88,
            ),
            const SizedBox(height: LnSpace.sm),
            Text(
              agent.name,
              style: ln.text.headline.copyWith(color: ln.colors.fg),
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: LnSpace.lg),
            Row(
              mainAxisAlignment: MainAxisAlignment.spaceEvenly,
              children: [
                hub(
                  FIcons.messageCircle,
                  l10n.t('conv_infoMessage'),
                  () => then(onMessage),
                ),
                hub(
                  FIcons.phone,
                  l10n.t('conv_infoCall'),
                  callable
                      ? () => then(() {
                          CallPresenter.origin =
                              GlassCompanionLayer.companionRect(context);
                          VoiceCalls.start(
                            context,
                            agentId: agent.id,
                            threadId: threadId,
                          );
                        })
                      : null,
                ),
                hub(
                  FIcons.settings,
                  l10n.t('settings'),
                  () => then(() => open(Routes.agentSettings(agent.id))),
                ),
              ],
            ),
            const SizedBox(height: LnSpace.lg),
            LnSection(
              children: [
                LnListTile(
                  icon: FIcons.chartCandlestick,
                  title: l10n.t('charts'),
                  onTap: () => then(
                    () => open(
                      Routes.charts(threadId: threadId, agentId: agent.id),
                    ),
                  ),
                ),
                LnListTile(
                  icon: FIcons.clock,
                  title: l10n.t('routines'),
                  onTap: () =>
                      then(() => open(Routes.routines(agentId: agent.id))),
                ),
                LnListTile(
                  icon: FIcons.folder,
                  title: l10n.t('artifacts'),
                  onTap: () =>
                      then(() => open(Routes.artifacts(threadId: threadId))),
                ),
                LnListTile(
                  icon: FIcons.slidersHorizontal,
                  title: l10n.t('chatPrefs'),
                  onTap: () => then(() => showChatPrefsSheet(context)),
                ),
              ],
            ),
          ],
        ),
      );
    },
  );
}

/// The pull-up's ring under the last message: it fills as the owner pulls ([pull], in dp, full
/// at [agentInfoPullFull]) and holds the companion's 'pull' place.
class AgentInfoPull extends StatelessWidget {
  const AgentInfoPull({super.key, required this.pull, required this.face});

  final ValueListenable<double> pull;

  /// The companion's avatar at 36 dp.
  final Widget face;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    return IgnorePointer(
      child: ValueListenableBuilder<double>(
        valueListenable: pull,
        builder: (context, v, _) {
          final p = (v / agentInfoPullFull).clamp(0.0, 1.0);
          return Opacity(
            opacity: (v / 50).clamp(0.0, 1.0),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                SizedBox.square(
                  dimension: 60,
                  child: CustomPaint(
                    painter: _Arc(p, ln.colors.brand),
                    child: Center(
                      child: GlassAnchor(id: 'pull', size: 36, child: face),
                    ),
                  ),
                ),
                const SizedBox(height: 6),
                Text(
                  context.l10n.t('conv_agentInfo'),
                  style: ln.text.caption.copyWith(
                    color: p >= 1 ? ln.colors.fg : ln.colors.fgMuted,
                  ),
                ),
              ],
            ),
          );
        },
      ),
    );
  }
}

class _Arc extends CustomPainter {
  _Arc(this.p, this.color);

  final double p;
  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    if (p <= 0) return;
    canvas.drawArc(
      Rect.fromCircle(center: size.center(Offset.zero), radius: 27),
      -1.5707963267948966,
      6.283185307179586 * p,
      false,
      Paint()
        ..color = color
        ..style = PaintingStyle.stroke
        ..strokeWidth = 3
        ..strokeCap = StrokeCap.round,
    );
  }

  @override
  bool shouldRepaint(_Arc old) => old.p != p || old.color != color;
}
