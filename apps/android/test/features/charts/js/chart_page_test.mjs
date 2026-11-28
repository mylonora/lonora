// The app's chart page (assets/chart) in headless Chrome with a phone's viewport and touch: the
// bridge messages it sends and takes (version 1), the scene drawn with the server renderer's mapping
// (every drawing kind, indicator panes, a monthly chart), the kept viewport, the owner's drawing
// tools placed with taps (points the server would refuse are not sent; a tool sent before the
// first scene is armed with it), and its Content Security Policy. Chrome stands in for the
// Android WebView (same engine; the device itself is not run here).
//
// Run: node --test test/features/charts/js/chart_page_test.mjs   (from apps/android; CHROME picks
// the browser; skipped when no Chrome is installed, except in CI (CI=true, as GitHub Actions sets
// it), where that fails). SHOTS=<dir> also saves light/dark screenshots.
import assert from "node:assert/strict";
import { after, before, describe, test } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";

import { findChrome, launch } from "./cdp.mjs";

const page = pathToFileURL(
  fileURLToPath(new URL("../../../../assets/chart/index.html", import.meta.url)),
).href;
const chrome = findChrome();

// The Dart tests' fixture (test/features/market/market_fixtures.dart hourlyCandles): 120 hourly
// XAUUSD candles from 2026-11-25 00:00 UTC.
function hourlyCandles(n, start = 2360) {
  const out = [];
  let price = start;
  for (let i = 0; i < n; i++) {
    const wave = (((i * 37) % 11) - 5) * 0.9;
    const drift = i < n * 0.6 ? 0.55 : -0.35;
    const open = price;
    const close = price + drift + wave * 0.5;
    const r = (v) => Number(v.toFixed(2));
    out.push({
      time: new Date(Date.UTC(2026, 10, 25, i)).toISOString().replace(".000Z", "Z"),
      open: r(open),
      high: r(Math.max(open, close) + 1.2 + (i % 3)),
      low: r(Math.min(open, close) - 1.1 - (i % 4) * 0.5),
      close: r(close),
      volume: 0,
    });
    price = close;
  }
  return out;
}

const drawings = [
  { type: "horizontal_line", price: 2395, label: "Resistance 2395" },
  { type: "price", price: 2380 },
  {
    type: "trend_line",
    source: "agent",
    label: "Support",
    start: { time: "2026-11-27T14:00:00Z", price: 2384 },
    end: { time: "2026-11-29T10:00:00Z", price: 2392 },
  },
  {
    type: "ray",
    style: { color: "#d95a64", line_style: "dashed", line_width: 2 },
    start: { time: "2026-11-28T00:00:00Z", price: 2398 },
    end: { time: "2026-11-28T12:00:00Z", price: 2394 },
  },
  {
    type: "channel",
    source: "agent",
    start: { time: "2026-11-27T16:00:00Z", price: 2376 },
    end: { time: "2026-11-29T16:00:00Z", price: 2386 },
    parallel: { time: "2026-11-28T12:00:00Z", price: 2391 },
  },
  {
    type: "price_zone",
    label: "Demand",
    start: { time: "2026-11-28T06:00:00Z", price: 2372 },
    end: { time: "2026-11-29T06:00:00Z", price: 2376 },
  },
  {
    type: "fibonacci",
    style: { line_style: "dotted" },
    start: { time: "2026-11-27T20:00:00Z", price: 2370 },
    end: { time: "2026-11-29T20:00:00Z", price: 2400 },
  },
  {
    type: "arrow",
    source: "agent",
    start: { time: "2026-11-29T12:00:00Z", price: 2378 },
    end: { time: "2026-11-29T20:00:00Z", price: 2383 },
  },
  {
    type: "scenario",
    source: "agent",
    label: "Long idea",
    start: { time: "2026-11-28T18:00:00Z", price: 2380 },
    end: { time: "2026-11-30T06:00:00Z", price: 2392 },
    stop: 2374,
  },
  { type: "note", text: "Breakout?", time: "2026-11-28T08:00:00Z", price: 2396 },
  // Not this chart's: another timeframe, another market.
  { type: "horizontal_line", price: 2200, timeframes: ["4h"] },
  {
    type: "price",
    price: 1.08,
    scope: { account_id: "acct-1", symbol: "EURUSD", chart_id: "c-1" },
  },
];

