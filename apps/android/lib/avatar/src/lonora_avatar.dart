// The Lonora agent avatar widget: the owner's Glass Bloub ball.
import 'dart:async';
import 'dart:math' as math;
import 'dart:ui' show FlutterView;

import 'package:flutter/material.dart' show Theme;
import 'package:flutter/scheduler.dart';
import 'package:flutter/widgets.dart';

import '../../design/tokens.dart';
import 'avatar_colors.dart';
import 'avatar_faces.dart';
import 'avatar_motion.dart';
import 'avatar_painter.dart';
import 'avatar_state.dart';

/// The agent's own avatar: a glass ball in the agent colour with a dark visor and two eyes,
/// whose state shows in the eyes, the motion and the light round it.
///
/// * [agentId] sets where it starts on the blink schedule and, when [color] is empty or
///   unknown, the shell colour.
/// * [face] is `Agent.avatar`. The ball no longer draws it; the look is the colour.
/// * [color] is `Agent.color`: a palette id/name/hex or any `#rgb/#rrggbb`. Light or dark
///   follows the app theme.
/// * [animate] runs a ≤ 30 fps ticker only while visible, foregrounded, inside an enabled
///   [TickerMode] and with animations allowed; otherwise a still poster of the state is drawn
///   (use `animate: false` in long lists).
/// * A touch plays the next reaction and, at rest, the eyes follow it. It never claims the
///   gesture, so a surrounding row still receives its tap. [onTap] is optional and, when set,
///   makes the avatar itself tappable.
class LonoraAvatar extends StatefulWidget {
  const LonoraAvatar({
    super.key,
    required this.agentId,
    this.face,
    this.color,
    this.state = LonoraAvatarState.idle,
    this.size = 44,
    this.tradesOnItsOwn = false,
    this.animate = true,
    this.onTap,
  });

  final String agentId;
  final String? face;
  final String? color;
  final LonoraAvatarState state;
  final double size;
  final bool tradesOnItsOwn;
  final bool animate;
  final VoidCallback? onTap;

  @override
  State<LonoraAvatar> createState() => _LonoraAvatarWidgetState();
}

/// Frames closer than this are skipped: 30 fps on 60/90/120 Hz displays.
const Duration _frameInterval = Duration(milliseconds: 30);
const Duration _offscreenPoll = Duration(milliseconds: 500);

