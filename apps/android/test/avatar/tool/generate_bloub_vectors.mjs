// Regenerates test/avatar/fixtures/bloub_vectors.json from the owner's design file, so the Dart
// port can be checked number for number against the engine it was ported from.
//
//   node apps/android/test/avatar/tool/generate_bloub_vectors.mjs <path to Lonora_Chat_Today_12.html>
//
// The design file lives outside this repository. The script lifts two pieces of it as they
// are: the "Glass Bloub" engine (from its header comment to the end of GlassRenderer) and the
// driver's head spring (`M`, `head`, `kick`, `updateHead`), and runs them without a browser;
// the maths never touches the DOM.
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const source = readFileSync(process.argv[2], "utf8");

const cut = (from, to) => {
  const start = source.indexOf(from);
  const end = source.indexOf(to, start);
  if (start < 0 || end < 0) throw new Error(`markers not found: ${from} .. ${to}`);
  return source.slice(start, end);
};
const engineCode = cut(" * Glass Bloub — animation engine.", "/* ═════════ Lonora chat preview").replace(/^/, "/*\n");
const headCode = cut('/* head spring: the "lively" motion of his file */', "/* idle glances */");

const lib = new Function(
  `${engineCode}\n${headCode}\nreturn { BotEngine, STATE_BY_ID, BLINKS, blinkLid, springEase, makeTheme, updateHead, kick, head, ease, clamp, lerp };`,
)();

const num = (v) => (Number.isFinite(v) ? v : null);
const sum = (a) => a.reduce((s, v) => s + v, 0);
const contour = (c) =>
  c
    ? {
        n: c.points.length,
        bbox: [c.bbox.minX, c.bbox.maxX, c.bbox.minY, c.bbox.maxY],
        sum: [sum(c.points.map((p) => p.x)), sum(c.points.map((p) => p.y))],
        first: [c.points[0].x, c.points[0].y],
        mid: [c.points[c.points.length >> 1].x, c.points[c.points.length >> 1].y],
      }
    : null;
const strip = (path) => {
  const pts = [...path.matchAll(/([ML])(-?[\d.]+) (-?[\d.]+)/g)].map((m) => [m[1] === "M" ? 1 : 0, +m[2], +m[3]]);
  return { n: pts.length, moves: sum(pts.map((p) => p[0])), sum: [sum(pts.map((p) => p[1])), sum(pts.map((p) => p[2]))] };
};
const signature = (frame) => ({
  body: [frame.center.y, (frame.bbox.maxX - frame.bbox.minX) / 2],
  visor: contour(frame.visor),
  visorAlpha: frame.visor ? frame.visor.alpha : null,
  eyes: frame.eyes.map(contour),
  headTarget: [frame.headTarget.x, frame.headTarget.y],
  glow: frame.glow,
  tone: frame.tone,
  dotsBehind: frame.dotsBehind,
  dots: frame.dots.map((d) => [d.x, d.y, d.r, d.depth, d.opacity]),
  arcs: frame.arcs.map((a) => ({
    front: strip(a.front),
    back: strip(a.back),
    width: a.width,
    opacity: a.opacity,
    hue: a.hue,
    hueSpan: a.hueSpan,
    grad: [a.grad.x1, a.grad.y1, a.grad.x2, a.grad.y2],
  })),
});

const states = [...lib.STATE_BY_ID.keys()];
const out = { states };

// Each state on its own, with the clock far from the state's start, as the engine is driven.
out.states_at = [];
for (const id of states) {
  for (const [start, since] of [[0, 0], [0, 0.3], [101.9, 1.5], [899.7, 3.1]]) {
    const e = new lib.BotEngine(100, "idle", null);
    e.cur = id;
    e.tCur = start;
    out.states_at.push({ state: id, start, now: start + since, frame: signature(e.sample(start + since)) });
  }
}

