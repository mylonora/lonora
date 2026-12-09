// The app-facing vocabulary of the avatar: state ids, what each shows, colours and faces.
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/avatar/avatar.dart';
import 'package:lonora/avatar/src/avatar_motion.dart';
import 'package:lonora/avatar/src/bloub_engine.dart';

const _colors = <(String, String?, String, String, String, String)>[
  ('', null, 'yellow', '#EAB308', '#D97706', '#141414'),
  ('a', null, 'yellow', '#EAB308', '#D97706', '#141414'),
  ('agent-1', null, 'violet', '#8B5CF6', '#7C3AED', '#FFFFFF'),
  ('geometry-review', null, 'violet', '#8B5CF6', '#7C3AED', '#FFFFFF'),
  (
    '0193f3f6-1c7a-7d38-9c2b-4d3e5f6a7b8c',
    null,
    'cyan',
    '#06B6D4',
    '#0284C7',
    '#FFFFFF',
  ),
  ('مرحبا', null, 'yellow', '#EAB308', '#D97706', '#141414'),
  ('bot_42', null, 'orange', '#F97316', '#EA580C', '#FFFFFF'),
  (
    'xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx',
    null,
    'magenta',
    '#EC4899',
    '#BE185D',
    '#FFFFFF',
  ),
  ('agent-1', 'violet', 'violet', '#8B5CF6', '#7C3AED', '#FFFFFF'),
  ('agent-1', 'Executive Violet', 'violet', '#8B5CF6', '#7C3AED', '#FFFFFF'),
  ('agent-1', '#8B5CF6', 'violet', '#8B5CF6', '#7C3AED', '#FFFFFF'),
  ('agent-1', '#ec4899', 'magenta', '#EC4899', '#BE185D', '#FFFFFF'),
  ('agent-1', '#abc', 'custom', '#abc', '#8895a3', '#141414'),
  ('agent-1', '#123456', 'custom', '#123456', '#0e2944', '#FFFFFF'),
  ('agent-1', '#FAFAFA', 'custom', '#FAFAFA', '#c8c8c8', '#141414'),
  ('agent-1', 'purple', 'violet', '#8B5CF6', '#7C3AED', '#FFFFFF'),
  ('agent-1', '', 'violet', '#8B5CF6', '#7C3AED', '#FFFFFF'),
];

