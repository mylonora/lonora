// Glass Bloub: the animation engine of the agent avatar (the owner's "Lonora-Avatar 3").
//
// Ported to Dart from the owner's interactive design (Lonora_Chat_Today_12.html), which is a
// plain-JavaScript port of bloub (https://github.com/jeremy-prt/bloub), Copyright (c) 2026
// Jérémy Perret, released under the MIT License:
//
//   Permission is hereby granted, free of charge, to any person obtaining a copy
//   of this software and associated documentation files (the "Software"), to deal
//   in the Software without restriction, including without limitation the rights
//   to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
//   copies of the Software, and to permit persons to whom the Software is
//   furnished to do so, subject to the following conditions:
//
//   The above copyright notice and this permission notice shall be included in all
//   copies or substantial portions of the Software.
//
//   THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
//   IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
//   FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
//   AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
//   LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
//   OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
//   SOFTWARE.
//
// Changes from bloub: the visor and eyes share a spherical projection, and the visor and
// eyes share a spherical surface on the painted shell (the design's change). Changes in this
// port: typed buffers and reused objects instead of per-frame allocations, and the pieces the
// design's driver never reaches (the expression catalogue, face marks and screen glyphs, the
// notification dot) are not ported.
//
// This file is pure maths (no dart:ui): the engine turns a state and a clock into a
// [BloubFrame]; `avatar_painter.dart` draws it and `avatar_motion.dart` drives it.
import 'dart:math' as math;
import 'dart:typed_data';

// ------------------------------------------------------------------ math

const double tau = math.pi * 2;

double clamp(double v, [double lo = 0, double hi = 1]) =>
    v < lo ? lo : (v > hi ? hi : v);

double lerp(double a, double b, double t) => a + (b - a) * t;

double smooth(double t) => t * t * t * (10 + t * (6 * t - 15));

double inOutCubic(double t) {
  if (t < 0.5) return 4 * t * t * t;
  final u = -2 * t + 2;
  return 1 - u * u * u / 2;
}

double outQuint(double t) {
  final u = 1 - t;
  return 1 - u * u * u * u * u;
}

/// The head's own morph curve: a damped spring that overshoots, then settles (`springEase`).
double springEase(double t) {
  if (t >= 1) return 1;
  const a = 5.0, b = 5.6;
  return 1 - math.exp(-a * t) * (math.cos(b * t) + (a / b) * math.sin(b * t));
}

double loopNoise(double t, double period, [double seed = 0]) {
  final p = t / period * tau;
  return 0.55 * math.sin(p + seed) +
      0.3 * math.sin(2 * p + seed * 1.7 + 1.1) +
      0.15 * math.sin(3 * p + seed * 2.3 + 2.4);
}

double deg(double d) => d * math.pi / 180;

/// `Math.imul`, as an unsigned 32-bit result (inputs taken modulo 2^32).
int imul32(int a, int b) {
  a &= 0xFFFFFFFF;
  b &= 0xFFFFFFFF;
  final lo = (a & 0xFFFF) * (b & 0xFFFF);
  final mid =
      (((a >> 16) * (b & 0xFFFF) + (a & 0xFFFF) * (b >> 16)) & 0xFFFF) << 16;
  return (lo + mid) & 0xFFFFFFFF;
}

/// mulberry32: the generator behind the blink schedule, the orbit rings and the colour pick.
double Function() seededRandom(int seed) {
  var value = seed & 0xFFFFFFFF;
  return () {
    value = (value + 1831565813) & 0xFFFFFFFF;
    var next = imul32(value ^ (value >> 15), 1 | value);
    next = ((next + imul32(next ^ (next >> 7), 61 | next)) & 0xFFFFFFFF) ^ next;
    return (next ^ (next >> 14)) / 4294967296;
  };
}

// ------------------------------------------------------------------ face

/// Ball radius in engine units; the painter's box is [viewBox] units either side of the centre.
const double ballRadius = 100;
const double viewBox = 168;

// The front reference has 92 x 198 px eyes, 291 px apart on a 1164 px sphere.
const double eyeSplit = 14.48;
const double eyeW = 0.163;
const double eyeH = 0.34;

// bloub's catalogue was measured around a 0.186 x 0.412 eye 15.46 deg apart.
const double _kw = eyeW / 0.186;
const double _kh = eyeH / 0.412;
const double _ks = eyeSplit / 15.46;

const double _visorHalfHeight = 0.422;
const double _visorCapCenter = 0.265;
const double _visorWidth = 2 * (_visorHalfHeight + _visorCapCenter);
const double _eyePadding = 0.047;

/// Writes a capsule outline as x, y pairs into [out] and returns the point count.
int _capsule(Float64List out, double w, double h, int caps, int straight) {
  final horizontal = w >= h;
  final r = math.min(w, h) / 2;
  final center = (w - h).abs() / 2;
  var n = 0;
  void add(double x, double y) {
    out[2 * n] = horizontal ? x : y;
    out[2 * n + 1] = horizontal ? y : x;
    n++;
  }

  final count = center > 0 ? caps + 1 : caps;
  for (final side in const [1.0, -1.0]) {
    for (var i = 0; i < count; i++) {
      final a = math.pi * (i / caps - 0.5);
      add(side * (center + r * math.cos(a)), side * r * math.sin(a));
    }
    if (center > 0) {
      for (var i = 1; i < straight; i++) {
        add(side * center * (1 - 2 * i / straight), side * r);
      }
    }
  }
  return n;
}

/// x, y, z triples on the unit sphere.
Float64List _onSphere(Float64List xy, int n) {
  final out = Float64List(n * 3);
  for (var i = 0; i < n; i++) {
    final x = xy[2 * i], y = xy[2 * i + 1];
    out[3 * i] = x;
    out[3 * i + 1] = y;
    out[3 * i + 2] = math.sqrt(math.max(0.0, 1 - x * x - y * y));
  }
  return out;
}

final ({Float64List xyz, int n}) _visor = () {
  final xy = Float64List(256);
  final n = _capsule(xy, _visorWidth, 2 * _visorHalfHeight, 20, 10);
  return (xyz: _onSphere(xy, n), n: n);
}();

const int _contourCap = 1024;

