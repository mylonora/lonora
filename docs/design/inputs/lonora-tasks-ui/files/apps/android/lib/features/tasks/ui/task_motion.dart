// Lonora · Tasks UI — shared motion values, the status ring and the brush-stroke tabs.
//
// Timings are the ones measured from the reference recording, set in Lonora's own tokens:
//   container transform 220 ms · skeleton ~480 ms · back collapse 200 ms · tab slide 220 ms
//   menu pop 100 ms · ring spin 1.1 s.

import 'dart:math' as math;

import 'package:flutter/widgets.dart';

import '../../../design/design.dart';

abstract final class TaskMotion {
  /// Strip / row → task page.
  static const open = Duration(milliseconds: 220);

  /// Task page → strip after a committed back gesture.
  static const collapse = Duration(milliseconds: 200);

  /// Placeholder bubbles before the page's content lands.
  static const skeleton = Duration(milliseconds: 480);

  /// Tab body slide and the underline's travel.
  static const tabSlide = Duration(milliseconds: 220);

  /// ⋮ menu popping from its corner.
  static const menuPop = Duration(milliseconds: 100);

  static const ringSpin = Duration(milliseconds: 1100);

  /// Material's emphasized-decelerate, the curve the reference uses for the transform.
  static const curve = Cubic(0.2, 0, 0, 1);

  /// Predictive back: the page shrinks to this scale at full drag.
  static const backMinScale = 0.86;
  static const backRadius = 28.0;

  /// Released past this fraction of the drag, the page closes.
  static const backCommit = 0.35;
}

/// The task's colour for its state word (running · waiting · done · failed …).
Color taskTone(LnPalette c, String status) => switch (status) {
  'completed' => c.successText,
  'failed' => c.error,
  'waiting' => c.attention,
  'paused' || 'cancelled' => c.fgSubtle,
  _ => c.link,
};

/// The ring at the start of a task row:
///   running → a spinning arc · queued/paused → a dotted ring · waiting → a filled half
///   completed → a filled disc with a tick · failed/cancelled → a ring with a dash.
/// No icon sits inside an avatar: this ring is the row's own mark, not the agent's face.
class TaskStatusRing extends StatefulWidget {
  const TaskStatusRing({super.key, required this.status, this.size = 22});

  final String status;
  final double size;

  @override
  State<TaskStatusRing> createState() => _TaskStatusRingState();
}

class _TaskStatusRingState extends State<TaskStatusRing>
    with SingleTickerProviderStateMixin {
  late final AnimationController _spin = AnimationController(
    vsync: this,
    duration: TaskMotion.ringSpin,
  );

  bool get _running => widget.status == 'running' || widget.status == 'queued';

  @override
  void initState() {
    super.initState();
    _sync();
  }

  @override
  void didUpdateWidget(TaskStatusRing old) {
    super.didUpdateWidget(old);
    _sync();
  }

  void _sync() {
    final reduce = WidgetsBinding
        .instance
        .platformDispatcher
        .accessibilityFeatures
        .disableAnimations;
    if (_running && !reduce) {
      if (!_spin.isAnimating) _spin.repeat();
    } else {
      _spin.stop();
    }
  }

  @override
  void dispose() {
    _spin.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final c = context.ln.colors;
    final tone = taskTone(c, widget.status);
    return RepaintBoundary(
      child: AnimatedBuilder(
        animation: _spin,
        builder: (_, _) => CustomPaint(
          size: Size.square(widget.size),
          painter: _RingPainter(
            status: widget.status,
            tone: tone,
            track: c.fill3,
            onTone: c.onAccent,
            turn: _spin.value,
          ),
        ),
      ),
    );
  }
}

class _RingPainter extends CustomPainter {
  _RingPainter({
    required this.status,
    required this.tone,
    required this.track,
    required this.onTone,
    required this.turn,
  });

  final String status;
  final Color tone;
  final Color track;
  final Color onTone;
  final double turn;

  @override
  void paint(Canvas canvas, Size size) {
    final r = size.width / 2 - 1.5;
    final o = size.center(Offset.zero);
    final stroke = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 2
      ..strokeCap = StrokeCap.round;
    switch (status) {
      case 'running':
        canvas.drawCircle(o, r, stroke..color = track);
        canvas.drawArc(
          Rect.fromCircle(center: o, radius: r),
          turn * 2 * math.pi - math.pi / 2,
          math.pi * 0.9,
          false,
          stroke..color = tone,
        );
      case 'completed':
        canvas.drawCircle(o, r + 1, Paint()..color = tone);
        final tick = Path()
          ..moveTo(o.dx - r * 0.42, o.dy + r * 0.02)
          ..lineTo(o.dx - r * 0.1, o.dy + r * 0.34)
          ..lineTo(o.dx + r * 0.46, o.dy - r * 0.3);
        canvas.drawPath(tick, stroke..color = onTone);
      case 'waiting':
        canvas.drawCircle(o, r, stroke..color = tone);
        canvas.drawArc(
          Rect.fromCircle(center: o, radius: r - 3),
          -math.pi / 2,
          math.pi,
          true,
          Paint()..color = tone,
        );
      case 'failed' || 'cancelled':
        canvas.drawCircle(o, r, stroke..color = tone);
        canvas.drawLine(
          o.translate(-r * 0.4, 0),
          o.translate(r * 0.4, 0),
          stroke..color = tone,
        );
      default: // queued · paused: dotted
        const dots = 12;
        final dot = Paint()..color = tone;
        for (var i = 0; i < dots; i++) {
          final a = i * 2 * math.pi / dots + turn * 2 * math.pi;
          canvas.drawCircle(o + Offset(math.cos(a), math.sin(a)) * r, 1.1, dot);
        }
    }
  }