void main() {
  test('state ids, faces and palette', () {
    expect(LonoraAvatarState.values.map((s) => s.id), [
      'thinking',
      'executing',
      'inspecting',
      'writing',
      'searching',
      'working',
      'listening',
      'reviewing',
      'waiting',
      'angry',
      'sending',
      'speaking',
      'success',
      'error',
      'warning',
      'analyzing',
      'learning',
      'sleeping',
      'celebrating',
      'connecting',
    ]);
    expect(LonoraAvatarState.idle, LonoraAvatarState.waiting);
    expect(LonoraAvatarState.fromId('nope'), LonoraAvatarState.waiting);
    expect(avatarFaces, hasLength(16));
    expect(resolveAvatarFace('face-wink'), 'face-wink');
    expect(resolveAvatarFace('robot'), 'orb');
    expect(resolveAvatarFace(null), 'orb');
    expect(avatarPalette.map((c) => c.hex), [
      '#FFFFFF',
      '#8B5CF6',
      '#10B981',
      '#F97316',
      '#06B6D4',
      '#3B82F6',
      '#EAB308',
      '#8D6E63',
      '#EF4444',
      '#EC4899',
      '#64748B',
    ]);
    expect(defaultAvatarColor, '#8B5CF6');
  });

  test('every state shows something, and what the design asked for', () {
    expect(avatarShows.keys.toSet(), LonoraAvatarState.values.toSet());
    BloubState show(LonoraAvatarState s) => avatarShows[s]!.show;
    expect(show(LonoraAvatarState.thinking), BloubState.thinking);
    expect(show(LonoraAvatarState.writing), BloubState.write);
    expect(show(LonoraAvatarState.searching), BloubState.search);
    expect(show(LonoraAvatarState.analyzing), BloubState.analyze);
    expect(show(LonoraAvatarState.listening), BloubState.listen);
    expect(show(LonoraAvatarState.speaking), BloubState.speak);
    expect(show(LonoraAvatarState.sleeping), BloubState.sleep);
    expect(show(LonoraAvatarState.error), BloubState.error);
    expect(show(LonoraAvatarState.warning), BloubState.alert);
    expect(show(LonoraAvatarState.reviewing), BloubState.notify);
    expect(show(LonoraAvatarState.connecting), BloubState.orbit);
    expect(show(LonoraAvatarState.waiting), BloubState.idle);
    expect(avatarShows[LonoraAvatarState.connecting]!.play, AvatarPlay.loop);
  });

  test('moments play once and then rest; held states stay', () {
    final motion = AvatarMotion('agent-1', LonoraAvatarState.celebrating);
    expect(motion.engine.state, BloubState.burst);
    for (var i = 0; i < 100; i++) {
      motion.tick(1 / 30);
    }
    expect(motion.engine.state, BloubState.idle);
    motion.setState(LonoraAvatarState.thinking);
    for (var i = 0; i < 300; i++) {
      motion.tick(1 / 30);
    }
    expect(motion.engine.state, BloubState.thinking);
    motion.setState(LonoraAvatarState.connecting);
    var replays = 0;
    for (var i = 0; i < 400; i++) {
      motion.tick(1 / 30);
      if (motion.engine.state != BloubState.orbit) replays++;
    }
    expect(replays, 0);
  });

  test('every state and every reaction samples finite numbers', () {
    for (final state in LonoraAvatarState.values) {
      final motion = AvatarMotion('agent-1', state);
      for (var i = 0; i < 120; i++) {
        motion.tick(1 / 30);
        if (i % 40 == 0) motion.react();
        final f = motion.frame;
        expect([
          f.bodyY,
          f.bodyR,
          f.glow,
          motion.head.dx,
          motion.head.a,
        ], everyElement(predicate<double>((v) => v.isFinite, "finite")));
      }
      motion.poster();
      expect(motion.frame.bodyR, greaterThan(0));
    }
  });

  test('shell colour resolution (explicit and hashed)', () {
    for (final (identity, explicit, id, hex, dark, eye) in _colors) {
      final c = resolveAvatarColor(identity, explicit);
      final why = 'color($identity, $explicit)';
      expect(c.id, id, reason: why);
      expect(c.hex, hex, reason: why);
      expect(c.dark, dark, reason: why);
      expect(c.eyeColor, eye, reason: why);
    }
  });

  test('avatarStateFor and the phase tables', () {
    expect(avatarStateFor(), LonoraAvatarState.waiting);
    expect(avatarStateFor(working: true), LonoraAvatarState.working);
    expect(
      avatarStateFor(working: true, waiting: true),
      LonoraAvatarState.reviewing,
    );
    expect(avatarStateFor(error: true, waiting: true), LonoraAvatarState.error);
    AvatarVoice voice({
      bool connected = true,
      bool speaking = false,
      bool muted = false,
      bool ending = false,
    }) => AvatarVoice(
      connected: connected,
      speaking: speaking,
      muted: muted,
      ending: ending,
    );
    expect(
      avatarStateFor(voice: voice(connected: false)),
      LonoraAvatarState.connecting,
    );
    expect(
      avatarStateFor(voice: voice(speaking: true, muted: true)),
      LonoraAvatarState.speaking,
    );
    expect(
      avatarStateFor(voice: voice(muted: true)),
      LonoraAvatarState.waiting,
    );
    expect(avatarStateFor(voice: voice()), LonoraAvatarState.listening);
    expect(
      avatarStateFor(voice: voice(connected: false, ending: true)),
      LonoraAvatarState.waiting,
    );
    expect(activityPhaseAvatar['reading'], LonoraAvatarState.inspecting);
    expect(activityPhaseAvatar['failed'], LonoraAvatarState.error);
    expect(liveAvatarState(), LonoraAvatarState.waiting);
    expect(liveAvatarState(state: 'paused'), LonoraAvatarState.sleeping);
    expect(
      liveAvatarState(state: 'idle', phase: 'monitoring'),
      LonoraAvatarState.inspecting,
    );
  });
}