/// One projected outline in ball units (the visor, or one eye): [n] points, 0 when it is
/// turned out of sight.
class Contour {
  Contour() : x = Float64List(_contourCap), y = Float64List(_contourCap);

  final Float64List x;
  final Float64List y;
  int n = 0;
  double minX = 0, maxX = 0, minY = 0, maxY = 0;

  void _begin() {
    n = 0;
    minX = minY = double.infinity;
    maxX = maxY = double.negativeInfinity;
  }

  void _add(double px, double py) {
    if (n >= _contourCap) return;
    x[n] = px;
    y[n] = py;
    n++;
    if (px < minX) minX = px;
    if (px > maxX) maxX = px;
    if (py < minY) minY = py;
    if (py > maxY) maxY = py;
  }
}

final Float64List _tx = Float64List(64);
final Float64List _ty = Float64List(64);
final Float64List _tz = Float64List(64);
final Float64List _capsuleXy = Float64List(256);
final Float64List _eye3 = Float64List(3 * 64);
final Float64List _basis = Float64List(9);

/// The face frame (forward, right, down) turned by yaw, pitch and roll, into [_basis].
void _faceBasis(double yaw, double pitch, double roll) {
  var f0 = 0.0, f1 = 0.0, f2 = 1.0;
  var r0 = 1.0, r1 = 0.0, r2 = 0.0;
  var d0 = 0.0, d1 = 1.0, d2 = 0.0;
  var c = math.cos(deg(yaw)), s = math.sin(deg(yaw));
  var n0 = f0 * c + r0 * s, n1 = f1 * c + r1 * s, n2 = f2 * c + r2 * s;
  r0 = r0 * c - f0 * s;
  r1 = r1 * c - f1 * s;
  r2 = r2 * c - f2 * s;
  f0 = n0;
  f1 = n1;
  f2 = n2;
  c = math.cos(deg(pitch));
  s = math.sin(deg(pitch));
  n0 = d0 * c + f0 * s;
  n1 = d1 * c + f1 * s;
  n2 = d2 * c + f2 * s;
  f0 = f0 * c - d0 * s;
  f1 = f1 * c - d1 * s;
  f2 = f2 * c - d2 * s;
  d0 = n0;
  d1 = n1;
  d2 = n2;
  c = math.cos(deg(roll));
  s = math.sin(deg(roll));
  n0 = r0 * c + d0 * s;
  n1 = r1 * c + d1 * s;
  n2 = r2 * c + d2 * s;
  d0 = d0 * c - r0 * s;
  d1 = d1 * c - r1 * s;
  d2 = d2 * c - r2 * s;
  r0 = n0;
  r1 = n1;
  r2 = n2;
  _basis[0] = f0;
  _basis[1] = f1;
  _basis[2] = f2;
  _basis[3] = r0;
  _basis[4] = r1;
  _basis[5] = r2;
  _basis[6] = d0;
  _basis[7] = d1;
  _basis[8] = d2;
}

/// Turns the sphere outline [c3] by [_basis], keeps the part facing us, closes it along the
/// limb and places it at [y0] with the ball [radius]. [out].n is 0 when nothing shows.
void _project(Float64List c3, int n, double radius, double y0, Contour out) {
  out._begin();
  final f0 = _basis[0], f1 = _basis[1], f2 = _basis[2];
  final r0 = _basis[3], r1 = _basis[4], r2 = _basis[5];
  final d0 = _basis[6], d1 = _basis[7], d2 = _basis[8];
  var first = -1;
  for (var i = 0; i < n; i++) {
    final x = c3[3 * i], y = c3[3 * i + 1], z = c3[3 * i + 2];
    _tx[i] = x * r0 + y * d0 + z * f0;
    _ty[i] = x * r1 + y * d1 + z * f1;
    _tz[i] = x * r2 + y * d2 + z * f2;
    if (first < 0 && _tz[i] > 0) first = i;
  }
  if (first < 0) {
    out.n = 0;
    return;
  }
  void place(double x, double y) => out._add(x * radius, y0 + y * radius);

  place(_tx[first], _ty[first]);
  var previous = first;
  var limbStart = 0.0;
  for (var i = 1; i <= n; i++) {
    final index = (first + i) % n;
    final pz = _tz[previous], z = _tz[index];
    if ((pz > 0) != (z > 0)) {
      final t = pz / (pz - z);
      final edge = math.atan2(
        lerp(_ty[previous], _ty[index], t),
        lerp(_tx[previous], _tx[index], t),
      );
      if (z > 0) {
        final delta = edge - limbStart;
        final span = math.atan2(math.sin(delta), math.cos(delta));
        final steps = math.max(1, (span.abs() / 0.055).ceil());
        for (var j = 1; j < steps; j++) {
          final a = limbStart + span * j / steps;
          place(math.cos(a), math.sin(a));
        }
      } else {
        limbStart = edge;
      }
      place(math.cos(edge), math.sin(edge));
    }
    if (z > 0 && i < n) place(_tx[index], _ty[index]);
    previous = index;
  }
  if (out.n < 3) out.n = 0;
}

double _blinkScale(double lid) => 0.06 + 0.94 * clamp(lid);

/// Writes one eye's outline on the sphere into [_eye3] and returns the point count.
int _eyeContour(EyeShape eye, double angle, double lid) {
  final center = math.sin(angle);
  final w = eye.w * math.cos(angle);
  final h = eye.h;
  final clearance =
      _visorHalfHeight -
      _eyePadding -
      math.max(0.0, center.abs() - _visorCapCenter);
  final scale = math.min(1.0, clearance / (math.max(w, h) / 2));
  final tilt = deg(eye.tilt);
  final c = math.cos(tilt), s = math.sin(tilt);
  final blink = _blinkScale(math.min(lid, eye.open));
  final n = _capsule(_capsuleXy, w * scale, h * scale, 10, 4);
  for (var i = 0; i < n; i++) {
    final x = _capsuleXy[2 * i], y = _capsuleXy[2 * i + 1];
    final px = center + x * c - y * s, py = (x * s + y * c) * blink;
    _eye3[3 * i] = px;
    _eye3[3 * i + 1] = py;
    _eye3[3 * i + 2] = math.sqrt(math.max(0.0, 1 - px * px - py * py));
  }
  return n;
}

