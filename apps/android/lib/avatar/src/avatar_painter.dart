// The glass avatar's renderer: the design's GlassRenderer (Lonora_Chat_Today_12.html) on a
// Flutter canvas. It paints in ball units (the ball's radius is 100) into a square box 1.68
// times the ball's width, centred on it, so glow, trails and the floor shadow have room.
//
// Glass Bloub is derived from bloub (MIT, Copyright (c) 2026 Jérémy Perret,
// https://github.com/jeremy-prt/bloub); see THIRD_PARTY_NOTICES.md.
import 'dart:math' as math;
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:flutter/widgets.dart';

import 'avatar_motion.dart';
import 'bloub_engine.dart';

/// The painted box over the ball's width.
const double avatarBoxScale = viewBox / ballRadius;

const double _ground = 118;
final Rect _unit = Rect.fromLTRB(-1.02, -1.02, 1.02, 1.02);
final MaskFilter _haloBlur = MaskFilter.blur(BlurStyle.normal, 3.5);
final MaskFilter _softBlur = MaskFilter.blur(BlurStyle.normal, 1.4);
final MaskFilter _sparkBlur = MaskFilter.blur(BlurStyle.normal, 4);

Color _c(String hex, [double alpha = 1]) => Color(argb(hexToRgb(hex), alpha));

List<Color> _colors(List<(String, double)> stops) => [
  for (final s in stops) _c(s.$1, s.$2),
];

/// A radial falloff of the design (`radialPaint`) as a unit-space paint.
Paint _falloff(double x, double y, double r, String hex, double peak) {
  const steps = [0.0, 0.18, 0.36, 0.54, 0.72, 0.86, 1.0];
  const alphas = [1.0, 0.96, 0.78, 0.53, 0.28, 0.11, 0.0];
  return Paint()
    ..shader = ui.Gradient.radial(Offset(x, y), r, [
      for (final a in alphas) _c(hex, a * peak),
    ], steps);
}

/// The visor's three layers (`VISOR_PAINT`), in the visor's unit square.
final List<Paint> _visorPaints = [
  Paint()
    ..shader = ui.Gradient.linear(
      const Offset(-1, -0.45),
      const Offset(1, 0.45),
      _colors([('#181b2e', 1), ('#0f121f', 1), ('#0c0f1a', 1)]),
      const [0, 0.5, 1],
    ),
  _falloff(-0.63, -0.67, 0.86, '#202336', 0.42),
  Paint()
    ..shader = ui.Gradient.linear(
      const Offset(0, -1),
      const Offset(0, 1),
      _colors([
        ('#070914', 0.82),
        ('#070914', 0),
        ('#222746', 0),
        ('#222746', 0.42),
        ('#222746', 0.93),
      ]),
      const [0, 0.16, 0.64, 0.88, 1],
    ),
];

final List<Color> _rimColors = _colors([
  ('#414480', 0.52),
  ('#8185f2', 0.06),
  ('#8185f2', 0.04),
  ('#c1c5ff', 0.5),
]);
final List<Color> _eyeColors = _colors([
  ('#fffffe', 1),
  ('#f9f9fd', 1),
  ('#e9ebf6', 1),
  ('#daddf1', 1),
]);

/// The shell of one colour and light: its six layers as unit-space paints, built once.
class AvatarBrushes {
  AvatarBrushes._(this.theme, this.shell, this.glow);

  final GlassTheme theme;
  final List<Paint> shell;

  /// The colour of the state's light round the ball.
  final List<double> glow;

  static final Map<String, AvatarBrushes> _cache = {};

  static AvatarBrushes of(String hex, {required bool light}) {
    final theme = makeTheme(hex, light: light);
    if (_cache.length > 48) _cache.clear();
    return _cache[theme.key] ??= AvatarBrushes._(
      theme,
      [
        for (final l in theme.shell)
          Paint()
            ..shader = l.radial
                ? ui.Gradient.radial(
                    Offset(l.geometry[0], l.geometry[1]),
                    l.geometry[2],
                    [for (final c in l.colors) Color(c)],
                    l.offsets,
                  )
                : ui.Gradient.linear(
                    Offset(l.geometry[0], l.geometry[1]),
                    Offset(l.geometry[2], l.geometry[3]),
                    [for (final c in l.colors) Color(c)],
                    l.offsets,
                  ),
      ],
      light
          ? hslToRgb(theme.hue, 0.9, 0.62)
          : mixRgb(theme.rgb, const [255, 255, 255], 0.15),
    );
  }
}