// Blends: the spring between states, looks, nested transitions, the shortest spin.
const scenarios = {
  thinking: { steps: [[5, "thinking"]], from: 4.9, to: 6.2 },
  orbit_out: { steps: [[3, "orbit"], [4, "idle"]], from: 2.9, to: 6 },
  burst: { steps: [[1, "burst"]], from: 0.9, to: 4 },
  looks: { steps: [], looks: [[2, { yaw: 20, pitch: 5, mix: 1, spin: 0, wander: 0.5 }, 0.26], [4, null, 0.32]], from: 1.9, to: 4.6 },
  nested: { steps: [[2, "error"], [2.1, "alert"], [2.2, "listen"]], from: 1.9, to: 3.4 },
  spin: { steps: [[1, "spin"], [2.6, "idle"]], from: 0.9, to: 4 },
  comet_play: { steps: [[1, "comet"], [2, "play"]], from: 0.9, to: 4.6 },
};
out.blends = [];
for (const [name, sc] of Object.entries(scenarios)) {
  const e = new lib.BotEngine(100, "idle", null);
  e.ease = lib.springEase;
  const events = [
    ...sc.steps.map(([at, id]) => ({ at, kind: "state", id })),
    ...(sc.looks || []).map(([at, look, morph]) => ({ at, kind: "look", look, morph })),
  ].sort((a, b) => a.at - b.at);
  const frames = [];
  let next = 0;
  for (let t = sc.from; t <= sc.to + 1e-9; t += 0.15) {
    while (next < events.length && events[next].at <= t) {
      const ev = events[next++];
      if (ev.kind === "state") e.setState(ev.id, ev.at);
      else e.setLook(ev.look, ev.at, ev.morph);
    }
    frames.push({ now: t, frame: signature(e.sample(t)) });
  }
  out.blends.push({
    name,
    steps: sc.steps,
    looks: (sc.looks || []).map(([at, look, morph]) => ({ at, look, morph })),
    frames,
  });
}

// Colours.
const themeIn = ["#787cfc", "#8B5CF6", "#FFFFFF", "#10B981", "#123456", "#64748B"];
out.themes = [];
for (const hex of themeIn) {
  for (const light of [false, true]) {
    const t = lib.makeTheme(hex, light);
    out.themes.push({
      hex,
      light,
      key: t.key,
      hue: t.hue,
      grey: t.grey,
      rgb: t.rgb,
      spark: t.spark,
      arcL: t.arcL,
      arcHue: [0, 95, 200, 359, 400].map((h) => t.arcHue(h)),
      arcSpan: [60, 100].map((s) => t.arcSpan(s)),
      shell: t.shell.map((l) => ({ geometry: l.linear || l.radial, stops: l.stops })),
    });
  }
}

// Blinks and the head spring.
out.blinks = lib.BLINKS.slice(0, 60);
out.blinkCount = lib.BLINKS.length;
out.blinkLid = [0, 1.4, 1.45, 1.5, 1.55, 1.6, 1.65, 3.2, 5.5, 10.2, 899.9, 900.5, 901.45].map((t) => [t, lib.blinkLid(t)]);
out.spring = [0, 0.1, 0.25, 0.5, 0.75, 0.99, 1].map((t) => [t, lib.springEase(t)]);

const spring = [];
const targets = [[0, 0], [0.4, -0.2], [0.4, -0.2], [-0.3, 0.3], [0, 0], [0, 0]];
for (let i = 0; i < 90; i++) {
  if (i === 10 || i === 50) lib.kick(i === 10 ? 1 : 0.8);
  const [x, y] = targets[Math.min(Math.floor(i / 15), targets.length - 1)];
  const dt = i % 7 === 3 ? 0.064 : 1 / 30;
  const h = lib.updateHead(dt, { headTarget: { x, y } });
  spring.push({ dt, kick: i === 10 ? 1 : i === 50 ? 0.8 : 0, target: [x, y], head: [h.dx, h.dy, h.a, h.b, h.c, h.d] });
}
out.head = spring;

const file = join(here, "../fixtures/bloub_vectors.json");
const text = JSON.stringify(out, (_, v) => (typeof v === "number" ? Number(v.toPrecision(10)) : v));
writeFileSync(file, text);
console.log("wrote", file, (text.length / 1024).toFixed(0) + " KB");