const double blinkLoop = 900;
const double _blinkDuration = 0.21;

/// When the eyes blink inside one [blinkLoop], from a fixed seed: the same on every avatar.
final List<double> _blinks = () {
  final rng = seededRandom(0x5eed);
  final out = <double>[];
  var t = 1.4;
  while (t < blinkLoop - 5) {
    out.add(t);
    t += 1.9 + rng() * 2.7;
    if (rng() < 0.18) {
      out.add(t);
      t += 0.24;
    }
  }
  return out;
}();

/// Start times of the blinks inside one loop (exposed for the parity test).
List<double> get blinkTimes => _blinks;

/// How open the lids are at [time] (1 open, 0 shut).
double blinkLid(double time) {
  final t = time % blinkLoop;
  for (final start in _blinks) {
    if (t < start) break;
    final k = (t - start) / _blinkDuration;
    if (k >= 0 && k <= 1) {
      return k < 0.42 ? 1 - smooth(k / 0.42) : smooth((k - 0.42) / 0.58);
    }
  }
  return 1;
}

// ----------------------------------------------------------------- decor

/// One orbiting arc (a ring, a swoosh or a comet ribbon), in ball units.
class ArcSeed {
  const ArcSeed({
    required this.a,
    required this.k,
    required this.tilt,
    required this.speed,
    required this.phase,
    required this.sweep,
    required this.hue,
    required this.hueSpan,
    required this.width,
    this.cx = 0,
    this.cy = 0,
  });

  final double a, k, tilt, speed, phase, sweep, hue, hueSpan, width, cx, cy;
}

final List<ArcSeed> _rings = () {
  final rng = seededRandom(0xa11ce);
  return [
    for (var i = 0; i < 6; i++)
      ArcSeed(
        a: 1.3 + rng() * 0.1,
        k: 0.05 + rng() * 0.4,
        tilt: (i / 6) * math.pi + rng() * 0.5,
        speed: 3 + rng() * 0.7,
        phase: rng() * tau,
        sweep: 0.6 + rng() * 0.25,
        hue: (i * 360) / 6 + rng() * 30,
        hueSpan: 60 + rng() * 60,
        width: 0.05 + rng() * 0.012,
        cy: 0.1,
      ),
  ];
}();

final List<ArcSeed> _swoosh = [
  for (var i = 0; i < 4; i++)
    ArcSeed(
      a: 0.78 + i * 0.2,
      k: 0.05 + i * 0.02,
      tilt: -0.62 + i * 0.05,
      speed: 0.3,
      phase: 0.06 * i,
      sweep: 0.4,
      hue: 95.0 + i * 62,
      hueSpan: 100,
      width: 0.05,
      cy: -0.12,
    ),
];

const double _cometDot = 0.129;

final List<ArcSeed> _cometRibbons = () {
  final rng = seededRandom(0xc0e7);
  return [
    for (var i = 0; i < 4; i++)
      () {
        final d = i - 1.5;
        return ArcSeed(
          a: 0.85 * (1 + d * 0.03),
          k: (0.15 / 0.85) * (1 + d * 0.16),
          tilt: (34 * math.pi) / 180 + d * 0.035,
          speed: 210 / 360,
          phase: -i * 0.045 + rng() * 0.012,
          sweep: 0.34,
          hue: i * 85 + rng() * 20,
          hueSpan: 80,
          width: 0.095,
        );
      }(),
  ];
}();

/// An arc seed at one moment of a state, with its own opacity and centre.
class ArcLayer {
  const ArcLayer(this.seed, this.cx, this.t, this.opacity);

  final ArcSeed seed;
  final double cx;
  final double t;
  final double opacity;
}

/// A spark of the burst, in ball-radius units until sampled.
class Dot {
  const Dot(this.x, this.y, this.r, this.depth, this.opacity);

  final double x, y, r, depth, opacity;
}

final List<({double birth, double angle, double rho})> _particleSeeds = () {
  final rng = seededRandom(0xbeef);
  return [
    for (var i = 0; i < 5; i++)
      (birth: i * 0.2, angle: rng() * tau, rho: 0.58 + rng() * 0.18),
  ];
}();

List<Dot> _particles(double t) {
  final out = <Dot>[];
  for (final p in _particleSeeds) {
    final u = t - p.birth;
    if (u < 0 || u > 0.62) continue;
    final rho = p.rho * math.pow(0.75, u * 10);
    final a = p.angle + (u * 100 * math.pi) / 180;
    out.add(
      Dot(
        math.cos(a) * rho,
        math.sin(a) * rho,
        0.04 + 0.028 * clamp(u / 0.55),
        clamp(1 - rho / 0.8),
        clamp(u / 0.06) * clamp((0.62 - u) / 0.08),
      ),
    );
  }
  return out;
}

/// One arc ready to draw, as front and back polylines in ball units; reused every frame.
class ArcStrip {
  final Float64List fx = Float64List(65), fy = Float64List(65);
  final Float64List bx = Float64List(65), by = Float64List(65);

  /// 1 where a polyline starts again (a `moveTo`); 0 where it continues (a `lineTo`).
  final Uint8List fm = Uint8List(65), bm = Uint8List(65);
  int fn = 0, bn = 0;
  double width = 0, opacity = 0, hue = 0, hueSpan = 0;
  double gx1 = 0, gy1 = 0, gx2 = 0, gy2 = 0;

  void _fill(ArcLayer layer, double scale) {
    final seed = layer.seed;
    final spin = seed.phase + layer.t * seed.speed * tau;
    final cu = math.cos(seed.tilt), su = math.sin(seed.tilt);
    final kz = math.sqrt(math.max(0.0, 1 - seed.k * seed.k));
    const steps = 64;
    final span = seed.sweep * tau;
    fn = bn = 0;
    bool? previous;
    for (var i = 0; i <= steps; i++) {
      final th = spin + (i / steps) * span;
      final ct = math.cos(th), st = math.sin(th);
      final x = seed.a * (ct * cu + st * -su * seed.k) + layer.cx;
      final y = seed.a * (ct * su + st * cu * seed.k) + seed.cy;
      final z = seed.a * st * kz;
      final behind = z < 0;
      final move = behind != previous ? 1 : 0;
      if (behind) {
        bx[bn] = x * scale;
        by[bn] = y * scale;
        bm[bn++] = move;
      } else {
        fx[fn] = x * scale;
        fy[fn] = y * scale;
        fm[fn++] = move;
      }
      previous = behind;
    }
    final gx = math.cos(seed.tilt) * seed.a * scale;
    final gy = math.sin(seed.tilt) * seed.a * scale;
    width = seed.width * scale;
    opacity = layer.opacity;
    hue = seed.hue;
    hueSpan = seed.hueSpan;
    gx1 = layer.cx * scale - gx;
    gy1 = seed.cy * scale - gy;
    gx2 = layer.cx * scale + gx;
    gy2 = seed.cy * scale + gy;
  }
}