/// Draws what [motion] last sampled. [floor] adds the shadow on the ground by day.
class AvatarPainter extends CustomPainter {
  AvatarPainter(this.motion, this.brushes, {this.floor = false})
    : super(repaint: motion);

  final AvatarMotion motion;
  final AvatarBrushes brushes;
  final bool floor;

  static final Path _visor = Path(), _eye = Path(), _arc = Path();
  static final Paint _fill = Paint(),
      _stroke = Paint()
        ..style = PaintingStyle.stroke
        ..strokeCap = StrokeCap.round,
      _rim = Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 0.68,
      _halo = Paint()
        ..color = const Color.fromRGBO(255, 255, 255, 0.23)
        ..maskFilter = _haloBlur;
  static final Float64List _matrix = Float64List(16)
    ..[10] = 1
    ..[15] = 1;

  GlassTheme get _theme => brushes.theme;

  @override
  void paint(Canvas canvas, Size size) {
    final f = motion.frame, head = motion.head;
    canvas.translate(size.width / 2, size.height / 2);
    canvas.scale(size.width / (2 * viewBox));
    // The head's lean and squash about the ball's centre, as one matrix for every layer.
    _matrix[0] = head.a;
    _matrix[1] = head.b;
    _matrix[4] = head.c;
    _matrix[5] = head.d;
    _matrix[12] = head.dx - head.c * f.bodyY;
    _matrix[13] = f.bodyY + head.dy - head.d * f.bodyY;
    canvas.save();
    canvas.transform(_matrix);
    _glow(canvas, f);
    _arcs(canvas, f, front: false);
    if (f.dotsBehind) _dots(canvas, f);
    canvas.restore();
    if (floor && _theme.light) _shadow(canvas, f, head);
    canvas.save();
    canvas.transform(_matrix);
    _shell(canvas, f);
    _face(canvas, f);
    if (!f.dotsBehind) _dots(canvas, f);
    _arcs(canvas, f, front: true);
    canvas.restore();
  }

  RRect _ball(BloubFrame f) => RRect.fromLTRBR(
    -f.bodyR,
    f.bodyY - f.bodyR,
    f.bodyR,
    f.bodyY + f.bodyR,
    Radius.circular(f.bodyR),
  );

  void _shell(Canvas canvas, BloubFrame f) {
    canvas.save();
    canvas.clipRRect(_ball(f));
    canvas.translate(0, f.bodyY);
    canvas.scale(f.bodyR);
    for (final p in brushes.shell) {
      canvas.drawRect(_unit, p);
    }
    canvas.restore();
  }

  void _face(Canvas canvas, BloubFrame f) {
    final v = f.visor;
    if (v.n < 3) return;
    canvas.save();
    canvas.clipRRect(_ball(f));
    final fade = f.visorAlpha < 0.999;
    if (fade) {
      canvas.saveLayer(
        null,
        Paint()..color = Color.fromRGBO(0, 0, 0, f.visorAlpha),
      );
    }
    _closed(_visor, v);
    canvas.save();
    canvas.clipPath(_visor);
    canvas.translate((v.minX + v.maxX) / 2, (v.minY + v.maxY) / 2);
    canvas.scale((v.maxX - v.minX) / 2, (v.maxY - v.minY) / 2);
    for (final p in _visorPaints) {
      canvas.drawRect(_unit, p);
    }
    canvas.restore();
    // shortcut: the rim and eye gradients follow each frame's bounds, so they are rebuilt per
    // frame; cache them by bounds if a profile ever shows the cost.
    _rim.shader = ui.Gradient.linear(
      Offset(0, v.minY),
      Offset(0, v.maxY),
      _rimColors,
      const [0, 0.26, 0.7, 1],
    );
    canvas.drawPath(_visor, _rim);
    canvas.clipPath(_visor);
    for (final e in f.eyes) {
      if (e.n < 3) continue;
      _closed(_eye, e);
      canvas.drawPath(_eye, _halo);
      _fill.shader = ui.Gradient.linear(
        Offset(0, e.minY),
        Offset(0, e.maxY),
        _eyeColors,
        const [0, 0.23, 0.61, 1],
      );
      canvas.drawPath(_eye, _fill);
    }
    if (fade) canvas.restore();
    canvas.restore();
  }

