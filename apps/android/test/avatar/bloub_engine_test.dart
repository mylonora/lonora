// Number-for-number parity of the Dart engine with the design's JavaScript engine (the owner's
// Lonora_Chat_Today_12.html). Vectors: test/avatar/fixtures/bloub_vectors.json, produced by
// `node test/avatar/tool/generate_bloub_vectors.mjs <the design file>`.
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/avatar/src/avatar_motion.dart';
import 'package:lonora/avatar/src/bloub_engine.dart';

late final Map<String, dynamic> vectors;

double _d(Object? v) => (v as num).toDouble();

void _close(double actual, Object? expected, String what, [double tol = 1e-7]) {
  final e = _d(expected);
  expect(
    (actual - e).abs() <= tol * (1 + e.abs()),
    isTrue,
    reason: '$what: dart $actual vs js $e',
  );
}

void _list(
  List<double> actual,
  List<dynamic> expected,
  String what, [
  double tol = 1e-7,
]) {
  expect(actual, hasLength(expected.length), reason: what);
  for (var i = 0; i < actual.length; i++) {
    _close(actual[i], expected[i], '$what[$i]', tol);
  }
}

double _sum(Float64List values, int n) {
  var s = 0.0;
  for (var i = 0; i < n; i++) {
    s += values[i];
  }
  return s;
}

void _contour(Contour c, Map<String, dynamic>? js, String what) {
  if (js == null) {
    expect(c.n, 0, reason: '$what is hidden');
    return;
  }
  expect(c.n, js['n'], reason: '$what points');
  _list([c.minX, c.maxX, c.minY, c.maxY], js['bbox'] as List, '$what bbox');
  _list([_sum(c.x, c.n), _sum(c.y, c.n)], js['sum'] as List, '$what sum');
  _list([c.x[0], c.y[0]], js['first'] as List, '$what first');
  final mid = c.n >> 1;
  _list([c.x[mid], c.y[mid]], js['mid'] as List, '$what mid');
}

/// The JS arcs round every point to 0.01, so sums and gradients agree to that.
void _strip(
  double sumX,
  double sumY,
  int n,
  int moves,
  Map<String, dynamic> js,
  String what,
) {
  expect(n, js['n'], reason: '$what points');
  expect(moves, js['moves'], reason: '$what restarts');
  _close(sumX, (js['sum'] as List)[0], '$what sum x', 0.01);
  _close(sumY, (js['sum'] as List)[1], '$what sum y', 0.01);
}

void _frame(BloubFrame f, Map<String, dynamic> js, String what) {
  final body = js['body'] as List;
  _close(f.bodyY, body[0], '$what body y');
  _close(f.bodyR, body[1], '$what body r');
  _contour(f.visor, js['visor'] as Map<String, dynamic>?, '$what visor');
  if (js['visorAlpha'] != null) {
    _close(f.visorAlpha, js['visorAlpha'], '$what alpha');
  }
  final eyes = f.eyes.where((e) => e.n > 0).toList();
  final jsEyes = js['eyes'] as List;
  expect(eyes, hasLength(jsEyes.length), reason: '$what eyes');
  for (var i = 0; i < eyes.length; i++) {
    _contour(eyes[i], jsEyes[i] as Map<String, dynamic>?, '$what eye $i');
  }
  _list([f.headX, f.headY], js['headTarget'] as List, '$what head target');
  _close(f.glow, js['glow'], '$what glow');
  expect(
    f.tone == Tone.none ? null : f.tone.name,
    js['tone'],
    reason: '$what tone',
  );
  expect(f.dotsBehind, js['dotsBehind'], reason: '$what dots behind');
  final dots = js['dots'] as List;
  expect(f.dots, hasLength(dots.length), reason: '$what dots');
  for (var i = 0; i < dots.length; i++) {
    final d = f.dots[i];
    _list([d.x, d.y, d.r, d.depth, d.opacity], dots[i] as List, '$what dot $i');
  }
  final arcs = js['arcs'] as List;
  expect(f.arcs, hasLength(arcs.length), reason: '$what arcs');
  for (var i = 0; i < arcs.length; i++) {
    final a = f.arcs[i], e = arcs[i] as Map<String, dynamic>;
    _strip(
      _sum(a.fx, a.fn),
      _sum(a.fy, a.fn),
      a.fn,
      a.fm.take(a.fn).fold(0, (s, m) => s + m),
      e['front'] as Map<String, dynamic>,
      '$what arc $i front',
    );
    _strip(
      _sum(a.bx, a.bn),
      _sum(a.by, a.bn),
      a.bn,
      a.bm.take(a.bn).fold(0, (s, m) => s + m),
      e['back'] as Map<String, dynamic>,
      '$what arc $i back',
    );
    _close(a.width, e['width'], '$what arc $i width');
    _close(a.opacity, e['opacity'], '$what arc $i opacity');
    _close(a.hue, e['hue'], '$what arc $i hue');
    _close(a.hueSpan, e['hueSpan'], '$what arc $i span');
    _list(
      [a.gx1, a.gy1, a.gx2, a.gy2],
      e['grad'] as List,
      '$what arc $i grad',
      0.01,
    );
  }
}

