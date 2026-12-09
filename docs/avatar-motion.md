# Agent avatar

The agent avatar is the owner's "Glass Bloub" (Lonora-Avatar 3): a glass ball in the agent
colour with a dark visor and two eyes. It is drawn natively in `apps/android/lib/avatar`; no
image, WebView or remote service is involved. The engine is a Dart port of the design's
JavaScript engine, which is itself derived from bloub (MIT, see `THIRD_PARTY_NOTICES.md`).

## Files

- `src/bloub_engine.dart`: pure maths (no Flutter). The sphere projection of visor and eyes,
  the blink schedule, the 21 states, the blend between states (spring easing), looks, the
  decor (orbit rings, swoosh, comet ribbons, sparks) and `makeTheme`, which recolours the
  glass from the agent colour for a light or dark screen.
- `src/avatar_motion.dart`: the director. It turns the app's state into an engine state,
  plays the tap reaction, glances about while it rests, and runs the head spring (lean,
  squash and pop). The one table `avatarShows` maps states.
- `src/avatar_painter.dart`: the `CustomPainter` (shell, visor, eyes, glow, trails, sparks and
  the floor shadow) and the "trades on its own" ring and crown.
- `src/lonora_avatar.dart`: the widget. API unchanged: `agentId`, `face`, `color`, `state`,
  `size`, `tradesOnItsOwn`, `animate`, `onTap`.

## States

Each `LonoraAvatarState` shows one engine state, held while the app is in it, played once and
then at rest (a moment that has passed), or repeated (`avatarShows`).

| App state | Shows | Plays |
| --- | --- | --- |
| waiting (idle) | idle | hold |
| thinking, working | thinking | hold |
| executing, analyzing | analyze | hold |
| inspecting, searching | search | hold |
| writing | write | hold |
| listening | listen | hold |
| speaking | speak | hold |
| reviewing | notify | hold |
| warning | alert | hold |
| error, angry | error | hold |
| sleeping | sleep | hold |
| connecting | orbit | loop |
| sending | nod | once |
| learning | exclaim | once |
| success | wink | once |
| celebrating | burst | once |

The engine's `follow`, `play`, `wide`, `spin` and `comet` have no app state; a tap reaches
`wide`, `spin` and `comet`. A tap plays the next of nine reactions (wink, spin, wide, burst,
notify, comet, orbit, thinking, alert) with a kick of the head, then returns to the app's
state. While it rests the eyes glance about and follow a touch for a moment.

## Look

The agent colour drives the glass (`makeTheme`); light or dark follows the app theme. The
`face` id no longer draws anything: the look is the colour. The ball is drawn in a box 1.68
times its width, centred on it, so the light and trails may extend past the layout box. The
floor shadow shows by day on an animating avatar only.

## Runtime rules

- At most 30 fps. The ticker runs only while the avatar is on screen, the app is in the
  foreground, its `TickerMode` is enabled and animations are allowed.
- Otherwise (`animate: false`, reduced motion) a still poster of the state is drawn once,
  with no blink or wander. Use `animate: false` in long lists.
- The painter reuses its paths and the shell paints are cached per colour; the gradients that
  follow the frame (eyes, rim, glow, trails) are rebuilt each frame.
- A touch never claims the gesture, so a surrounding row still receives its tap.
- `tradesOnItsOwn` adds the gold ring and crown; it does not change the motion. The avatar
  has no financial authority.

## Verification

`test/avatar/bloub_engine_test.dart` compares the engine with the design's JavaScript number
for number, using `test/avatar/fixtures/bloub_vectors.json`. Regenerate the vectors with
`node apps/android/test/avatar/tool/generate_bloub_vectors.mjs <Lonora_Chat_Today_12.html>`.
`avatar_state_test.dart` covers the mapping table, colours and state derivation;
`avatar_widget_test.dart` the ticker rules; the golden tests the look. Smoothness on a
physical device still needs a check by eye.