  /// A smooth closed curve through the contour's points (the design's `closedPath`).
  static void _closed(Path path, Contour c) {
    final n = c.n, x = c.x, y = c.y;
    path.reset();
    path.moveTo(x[0], y[0]);
    for (var i = 0; i < n; i++) {
      final p0 = (i + n - 1) % n, p2 = (i + 1) % n, p3 = (i + 2) % n;
      path.cubicTo(
        x[i] + (x[p2] - x[p0]) / 6,
        y[i] + (y[p2] - y[p0]) / 6,
        x[p2] - (x[p3] - x[i]) / 6,
        y[p2] - (y[p3] - y[i]) / 6,
        x[p2],
        y[p2],
      );
    }
    path.close();
  }

  void _glow(Canvas canvas, BloubFrame f) {
    final k = clamp(f.glow);
    if (k < 0.01) return;
    final light = _theme.light;
    final rgb = f.tone == Tone.error
        ? const [255.0, 93.0, 122.0]
        : f.tone == Tone.warning
        ? const [255.0, 181.0, 74.0]
        : brushes.glow;
    final r = f.bodyR, inner = 0.8 / 1.62;
    final peak = Color(argb(rgb, k * (light ? 0.42 : 0.55)));
    canvas.drawRect(
      Rect.fromLTWH(-r * 1.7, f.bodyY - r * 1.7, r * 3.4, r * 3.4),
      Paint()
        ..blendMode = light ? BlendMode.srcOver : BlendMode.plus
        ..shader = ui.Gradient.radial(
          Offset(0, f.bodyY),
          r * 1.62,
          [
            peak,
            peak,
            Color(argb(rgb, k * (light ? 0.16 : 0.22))),
            Color(argb(rgb, 0)),
          ],
          [0, inner, inner + 0.45 * (1 - inner), 1],
        ),
    );
  }

  void _shadow(Canvas canvas, BloubFrame f, HeadSpring head) {
    final gap = math.max(0.0, _ground - (f.bodyY + f.bodyR + head.dy));
    final fade = clamp(1 - gap / 130);
    if (fade <= 0.01) return;
    final rx = f.bodyR * (0.86 - math.min(gap, 120) * 0.0022);
    canvas.save();
    canvas.translate(head.dx, _ground);
    canvas.scale(rx, math.max(3, rx * 0.15));
    canvas.drawCircle(
      Offset.zero,
      1,
      Paint()
        ..shader = ui.Gradient.radial(
          Offset.zero,
          1,
          [
            Color.fromRGBO(15, 26, 23, 0.24 * fade),
            Color.fromRGBO(15, 26, 23, 0.14 * fade),
            const Color.fromRGBO(15, 26, 23, 0),
          ],
          const [0, 0.45, 1],
        ),
    );
    canvas.restore();
  }

  void _dots(Canvas canvas, BloubFrame f) {
    final light = _theme.light;
    final blend = light ? BlendMode.srcOver : BlendMode.plus;
    for (final d in f.dots) {
      final a = d.opacity * (0.35 + 0.65 * d.depth);
      final at = Offset(d.x, d.y), r = math.max(d.r, 0.01);
      canvas.drawCircle(
        at,
        r,
        Paint()
          ..blendMode = blend
          ..maskFilter = _sparkBlur
          ..color = Color(argb(_theme.rgb, a * (light ? 0.55 : 1))),
      );
      canvas.drawCircle(
        at,
        r,
        Paint()
          ..blendMode = blend
          ..color = Color(argb(_theme.spark, a)),
      );
    }
  }

