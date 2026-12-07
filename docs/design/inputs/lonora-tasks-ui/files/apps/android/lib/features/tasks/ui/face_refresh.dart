// Lonora · Tasks UI — pull to refresh with the agent's face instead of a spinner.
//
// Pull down: the face drops in from under the header, grows with the pull and looks
// «listening». Past the threshold it nods (haptic) and, on release, «thinks» while the load
// runs, then «success» for a beat and slides back up. The face alone says every state: no
// icon, arrow or spinner is drawn on or around it.

import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';

import '../../../avatar/avatar.dart';
import '../../../design/design.dart';

class FaceRefresh extends StatefulWidget {
  const FaceRefresh({
    super.key,
    required this.onRefresh,
    required this.child,
    this.agentId = 'lonora',
    this.face,
    this.color,
  });

  final Future<void> Function() onRefresh;

  /// A scrollable; it gets bouncing physics so the pull has something to read on Android.
  final Widget child;

  /// Whose face pulls down. The Tasks tab passes the main agent.
  final String agentId;
  final String? face;
  final String? color;

  @override
  State<FaceRefresh> createState() => _FaceRefreshState();
}

enum _Phase { idle, pulling, armed, loading, done }

class _FaceRefreshState extends State<FaceRefresh>
    with SingleTickerProviderStateMixin {
  static const _threshold = 72.0;
  static const _rest = 56.0;
  static const _face = 36.0;

  double _pull = 0;
  _Phase _phase = _Phase.idle;
  late final AnimationController _settle = AnimationController(
    vsync: this,
    duration: LnMotion.slow,
  );
  double _settleFrom = 0, _settleTo = 0;

  @override
  void initState() {
    super.initState();
    _settle.addListener(() {
      final t = LnMotion.emphasized.transform(_settle.value);
      setState(() => _pull = _settleFrom + (_settleTo - _settleFrom) * t);
    });
  }

  @override
  void dispose() {
    _settle.dispose();
    super.dispose();
  }

  void _animateTo(double to) {
    _settleFrom = _pull;
    _settleTo = to;
    _settle.forward(from: 0);
  }

  bool _onScroll(ScrollNotification n) {
    if (n.depth != 0) return false;
    if (_phase == _Phase.loading || _phase == _Phase.done) return false;
    final m = n.metrics;
    if (n is ScrollUpdateNotification || n is OverscrollNotification) {
      final over = (m.minScrollExtent - m.pixels).clamp(0.0, 200.0);
      final dragging = switch (n) {
        ScrollUpdateNotification(:final dragDetails) => dragDetails != null,
        OverscrollNotification(:final dragDetails) => dragDetails != null,
        _ => false,
      };
      if (!dragging && over == 0) return false;
      final armed = over >= _threshold;
      if (armed && _phase != _Phase.armed) HapticFeedback.selectionClick();
      setState(() {
        _pull = over;
        _phase = over <= 0
            ? _Phase.idle
            : armed
            ? _Phase.armed
            : _Phase.pulling;
      });
    } else if (n is ScrollEndNotification) {
      if (_phase == _Phase.armed) {
        unawaited(_run());
      } else if (_pull > 0) {
        _phase = _Phase.idle;
        _animateTo(0);
      }
    }
    return false;
  }

  Future<void> _run() async {
    HapticFeedback.mediumImpact();
    setState(() => _phase = _Phase.loading);
    _animateTo(_rest);
    try {
      await widget.onRefresh();
    } finally {
      if (mounted) {
        setState(() => _phase = _Phase.done);
        await Future<void>.delayed(const Duration(milliseconds: 420));
        if (mounted) {
          _animateTo(0);
          await Future<void>.delayed(LnMotion.slow);
          if (mounted) setState(() => _phase = _Phase.idle);
        }
      }
    }
  }

  LonoraAvatarState get _state => switch (_phase) {
    _Phase.pulling => LonoraAvatarState.listening,
    _Phase.armed => LonoraAvatarState.reviewing,
    _Phase.loading => LonoraAvatarState.thinking,
    _Phase.done => LonoraAvatarState.success,
    _Phase.idle => LonoraAvatarState.idle,
  };

  @override
  Widget build(BuildContext context) {
    final t = (_pull / _threshold).clamp(0.0, 1.0);
    final scale = 0.4 + 0.6 * t;
    return NotificationListener<ScrollNotification>(
      onNotification: _onScroll,
      child: Stack(
        children: [
          // The list rides down with the face while it loads.
          Transform.translate(
            offset: Offset(
              0,
              _phase == _Phase.loading || _phase == _Phase.done ? _pull : 0,
            ),
            child: ScrollConfiguration(
              behavior: ScrollConfiguration.of(context).copyWith(
                physics: const BouncingScrollPhysics(
                  parent: AlwaysScrollableScrollPhysics(),
                ),
                overscroll: false,
              ),
              child: widget.child,
            ),
          ),
          if (_pull > 1)
            Positioned(
              top: (_pull - _face) / 2 + 4,
              left: 0,
              right: 0,
              child: IgnorePointer(
                child: Center(
                  child: Opacity(
                    opacity: t,
                    child: Transform.scale(
                      scale: scale,
                      child: LonoraAvatar(
                        agentId: widget.agentId,
                        face: widget.face,
                        color: widget.color,
                        state: _state,
                        size: _face,
                      ),
                    ),
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }
}
