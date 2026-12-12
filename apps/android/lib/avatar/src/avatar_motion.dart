// What drives one avatar: the app's state becomes a state of the Glass Bloub engine, a tap
// plays the next reaction, the eyes glance about while it rests, and the head leans on a spring.
//
// Ported from the driver of the owner's design (Lonora_Chat_Today_12.html): `M`, `head`, `kick`,
// `updateHead`, `GLANCES`, `goState`, `play`, `react`, the hop's kicks and look-ahead in `place`
// and the caret look in `aim`. The engine it drives is derived from bloub (MIT, Copyright (c)
// 2026 Jérémy Perret, https://github.com/jeremy-prt/bloub); the full notice is in
// bloub_engine.dart and THIRD_PARTY_NOTICES.md.
import 'dart:math' as math;

import 'package:flutter/foundation.dart' show ChangeNotifier;

import 'avatar_colors.dart' show identityHash;
import 'avatar_state.dart';
import 'bloub_engine.dart';

/// How an app state shows: held while the app is in it, played once and then rested (a
/// moment that has passed), or repeated for as long as it lasts.
enum AvatarPlay { hold, once, loop }

/// What each app state shows in the engine. The one table where the two vocabularies meet;
/// `play` and `exclaim` of the engine have no app state (taps reach `wide`, `spin`).
const Map<LonoraAvatarState, ({BloubState show, AvatarPlay play})>
avatarShows = {
  LonoraAvatarState.waiting: (show: BloubState.idle, play: AvatarPlay.hold),
  LonoraAvatarState.thinking: (
    show: BloubState.thinking,
    play: AvatarPlay.hold,
  ),
  LonoraAvatarState.working: (show: BloubState.thinking, play: AvatarPlay.hold),
  LonoraAvatarState.executing: (
    show: BloubState.analyze,
    play: AvatarPlay.hold,
  ),
  LonoraAvatarState.inspecting: (
    show: BloubState.search,
    play: AvatarPlay.hold,
  ),
  LonoraAvatarState.searching: (show: BloubState.search, play: AvatarPlay.hold),
  LonoraAvatarState.analyzing: (
    show: BloubState.analyze,
    play: AvatarPlay.hold,
  ),
  LonoraAvatarState.writing: (show: BloubState.write, play: AvatarPlay.hold),
  LonoraAvatarState.listening: (show: BloubState.listen, play: AvatarPlay.hold),
  LonoraAvatarState.speaking: (show: BloubState.speak, play: AvatarPlay.hold),
  LonoraAvatarState.reviewing: (show: BloubState.notify, play: AvatarPlay.hold),
  LonoraAvatarState.warning: (show: BloubState.alert, play: AvatarPlay.hold),
  LonoraAvatarState.error: (show: BloubState.error, play: AvatarPlay.hold),
  LonoraAvatarState.angry: (show: BloubState.error, play: AvatarPlay.hold),
  LonoraAvatarState.sleeping: (show: BloubState.sleep, play: AvatarPlay.hold),
  LonoraAvatarState.connecting: (show: BloubState.orbit, play: AvatarPlay.loop),
  LonoraAvatarState.sending: (show: BloubState.nod, play: AvatarPlay.once),
  LonoraAvatarState.learning: (show: BloubState.exclaim, play: AvatarPlay.once),
  LonoraAvatarState.success: (show: BloubState.wink, play: AvatarPlay.once),
  LonoraAvatarState.celebrating: (
    show: BloubState.burst,
    play: AvatarPlay.once,
  ),
  LonoraAvatarState.typing: (show: BloubState.follow, play: AvatarPlay.hold),
  LonoraAvatarState.acknowledging: (
    show: BloubState.nod,
    play: AvatarPlay.hold,
  ),
  LonoraAvatarState.surprised: (show: BloubState.wide, play: AvatarPlay.hold),
  LonoraAvatarState.notifying: (show: BloubState.notify, play: AvatarPlay.once),
  LonoraAvatarState.laughing: (show: BloubState.spin, play: AvatarPlay.once),
};

/// What a tap plays, in turn (the design's `REACTIONS`).
const List<BloubState> _reactions = [
  BloubState.wink,
  BloubState.spin,
  BloubState.wide,
  BloubState.burst,
  BloubState.notify,
  BloubState.comet,
  BloubState.orbit,
  BloubState.thinking,
  BloubState.alert,
];

/// Where the eyes glance while it rests: yaw, pitch and how long to hold; null looks back
/// at the front (the design's `GLANCES`).
const List<(double, double, double)?> _glances = [
  (26, 5, 1.72),
  (6, 21, 1.5),
  (-26, 7, 1.7),
  null,
  (-18, -17, 1.55),
  (22, -15, 1.65),
  (2, -21, 1.6),
  null,
];

const double _glanceRate = 1.8;

/// The design's `lookAt`: a direction -1..1 either way (x to the right, y down) as a look.
Look _lookAt(double x, double y, double wander) =>
    Look(x * 24, -y * 20, wander: wander);

