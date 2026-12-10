// The companion's place on a surface of its own (Market, Profile): a [GlassAnchor] holding the
// open chat's agent, or the owner's personal agent (else the first in the owner's order) when no
// direct chat is open.
import 'package:flutter/widgets.dart';

import '../../app/open_chat.dart';
import '../../avatar/avatar.dart';
import '../../design/design.dart';
import '../../state/actions/base.dart';
import '../../state/app_state.dart';

class CompanionFace extends StatelessWidget {
  const CompanionFace({
    super.key,
    required this.anchor,
    required this.size,
    required this.fallback,
    this.animate = true,
    this.state,
  });

  /// The [GlassAnchor] id of this place.
  final String anchor;
  final double size;
  final bool animate;

  /// Shown before the owner has an agent.
  final Widget fallback;

  /// What the place shows; null rests (asleep while the agent is paused).
  final LonoraAvatarState? state;

  @override
  Widget build(BuildContext context) => ValueListenableBuilder<String?>(
    valueListenable: OpenChat.instance,
    builder: (context, open, _) {
      final agent = context.select((AppState s) {
        final agents = s.shell.orderedAgents;
        return agents.where((a) => a.id == open).firstOrNull ??
            agents.where((a) => a.isPersonal).firstOrNull ??
            agents.firstOrNull;
      });
      if (agent == null) return fallback;
      return GlassAnchor(
        id: anchor,
        size: size,
        child: LonoraAvatar(
          agentId: agent.id,
          face: agent.avatar,
          color: agent.color,
          state:
              state ??
              (agent.paused
                  ? LonoraAvatarState.sleeping
                  : LonoraAvatarState.idle),
          size: size,
          animate: animate,
        ),
      );
    },
  );
}