  /// One arc: a blurred halo, a softer wide core and the crisp stroke, each in the arc's
  /// gradient (the design's `drawArcs`).
  void _arcs(Canvas canvas, BloubFrame f, {required bool front}) {
    final light = _theme.light;
    final l = _theme.arcL;
    for (final a in f.arcs) {
      final n = front ? a.fn : a.bn;
      if (n == 0) continue;
      final xs = front ? a.fx : a.bx, ys = front ? a.fy : a.by;
      final moves = front ? a.fm : a.bm;
      _arc.reset();
      for (var i = 0; i < n; i++) {
        moves[i] == 1 ? _arc.moveTo(xs[i], ys[i]) : _arc.lineTo(xs[i], ys[i]);
      }
      final h0 = _theme.arcHue(a.hue), span = _theme.arcSpan(a.hueSpan);
      final end = hslToRgb(h0, 1, l[0]);
      final mid = hslToRgb(h0 + span / 2, 1, l[1]);
      final start = Offset(a.gx1, a.gy1), stop = Offset(a.gx2, a.gy2);
      ui.Gradient gradient(double alpha) => ui.Gradient.linear(
        start,
        stop,
        [
          Color(argb(end, alpha)),
          Color(argb(mid, alpha)),
          Color(argb(hslToRgb(h0 + span, 1, l[0]), alpha)),
        ],
        const [0, 0.5, 1],
      );
      final glow = a.opacity * (front ? 0.95 : 0.8) * (light ? 0.55 : 1);
      _stroke
        ..blendMode = light ? BlendMode.srcOver : BlendMode.plus
        ..strokeWidth = a.width * 1.6
        ..shader = null
        ..color = Color(
          argb(hslToRgb(h0 + span / 2, 1, l[0] - 0.05), glow * 0.95),
        )
        ..maskFilter = _haloBlur;
      canvas.drawPath(_arc, _stroke);
      _stroke
        ..shader = gradient(glow)
        ..maskFilter = _softBlur;
      canvas.drawPath(_arc, _stroke);
      _stroke
        ..shader = gradient(a.opacity * (front ? 1 : 0.85))
        ..strokeWidth = a.width
        ..maskFilter = null;
      canvas.drawPath(_arc, _stroke);
    }
  }

  @override
  bool shouldRepaint(AvatarPainter old) =>
      old.motion != motion || old.brushes != brushes || old.floor != floor;
}

/// Gold "trades on its own" ring: 2 px stroke whose outer edge sits 3 px outside the
/// avatar (bot-avatar.tsx:306-312). Paint it over a box inflated by 3 px.
class AvatarRingPainter extends CustomPainter {
  const AvatarRingPainter();

  static const Color gold = Color(0xFFF0C866);

  @override
  void paint(Canvas canvas, Size size) {
    canvas.drawCircle(
      size.center(Offset.zero),
      size.shortestSide / 2 - 1,
      Paint()
        ..color = gold
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2,
    );
  }

  @override
  bool shouldRepaint(AvatarRingPainter oldDelegate) => false;
}

/// Crown badge, 20-unit viewBox: a disc in the page background and the gold crown
/// `M4 7 7 9 10 4 13 9 16 7 14 14H6Z` (bot-avatar.tsx:313-322).
class AvatarCrownPainter extends CustomPainter {
  const AvatarCrownPainter(this.background);

  final Color background;

  static final Path _crown = Path()
    ..moveTo(4, 7)
    ..lineTo(7, 9)
    ..lineTo(10, 4)
    ..lineTo(13, 9)
    ..lineTo(16, 7)
    ..lineTo(14, 14)
    ..lineTo(6, 14)
    ..close();

  @override
  void paint(Canvas canvas, Size size) {
    canvas.scale(size.shortestSide / 20);
    canvas.drawCircle(const Offset(10, 10), 10, Paint()..color = background);
    canvas.drawPath(_crown, Paint()..color = AvatarRingPainter.gold);
  }

  @override
  bool shouldRepaint(AvatarCrownPainter oldDelegate) =>
      oldDelegate.background != background;
}