function wave(n, mid, amp, from) {
  return Array.from({ length: n }, (_, i) =>
    i < from ? null : mid + amp * (((i * 5) % 17) / 17 - 0.5),
  );
}

function scene({ version = 7, revision = 4, n = 120, annotations = drawings } = {}) {
  const candles = hourlyCandles(n);
  const closes = candles.map((c) => c.close);
  let ema = null;
  return {
    chart_id: "c-1",
    revision,
    scene_version: version,
    data_revision: `d-${version}-${n}`,
    status: "ready",
    symbol: "XAUUSD",
    timeframe: "1h",
    candles,
    indicators: [
      {
        name: "ema",
        period: 20,
        series: {
          value: closes.map(
            (c, i) => (
              (ema = ema === null ? c : c * (2 / 21) + ema * (19 / 21)),
              i < 19 ? null : ema
            ),
          ),
        },
      },
      { name: "rsi", period: 14, series: { value: wave(n, 52, 30, 14) } },
      {
        name: "macd",
        period: 12,
        series: {
          macd: wave(n, 0.4, 3, 26),
          signal: wave(n, 0.2, 2, 34),
          histogram: wave(n, 0.1, 1.5, 34),
        },
      },
    ],
    annotations,
  };
}

const dark = {
  background: "#141414",
  grid: "rgba(255, 255, 255, 0.059)",
  axis: "rgba(255, 255, 255, 0.122)",
  text: "#ffffff",
  muted: "rgba(255, 255, 255, 0.6)",
  up: "#2fd39a",
  down: "#ff6369",
  crosshair: "#3a3a3c",
  onCrosshair: "#ffffff",
  accent: "#347adb",
};
const light = {
  ...dark,
  background: "#ffffff",
  grid: "rgba(0, 0, 0, 0.059)",
  axis: "rgba(0, 0, 0, 0.122)",
  text: "#1f1f1f",
  muted: "rgba(31, 31, 31, 0.62)",
  up: "#1fa971",
  down: "#e5484d",
  crosshair: "#141414",
  accent: "#2276ec",
};

const show = (value, locale = "en") => ({
  v: 1,
  type: "lonora.chart.scene",
  scene: value,
  account_id: "acct-1",
  locale,
});

const ci = process.env.CI === "true";

