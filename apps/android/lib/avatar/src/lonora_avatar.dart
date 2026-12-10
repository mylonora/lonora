// The Lonora agent avatar widget: the owner's Glass Bloub ball.
import 'dart:async';
import 'dart:ui' show FlutterView;

import 'package:flutter/material.dart' show Theme;
import 'package:flutter/scheduler.dart';
import 'package:flutter/services.dart' show HapticFeedback;
import 'package:flutter/widgets.dart';

import 'avatar_colors.dart';
import 'avatar_motion.dart';
import 'avatar_painter.dart';
import 'avatar_state.dart';

/// The agent's own avatar: a glass ball in the agent colour with a dark visor and two eyes,
/// whose state shows in the eyes, the motion and the light round it. Nothing is drawn on it.
///
/// * [agentId] sets where it starts on the blink schedule and, when [color] is empty or
///   unknown, the shell colour.
/// * [face] is `Agent.avatar`. The ball no longer draws it; the look is the colour.
/// * [color] is `Agent.color`: a palette id/name/hex or any `#rgb/#rrggbb`. Light or dark
///   follows the app theme.
/// * [animate] runs a ≤ 30 fps ticker only while visible, foregrounded, inside an enabled
///   [TickerMode] and with animations allowed; otherwise a still poster of the state is drawn
///   (use `animate: false` in long lists).
/// * Under an [AvatarMotionScope] (a place of the companion) an animated avatar draws the
///   scope's engine for [agentId], shared with the companion's other places.
/// * A real tap on the ball (down within 0.55 × [size] of its centre, moved at most 12 dp,
///   up within 380 ms) plays the next reaction with a light tick; a drag or a scroll that
///   starts on it does nothing. At rest the eyes follow a touch. It never claims the gesture,
///   so a surrounding row still receives its tap. [onTap] is optional and, when set, makes
///   the avatar itself tappable.
class LonoraAvatar extends StatefulWidget {
  const LonoraAvatar({
    super.key,
    required this.agentId,
    this.face,
    this.color,
    this.state = LonoraAvatarState.idle,
    this.size = 44,
    this.animate = true,
    this.onTap,
  });

  final String agentId;
  final String? face;
  final String? color;
  final LonoraAvatarState state;
  final double size;
  final bool animate;
  final VoidCallback? onTap;

  @override
  State<LonoraAvatar> createState() => _LonoraAvatarWidgetState();
}

/// Gives the avatars below it the engines of [pool]: the companion's places.
class AvatarMotionScope extends InheritedWidget {
  const AvatarMotionScope({
    super.key,
    required this.pool,
    required super.child,
  });

  final AvatarMotionPool pool;