  @override
  bool shouldRepaint(_RingPainter old) =>
      old.turn != turn || old.status != status || old.tone != tone;
}

/// «اليوم · الكل» with a brush-stroke underline that slides and stretches between labels
/// (220 ms, emphasized). Each label can carry a small count.
class TaskTabs extends StatefulWidget {
  const TaskTabs({
    super.key,
    required this.labels,
    required this.index,
    required this.onSelect,
    this.counts = const [],
  });

  final List<String> labels;
  final int index;
  final ValueChanged<int> onSelect;
  final List<int?> counts;

  @override
  State<TaskTabs> createState() => _TaskTabsState();
}

class _TaskTabsState extends State<TaskTabs> {
  late List<GlobalKey> _keys = _make();
  Rect? _under;

  List<GlobalKey> _make() => [for (final _ in widget.labels) GlobalKey()];

  @override
  void didUpdateWidget(TaskTabs old) {
    super.didUpdateWidget(old);
    if (old.labels.length != widget.labels.length) _keys = _make();
    WidgetsBinding.instance.addPostFrameCallback((_) => _measure());
  }

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _measure());
  }

  void _measure() {
    if (!mounted) return;
    final self = context.findRenderObject() as RenderBox?;
    final box =
        _keys[widget.index].currentContext?.findRenderObject() as RenderBox?;
    if (self == null || box == null) return;
    final at = box.localToGlobal(Offset.zero, ancestor: self);
    final next = at & box.size;
    if (next != _under) setState(() => _under = next);
  }

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    final u = _under;
    return Stack(
      clipBehavior: Clip.none,
      children: [
        if (u != null)
          AnimatedPositioned(
            duration: TaskMotion.tabSlide,
            curve: TaskMotion.curve,
            left: u.left - 4,
            width: u.width + 8,
            top: u.bottom - 7,
            height: 8,
            child: CustomPaint(
              painter: _BrushPainter(c.fg.withValues(alpha: 0.18)),
            ),
          ),
        Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            for (var i = 0; i < widget.labels.length; i++)
              LnTappable(
                onTap: () => widget.onSelect(i),
                selected: i == widget.index,
                child: Padding(
                  padding: const EdgeInsetsDirectional.only(
                    end: 20,
                    top: 6,
                    bottom: 8,
                  ),
                  child: Row(
                    key: _keys[i],
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      AnimatedDefaultTextStyle(
                        duration: TaskMotion.tabSlide,
                        style: ln.text.title.copyWith(
                          color: i == widget.index ? c.fg : c.fgSubtle,
                        ),
                        child: Text(widget.labels[i]),
                      ),
                      if (i < widget.counts.length &&
                          (widget.counts[i] ?? 0) > 0) ...[
                        const SizedBox(width: 6),
                        Text(
                          '${widget.counts[i]}',
                          style: ln.text.footnote.copyWith(
                            color: c.fgSubtle,
                          ),
                        ),
                      ],
                    ],
                  ),
                ),
              ),
          ],
        ),
      ],
    );
  }
}

/// The same stroke as the preview's SVG: M3 8.2 C18 5.6 34 9.4 52 6.6 S84 4.4 97 6.2.
class _BrushPainter extends CustomPainter {
  _BrushPainter(this.color);
  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    final sx = size.width / 100, sy = size.height / 12;
    final p = Path()
      ..moveTo(3 * sx, 8.2 * sy)
      ..cubicTo(18 * sx, 5.6 * sy, 34 * sx, 9.4 * sy, 52 * sx, 6.6 * sy)
      ..cubicTo(70 * sx, 3.8 * sy, 84 * sx, 4.4 * sy, 97 * sx, 6.2 * sy);
    canvas.drawPath(
      p,
      Paint()
        ..color = color
        ..style = PaintingStyle.stroke
        ..strokeWidth = 5
        ..strokeCap = StrokeCap.round,
    );
  }

  @override
  bool shouldRepaint(_BrushPainter old) => old.color != color;
}
