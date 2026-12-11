// The profile hub's hero: the agent's live avatar, name, role, status and the three primary
// actions, composed from the kit. It has no surface of its own: it sits on the profile page's
// screen-fixed gradient ([LnPalette.profileTop] → [LnPalette.profileBottom]).
import 'package:flutter/widgets.dart';

import '../../../avatar/avatar.dart';
import '../../../core/models/models.dart';
import '../../../design/design.dart';
import '../../../l10n/l10n.dart';

/// One of the hero's primary actions (Message · Call · Tasks).
@immutable
class HubAction {
  const HubAction({
    required this.icon,
    required this.label,
    required this.onTap,
    this.enabled = true,
  });

  final IconData icon;
  final String label;
  final VoidCallback onTap;

  /// Dimmed but still tappable (it explains why, e.g. calls not set up).
  final bool enabled;
}

class AgentHero extends StatelessWidget {
  const AgentHero({
    super.key,
    required this.agent,
    required this.avatarState,
    required this.statusKind,
    required this.statusLabel,
    required this.role,
    required this.actions,
    required this.topPadding,
    required this.onEdit,
    this.avatarKey,
    this.animate = true,
  });

  final Agent agent;
  final LonoraAvatarState avatarState;
  final StatusChipKind statusKind;
  final String statusLabel;
  final String role;
  final List<HubAction> actions;

  /// Room for the floating header row above the avatar.
  final double topPadding;
  final VoidCallback onEdit;
  final GlobalKey? avatarKey;
  final bool animate;

  static const double avatarSize = 96;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    final l10n = context.l10n;

    final face = Semantics(
      image: true,
      label: agent.name,
      child: GlassAnchor(
        key: avatarKey,
        id: 'hero',
        size: avatarSize,
        child: LonoraAvatar(
          agentId: agent.id,
          face: agent.avatar,
          color: agent.color,
          state: avatarState,
          size: avatarSize,
          animate: animate,
        ),
      ),
    );
    final cover = ModalRoute.of(context)?.secondaryAnimation;
    final avatar = cover == null
        ? face
        : FadeTransition(opacity: ReverseAnimation(cover), child: face);

    return Padding(
      padding: EdgeInsetsDirectional.fromSTEB(
        LnSpace.pageGutter,
        topPadding,
        LnSpace.pageGutter,
        LnSpace.lg,
      ),
      child: Column(
        children: [
          avatar,
          const SizedBox(height: LnSpace.sm),
          Semantics(
            header: true,
            child: Text(
              agent.name,
              textAlign: TextAlign.center,
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              style: ln.text.display.copyWith(color: c.fg),
            ),
          ),
          const SizedBox(height: LnSpace.sm),
          Semantics(
            liveRegion: true,
            child: StatusChip(label: statusLabel, kind: statusKind),
          ),
          if (role.isNotEmpty) ...[
            const SizedBox(height: LnSpace.xxs),
            Text(
              role,
              textAlign: TextAlign.center,
              maxLines: 3,
              overflow: TextOverflow.ellipsis,
              style: ln.text.caption.copyWith(color: c.fgMuted),
            ),
          ],
          const SizedBox(height: LnSpace.sm),
          BlockButton(
            label: l10n.t('edit'),
            variant: BlockButtonVariant.secondary,
            expand: false,
            onPressed: onEdit,
          ),
          const SizedBox(height: LnSpace.lg),
          Row(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              for (final a in actions)
                Expanded(child: _HubActionButton(action: a)),
            ],
          ),
        ],
      ),
    );
  }
}

class _HubActionButton extends StatelessWidget {
  const _HubActionButton({required this.action});

  final HubAction action;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    // On the profile gradient: a 7 % ink lift in dark (the page's own controls read one step
    // above the gradient), the white chrome circle with its rim and shadow in light.
    final circle = Container(
      width: 52,
      height: 52,
      alignment: Alignment.center,
      decoration: BoxDecoration(
        color: c.isDark ? c.fill4 : c.chromeCircle,
        shape: BoxShape.circle,
        border: Border.fromBorderSide(ln.chromeRim),
        boxShadow: c.isDark ? null : ln.chromeShadow,
      ),
      child: Icon(action.icon, size: LnSize.chromeIcon, color: c.fg),
    );
    return LnTappable(
      onTap: action.onTap,
      haptic: true,
      semanticLabel: action.label,
      excludeChildSemantics: true,
      child: Opacity(
        opacity: action.enabled ? 1 : 0.4,
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: 48),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              circle,
              const SizedBox(height: 6),
              Text(
                action.label,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: ln.text.footnote.copyWith(color: c.fg),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