/// The head's lively motion (the design's `M` and `updateHead`): it leans after where the
/// eyes look, squashes with its speed and pops when kicked. [dx] and [dy] move the ball in
/// ball units; [a], [b], [c], [d] are the 2x2 lean and squash about its centre.
class HeadSpring {
  static const double _amp = 0.28,
      _freq = 1.6,
      _zeta = 0.38,
      _squash = 1.7,
      _lean = 1.5,
      _pop = 1.4;

  double _x = 0, _y = 0, _vx = 0, _vy = 0, _q = 0, _vq = 0;
  double dx = 0, dy = 0, a = 1, b = 0, c = 0, d = 1;

  void kick([double k = 1]) => _vq -= 1.1 * _pop * k;

  /// Moves the spring by [dt] seconds towards the frame's head target (-1..1 either way).
  void update(double dt, double targetX, double targetY) {
    final tx = targetX * _amp * 100, ty = targetY * _amp * 100;
    final w = tau * _freq, k = w * w, damping = 2 * _zeta * w, wq = tau * 2.6;
    var left = dt;
    while (left > 1e-6) {
      final h = math.min(left, 1 / 240);
      left -= h;
      _vx += (k * (tx - _x) - damping * _vx) * h;
      _x += _vx * h;
      _vy += (k * (ty - _y) - damping * _vy) * h;
      _y += _vy * h;
      _vq += (-wq * wq * _q - 2 * 0.3 * wq * _vq) * h;
      _q += _vq * h;
    }
    _q = clamp(_q, -0.16, 0.16);
    final speed = math.sqrt(_vx * _vx + _vy * _vy);
    final e = math.min(0.05 * _squash, speed * 0.0008 * _squash);
    final th = math.atan2(_vy, _vx), cs = math.cos(th), sn = math.sin(th);
    final s1 = 1 + e, s2 = 1 / s1;
    final s00 = cs * cs * s1 + sn * sn * s2;
    final s01 = cs * sn * (s1 - s2);
    final s11 = sn * sn * s1 + cs * cs * s2;
    final px = 1 - _q * 0.6, py = 1 + _q;
    final m00 = s00 * px, m10 = s01 * px, m01 = s01 * py, m11 = s11 * py;
    final rot = clamp(_vx * 0.0013 * _lean, -0.08, 0.08);
    final cr = math.cos(rot), sr = math.sin(rot);
    dx = _x;
    dy = _y;
    a = cr * m00 - sr * m10;
    b = sr * m00 + cr * m10;
    c = cr * m01 - sr * m11;
    d = sr * m01 + cr * m11;
  }

  /// Still, upright and centred (a poster frame).
  void rest() {
    _x = _y = _vx = _vy = _q = _vq = 0;
    dx = dy = b = c = 0;
    a = d = 1;
  }
}

/// Frames closer than this are skipped: 30 fps on 60/90/120 Hz displays.
const Duration avatarFrameInterval = Duration(milliseconds: 30);

/// One avatar's engine, its head and the director around them. Notifies after every [tick]
/// and [poster], so a painter can repaint from it.
class AvatarMotion extends ChangeNotifier {
  /// [identity] sets where on the shared blink schedule this avatar starts, so a row of
  /// them does not blink together.
  AvatarMotion(String identity, LonoraAvatarState state)
    : _clock = (identityHash(identity) % blinkLoop).toDouble(),
      _app = state {
    _apply(state);
    engine.reset(_want, _clock);
    engine.sample(_clock);
  }

  final BloubEngine engine = BloubEngine();
  final HeadSpring head = HeadSpring();

  double _clock;
  LonoraAvatarState _app;
  BloubState _base = BloubState.idle;
  BloubState? _once;
  double _onceUntil = 0;
  double _loopAt = double.infinity;
  int _reaction = 0;
  int _glance = 0;
  double _glanceAt = 0.8;
  double _aimUntil = 0;
  bool _hopping = false;
  (double, double)? _caret;
  Duration? _stamp;

  BloubFrame get frame => engine.frame;
  BloubState get _want => _once ?? _base;

  /// The app state it shows now.
  LonoraAvatarState get state => _app;

  /// The frame time it last advanced to, or null before the first.
  Duration? get advancedAt => _stamp;

  /// Shows [state] from now on, from wherever the pose is. A reaction that is playing
  /// finishes first unless [state] is itself a moment.
  void setState(LonoraAvatarState state) {
    if (state == _app) return;
    _app = state;
    _apply(state);
    _sync();
  }

  void _apply(LonoraAvatarState state) {
    final show = avatarShows[state]!;
    _loopAt = double.infinity;
    if (show.play == AvatarPlay.once) {
      _base = BloubState.idle;
      _play(show.show);
    } else {
      _base = show.show;
      if (show.play == AvatarPlay.loop) {
        _loopAt = _clock + stateDef(_base).duration;
      }
    }
  }

  void _play(BloubState state) {
    _once = state;
    _onceUntil = _clock + stateDef(state).duration;
  }

