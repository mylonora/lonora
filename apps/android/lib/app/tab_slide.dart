// Lonora · moving between the app's sections.
//
// Three ways, one motion:
// • tap a tab: the new page slides in from the side its tab is on (220 ms);
// • swipe the page sideways: the pages follow the finger, the bar's highlight follows the pages,
//   and on release they finish the move (past 32 % or on a flick) or spring back;
// • press the bar and drag (FloatingTabBar): the highlight rides under the finger and the pages
//   slide when it's let go.
//
// The bar's highlight is driven from here through [TabTrack], so pages and highlight always land
// together, whatever started the move.
//
// Use as StatefulShellRoute's navigatorContainerBuilder (router.dart):
//
//   navigatorContainerBuilder: (context, shell, children) => TabSlideStack(
//     index: shell.currentIndex,
//     swipeableCount: 4, // Chats, Tasks, Market, then the profile (the circle beside the bar)
//     track: TabTrack.main,
//     onSwipe: shell.goBranch,
//     children: children,
//   ),
//
// Every branch stays mounted (like IndexedStack); only the one or two pages on screen are painted.
// Directions mirror in RTL: there the next tab is to the left, so a finger moving right brings it.
//
// Not swiped: a branch past [swipeableCount], the edges where Android's back gesture
// lives, and anything inside a page that scrolls sideways itself (its own gesture wins).

import 'dart:math' as math;

import 'package:flutter/gestures.dart';
import 'package:flutter/scheduler.dart';
import 'package:flutter/services.dart' show HapticFeedback;
import 'package:flutter/widgets.dart';

import '../design/design.dart';

class TabSlideStack extends StatefulWidget {
  const TabSlideStack({
    super.key,
    required this.index,
    required this.children,
    this.swipeableCount = 0,
    this.onSwipe,
    this.track,
  });

  /// The branch on screen (the shell's current index).
  final int index;
  final List<Widget> children;

  /// The first N branches, in the tab bar's order, can be swiped between.
  final int swipeableCount;

  /// Called on release when a swipe lands on another branch (the shell's `goBranch`).
  final ValueChanged<int>? onSwipe;

  /// Receives the highlight's position, in tabs, on every frame of a move.
  final TabTrack? track;

  static const duration = Duration(milliseconds: 220);

  /// The slide's curve, the same as the bar's highlight.
  static const curve = Cubic(0.2, 0, 0, 1);

  /// After a flick: leaves at the finger's speed, lands softly.
  static const fling = Cubic(0.18, 0.72, 0.26, 1);

  /// Released past this share of the width, the move finishes.
  static const commitFraction = 0.32;

  /// A flick this fast (dp/s) finishes the move however short it was.
  static const flingVelocity = 420.0;

  /// No swipe starts this close to a side, where the system's back gesture lives.
  static const edge = 18.0;

  @override
  State<TabSlideStack> createState() => _TabSlideStackState();
}