class _LonoraAvatarWidgetState extends State<LonoraAvatar>
    with SingleTickerProviderStateMixin {
  late final AvatarMotion _motion;
  late final Ticker _ticker;
  late final AppLifecycleListener _lifecycle;
  late AvatarBrushes _brushes;
  Timer? _offscreen;
  bool _foreground = true;
  bool _reduced = false;
  bool _started = false;
  FlutterView? _view;
  Duration? _previous;

  bool get _animating => widget.animate && !_reduced;

  @override
  void initState() {
    super.initState();
    _motion = AvatarMotion(widget.agentId, widget.state);
    _ticker = createTicker(_tick);
    final lifecycle = SchedulerBinding.instance.lifecycleState;
    _foreground = lifecycle == null || lifecycle == AppLifecycleState.resumed;
    _lifecycle = AppLifecycleListener(onStateChange: _onLifecycle);
  }

  void _resolveBrushes() {
    _brushes = AvatarBrushes.of(
      resolveAvatarColor(widget.agentId, widget.color).hex,
      light: Theme.of(context).brightness == Brightness.light,
    );
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _view = View.maybeOf(context);
    _resolveBrushes();
    final reduced = MediaQuery.maybeDisableAnimationsOf(context) ?? false;
    if (!_started || reduced != _reduced) {
      _started = true;
      _reduced = reduced;
      _restart();
    }
  }

  @override
  void didUpdateWidget(LonoraAvatar old) {
    super.didUpdateWidget(old);
    _resolveBrushes();
    if (old.state != widget.state) _motion.setState(widget.state);
    if (old.state != widget.state || old.animate != widget.animate) _restart();
  }

  @override
  void dispose() {
    _offscreen?.cancel();
    _lifecycle.dispose();
    _ticker.dispose();
    _motion.dispose();
    super.dispose();
  }

  /// Shows the poster when still, and (re)starts the loop when animating.
  void _restart() {
    if (!_animating) _motion.poster();
    _syncTicker();
  }

  void _onLifecycle(AppLifecycleState state) {
    _foreground = state == AppLifecycleState.resumed;
    _syncTicker();
  }

  void _syncTicker() {
    final run = _animating && _foreground;
    if (run && !_ticker.isActive && _offscreen == null) {
      _previous = null;
      _ticker.start();
    } else if (!run) {
      _offscreen?.cancel();
      _offscreen = null;
      if (_ticker.isActive) _ticker.stop();
    }
  }

  bool _onScreen() {
    final box = context.findRenderObject();
    final view = _view;
    if (box is! RenderBox || !box.attached || !box.hasSize || view == null) {
      return true;
    }
    final rect = MatrixUtils.transformRect(
      box.getTransformTo(null),
      Offset.zero & box.size,
    );
    return rect.overlaps(
      Offset.zero & (view.physicalSize / view.devicePixelRatio),
    );
  }

  /// Off screen the ticker stops and a cheap timer checks back, so a cached list row
  /// does not keep the engine producing frames.
  void _pauseOffscreen() {
    _ticker.stop();
    _offscreen = Timer.periodic(_offscreenPoll, (timer) {
      if (!mounted || !_onScreen()) return;
      timer.cancel();
      _offscreen = null;
      _syncTicker();
    });
  }

  void _tick(Duration now) {
    final previous = _previous;
    if (previous != null && now - previous < _frameInterval) return;
    if (!_onScreen()) {
      _pauseOffscreen();
      return;
    }
    final dt = previous == null
        ? 0.0
        : math.min((now - previous).inMicroseconds / 1e6, 0.064);
    _previous = now;
    _motion.tick(dt);
  }

  void _aim(Offset local) {
    if (!_animating) return;
    final size = widget.size;
    _motion.aim(
      ((local.dx / size - 0.5) * 2).clamp(-1.0, 1.0),
      ((local.dy / size - 0.5) * 2).clamp(-1.0, 1.0),
    );
  }

  @override
  Widget build(BuildContext context) {
    final size = widget.size;
    final box = size * avatarBoxScale, inset = (box - size) / 2;
    Widget avatar = Stack(
      clipBehavior: Clip.none,
      children: [
        Positioned(
          left: -inset,
          top: -inset,
          width: box,
          height: box,
          child: RepaintBoundary(
            child: CustomPaint(
              painter: AvatarPainter(_motion, _brushes, floor: widget.animate),
            ),
          ),
        ),
        if (widget.tradesOnItsOwn) ...[
          const Positioned(
            left: -3,
            top: -3,
            right: -3,
            bottom: -3,
            child: IgnorePointer(
              child: CustomPaint(painter: AvatarRingPainter()),
            ),
          ),
          _crown(context, math.max(12.0, size * 0.34)),
        ],
      ],
    );
    avatar = Listener(
      behavior: HitTestBehavior.opaque,
      onPointerDown: (event) {
        if (!_animating) return;
        _aim(event.localPosition);
        _motion.react();
      },
      onPointerMove: (event) => _aim(event.localPosition),
      child: SizedBox.square(dimension: size, child: avatar),
    );
    if (widget.onTap != null) {
      avatar = GestureDetector(
        behavior: HitTestBehavior.opaque,
        onTap: widget.onTap,
        child: avatar,
      );
    }
    return avatar;
  }

  /// Crown at right −3 / top −4 of the ring box, which itself is inset −3.
  Widget _crown(BuildContext context, double crownSize) {
    final dark = Theme.of(context).brightness == Brightness.dark;
    return Positioned(
      right: -6,
      top: -7,
      width: crownSize,
      height: crownSize,
      child: Semantics(
        label: avatarWord(context, 'onItsOwn'),
        child: IgnorePointer(
          child: CustomPaint(
            painter: AvatarCrownPainter(
              dark ? LnPalette.dark.bg : LnPalette.light.bg,
            ),
          ),
        ),
      ),
    );
  }
}