// ---------------------------------------------------------------- states

/// How the state tints the light around the ball (none = the agent's colour).
enum Tone { none, warning, error }

/// One eye: width and height as fractions of the ball radius, tilt in degrees, and how far
/// the lid may open (1 = fully).
class EyeShape {
  double w = eyeW, h = eyeH, tilt = 0, open = 1;

  void set(double w, double h, [double tilt = 0, double open = 1]) {
    this.w = w;
    this.h = h;
    this.tilt = tilt;
    this.open = open;
  }

  void copyFrom(EyeShape o) => set(o.w, o.h, o.tilt, o.open);

  void lerpFrom(EyeShape a, EyeShape b, double t) => set(
    lerp(a.w, b.w, t),
    lerp(a.h, b.h, t),
    lerp(a.tilt, b.tilt, t),
    lerp(a.open, b.open, t),
  );
}

const List<ArcLayer> _noArcs = [];
const List<Dot> _noDots = [];

/// What one state looks like at one moment: the design's `base()` with its overrides.
class Pose {
  double radius = 1, y = 0, spin = 0, split = eyeSplit;
  double yaw = 0, pitch = 0, roll = 0;
  double eyeAlpha = 1, glow = 0, headFollow = 1;
  Tone tone = Tone.none;
  bool dotsBehind = false;
  final EyeShape left = EyeShape(), right = EyeShape();
  List<ArcLayer> arcs = _noArcs;
  List<Dot> dots = _noDots;

  void reset() {
    radius = 1;
    y = spin = yaw = pitch = roll = glow = 0;
    split = eyeSplit;
    eyeAlpha = headFollow = 1;
    tone = Tone.none;
    dotsBehind = false;
    left.set(eyeW, eyeH);
    right.set(eyeW, eyeH);
    arcs = _noArcs;
    dots = _noDots;
  }

  void copyFrom(Pose o) {
    radius = o.radius;
    y = o.y;
    spin = o.spin;
    split = o.split;
    yaw = o.yaw;
    pitch = o.pitch;
    roll = o.roll;
    eyeAlpha = o.eyeAlpha;
    glow = o.glow;
    headFollow = o.headFollow;
    tone = o.tone;
    dotsBehind = o.dotsBehind;
    left.copyFrom(o.left);
    right.copyFrom(o.right);
    arcs = o.arcs;
    dots = o.dots;
  }

  void gaze(double yaw, double pitch, double roll) {
    this.yaw = yaw;
    this.pitch = pitch;
    this.roll = roll;
  }

  void eyes(double w, double h) {
    left.set(w, h);
    right.set(w, h);
  }

  /// A face from bloub's catalogue, re-proportioned for the glass eyes.
  void face(
    double yaw,
    double pitch,
    double roll,
    double split,
    double w,
    double h,
  ) {
    gaze(yaw, pitch, roll);
    this.split = split * _ks;
    eyes(w * _kw, h * _kh);
  }
}

/// The pose between two poses. The spring may overshoot, so the gaze follows [t] as it
/// comes; everything else uses [t] held in 0..1. Layer opacity and geometry stay bounded.
void blendPose(Pose out, Pose a, Pose b, double t) {
  final p = clamp(t);
  final spinDelta = deg(b.spin - a.spin);
  out.spin =
      a.spin +
      (180 / math.pi) *
          math.atan2(math.sin(spinDelta), math.cos(spinDelta)) *
          p;
  out.radius = lerp(a.radius, b.radius, p);
  out.y = lerp(a.y, b.y, p);
  out.yaw = lerp(a.yaw, b.yaw, t);
  out.pitch = lerp(a.pitch, b.pitch, t);
  out.roll = lerp(a.roll, b.roll, t);
  out.split = lerp(a.split, b.split, p);
  out.left.lerpFrom(a.left, b.left, p);
  out.right.lerpFrom(a.right, b.right, p);
  out.eyeAlpha = lerp(a.eyeAlpha, b.eyeAlpha, p);
  out.headFollow = lerp(a.headFollow, b.headFollow, p);
  out.glow = lerp(a.glow, b.glow, p);
  out.tone = p < 0.5 ? a.tone : b.tone;
  out.dotsBehind = p < 0.5 ? a.dotsBehind : b.dotsBehind;
  out.arcs = _blendArcs(a.arcs, b.arcs, p);
  out.dots = _blendDots(a.dots, b.dots, p);
}

List<ArcLayer> _blendArcs(List<ArcLayer> a, List<ArcLayer> b, double p) {
  if (a.isEmpty && b.isEmpty) return _noArcs;
  return [
    for (final l in a) ArcLayer(l.seed, l.cx, l.t, l.opacity * (1 - p)),
    for (final l in b) ArcLayer(l.seed, l.cx, l.t, l.opacity * p),
  ];
}

List<Dot> _blendDots(List<Dot> a, List<Dot> b, double p) {
  if (a.isEmpty && b.isEmpty) return _noDots;
  return [
    for (final d in a) Dot(d.x, d.y, d.r, d.depth, d.opacity * (1 - p)),
    for (final d in b) Dot(d.x, d.y, d.r, d.depth, d.opacity * p),
  ];
}

const double _spinTime = 1.5;

double _analysisIndex(double t) =>
    ((math.max(0.0, t) / 0.92).floor() % 4).toDouble();

