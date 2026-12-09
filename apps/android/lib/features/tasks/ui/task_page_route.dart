// Lonora · Tasks UI — the task page grows out of the thing you tapped and shrinks back into it.
//
// Open (220 ms, Cubic(0.2, 0, 0, 1)): a container transform from the strip's / row's rect to the
// full screen; corners 16 → 0, the page's content fades in over the first 60 %.
//
// Predictive back (Android 14+): while the edge is dragged the page scales down to 0.86, rounds
// its corners to 28 and follows the finger a little vertically. Released past 35 % it collapses
// into the strip it came from in 200 ms; released before, it springs back.
//
// The origin is re-measured on every frame from [originKey], so if the chat scrolled while the
// page was open, it still lands back on the strip.

import 'dart:ui' show lerpDouble;

import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';

import '../../../design/design.dart';
import 'task_motion.dart';

class TaskPageRoute<T> extends PageRoute<T> {
  TaskPageRoute({
    required this.builder,
    required this.originKey,
    super.settings,
  });

  final WidgetBuilder builder;

  /// The strip or row the page grows from (null origin → a plain fade-through).
  final GlobalKey originKey;

  /// 0 … 1 while a predictive-back drag is held; kept after a commit so the collapse starts
  /// from where the finger left the page.
  final ValueNotifier<double> backProgress = ValueNotifier(0);

  /// Vertical follow of the finger during the drag, in logical pixels.
  final ValueNotifier<double> backDy = ValueNotifier(0);

  @override
  Duration get transitionDuration => TaskMotion.open;

  @override
  Duration get reverseTransitionDuration => TaskMotion.collapse;

  /// The chat stays painted under the growing page.
  @override
  bool get opaque => false;

  @override
  bool get maintainState => true;

  @override
  Color? get barrierColor => null;

  @override
  String? get barrierLabel => null;

  @override
  void dispose() {
    backProgress.dispose();
    backDy.dispose();
    super.dispose();
  }

  Rect? originRect() {
    final box = originKey.currentContext?.findRenderObject() as RenderBox?;
    if (box == null || !box.attached || !box.hasSize) return null;
    return box.localToGlobal(Offset.zero) & box.size;
  }

  @override
  Widget buildPage(
    BuildContext context,
    Animation<double> animation,
    Animation<double> secondaryAnimation,
  ) => _BackGesture(route: this, child: builder(context));

  @override
  Widget buildTransitions(
    BuildContext context,
    Animation<double> animation,
    Animation<double> secondaryAnimation,
    Widget child,
  ) => _ContainerTransform(route: this, animation: animation, child: child);
}

class _ContainerTransform extends StatelessWidget {
  const _ContainerTransform({
    required this.route,
    required this.animation,
    required this.child,
  });

  final TaskPageRoute route;
  final Animation<double> animation;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final c = context.ln.colors;
    final screen = Offset.zero & MediaQuery.sizeOf(context);
    return AnimatedBuilder(
      animation: Listenable.merge([
        animation,
        route.backProgress,
        route.backDy,
      ]),
      child: child,
      builder: (context, child) {
        final reversing = animation.status == AnimationStatus.reverse;
        final t = (reversing ? Curves.easeInCubic : TaskMotion.curve).transform(
          animation.value,
        );
        final p = route.backProgress.value;
        final scale = 1 - (1 - TaskMotion.backMinScale) * p;

        // The page's own rect after the back drag (centered, following the finger).
        final full = Rect.fromCenter(
          center: screen.center.translate(0, route.backDy.value),
          width: screen.width * scale,
          height: screen.height * scale,
        );
        final origin = route.originRect();
        final rect = origin == null ? full : Rect.lerp(origin, full, t)!;
        final radius = lerpDouble(
          16,
          TaskMotion.backRadius * p,
          origin == null ? 1 : t,
        )!;
        final fade = origin == null
            ? t
            : Interval(0, 0.6, curve: Curves.easeOut).transform(t);

        return Stack(
          children: [
            Positioned.fromRect(
              rect: rect,
              child: ClipRRect(
                borderRadius: BorderRadius.circular(radius),
                child: ColoredBox(
                  color: c.bg,
                  // The page lays out at full size and is scaled into the rect, so text does
                  // not reflow while it grows.
                  child: FittedBox(
                    fit: BoxFit.fill,
                    alignment: Alignment.topCenter,
                    child: SizedBox.fromSize(
                      size: screen.size,
                      child: Opacity(opacity: fade, child: child),
                    ),
                  ),
                ),
              ),
            ),
          ],
        );
      },
    );
  }
}

/// Listens for Android's predictive back on the page that is on top, and drives
/// [TaskPageRoute.backProgress] / [TaskPageRoute.backDy].
class _BackGesture extends StatefulWidget {
  const _BackGesture({required this.route, required this.child});
  final TaskPageRoute route;
  final Widget child;

  @override
  State<_BackGesture> createState() => _BackGestureState();
}

class _BackGestureState extends State<_BackGesture>
    with WidgetsBindingObserver, SingleTickerProviderStateMixin {
  late final AnimationController _spring = AnimationController(
    vsync: this,
    duration: LnMotion.medium,
  );
  double _startY = 0;
  double _from = 0, _fromDy = 0;

  TaskPageRoute get route => widget.route;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _spring.addListener(() {
      final k = 1 - Curves.easeOutBack.transform(_spring.value);
      route.backProgress.value = (_from * k).clamp(0.0, 1.0);
      route.backDy.value = _fromDy * k;
    });
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _spring.dispose();
    super.dispose();
  }

  @override
  bool handleStartBackGesture(PredictiveBackEvent backEvent) {
    if (!route.isCurrent || !route.isActive) return false;
    _spring.stop();
    _startY = backEvent.touchOffset?.dy ?? 0;
    HapticFeedback.selectionClick();
    return true;
  }

  @override
  void handleUpdateBackGestureProgress(PredictiveBackEvent backEvent) {
    final h = MediaQuery.sizeOf(context).height;
    final p = backEvent.progress.clamp(0.0, 1.0);
    route.backProgress.value = p;
    final y = backEvent.touchOffset?.dy ?? _startY;
    route.backDy.value = h > 0
        ? ((y - _startY) / h).clamp(-1.0, 1.0) * 60 * p
        : 0;
  }

  @override
  void handleCancelBackGesture() => _springBack();

  @override
  void handleCommitBackGesture() {
    if (route.backProgress.value < TaskMotion.backCommit) {
      _springBack();
      return;
    }
    // Keep the shrunken rect: the 200 ms reverse transition collapses it into the strip.
    Navigator.of(context).pop();
  }

  void _springBack() {
    _from = route.backProgress.value;
    _fromDy = route.backDy.value;
    _spring.forward(from: 0);
  }

  @override
  Widget build(BuildContext context) => widget.child;
}

/// Opens [page] growing out of [originKey]'s widget.
Future<T?> openTaskPage<T>(
  BuildContext context, {
  required GlobalKey originKey,
  required WidgetBuilder page,
}) {
  HapticFeedback.lightImpact();
  // Pushed above the shell, the page still sees the companion, which flies into it.
  final share = GlassCompanionLayer.share(context);
  return Navigator.of(context, rootNavigator: true).push<T>(
    TaskPageRoute<T>(
      builder: (pageContext) => share(page(pageContext)),
      originKey: originKey,
    ),
  );
}