  static AvatarMotionPool? maybeOf(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<AvatarMotionScope>()?.pool;

  @override
  bool updateShouldNotify(AvatarMotionScope old) => old.pool != pool;
}

/// What counts as a tap on the ball (the design's press: 0.55 × size, 12 px, 380 ms).
const double _tapReach = 0.55;
const double _tapSlop = 12;
const Duration _tapTime = Duration(milliseconds: 380);
const Duration _offscreenPoll = Duration(milliseconds: 500);

class _LonoraAvatarWidgetState extends State<LonoraAvatar>
    with SingleTickerProviderStateMixin {
  /// The engine drawn: its own, or the companion's shared one.
  late AvatarMotion _motion;
  AvatarMotion? _own;
  late final Ticker _ticker;
  late final AppLifecycleListener _lifecycle;
  late AvatarBrushes _brushes;
  Timer? _offscreen;
  bool _foreground = true;
  bool _reduced = false;
  bool _started = false;
  FlutterView? _view;
  AvatarMotionPool? _pool;

  /// The press that may become a tap: its pointer and where it went down; it lapses after
  /// [_tapTime].
  ({int pointer, Offset at})? _press;
  Timer? _pressLapse;

  bool get _animating => widget.animate && !_reduced;

  @override
  void initState() {
    super.initState();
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

  /// Draws the shared engine when animated under a scope, else one of its own.
  void _bind() {
    final pool = _animating ? _pool : null;
    if (pool != null) {
      _own?.dispose();
      _own = null;
      _motion = pool.of(widget.agentId, widget.state);
    } else {
      _motion = _own ??= AvatarMotion(widget.agentId, widget.state);
    }
    _motion.setState(widget.state);
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _view = View.maybeOf(context);
    _resolveBrushes();
    final reduced = MediaQuery.maybeDisableAnimationsOf(context) ?? false;
    final pool = AvatarMotionScope.maybeOf(context);
    if (!_started || reduced != _reduced || pool != _pool) {
      _reduced = reduced;
      _pool = pool;
      _bind();
      _started = true;
      _restart();
    }
  }

  @override
  void didUpdateWidget(LonoraAvatar old) {
    super.didUpdateWidget(old);
    _resolveBrushes();
    if (old.agentId != widget.agentId) {
      _own?.dispose();
      _own = null;
      _bind();
    } else if (old.animate != widget.animate) {
      _bind();
    } else if (old.state != widget.state) {
      _motion.setState(widget.state);
    }
    if (old.state != widget.state ||
        old.animate != widget.animate ||
        old.agentId != widget.agentId) {
      _restart();
    }
  }

  @override
  void dispose() {
    _offscreen?.cancel();
    _pressLapse?.cancel();
    _lifecycle.dispose();
    _ticker.dispose();
    _own?.dispose();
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

  void _tick(Duration _) {
    final stamp = SchedulerBinding.instance.currentFrameTimeStamp;
    if (!_motion.due(stamp)) return;
    if (!_onScreen()) {
      _pauseOffscreen();
      return;
    }
    // A shared engine shows the state of the place on the screen now.
    _motion
      ..setState(widget.state)
      ..advance(stamp);
  }

  void _aim(Offset local) {
    if (!_animating) return;
    final size = widget.size;
    _motion.aim(
      ((local.dx / size - 0.5) * 2).clamp(-1.0, 1.0),
      ((local.dy / size - 0.5) * 2).clamp(-1.0, 1.0),
    );
  }

  void _down(PointerDownEvent event) {
    _press = null;
    if (!_animating) return;
    final size = widget.size;
    final centre = Offset(size / 2, size / 2);
    if ((event.localPosition - centre).distance > size * _tapReach) return;
    _aim(event.localPosition);
    _press = (pointer: event.pointer, at: event.position);
    _pressLapse?.cancel();
    _pressLapse = Timer(_tapTime, () => _press = null);
  }

  void _move(PointerMoveEvent event) {
    final press = _press;
    if (press == null || press.pointer != event.pointer) return;
    if ((event.position - press.at).distance > _tapSlop) {
      _press = null;
      return;
    }
    _aim(event.localPosition);
  }

  void _up(PointerUpEvent event) {
    final press = _press;
    _press = null;
    if (press == null || press.pointer != event.pointer || !_animating) return;
    _pressLapse?.cancel();
    if ((event.position - press.at).distance > _tapSlop) return;
    HapticFeedback.selectionClick();
    _motion.react();
  }

  @override
  Widget build(BuildContext context) {
    final size = widget.size;
    final box = size * avatarBoxScale, inset = (box - size) / 2;
    Widget avatar = Listener(
      behavior: HitTestBehavior.opaque,
      onPointerDown: _down,
      onPointerMove: _move,
      onPointerUp: _up,
      onPointerCancel: (_) => _press = null,
      child: SizedBox.square(
        dimension: size,
        child: Stack(
          clipBehavior: Clip.none,
          children: [
            Positioned(
              left: -inset,
              top: -inset,
              width: box,
              height: box,
              child: RepaintBoundary(
                child: CustomPaint(painter: AvatarPainter(_motion, _brushes)),
              ),
            ),
          ],
        ),
      ),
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
}