/// The twenty-one states of the design's engine: its `STATES` and `SCENE_STATES`.
enum BloubState {
  idle,
  thinking,
  wink,
  wide,
  alert,
  notify,
  exclaim,
  sleep,
  play,
  orbit,
  burst,
  comet,
  spin,
  nod,
  listen,
  speak,
  write,
  follow,
  search,
  analyze,
  error,
}

/// One state: how long it runs when played once, how long the blend into it takes, whether
/// the eyes blink while it shows (the design's states blink unless they say not), the moment a still frame shows, and its pose.
class StateDef {
  const StateDef(
    this.duration,
    this.morph,
    this.pose, {
    this.blink = true,
    this.poster = 0,
  });

  final double duration;
  final double morph;
  final bool blink;

  /// Seconds into the state that a still frame shows (reduced motion, list posters).
  final double poster;
  final void Function(Pose p, double t) pose;
}

void _thinking(Pose p, double t) {
  final breath = 0.5 + 0.5 * math.sin(t * 2.4);
  p.y = -0.012 * math.sin(t * 1.2);
  p.gaze(-14 + 6 * math.sin(t * 0.9), 13 + 3 * math.sin(t * 1.3), -7);
  p.eyes(eyeW * 1.05, eyeH * (0.72 + 0.08 * math.sin(t * 2.1)));
  p.glow = 0.25 + 0.3 * breath;
}

void _wink(Pose p, double t) {
  final wink =
      smooth(clamp((t - 0.08) / 0.19)) * (1 - smooth(clamp((t - 0.54) / 0.27)));
  p.gaze(-5.37 * wink, 4.55 * wink, 6.7 * wink);
  p.left.set(eyeW, eyeH * (1 + 0.08 * wink));
  p.right.set(lerp(eyeW, 0.27, wink), lerp(eyeH, 0.075, wink));
}

void _wide(Pose p, double t) => p.face(4, -7, 4, 17.7, 0.32, 0.76);

void _alert(Pose p, double t) {
  p.face(12 + 5 * math.sin(t * tau * 1.8), 8, -7, 16.5, 0.21, 0.37);
  final s = math.sin(t * 5);
  p.glow = 0.45 + 0.4 * s * s;
  p.tone = Tone.warning;
}

void _notify(Pose p, double t) {
  // A little hop, wide eyes towards the new message, and a bright light.
  final k = clamp(t / 0.45);
  final pop = 1 + (1.14 - 1) * math.sin(k * math.pi) * (1 - k * 0.35);
  p.face(-21.94, -5.82, -12.2, 18.89, 0.505, 0.498);
  p.y = -0.07 * math.sin(k * math.pi);
  p.radius = 1 + (pop - 1) * 0.35;
  p.glow = 0.75 * (1 - 0.5 * clamp((t - 0.45) / 1.6));
}

void _exclaim(Pose p, double t) {
  p.face(-3, 10 + 6 * math.exp(-t * 2), -3, 20, 0.31, 0.6);
  p.y = -0.05 * math.exp(-t * 3);
  p.glow = 0.6 * math.exp(-t * 1.5);
}

void _sleep(Pose p, double t) {
  final breath = math.sin((t * tau) / 1.5);
  p.y = 0.02 + 0.025 * breath;
  p.radius = 0.98 + 0.018 * breath;
  p.gaze(-5, -9, -5);
  p.eyes(0.26, 0.043);
}

void _play(Pose p, double t) {
  final fade = clamp(t / 0.35) * clamp((2.2 - t) / 0.5);
  p.headFollow = 0.8;
  p.face(12 * math.cos(t * 4.1), -8 + math.sin(t * 4) * 6, -6, 15, 0.21, 0.4);
  p.arcs = [
    for (var i = 0; i < _swoosh.length; i++)
      ArcLayer(_swoosh[i], 0.45 - t * 0.42, t, fade),
  ];
}

void _orbit(Pose p, double t) {
  final back = inOutCubic(clamp((t - 1.6) / 0.9));
  final fade = clamp(t / 0.8) * clamp((3.6 - t) / 0.9);
  p.gaze(math.sin(t * 5.2) * 38 * (1 - back), -4 * (1 - back), -6 * (1 - back));
  p.split = lerp(15 * _ks, eyeSplit, back);
  p.eyes(lerp(0.18 * _kw, eyeW, back), lerp(0.34 * _kh, eyeH, back));
  p.headFollow = lerp(0.25, 1, back);
  p.arcs = [
    for (var i = 0; i < _rings.length; i++)
      ArcLayer(_rings[i], 0, t, fade * clamp((t - i * 0.13) / 0.3)),
  ];
}

void _burst(Pose p, double t) {
  final collapse = 1 - 0.834 * outQuint(clamp(t / 0.7));
  final regrow = outQuint(clamp((t - 1.7) / 0.7));
  p.radius = collapse + (1 - collapse) * regrow;
  p.eyeAlpha = clamp((t - 1.85) / 0.4);
  p.dots = _particles(t);
  p.dotsBehind = true;
}

void _comet(Pose p, double t) {
  final collapse = 1 - (1 - _cometDot) * outQuint(clamp(t / 0.55));
  final regrow = outQuint(clamp((t - 1.85) / 0.6));
  final fade = clamp((t - 0.15) / 0.25) * clamp((1.95 - t) / 0.3);
  p.radius = collapse + (1 - collapse) * regrow;
  p.y = math.sin(clamp(t / 1.7) * math.pi) * 0.035;
  p.eyeAlpha = clamp((t - 2) / 0.35);
  p.arcs = [
    for (var i = 0; i < _cometRibbons.length; i++)
      ArcLayer(_cometRibbons[i], 0, t, fade),
  ];
}

void _spinPose(Pose p, double t) =>
    p.spin = 360 * inOutCubic(clamp(t / _spinTime));

/// Your message is on its way: a quick nod with happy, squinted eyes.
void _nod(Pose p, double t) {
  final n = math.sin(clamp(t / 0.5) * math.pi);
  p.y = 0.03 * n;
  p.gaze(0, -14 * n, 0);
  p.eyes(eyeW * 1.08, eyeH * (1 - 0.5 * n));
  p.glow = 0.2 * n;
}