void main() {
  setUpAll(() {
    vectors = jsonDecode(
      File('test/avatar/fixtures/bloub_vectors.json').readAsStringSync(),
    ) as Map<String, dynamic>;
  });

  test('the states are the design\'s, in its order', () {
    expect(BloubState.values.map((s) => s.name), vectors['states']);
  });

  test('every state samples as the design does, away from its start', () {
    for (final raw in vectors['states_at'] as List) {
      final e = raw as Map<String, dynamic>;
      final engine = BloubEngine()
        ..reset(BloubState.values.byName(e['state'] as String), _d(e['start']));
      _frame(
        engine.sample(_d(e['now'])),
        e['frame'] as Map<String, dynamic>,
        '${e['state']} @${e['now']}',
      );
    }
  });

  test('blends, looks and nested transitions follow the spring', () {
    for (final raw in vectors['blends'] as List) {
      final sc = raw as Map<String, dynamic>;
      final engine = BloubEngine();
      final events = <(double, void Function())>[
        for (final s in sc['steps'] as List)
          (
            _d((s as List)[0]),
            () => engine.setState(
              BloubState.values.byName(s[1] as String),
              _d(s[0]),
            ),
          ),
        for (final l in sc['looks'] as List)
          (
            _d((l as Map)['at']),
            () {
              final look = l['look'] as Map<String, dynamic>?;
              engine.setLook(
                look == null
                    ? null
                    : Look(
                        _d(look['yaw']),
                        _d(look['pitch']),
                        mix: _d(look['mix']),
                        wander: _d(look['wander']),
                      ),
                _d(l['at']),
                _d(l['morph']),
              );
            },
          ),
      ]..sort((a, b) => a.$1.compareTo(b.$1));
      var next = 0;
      for (final fr in sc['frames'] as List) {
        final now = _d((fr as Map)['now']);
        while (next < events.length && events[next].$1 <= now) {
          events[next++].$2();
        }
        _frame(
          engine.sample(now),
          fr['frame'] as Map<String, dynamic>,
          '${sc['name']} @$now',
        );
      }
    }
  });

  test('the blink schedule is the same on every avatar', () {
    final js = vectors['blinks'] as List;
    expect(blinkTimes, hasLength(vectors['blinkCount']));
    _list(blinkTimes.take(js.length).toList(), js, 'blink starts', 1e-9);
    for (final p in vectors['blinkLid'] as List) {
      _close(blinkLid(_d((p as List)[0])), p[1], 'lid @${p[0]}');
    }
  });

  test('the head spring and the morph curve match', () {
    for (final p in vectors['spring'] as List) {
      _close(springEase(_d((p as List)[0])), p[1], 'spring @${p[0]}');
    }
    final head = HeadSpring();
    for (final raw in vectors['head'] as List) {
      final s = raw as Map<String, dynamic>;
      final kick = _d(s['kick']);
      if (kick > 0) head.kick(kick);
      final target = s['target'] as List;
      head.update(_d(s['dt']), _d(target[0]), _d(target[1]));
      _list(
        [head.dx, head.dy, head.a, head.b, head.c, head.d],
        s['head'] as List,
        'head',
      );
    }
  });

  test('colours are lit as the design lights them', () {
    for (final raw in vectors['themes'] as List) {
      final e = raw as Map<String, dynamic>;
      final theme = makeTheme(e['hex'] as String, light: e['light'] as bool);
      final what = 'theme ${e['hex']} ${e['light']}';
      expect(theme.light, e['light']);
      expect(theme.grey, e['grey'], reason: what);
      _close(theme.hue, e['hue'], '$what hue');
      _list(theme.rgb, e['rgb'] as List, '$what rgb');
      _list(theme.spark, e['spark'] as List, '$what spark');
      _list(theme.arcL, e['arcL'] as List, '$what arcL');
      _list(
        [
          for (final h in [0, 95, 200, 359, 400]) theme.arcHue(h.toDouble()),
        ],
        e['arcHue'] as List,
        '$what arc hue',
      );
      _list(
        [
          for (final s in [60, 100]) theme.arcSpan(s.toDouble()),
        ],
        e['arcSpan'] as List,
        '$what arc span',
      );
      final shell = e['shell'] as List;
      expect(theme.shell, hasLength(shell.length), reason: what);
      for (var i = 0; i < shell.length; i++) {
        final js = shell[i] as Map<String, dynamic>, layer = theme.shell[i];
        _list(layer.geometry, js['geometry'] as List, '$what layer $i');
        final stops = js['stops'] as List;
        for (var j = 0; j < stops.length; j++) {
          final stop = stops[j] as List;
          final rgb = hexToRgb(stop[1] as String);
          final alpha = stop[2] == null ? 1.0 : _d(stop[2]);
          final c = layer.colors[j];
          _close(layer.offsets[j], stop[0], '$what layer $i stop $j offset');
          expect(
            [(c >> 16) & 255, (c >> 8) & 255, c & 255],
            [rgb[0].round(), rgb[1].round(), rgb[2].round()],
            reason: '$what layer $i stop $j colour',
          );
          expect(
            c >>> 24,
            (alpha * 255).round(),
            reason: '$what layer $i stop $j alpha',
          );
        }
      }
    }
  });
}
