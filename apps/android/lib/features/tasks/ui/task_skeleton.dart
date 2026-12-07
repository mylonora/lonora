// Lonora · Tasks UI — shimmering placeholders shown ~480 ms while a list or a task page loads.
//
// [TaskRowsSkeleton] is shaped like TaskRow (ring · two-line title · state line).
// [BubblesSkeleton] is shaped like a short exchange: one agent bubble, one owner bubble, one
// longer agent bubble with a card under it.

import 'package:flutter/widgets.dart';
import 'package:shimmer/shimmer.dart';

import '../../../design/design.dart';

Widget _shimmer(BuildContext context, Widget child, {String label = ''}) {
  final c = context.ln.colors;
  final base = Color.alphaBlend(c.fill3, c.bg);
  final hi = Color.alphaBlend(c.fill1, c.bg);
  final reduce = MediaQuery.maybeDisableAnimationsOf(context) ?? false;
  return Semantics(
    label: label,
    child: ExcludeSemantics(
      child: reduce
          ? child
          : Shimmer.fromColors(
              baseColor: base,
              highlightColor: hi,
              period: const Duration(milliseconds: 1400),
              child: child,
            ),
    ),
  );
}

Widget _bar(Color color, double w, double h, {double? r}) => Container(
  width: w,
  height: h,
  decoration: BoxDecoration(
    color: color,
    borderRadius: BorderRadius.all(Radius.circular(r ?? h / 2)),
  ),
);

class TaskRowsSkeleton extends StatelessWidget {
  const TaskRowsSkeleton({super.key, this.count = 5, this.label = ''});
  final int count;
  final String label;

  @override
  Widget build(BuildContext context) {
    final c = context.ln.colors;
    final base = Color.alphaBlend(c.fill3, c.bg);
    return _shimmer(
      context,
      label: label,
      Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          for (var i = 0; i < count; i++)
            Padding(
              padding: const EdgeInsetsDirectional.fromSTEB(20, 14, 20, 14),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  _bar(base, 22, 22),
                  const SizedBox(width: 14),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          children: [
                            _bar(base, 150.0 + (i * 41) % 80, 14),
                            const Spacer(),
                            _bar(base, 34, 11),
                          ],
                        ),
                        const SizedBox(height: 9),
                        _bar(base, 110.0 + (i * 29) % 70, 11),
                      ],
                    ),
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }
}

class BubblesSkeleton extends StatelessWidget {
  const BubblesSkeleton({super.key, this.label = ''});
  final String label;

  @override
  Widget build(BuildContext context) {
    final c = context.ln.colors;
    final base = Color.alphaBlend(c.fill3, c.bg);
    Widget bubble(double w, double h, {required bool mine}) => Align(
      alignment: mine
          ? AlignmentDirectional.centerEnd
          : AlignmentDirectional.centerStart,
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 6),
        child: _bar(base, w, h, r: 20),
      ),
    );
    return _shimmer(
      context,
      label: label,
      Padding(
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            bubble(230, 58, mine: false),
            bubble(170, 40, mine: true),
            bubble(270, 92, mine: false),
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: Padding(
                padding: const EdgeInsets.only(top: 4),
                child: _bar(base, 270, 64, r: 16),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// Shows [skeleton] for at least [TaskMotion.skeleton]-ish time, then cross-fades to [child]
/// once [ready]. Avoids a flash when the data is already cached.
class SkeletonSwitch extends StatefulWidget {
  const SkeletonSwitch({
    super.key,
    required this.ready,
    required this.skeleton,
    required this.child,
    this.minimum = const Duration(milliseconds: 480),
  });

  final bool ready;
  final Widget skeleton;
  final Widget child;
  final Duration minimum;

  @override
  State<SkeletonSwitch> createState() => _SkeletonSwitchState();
}

class _SkeletonSwitchState extends State<SkeletonSwitch> {
  bool _waited = false;

  @override
  void initState() {
    super.initState();
    Future<void>.delayed(widget.minimum, () {
      if (mounted) setState(() => _waited = true);
    });
  }

  @override
  Widget build(BuildContext context) {
    final show = widget.ready && _waited;
    return AnimatedSwitcher(
      duration: LnMotion.medium,
      switchInCurve: LnMotion.emphasized,
      child: KeyedSubtree(
        key: ValueKey(show),
        child: show ? widget.child : widget.skeleton,
      ),
    );
  }
}