/// Listening: head tilted towards you, eyes a little wider, small nods, the light pulsing.
void _listen(Pose p, double t) {
  final pulse = 0.5 + 0.5 * math.sin(t * 4.4);
  p.y = 0.012 * math.sin(t * 2.2);
  p.gaze(7 + 4 * math.sin(t * 1.8), 3 + pulse * 4, -9);
  p.eyes(eyeW * 1.06, eyeH * 1.06);
  p.glow = 0.2 + 0.3 * pulse;
}

/// Speaking: the eyes open and close with each syllable, like a mouth; the ball bounces.
void _speak(Pose p, double t) {
  final syl = math.sin(t * 8.5).abs() * (0.65 + 0.35 * math.sin(t * 2.3).abs());
  p.y = -0.022 * syl;
  p.radius = 1 + 0.018 * syl;
  p.gaze(4 * math.sin(t * 2.3), 2 + 4.5 * syl, 2 * math.sin(t * 2.3));
  p.eyes(eyeW * (1.08 - 0.06 * syl), eyeH * (0.62 + 0.42 * syl));
  p.glow = 0.25 + 0.45 * syl;
}

/// Writing the reply: eyes down on the text, running along each line and back.
void _write(Pose p, double t) {
  final line = (t % 1.25) / 1.25;
  final run = line < 0.85 ? line / 0.85 : 1 - (line - 0.85) / 0.15;
  p.y = 0.008 * math.sin(t * 16);
  p.gaze(14 - 28 * run, -13, 4);
  p.eyes(eyeW, eyeH * 0.78);
  p.glow = 0.2 + 0.1 * math.sin(t * 3);
}

/// Following what you type: attentive and open, eyes down on the composer.
void _follow(Pose p, double t) {
  p.gaze(0, -10, 0);
  p.eyes(eyeW * 1.04, eyeH * 0.96);
  p.glow = 0.12;
}

/// Searching: wide eyes sweeping side to side, the head following.
void _search(Pose p, double t) {
  final scan = math.sin(t * 2.6);
  p.gaze(scan * 28, 2 + math.cos(t * 2.6) * 6, -5 * scan);
  p.eyes(eyeW * 1.12, eyeH * 1.02);
  p.glow = 0.3 + 0.15 * scan.abs();
}

/// Analysing: narrowed, focused eyes stepping from point to point.
void _analyze(Pose p, double t) {
  final index = _analysisIndex(t);
  final phase = t / 0.92 - (t / 0.92).floor();
  final previous = t < 0.92 ? index : (index + 4 - 1) % 4;
  final aim = lerp(previous, index, smooth(clamp(phase / 0.25)));
  p.gaze((1.5 - aim) * 13, -6 + 3 * math.sin(t * 2.8), -3);
  p.eyes(eyeW * 1.14, eyeH * 0.6);
  p.glow = 0.3 + 0.2 * (1 - clamp(phase / 0.3));
}

/// Something went wrong: worried eyes, a shake, a red light.
void _error(Pose p, double t) {
  final shake = math.exp(-t * 4.6) * math.sin(t * 27);
  p.gaze(15 * shake - 6, -8, -6 + 8 * shake);
  p.left.set(0.18, 0.27, -15);
  p.right.set(0.18, 0.27, 15);
  p.glow = 0.35 + 0.25 * math.exp(-t * 1.5);
  p.tone = Tone.error;
}

void _idle(Pose p, double t) {}

/// The states in [BloubState] order. Duration is the design's `play()` length (2 s for the
/// scene states, which declare none).
final List<StateDef> _defs = [
  const StateDef(2.4, 0.45, _idle),
  const StateDef(2.6, 0.4, _thinking),
  const StateDef(1.3, 0.34, _wink, poster: 0.3),
  const StateDef(1.8, 0.55, _wide),
  const StateDef(2.4, 0.45, _alert),
  const StateDef(2.2, 0.5, _notify),
  const StateDef(2, 0.45, _exclaim),
  const StateDef(2.4, 0.5, _sleep),
  const StateDef(2, 0.5, _play),
  const StateDef(3.4, 0.6, _orbit, poster: 1),
  const StateDef(2.6, 0.4, _burst),
  const StateDef(2.4, 0.45, _comet),
  const StateDef(_spinTime, 0.3, _spinPose),
  const StateDef(2, 0.25, _nod, blink: false),
  const StateDef(2, 0.36, _listen),
  const StateDef(2, 0.3, _speak, blink: false),
  const StateDef(2, 0.38, _write),
  const StateDef(2, 0.38, _follow),
  const StateDef(2, 0.42, _search),
  const StateDef(2, 0.38, _analyze),
  const StateDef(2, 0.32, _error),
];

StateDef stateDef(BloubState state) => _defs[state.index];

// ---------------------------------------------------------------- engine

/// Where the eyes look when something draws them: yaw and pitch in degrees, how much of the
/// state's own gaze it replaces ([mix]) and how much the idle wander stays ([wander]).
class Look {
  const Look(this.yaw, this.pitch, {this.mix = 1, this.wander = 0.5});

  final double yaw, pitch, mix, wander;
}

const Look _restLook = Look(0, 0, mix: 0, wander: 1);
const double _lookMorph = 0.24;

/// One sampled frame, in ball units (the ball radius is [ballRadius]). Reused by the engine.
class BloubFrame {
  /// The ball: centre (0, [bodyY]), radius [bodyR].
  double bodyY = 0, bodyR = ballRadius;
  final Contour visor = Contour();
  final List<Contour> eyes = [Contour(), Contour()];
  double visorAlpha = 1;

  /// Where the head leans: -1..1 either way, for the spring.
  double headX = 0, headY = 0;
  List<Dot> dots = _noDots;
  bool dotsBehind = false;
  final List<ArcStrip> arcs = [];
  final List<ArcStrip> _arcPool = [];
  double glow = 0;
  Tone tone = Tone.none;
}

class BloubEngine {
  BloubEngine([BloubState initial = BloubState.idle]) : _cur = initial;

  final BloubFrame frame = BloubFrame();
  final Pose _raw = Pose(), _mix = Pose(), _from = Pose();
  BloubState _cur;
  double _since = 0;
  bool _hasFrom = false;

  Look _look = _restLook, _lookPrev = _restLook;
  double _lookAt = -10, _lookMorphTime = _lookMorph;
  double _lookYaw = 0, _lookPitch = 0, _lookMix = 0, _lookWander = 1;