  /// The design's `goState`: a kick, the gaze back to the front, then the blend.
  void _sync() {
    final want = _want;
    if (engine.state == want) return;
    head.kick();
    engine.setLook(null, _clock, 0.28);
    _glanceAt = _clock + 0.9;
    _aimUntil = 0;
    engine.setState(want, _clock);
  }

  /// A tap: a kick, then the next reaction (the design's `react`).
  void react() {
    head.kick(0.8);
    _play(_reactions[_reaction++ % _reactions.length]);
    _sync();
  }

  /// Landing in the header from a chat row: a kick, then a wink (the face flight's `land`).
  void greet() {
    head.kick(0.9);
    _play(BloubState.wink);
    _sync();
  }

  /// A hop starts towards a place [x], [y] away (-1..1 either way, x to the right, y down)
  /// and lasts [seconds]: a small kick and the eyes on the destination until it lands.
  void takeOff(double x, double y, double seconds) {
    _hopping = true;
    head.kick(0.5);
    engine.setLook(_lookAt(x, y, 0.1), _clock, 0.18);
    _aimUntil = _clock + seconds;
  }

  /// The hop lands: a full kick and the eyes back to the front.
  void land() {
    _hopping = false;
    head.kick();
    engine.setLook(null, _clock, 0.3);
    _aimUntil = 0;
    _glanceAt = _clock + 0.9;
  }

  /// While it follows ([LonoraAvatarState.typing]) the eyes rest on the caret, [x] and [y]
  /// away (-1..1 across, -0.2..1 down); every frame looks there again, as the caret moves.
  void follow(double x, double y) =>
      _caret = (clamp(x, -1, 1), clamp(y, -0.2, 1));

  /// While it rests the eyes follow a touch for a moment: [x] and [y] run -1..1 across it.
  void aim(double x, double y) {
    if (_hopping || engine.state != BloubState.idle) return;
    engine.setLook(_lookAt(x, y, 0.25), _clock);
    _aimUntil = _clock + 1.15;
  }

  /// Whether a frame at [stamp] would advance it (at most ~30 fps, once per frame however
  /// many widgets draw it).
  bool due(Duration stamp) {
    final last = _stamp;
    return last == null || stamp - last >= avatarFrameInterval;
  }

  /// Advances to the frame at [stamp] (the scheduler's frame time) when [due].
  void advance(Duration stamp) {
    if (!due(stamp)) return;
    final last = _stamp;
    _stamp = stamp;
    tick(
      last == null ? 0 : math.min((stamp - last).inMicroseconds / 1e6, 0.064),
    );
  }

  /// Advances the clock by [dt] seconds and samples the frame.
  void tick(double dt) {
    _clock += dt;
    if (_once != null && _clock >= _onceUntil) _once = null;
    if (_once == null && _clock >= _loopAt) {
      _loopAt = _clock + stateDef(_base).duration;
      engine.setState(_base, _clock);
    }
    _sync();
    final caret = _caret;
    if (engine.state == BloubState.idle && !_hopping) {
      _glanceAbout();
    } else if (engine.state == BloubState.follow &&
        !_hopping &&
        caret != null) {
      engine.setLook(_lookAt(caret.$1, caret.$2, 0.08), _clock, 0.15);
    }
    engine.sample(_clock);
    head.update(dt, frame.headX, frame.headY);
    notifyListeners();
  }

  void _glanceAbout() {
    if (_clock < _aimUntil) return;
    if (_aimUntil != 0) {
      _aimUntil = 0;
      engine.setLook(null, _clock, 0.7);
      _glanceAt = _clock + 0.9;
    }
    if (_clock < _glanceAt) return;
    final g = _glances[_glance];
    _glance = (_glance + 1) % _glances.length;
    engine.setLook(
      g == null ? null : Look(g.$1, g.$2),
      _clock,
      g == null ? 0.32 : 0.26,
    );
    _glanceAt = _clock + (g?.$3 ?? 1.55) / _glanceRate;
  }

  /// A still frame of the state: its poster moment, eyes open and steady, head at rest.
  void poster() {
    engine.reset(_want, 0);
    engine.sample(stateDef(_want).poster, blink: false, wander: false);
    head.rest();
    notifyListeners();
  }
}

/// The companion's engines, one per agent: every place it sits and the hop between them draw
/// the same [AvatarMotion], so a move neither restarts its state nor cuts a reaction (the
/// design keeps one engine for the whole screen).
class AvatarMotionPool {
  final Map<String, AvatarMotion> _motions = {};

  /// The engine of [agentId]'s companion.
  AvatarMotion of(String agentId, LonoraAvatarState state) =>
      _motions.putIfAbsent(agentId, () => AvatarMotion(agentId, state));

  /// The engine that drew the latest frame: the companion on the screen now.
  AvatarMotion? get active {
    AvatarMotion? best;
    for (final m in _motions.values) {
      final at = m.advancedAt;
      if (at == null) continue;
      final bestAt = best?.advancedAt;
      if (bestAt == null || at > bestAt) best = m;
    }
    return best;
  }

  void dispose() {
    for (final m in _motions.values) {
      m.dispose();
    }
    _motions.clear();
  }
}