class _TabSlideStackState extends State<TabSlideStack>
    with TickerProviderStateMixin {
  /// 0 → 1: how far the move from [_from] to [_to] has gone (already curved when animating).
  late final AnimationController _t = AnimationController(
    vsync: this,
    duration: TabSlideStack.duration,
  )..addListener(_tick);

  /// Pixels the page is pulled past the first or last section (it resists, then springs back).
  late final AnimationController _rubber = AnimationController.unbounded(
    vsync: this,
  )..addListener(_tick);

  late int _from = widget.index;
  late int _to = widget.index;

  /// Where the highlight starts this move, in tabs (a bar drag may hand it over mid-way).
  late double _barFrom = widget.index.toDouble();

  bool _dragging = false;
  double _drag = 0;
  double _width = 1;

  /// The branch a swipe asked the shell for, until the shell reports it.
  int? _swipedTo;

  /// True while didUpdateWidget runs: nothing may notify the bar mid-build.
  bool _quiet = false;

  int get _count => widget.swipeableCount;
  bool get _rtl => Directionality.of(context) == TextDirection.rtl;

  @override
  void initState() {
    super.initState();
    if (widget.index < _count) widget.track?.reset(widget.index.toDouble());
    SchedulerBinding.instance.addPostFrameCallback((_) => _publish());
  }

  @override
  void didUpdateWidget(TabSlideStack old) {
    super.didUpdateWidget(old);
    if (old.index == widget.index) return;
    if (widget.index == _swipedTo) {
      _swipedTo = null; // our own swipe: its settle is already running
      return;
    }
    // A tap on a tab, a bar drag, a deep link: slide from what's on screen to the new branch.
    _quiet = true;
    _rubber.value = 0;
    _from = _t.value >= 0.5 ? _to : _from;
    if (_from == widget.index) _from = old.index;
    _to = widget.index;
    _barFrom = _from < _count
        ? (widget.track?.position ?? _from.toDouble())
        : _to.toDouble();
    _dragging = false;
    final reduce = MediaQuery.maybeDisableAnimationsOf(context) ?? false;
    if (reduce) {
      _from = _to = widget.index;
      _t.value = 0;
    } else {
      _t.value = 0;
      _t
          .animateTo(
            1,
            duration: TabSlideStack.duration,
            curve: TabSlideStack.curve,
          )
          .whenComplete(_finish);
    }
    _quiet = false;
    SchedulerBinding.instance.addPostFrameCallback((_) => _publish());
  }

  @override
  void dispose() {
    _t.dispose();
    _rubber.dispose();
    super.dispose();
  }

  void _tick() {
    if (_quiet) return;
    setState(() {});
    _publish();
  }

  void _finish() {
    if (!mounted) return;
    _from = _to = widget.index;
    _dragging = false;
    _t.value = 0; // notifies: rebuild + publish
    setState(() {});
    _publish();
  }

  /// Tells the bar where its highlight is.
  void _publish() {
    final track = widget.track;
    if (track == null || !mounted) return;
    double pos;
    if (_from == _to) {
      // Past the swipeable branches: the bar hides its highlight.
      if (_from >= _count) return;
      // Pulled past an end: the highlight leans the same way, a little.
      final lean = _rubber.value * (_rtl ? 1 : -1) / _width;
      pos = _from + lean;
    } else if (_to >= _count) {
      pos = _barFrom;
    } else if (_from >= _count) {
      pos = _to.toDouble();
    } else {
      pos = _barFrom + (_to - _barFrom) * _t.value;
    }
    track.set(pos, dragging: _dragging);
  }

  // ── the swipe ──

  bool _allow(PointerDownEvent e) {
    if (widget.onSwipe == null || _count < 2 || widget.index >= _count) {
      return false;
    }
    if (_t.isAnimating || _rubber.isAnimating) return false;
    final size = MediaQuery.sizeOf(context);
    final insets = MediaQuery.systemGestureInsetsOf(context);
    final left = math.max(insets.left, TabSlideStack.edge);
    final right = math.max(insets.right, TabSlideStack.edge);
    return e.position.dx > left && e.position.dx < size.width - right;
  }

  void _onStart(DragStartDetails d) {
    _dragging = true;
    _drag = 0;
    _from = _to = widget.index;
    _barFrom = _from.toDouble();
    _t.value = 0;
    _rubber.value = 0;
  }

  void _onUpdate(DragUpdateDetails d) {
    if (!_dragging) return;
    _drag += d.primaryDelta ?? 0;
    // LTR: a finger moving left brings the next tab; RTL: a finger moving right does.
    final toward = _from + _drag.sign.toInt() * (_rtl ? 1 : -1);
    if (_drag == 0 || toward < 0 || toward >= _count) {
      _to = _from;
      _t.value = 0;
      _rubber.value = _resist(_drag);
    } else {
      _to = toward;
      _rubber.value = 0;
      _t.value = (_drag.abs() / _width).clamp(0.0, 1.0);
    }
  }

  /// Past the first or last section the page moves less and less (at most 14 % of the width).
  double _resist(double d) {
    final cap = _width * 0.14;
    return d.sign * cap * (1 - math.exp(-d.abs() * 0.4 / cap));
  }

  void _onEnd(DragEndDetails d) => _release(d.primaryVelocity ?? 0);

  void _onCancel() => _release(0);

  /// [v] is the finger's speed at release in dp/s, + rightwards.
  void _release(double v) {
    if (!_dragging) return;
    _dragging = false;
    if (_to == _from) {
      _rubber.animateTo(
        0,
        duration: TabSlideStack.duration,
        curve: TabSlideStack.curve,
      );
      return;
    }
    final p = _t.value;
    final flick =
        v.abs() > TabSlideStack.flingVelocity &&
        v.sign == _drag.sign &&
        p > 0.03;
    if (p > TabSlideStack.commitFraction || flick) {
      final left = (1 - p) * _width;
      final ms = flick
          ? left / math.max(v.abs() * 0.0016, 1.2)
          : 120 + (1 - p) * 180;
      _swipedTo = _to;
      HapticFeedback.selectionClick();
      widget.onSwipe?.call(_to);
      _t
          .animateTo(
            1,
            duration: Duration(milliseconds: ms.clamp(150, 300).round()),
            curve: flick ? TabSlideStack.fling : TabSlideStack.curve,
          )
          .whenComplete(_finish);
    } else {
      _t
          .animateBack(
            0,
            duration: Duration(milliseconds: (120 + p * 180).round()),
            curve: TabSlideStack.curve,
          )
          .whenComplete(() {
            if (!mounted) return;
            setState(() => _to = _from);
            _publish();
          });
    }
  }

  @override
  Widget build(BuildContext context) {
    final rtl = _rtl;
    final moving = _from != _to;
    // +1: the target page sits on the end side (right in LTR, left in RTL).
    final side = (_to > _from ? 1.0 : -1.0) * (rtl ? -1 : 1);
    final e = _t.value;
    return LayoutBuilder(
      builder: (context, c) {
        _width = math.max(1, c.maxWidth);
        return RawGestureDetector(
          gestures: {
            _SwipeRecognizer:
                GestureRecognizerFactoryWithHandlers<_SwipeRecognizer>(
                  () => _SwipeRecognizer(allow: _allow, debugOwner: this),
                  (r) => r
                    ..dragStartBehavior = DragStartBehavior.start
                    ..onStart = _onStart
                    ..onUpdate = _onUpdate
                    ..onEnd = _onEnd
                    ..onCancel = _onCancel,
                ),
          },
          child: Stack(
            fit: StackFit.expand,
            children: [
              for (var i = 0; i < widget.children.length; i++)
                _Pane(
                  key: ValueKey(i),
                  visible: i == _from || i == _to,
                  interactive: i == widget.index && !moving && !_dragging,
                  dx: !moving
                      ? (i == _from ? _rubber.value : 0)
                      : i == _from
                      ? -side * e * _width
                      : side * (1 - e) * _width,
                  child: widget.children[i],
                ),
            ],
          ),
        );
      },
    );
  }
}

/// A horizontal drag that never starts at the screen's side edges or where [allow] says no.
class _SwipeRecognizer extends HorizontalDragGestureRecognizer {
  _SwipeRecognizer({required this.allow, super.debugOwner});

  final bool Function(PointerDownEvent event) allow;

  @override
  bool isPointerAllowed(PointerEvent event) {
    if (event is PointerDownEvent && !allow(event)) return false;
    return super.isPointerAllowed(event);
  }
}

class _Pane extends StatelessWidget {
  const _Pane({
    super.key,
    required this.visible,
    required this.interactive,
    required this.dx,
    required this.child,
  });

  final bool visible;
  final bool interactive;

  /// Horizontal offset in logical pixels.
  final double dx;
  final Widget child;

  @override
  Widget build(BuildContext context) => Offstage(
    offstage: !visible,
    child: TickerMode(
      enabled: visible,
      child: IgnorePointer(
        ignoring: !interactive,
        child: Transform.translate(
          offset: Offset(dx, 0),
          child: ColoredBox(color: context.ln.colors.bg, child: child),
        ),
      ),
    ),
  );
}