  BloubState get state => _cur;

  /// Looks somewhere (null: back to the state's own gaze), easing over [morph] seconds.
  void setLook(Look? look, double now, [double morph = _lookMorph]) {
    _lookAtTime(now);
    _lookPrev = Look(_lookYaw, _lookPitch, mix: _lookMix, wander: _lookWander);
    _look = look ?? _restLook;
    _lookAt = now;
    _lookMorphTime = morph;
  }

  void _lookAtTime(double now) {
    final p = clamp((now - _lookAt) / _lookMorphTime);
    if (p >= 1) {
      _lookYaw = _look.yaw;
      _lookPitch = _look.pitch;
      _lookMix = _look.mix;
      _lookWander = _look.wander;
      return;
    }
    final e = outQuint(p);
    _lookYaw = lerp(_lookPrev.yaw, _look.yaw, e);
    _lookPitch = lerp(_lookPrev.pitch, _look.pitch, e);
    _lookMix = lerp(_lookPrev.mix, _look.mix, e);
    _lookWander = lerp(_lookPrev.wander, _look.wander, e);
  }

  Pose _compose(double now) {
    final def = _defs[_cur.index];
    final since = math.max(0.0, now - _since);
    _raw.reset();
    def.pose(_raw, since);
    if (!_hasFrom || since >= def.morph) return _raw;
    blendPose(_mix, _from, _raw, springEase(since / def.morph));
    return _mix;
  }

  /// Moves to [next] from wherever the pose is now. Replaying a state restarts it.
  void setState(BloubState next, double now) {
    if (next == BloubState.idle && _cur == BloubState.idle) return;
    _from.copyFrom(_compose(now));
    _hasFrom = true;
    _cur = next;
    _since = now;
  }

  /// Starts in [next] with no blend from the previous state.
  void reset(BloubState next, double now) {
    _cur = next;
    _since = now;
    _hasFrom = false;
  }

  /// Samples the face, body and decor at [now] into [frame] and returns it. [blink] and
  /// [wander] switch the idle life of the eyes off (a still poster).
  BloubFrame sample(double now, {bool blink = true, bool wander = true}) {
    final def = _defs[_cur.index];
    final pose = _compose(now);
    final alive = pose.eyeAlpha > 0.01;
    _lookAtTime(now);
    final w = alive && wander ? _lookWander : 0.0;
    final dYaw =
        (loopNoise(now, 11.3, 0.4) * 5.5 + loopNoise(now, 3.7, 2.1) * 1.6) * w;
    final dPitch =
        (loopNoise(now, 9.1, 1.3) * 4.2 + loopNoise(now, 4.3, 0.7) * 1.3) * w;
    final dRoll = loopNoise(now, 13.7, 3.2) * 2.2 * w;
    final lid = alive && blink && def.blink ? blinkLid(now) : 1.0;
    final yaw = lerp(pose.yaw, _lookYaw, _lookMix) + dYaw + pose.spin;
    final pitch = lerp(pose.pitch, _lookPitch, _lookMix) + dPitch;
    final roll = pose.roll + dRoll;

    final f = frame;
    final radius = pose.radius * ballRadius;
    final y0 = pose.y * ballRadius;
    f.bodyR = radius;
    f.bodyY = y0;
    f.visorAlpha = clamp(pose.eyeAlpha);
    f.eyes[0].n = f.eyes[1].n = 0;
    f.visor.n = 0;
    if (alive) {
      _faceBasis(yaw, pitch, roll);
      _project(_visor.xyz, _visor.n, radius, y0, f.visor);
      if (f.visor.n > 0) {
        final split = deg(pose.split);
        for (var i = 0; i < 2; i++) {
          final count = _eyeContour(
            i == 0 ? pose.left : pose.right,
            i == 0 ? -split : split,
            lid,
          );
          _project(_eye3, count, radius, y0, f.eyes[i]);
        }
      }
    }
    f.headX = math.sin(deg(yaw)) * pose.eyeAlpha * pose.headFollow;
    f.headY =
        -math.sin(deg(clamp(pitch, -60, 60))) * pose.eyeAlpha * pose.headFollow;
    f.glow = pose.glow;
    f.tone = pose.tone;
    f.dotsBehind = pose.dotsBehind;

    f.dots = pose.dots.isEmpty ? _noDots : _scaledDots(pose.dots, y0);
    f.arcs.clear();
    var used = 0;
    for (final layer in pose.arcs) {
      if (layer.opacity <= 0.01) continue;
      if (used == f._arcPool.length) f._arcPool.add(ArcStrip());
      final strip = f._arcPool[used++];
      strip._fill(layer, ballRadius);
      f.arcs.add(strip);
    }
    return f;
  }

  List<Dot> _scaledDots(List<Dot> dots, double y0) => [
    for (final d in dots)
      if (d.opacity > 0.01 && d.r * ballRadius > 0.0005)
        Dot(
          d.x * ballRadius,
          d.y * ballRadius + y0,
          d.r * ballRadius,
          d.depth,
          d.opacity,
        ),
  ];
}

// ---------------------------------------------------------------- colours

const List<double> _white = [255, 255, 255];

/// The colour the design's shell, light and visor were sampled from.
const String defaultGlassColor = '#787cfc';

List<double> hexToRgb(String hex) {
  var h = hex.trim().replaceFirst('#', '');
  if (h.length == 3) h = h.split('').map((c) => c + c).join();
  final v = int.tryParse(h, radix: 16);
  if (v == null || h.length != 6) return const [120, 124, 252];
  return [
    ((v >> 16) & 255).toDouble(),
    ((v >> 8) & 255).toDouble(),
    (v & 255).toDouble(),
  ];
}

/// Hue 0..360, saturation and lightness 0..1.
List<double> rgbToHsl(List<double> c) {
  final r = c[0] / 255, g = c[1] / 255, b = c[2] / 255;
  final mx = math.max(r, math.max(g, b)), mn = math.min(r, math.min(g, b));
  final l = (mx + mn) / 2;
  if (mx == mn) return [0, 0, l];
  final d = mx - mn;
  final s = l > 0.5 ? d / (2 - mx - mn) : d / (mx + mn);
  final double h;
  if (mx == r) {
    h = ((g - b) / d + (g < b ? 6 : 0)) * 60;
  } else if (mx == g) {
    h = ((b - r) / d + 2) * 60;
  } else {
    h = ((r - g) / d + 4) * 60;
  }
  return [h, s, l];
}