describe("chart page", { skip: chrome || ci ? false : "no Chrome installed" }, () => {
  let p;
  before(async () => {
    assert.ok(chrome, "no Chrome found (set CHROME): in CI this test runs, it is not skipped");
    p = await launch(chrome);
    await p.open(page);
    await p.until("window.__messages.length > 0");
  });
  after(async () => p && (await p.close()));

  async function applied(count) {
    await p.until(
      `window.__messages.filter((m) => m.type === "lonora.chart.applied").length >= ${count}`,
    );
    return (await p.messages("lonora.chart.applied")).at(count - 1);
  }

  test("says it is ready, as version 1 of the bridge", async () => {
    const [ready] = await p.messages("lonora.chart.ready");
    assert.deepEqual(ready, {
      v: 1,
      type: "lonora.chart.ready",
      renderer: "klinecharts",
      version: "10.1.1",
    });
  });

  test("draws the scene with the renderer's mapping", async () => {
    await p.send({ v: 1, type: "lonora.chart.theme", theme: dark });
    await p.send(show(scene()));
    assert.deepEqual(await applied(1), {
      v: 1,
      type: "lonora.chart.applied",
      chart_id: "c-1",
      scene_version: 7,
      data_revision: "d-7-120",
    });
    const overlays = await p.eval(
      "__chart.getOverlays().map((o) => [o.name, o.extendData.type, o.lock])",
    );
    // Every kind of this chart drawn by its template, locked; the other timeframe's and market's not.
    assert.deepEqual(
      overlays.map(([, type]) => type),
      [
        "horizontal_line",
        "price",
        "trend_line",
        "ray",
        "channel",
        "price_zone",
        "fibonacci",
        "arrow",
        "scenario",
        "note",
      ],
    );
    assert.ok(overlays.every(([name, , lock]) => /^lonora_drawing_[123]$/.test(name) && lock));
    const colours = await p.eval("__chart.getOverlays().map((o) => o.extendData.color)");
    assert.equal(colours[2], "#6289e8", "the agent's trend line");
    assert.equal(colours[0], "#d4a73c", "the owner's level");
    assert.equal(colours[3], "#d95a64", "the drawing's own colour");
    const fib = await p.eval("__chart.getOverlays()[6].extendData.levels");
    assert.deepEqual(fib[3], [0.5, "2385.00"]);
    // EMA on the candles; RSI and MACD in their own panes.
    const panes = await p.eval(
      "__chart.getIndicators().map((i) => [i.paneId === 'candle_pane', i.shortName])",
    );
    assert.deepEqual(panes, [
      [true, "EMA 20"],
      [false, "RSI 14"],
      [false, "MACD"],
    ]);
    assert.equal(await p.eval("__chart.getStyles().candle.bar.upColor"), dark.up);
    // The candle's lines only while the owner reads a candle: on a phone they would cover the pane.
    assert.equal(await p.eval("__chart.getStyles().candle.tooltip.showRule"), "follow_cross");
    assert.equal(await p.eval("__chart.getDataList().length"), 120);
    if (process.env.SHOTS) await p.screenshot(`${process.env.SHOTS}/page_dark_en.png`);
  });

  test("an older scene, another version and a bad theme are ignored", async () => {
    await p.send(show(scene({ version: 6 })));
    await p.send({ v: 2, type: "lonora.chart.scene", scene: scene({ version: 9 }), locale: "en" });
    await p.send({ v: 1, type: "lonora.chart.theme", theme: { ...light, up: "red;}" } });
    await new Promise((resolve) => setTimeout(resolve, 300));
    assert.equal((await p.messages("lonora.chart.applied")).length, 1);
    assert.equal(await p.eval("__chart.getStyles().candle.bar.upColor"), dark.up);
  });

  test("a scene it cannot draw is reported", async () => {
    await p.send(show({ ...scene(), candles: [] }));
    const [failed] = await p.messages("lonora.chart.failed");
    assert.deepEqual(failed, {
      v: 1,
      type: "lonora.chart.failed",
      chart_id: "c-1",
      code: "chart_scene_refused",
    });
  });

  test("a live update keeps the owner's zoom and place", async () => {
    await p.eval("__chart.setBarSpace(9); __chart.scrollToDataIndex(80, 0)");
    const before = await p.eval("__chart.getVisibleRange()");
    await p.send(show(scene({ version: 8, n: 121 })));
    await applied(2);
    assert.equal(await p.eval("__chart.getBarSpace().bar"), 9);
    assert.deepEqual(await p.eval("__chart.getVisibleRange()"), before);
    // Following the latest bar, an update still shows the latest bar.
    await p.eval("__chart.scrollToRealTime(0)");
    await p.send(show(scene({ version: 9, n: 122 })));
    await applied(3);
    const range = await p.eval("__chart.getVisibleRange()");
    assert.ok(range.realTo >= 122, JSON.stringify(range));
  });

  test("the owner places a trend line with two taps", async () => {
    await p.send({ v: 1, type: "lonora.chart.tool", tool: "trend_line" });
    // A scene that comes while the owner places points waits.
    await p.send(show(scene({ version: 10, n: 122 })));
    await p.tap(120, 120);
    assert.equal((await p.messages("lonora.chart.applied")).length, 3);
    await p.tap(250, 90);
    await p.until("window.__messages.some((m) => m.type === 'lonora.chart.drawn')");
    const [drawn] = await p.messages("lonora.chart.drawn");
    assert.equal(drawn.v, 1);
    assert.equal(drawn.drawing.type, "trend_line");
    const { start, end } = drawn.drawing;
    // On bar times (the hour), later on the right, prices in the candles' precision.
    for (const point of [start, end]) {
      assert.match(point.time, /^2026-1[12]-\d\dT\d\d:00:00Z$/);
      assert.equal(point.price, Number(point.price.toFixed(2)));
      assert.ok(point.price > 2300 && point.price < 2450, String(point.price));
    }
    assert.ok(Date.parse(end.time) > Date.parse(start.time));
    assert.ok(end.price > start.price, "the second tap is higher on the screen");
    // The waiting scene is drawn now, and the placed line stays, locked, until Flutter answers.
    await applied(4);
    const drafts = await p.eval(
      "__chart.getOverlays().filter((o) => o.groupId === 'lonora_draft').map((o) => o.lock)",
    );
    assert.deepEqual(drafts, [true]);
    await p.send({ v: 1, type: "lonora.chart.tool", tool: null });
    assert.equal(
      await p.eval("__chart.getOverlays().filter((o) => o.groupId === 'lonora_draft').length"),
      0,
    );
  });

  test("one tap places a level and a note; three a scenario", async () => {
    const before = (await p.messages("lonora.chart.drawn")).length;
    const pause = () => new Promise((resolve) => setTimeout(resolve, 600)); // not a double tap
    await p.send({ v: 1, type: "lonora.chart.tool", tool: "horizontal_line" });
    await p.tap(150, 150);
    await pause();
    await p.send({ v: 1, type: "lonora.chart.tool", tool: "note" });
    await p.tap(150, 150);
    await pause();
    await p.send({ v: 1, type: "lonora.chart.tool", tool: "scenario" });
    await p.tap(100, 150);
    await pause();
    await p.tap(260, 80);
    await pause();
    await p.tap(200, 178); // below the entry, still in the candles' pane
    await p.until(
      `window.__messages.filter((m) => m.type === 'lonora.chart.drawn').length >= ${before + 3}`,
    );
    const [level, note, scenario] = (await p.messages("lonora.chart.drawn"))
      .slice(before)
      .map((m) => m.drawing);
    assert.deepEqual(Object.keys(level), ["type", "price"]);
    assert.deepEqual(Object.keys(note), ["type", "time", "price"]);
    assert.equal(note.price, level.price);
    assert.deepEqual(Object.keys(scenario), ["type", "start", "end", "stop"]);
    assert.ok(scenario.stop < scenario.start.price && scenario.start.price < scenario.end.price);
    await p.send({ v: 1, type: "lonora.chart.tool", tool: null });
  });

  test("a double tap or a tap on the price axis does not end a shape", async () => {
    const before = (await p.messages("lonora.chart.drawn")).length;
    const pause = () => new Promise((resolve) => setTimeout(resolve, 600));
    const drawn = async () => (await p.messages("lonora.chart.drawn")).length - before;
    await p.send({ v: 1, type: "lonora.chart.tool", tool: "trend_line" });
    // A double tap ends the line at one point: it is not sent, and the tool is armed again.
    await p.tap(120, 140);
    await p.tap(120, 140);
    await pause();
    assert.equal(await drawn(), 0);
    // A point on the price axis has no time: not sent either.
    await p.tap(380, 100);
    await pause();
    await p.tap(200, 120);
    await pause();
    assert.equal(await drawn(), 0);
    await p.tap(120, 140);
    await pause();
    await p.tap(240, 120);
    await p.until(
      `window.__messages.filter((m) => m.type === 'lonora.chart.drawn').length > ${before}`,
    );
    assert.equal(await drawn(), 1);
    await p.send({ v: 1, type: "lonora.chart.tool", tool: null });
  });

  test("points the server would refuse are not sent: Flutter is told why, the tool armed again", async () => {
    const drawn = (await p.messages("lonora.chart.drawn")).length;
    const pause = () => new Promise((resolve) => setTimeout(resolve, 600));
    const place = async (tool, taps) => {
      await p.send({ v: 1, type: "lonora.chart.tool", tool });
      for (const [x, y] of taps) {
        await p.tap(x, y);
        await pause();
      }
    };
    await place("trend_line", [
      [150, 140],
      [150, 100],
    ]); // one candle
    await place("price_zone", [
      [120, 120],
      [240, 120],
    ]); // one price
    await place("channel", [
      [100, 150],
      [250, 100],
      [250, 100],
    ]); // the parallel on the line
    await place("scenario", [
      [220, 150],
      [120, 80],
      [180, 178],
    ]); // the target before the entry
    await p.until(
      "window.__messages.filter((m) => m.type === 'lonora.chart.unplaced').length >= 4",
    );
    assert.deepEqual(
      (await p.messages("lonora.chart.unplaced")).map(({ v, tool, code }) => [v, tool, code]),
      [
        [1, "trend_line", "same_time"],
        [1, "price_zone", "same_price"],
        [1, "channel", "on_line"],
        [1, "scenario", "scenario_order"],
      ],
    );
    assert.equal((await p.messages("lonora.chart.drawn")).length, drawn);
    // Armed again, with no point placed.
    const drafts = await p.eval(
      "__chart.getOverlays().filter((o) => o.groupId === 'lonora_draft').map((o) => [o.extendData.type, o.points.length])",
    );
    assert.deepEqual(drafts, [["scenario", 0]]);
    await p.send({ v: 1, type: "lonora.chart.tool", tool: null });
  });

  test("an unknown tool places nothing", async () => {
    await p.send({ v: 1, type: "lonora.chart.tool", tool: "brush" });
    assert.equal(
      await p.eval("__chart.getOverlays().filter((o) => o.groupId === 'lonora_draft').length"),
      0,
    );
  });

  test("Arabic: the page reads right to left, the chart stays left to right", async () => {
    await p.send({ v: 1, type: "lonora.chart.theme", theme: light });
    await p.send(show(scene({ version: 11, n: 122 }), "ar"));
    await applied(5);
    assert.equal(await p.eval("document.documentElement.dir"), "rtl");
    assert.equal(await p.eval("document.querySelector('.chart-renderer').dir"), "ltr");
    assert.equal(await p.eval("__chart.getLocale()"), "ar");
    if (process.env.SHOTS) await p.screenshot(`${process.env.SHOTS}/page_light_ar.png`);
  });

  test("a reloaded page arms a tool that came before its first scene", async () => {
    await p.open(page);
    await p.until("window.__messages.length > 0");
    // Flutter sends the theme, the armed tool, then the scene (kline_chart.dart _flush).
    await p.send({ v: 1, type: "lonora.chart.theme", theme: dark });
    await p.send({ v: 1, type: "lonora.chart.tool", tool: "trend_line" });
    await p.send(show(scene({ version: 12, n: 122 })));
    await applied(1);
    await p.tap(120, 140);
    await new Promise((resolve) => setTimeout(resolve, 600));
    await p.tap(240, 110);
    await p.until("window.__messages.some((m) => m.type === 'lonora.chart.drawn')");
    const [drawn] = await p.messages("lonora.chart.drawn");
    assert.equal(drawn.drawing.type, "trend_line");
    await p.send({ v: 1, type: "lonora.chart.tool", tool: null });
  });

  test("a monthly chart, in the server's spelling 1mn, is drawn", async () => {
    const candles = hourlyCandles(60).map((candle, i) => ({
      ...candle,
      time: new Date(Date.UTC(2021, i, 1)).toISOString().replace(".000Z", "Z"),
    }));
    await p.send(
      show({
        ...scene({ version: 1, n: 60, annotations: [] }),
        chart_id: "c-mn",
        timeframe: "1mn",
        candles,
      }),
    );
    assert.equal((await applied(2)).chart_id, "c-mn");
    assert.deepEqual(await p.eval("__chart.getPeriod()"), { type: "month", span: 1 });
    assert.deepEqual(await p.messages("lonora.chart.failed"), []);
  });

  test("nothing outside the page loads: the policy refuses it", async () => {
    const outcome = await p.eval(
      "fetch('https://example.com/').then(() => 'loaded', () => 'refused')",
    );
    assert.equal(outcome, "refused");
    await p.eval(
      "new Promise((resolve) => { const s = document.createElement('script'); s.src = 'https://example.com/x.js'; s.onerror = resolve; document.body.append(s); })",
    );
    const violations = await p.eval("window.__violations");
    assert.ok(
      violations.includes("connect-src") && violations.includes("script-src-elem"),
      String(violations),
    );
  });
});
