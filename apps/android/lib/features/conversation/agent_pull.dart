import 'package:flutter/foundation.dart' show ValueListenable;
import 'package:flutter/widgets.dart';

import '../../design/design.dart';
import '../../l10n/l10n.dart';

const double agentInfoPullFull = 120;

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
                  context.l10n.t('conv_agentProfile'),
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