List<double> hslToRgb(double h, double s, double l) {
  h = ((h % 360) + 360) % 360;
  final c = (1 - (2 * l - 1).abs()) * s;
  final x = c * (1 - (((h / 60) % 2) - 1).abs());
  final m = l - c / 2;
  final List<double> v = h < 60
      ? [c, x, 0]
      : h < 120
      ? [x, c, 0]
      : h < 180
      ? [0, c, x]
      : h < 240
      ? [0, x, c]
      : h < 300
      ? [x, 0, c]
      : [c, 0, x];
  return [(v[0] + m) * 255, (v[1] + m) * 255, (v[2] + m) * 255];
}

List<double> mixRgb(List<double> a, List<double> b, double t) => [
  for (var i = 0; i < 3; i++) a[i] + (b[i] - a[i]) * t,
];

/// 0xAARRGGBB from float channels (rounded, as a canvas does) and an opacity 0..1.
int argb(List<double> rgb, [double alpha = 1]) {
  int ch(double v) => clamp(v, 0, 255).round();
  return (clamp(alpha * 255, 0, 255).round() << 24) |
      (ch(rgb[0]) << 16) |
      (ch(rgb[1]) << 8) |
      ch(rgb[2]);
}

/// One gradient fill of the shell, in the shell's unit square: a linear gradient
/// (`geometry` x0, y0, x1, y1) or a radial one (x, y, r), with ARGB stops.
class GlassLayer {
  const GlassLayer(this.geometry, this.offsets, this.colors);

  final List<double> geometry;
  final List<double> offsets;
  final List<int> colors;

  bool get radial => geometry.length == 3;
}

class _ShellSource {
  const _ShellSource(this.geometry, this.offsets, this.hexes, this.alphas);

  final List<double> geometry;
  final List<double> offsets;
  final List<String> hexes;
  final List<double> alphas;
}

/// A radial falloff in the design's seven steps (`radialPaint`).
_ShellSource _falloff(double x, double y, double r, String hex, double peak) {
  const steps = [0.0, 0.18, 0.36, 0.54, 0.72, 0.86, 1.0];
  const alphas = [1.0, 0.96, 0.78, 0.53, 0.28, 0.11, 0.0];
  return _ShellSource([x, y, r], steps, [for (final _ in steps) hex], [
    for (final a in alphas) a * peak,
  ]);
}

/// Lighting of the shell, sampled from the reference, in coordinates normalised to the
/// shell (the design's `SHELL_PAINT`).
final List<_ShellSource> _shellSource = [
  const _ShellSource(
    [-0.52, -0.82, 0.52, 0.82],
    [0, 0.33, 0.67, 1],
    ['#a3a5f7', '#7a7dfd', '#4f52e3', '#0d10a6'],
    [1, 1, 1, 1],
  ),
  _falloff(-0.429, -0.68, 0.494, '#d7d8fb', 0.788),
  _falloff(0.452, 0.79, 0.594, '#030592', 0.728),
  _falloff(0.129, 0.141, 0.973, '#9099ff', 0.92),
  _falloff(1.148, -1.15, 1.247, '#3b40d7', 0.92),
  const _ShellSource(
    [0, 0, 1],
    [0.77, 0.86, 0.93, 1],
    ['#b3b0ff', '#b3b0ff', '#b3b0ff', '#b3b0ff'],
    [0, 0.128, 0.433, 0.794],
  ),
];

/// The agent's colour as the design lights it: the shell recoloured around the reference
/// hue, and the colours of the arcs and sparks, for a light or dark screen.
class GlassTheme {
  GlassTheme._({
    required this.key,
    required this.light,
    required this.rgb,
    required this.hue,
    required this.grey,
    required this.shell,
    required this.spark,
  });

  final String key;
  final bool light;
  final List<double> rgb;
  final double hue;
  final bool grey;
  final List<GlassLayer> shell;
  final List<double> spark;

  /// Lightness of an arc's ends and middle.
  List<double> get arcL => light ? const [0.44, 0.48] : const [0.6, 0.64];

  double arcHue(double h) =>
      grey ? h : hue + ((((h % 360) + 360) % 360) / 360 - 0.5) * 150;

  double arcSpan(double s) => grey ? s : (s * 150) / 360;
}

/// The theme of [hex] (any `#rgb` or `#rrggbb`; anything else reads as the design's colour).
GlassTheme makeTheme(String hex, {required bool light}) {
  final rgb = hexToRgb(hex);
  final hsl = rgbToHsl(rgb);
  final hue = hsl[0], sat = hsl[1], l = hsl[2];
  final grey = sat < 0.25;
  final reference = rgbToHsl(hexToRgb(defaultGlassColor));
  final isReference = argb(rgb) == argb(hexToRgb(defaultGlassColor));
  List<double> recolor(String color) {
    final c = hexToRgb(color);
    if (isReference) return c;
    final h = rgbToHsl(c);
    return hslToRgb(
      h[0] + hue - reference[0],
      clamp((h[1] * sat) / reference[1]),
      clamp(h[2] + (l - reference[2]) * 0.55),
    );
  }

  final shell = [
    for (final src in _shellSource)
      GlassLayer(src.geometry, src.offsets, [
        for (var i = 0; i < src.hexes.length; i++)
          argb(_rounded(recolor(src.hexes[i])), src.alphas[i]),
      ]),
  ];
  final key = argb(rgb).toRadixString(16);
  return GlassTheme._(
    key: '$key${light ? ':day' : ':night'}',
    light: light,
    rgb: rgb,
    hue: hue,
    grey: grey,
    shell: shell,
    spark: light
        ? hslToRgb(hue, grey ? 0.3 : 1, 0.36)
        : mixRgb(rgb, _white, 0.35),
  );
}

/// The recoloured stop as the design stores it: a hex string, so rounded to 8 bits.
List<double> _rounded(List<double> rgb) => [
  for (final v in rgb) clamp(v, 0, 255).roundToDouble(),
];
