// Lonora's chart page in the Android app (KLineChart 10.1.1, Apache-2.0). The app loads it from
// its own assets into a locked WebView (lib/features/charts/kline_chart.dart): no network, a
// strict CSP, no navigation. It draws a chart scene as the server's renderer draws it for the
// agent's captures: the part between the two «verbatim» markers is copied unchanged from
// apps/chart-renderer/chart-runtime/renderer.js (test/features/charts/chart_page_test.dart
// compares them), so the candles, the server's indicator values and every saved drawing map the
// same way. Nothing is computed here. Around that part: the app's light and dark colours, a
// viewport kept across live updates, the owner's drawing tools and the bridge.
//
// Bridge, version 1 (lib/features/charts/chart_bridge.dart). Every message is JSON with `v: 1`;
// one of another version is ignored.
//   Flutter → page, `window.lonoraChart.receive(text)`:
//     {type: "lonora.chart.theme", theme: {background, grid, axis, text, muted, up, down,
//       crosshair, onCrosshair, accent}}   CSS colours (#rrggbb or rgba(r, g, b, a))
//     {type: "lonora.chart.scene", scene, account_id, locale}   the server's scene, as captured
//     {type: "lonora.chart.tool", tool}    a drawing type to place with taps, or null: none
//   Page → Flutter, `LonoraChartHost.postMessage(text)`:
//     {type: "lonora.chart.ready", renderer: "klinecharts", version}
//     {type: "lonora.chart.applied", chart_id, scene_version, data_revision}
//     {type: "lonora.chart.failed", chart_id, code}
//     {type: "lonora.chart.drawn", drawing: {type, ...geometry}}   price; time and price; or
//       start, end and a channel's parallel or a scenario's stop
//     {type: "lonora.chart.unplaced", tool, code}   points the server would refuse, not sent; the
//       tool is armed again. code: same_time, same_price, on_line or scenario_order
// A drawing the owner placed stays on the chart, locked, until the next `tool` message: Flutter
// saves it and then sends the scene that holds it. A tool sent before the first scene is armed
// once that scene is drawn.
(() => {
  "use strict";

  const kc = window.klinecharts;
  const surface = document.querySelector(".chart-renderer");

  // ---- verbatim: apps/chart-renderer/chart-runtime/renderer.js ----

  const AGENT = "#6289e8";
  const OWNER = "#d4a73c";
  const STOP = "#d95a64";
  const TEXT = "#e8ecf4";
  const SERIES = ["#6289e8", "#d4a73c", "#b48adb"];
  // Indicators drawn in their own pane; the others share the candles' pane.
  const OWN_PANE = new Set(["rsi", "macd", "atr"]);
  const UNITS = { m: "minute", h: "hour", d: "day", w: "week", M: "month" };
  const UNIT_MS = { minute: 6e4, hour: 36e5, day: 864e5, week: 6048e5, month: 2592e6 };

  // Lonora's fifteen languages; any other reads English.
  const LANGUAGES = ["ar", "en", "de", "es", "fr", "he", "it", "ja", "ko", "nl", "pl", "pt-BR", "ru", "tr", "zh-Hans"];

  function localeOf(value) {
    return LANGUAGES.includes(value) ? value : "en";
  }

  function applyLocale(locale) {
    document.documentElement.lang = locale;
    document.documentElement.dir = locale === "ar" || locale === "he" ? "rtl" : "ltr";
  }

  // The chart library carries English (en-US) and Simplified Chinese (zh-CN); the rest are here.
  function chartLocale(locale) {
    return locale === "en" ? "en-US" : locale === "zh-Hans" ? "zh-CN" : locale;
  }

  const TOOLTIP_WORDS = {
    ar: ["الوقت ", "الافتتاح ", "الأعلى ", "الأدنى ", "الإغلاق ", "الحجم ", "القيمة ", "التغير ", "ث", "د", "س", "ي", "أ", "ش", "سنة"],
    de: ["Zeit: ", "Eröffnung: ", "Hoch: ", "Tief: ", "Schluss: ", "Volumen: ", "Umsatz: ", "Änderung: ", "s", "", "h", "T", "W", "M", "J"],
    es: ["Hora: ", "Apertura: ", "Máximo: ", "Mínimo: ", "Cierre: ", "Volumen: ", "Importe: ", "Cambio: ", "s", "", "h", "d", "sem", "mes", "año"],
    fr: ["Heure : ", "Ouverture : ", "Haut : ", "Bas : ", "Clôture : ", "Volume : ", "Montant : ", "Variation : ", "s", "", "h", "j", "sem", "mois", "an"],
    he: ["זמן: ", "פתיחה: ", "גבוה: ", "נמוך: ", "סגירה: ", "נפח: ", "מחזור: ", "שינוי: ", "שנ׳", "", "שע׳", "י׳", "שב׳", "ח׳", "שנה"],
    it: ["Ora: ", "Apertura: ", "Massimo: ", "Minimo: ", "Chiusura: ", "Volume: ", "Controvalore: ", "Variazione: ", "s", "", "h", "g", "sett", "mese", "anno"],
    ja: ["時間：", "始値：", "高値：", "安値：", "終値：", "出来高：", "売買代金：", "変化：", "秒", "", "時間", "日", "週", "月", "年"],
    ko: ["시간: ", "시가: ", "고가: ", "저가: ", "종가: ", "거래량: ", "거래대금: ", "변동: ", "초", "", "시간", "일", "주", "월", "년"],
    nl: ["Tijd: ", "Open: ", "Hoog: ", "Laag: ", "Slot: ", "Volume: ", "Omzet: ", "Verandering: ", "s", "", "u", "d", "w", "mnd", "jr"],
    pl: ["Czas: ", "Otwarcie: ", "Maks.: ", "Min.: ", "Zamknięcie: ", "Wolumen: ", "Obrót: ", "Zmiana: ", "s", "", "godz.", "d", "tydz.", "mies.", "rok"],
    "pt-BR": ["Hora: ", "Abertura: ", "Máxima: ", "Mínima: ", "Fechamento: ", "Volume: ", "Giro: ", "Variação: ", "s", "", "h", "d", "sem", "mês", "ano"],
    ru: ["Время: ", "Открытие: ", "Максимум: ", "Минимум: ", "Закрытие: ", "Объём: ", "Оборот: ", "Изменение: ", "с", "", "ч", "д", "нед", "мес", "г"],
    tr: ["Zaman: ", "Açılış: ", "Yüksek: ", "Düşük: ", "Kapanış: ", "Hacim: ", "İşlem tutarı: ", "Değişim: ", "sn", "", "sa", "g", "hf", "ay", "yıl"],
  };
  const TOOLTIP_KEYS = ["time", "open", "high", "low", "close", "volume", "turnover", "change", "second", "minute", "hour", "day", "week", "month", "year"];
  Object.entries(TOOLTIP_WORDS).forEach(([name, words]) =>
    kc.registerLocale(name, Object.fromEntries(TOOLTIP_KEYS.map((key, i) => [key, words[i]])))
  );

  // ---- The scene: the same bounds the server enforces (visual.py) ----

  function finite(value) {
    return value !== null && value !== "" && Number.isFinite(Number(value));
  }

  function acceptable(scene) {
    if (
      !scene ||
      typeof scene.chart_id !== "string" ||
      typeof scene.symbol !== "string" ||
      typeof scene.timeframe !== "string" ||
      !Number.isInteger(scene.scene_version) ||
      !Number.isInteger(scene.revision) ||
      scene.scene_version < 0 ||
      scene.revision < 0 ||
      !Array.isArray(scene.candles) ||
      scene.candles.length === 0 ||
      scene.candles.length > 10000 ||
      !Array.isArray(scene.annotations) ||
      scene.annotations.length > 500 ||
      !Array.isArray(scene.indicators) ||
      scene.indicators.length > 32 ||
      !period(scene.timeframe)
    )
      return false;
    if (
      scene.candles.some(
        (candle) =>
          !candle ||
          !Number.isFinite(Date.parse(candle.time)) ||
          ![candle.open, candle.high, candle.low, candle.close].every(finite),
      )
    )
      return false;
    return scene.indicators.every(
      (indicator) =>
        indicator &&
        typeof indicator.name === "string" &&
        indicator.series &&
        typeof indicator.series === "object" &&
        Object.values(indicator.series).every(
          (values) =>
            Array.isArray(values) &&
            values.length <= 10000 &&
            values.every((value) => value === null || Number.isFinite(value)),
        ),
    );
  }

  // The server's timeframes end in m, h, d, w or mn (month: chart_controller.py TIMEFRAMES).
  function period(timeframe) {
    const match = /^(\d{1,3})(mn|[mhdwM])$/.exec(timeframe);
    return match
      ? { type: UNITS[match[2] === "mn" ? "M" : match[2]], span: Number(match[1]) }
      : null;
  }

  function decimals(value) {
    const text = String(value);
    const dot = text.indexOf(".");
    return dot < 0 || /e/i.test(text) ? 0 : text.length - dot - 1;
  }

  function precisionOf(candles) {
    let best = 0;
    for (const candle of candles.slice(-500))
      for (const key of ["open", "high", "low", "close"])
        best = Math.max(best, decimals(candle[key]));
    return Math.min(best, 8);
  }

  // ---- Time to bar position: drawings may start before the data or end in the future ----

  function positions(times, step) {
    return (iso) => {
      const time = Date.parse(iso);
      const last = times.length - 1;
      if (time <= times[0]) return (time - times[0]) / step;
      if (time >= times[last]) return last + (time - times[last]) / step;
      let low = 0;
      let high = last;
      while (high - low > 1) {
        const middle = (low + high) >> 1;
        if (times[middle] <= time) low = middle;
        else high = middle;
      }
      return low + (time - times[low]) / (times[high] - times[low]);
    };
  }

  // ---- Drawings: one overlay template per point count, all drawn by figures() ----

  function lineStyle(color, drawing) {
    const style = drawing.style || {};
    const kind = style.line_style || "solid";
    return {
      style: kind === "solid" ? "solid" : "dashed",
      dashedValue: kind === "dotted" ? [1, 3] : [6, 4],
      size: style.line_width || 1,
      color,
    };
  }

  function textStyle(color) {
    return {
      style: "fill",
      color: TEXT,
      size: 12,
      family: "DejaVu Sans, sans-serif",
      weight: "normal",
      paddingLeft: 4,
      paddingRight: 4,
      paddingTop: 2,
      paddingBottom: 2,
      borderRadius: 2,
      borderSize: 0,
      backgroundColor: `${color}cc`,
    };
  }

  function line(from, to, styles) {
    return { type: "line", attrs: { coordinates: [from, to] }, styles };
  }

  // A label near the right edge is drawn to the left of its point, so it is not cut off.
  function label(text, at, color, align = "left", bounding = null) {
    if (!text) return null;
    const right = bounding && at.x > bounding.width - 90;
    return {
      type: "text",
      attrs: { x: at.x, y: at.y, text, align: right ? "right" : align, baseline: "bottom" },
      styles: textStyle(color),
    };
  }

  function arrowHead(from, to, color) {
    const angle = Math.atan2(to.y - from.y, to.x - from.x);
    const size = 9;
    const side = (turn) => ({
      x: to.x - size * Math.cos(angle + turn),
      y: to.y - size * Math.sin(angle + turn),
    });
    return {
      type: "polygon",
      attrs: { coordinates: [to, side(0.45), side(-0.45)] },
      styles: { style: "fill", color },
    };
  }

  function figures({ overlay, coordinates: c, bounding }) {
    const drawing = overlay.extendData;
    const color = drawing.color;
    const stroke = lineStyle(color, drawing);
    const text = drawing.text;
    const out = [];
    switch (drawing.type) {
      case "price":
      case "horizontal_line":
        out.push(line({ x: 0, y: c[0].y }, { x: bounding.width, y: c[0].y }, stroke));
        out.push(label(text, { x: 4, y: c[0].y - 2 }, color));
        break;
      case "note":
        out.push(label(text, { x: c[0].x, y: c[0].y - 4 }, color, "center"));
        break;
      case "trend_line":
        out.push(line(c[0], c[1], stroke), label(text, c[1], color, "left", bounding));
        break;
      case "arrow":
        out.push(line(c[0], c[1], stroke), arrowHead(c[0], c[1], color), label(text, c[1], color, "left", bounding));
        break;
      case "ray": {
        const edge = c[1].x >= c[0].x ? bounding.width : 0;
        const slope = c[1].x === c[0].x ? 0 : (c[1].y - c[0].y) / (c[1].x - c[0].x);
        out.push(line(c[0], { x: edge, y: c[0].y + slope * (edge - c[0].x) }, stroke));
        out.push(label(text, c[1], color, "left", bounding));
        break;
      }
      case "price_zone":
        out.push({
          type: "rect",
          attrs: {
            x: Math.min(c[0].x, c[1].x),
            y: Math.min(c[0].y, c[1].y),
            width: Math.abs(c[1].x - c[0].x),
            height: Math.abs(c[1].y - c[0].y),
          },
          styles: {
            style: "stroke_fill",
            color: `${color}26`,
            borderColor: color,
            borderSize: stroke.size,
            borderStyle: stroke.style,
            borderDashedValue: stroke.dashedValue,
          },
        });
        out.push(label(text, { x: Math.min(c[0].x, c[1].x) + 2, y: Math.min(c[0].y, c[1].y) - 2 }, color));
        break;
      case "channel": {
        const slope = (c[1].y - c[0].y) / (c[1].x - c[0].x || 1);
        const shift = c[2].y - (c[0].y + slope * (c[2].x - c[0].x));
        const a = { x: c[0].x, y: c[0].y + shift };
        const b = { x: c[1].x, y: c[1].y + shift };
        out.push({
          type: "polygon",
          attrs: { coordinates: [c[0], c[1], b, a] },
          styles: { style: "fill", color: `${color}1f` },
        });
        out.push(line(c[0], c[1], stroke), line(a, b, stroke), label(text, c[1], color, "left", bounding));
        break;
      }
      case "fibonacci": {
        const left = Math.min(c[0].x, c[1].x);
        const right = Math.max(c[0].x, c[1].x);
        for (const [level, price] of drawing.levels) {
          const y = c[0].y + (c[1].y - c[0].y) * level;
          out.push(line({ x: left, y }, { x: right, y }, stroke));
          out.push(label(`${level} (${price})`, { x: left + 2, y: y - 2 }, color));
        }
        out.push(label(text, { x: right, y: c[1].y - 16 }, color, "right"));
        break;
      }
      case "scenario":
        out.push(line(c[0], c[1], stroke), arrowHead(c[0], c[1], color));
        out.push(line({ x: c[0].x, y: c[2].y }, { x: c[1].x, y: c[2].y }, { ...stroke, color: STOP }));
        out.push(label(text, c[1], color, "left", bounding));
        break;
    }
    return out.filter(Boolean);
  }

  for (const count of [1, 2, 3])
    kc.registerOverlay({
      name: `lonora_drawing_${count}`,
      totalStep: count + 1,
      lock: true,
      needDefaultPointFigure: false,
      needDefaultXAxisFigure: false,
      needDefaultYAxisFigure: false,
      createPointFigures: figures,
    });

  function visible(drawing, scene, accountId) {
    const scope = drawing.scope || {};
    return (
      (!scope.chart_id || scope.chart_id === scene.chart_id) &&
      (!scope.symbol || scope.symbol === scene.symbol) &&
      (!scope.account_id || scope.account_id === accountId) &&
      (!Array.isArray(drawing.timeframes) || drawing.timeframes.includes(scene.timeframe))
    );
  }

  function formatted(price, precision) {
    return Number(price).toFixed(precision);
  }

  // The overlay for one saved drawing, or null for a shape this renderer does not know.
  function overlayFor(drawing, at, scene, precision) {
    const color =
      (drawing.style && drawing.style.color) || (drawing.source === "agent" ? AGENT : OWNER);
    const text = String(drawing.label ?? drawing.text ?? "");
    const last = scene.candles[scene.candles.length - 1];
    const point = (value) => ({ dataIndex: at(value.time), value: Number(value.price) });
    const data = { type: drawing.type, style: drawing.style, color, text };
    let points;
    switch (drawing.type) {
      case "price":
      case "horizontal_line":
        points = [{ dataIndex: at(last.time), value: Number(drawing.price) }];
        data.text = text || formatted(drawing.price, precision);
        break;
      case "note":
        points = [
          {
            dataIndex: at(drawing.time || last.time),
            value: Number(drawing.price ?? last.close),
          },
        ];
        break;
      case "trend_line":
      case "arrow":
      case "ray":
      case "price_zone":
        points = [point(drawing.start), point(drawing.end)];
        break;
      case "channel":
        points = [point(drawing.start), point(drawing.end), point(drawing.parallel)];
        break;
      case "fibonacci": {
        const from = Number(drawing.start.price);
        const to = Number(drawing.end.price);
        points = [point(drawing.start), point(drawing.end)];
        data.levels = (drawing.levels || [0, 0.236, 0.382, 0.5, 0.618, 1]).map((level) => [
          Number(level),
          formatted(from + (to - from) * Number(level), precision),
        ]);
        break;
      }
      case "scenario":
        points = [
          point(drawing.start),
          point(drawing.end),
          { dataIndex: at(drawing.start.time), value: Number(drawing.stop) },
        ];
        break;
      default:
        return null;
    }
    if (points.some((p) => !Number.isFinite(p.dataIndex) || !Number.isFinite(p.value))) return null;
    return { name: `lonora_drawing_${points.length}`, lock: true, points, extendData: data };
  }

  // ---- Indicators: the server's values, shown as they are ----

  function indicatorFor(indicator, index, precision) {
    const kind = indicator.name.toLowerCase();
    const keys = Object.keys(indicator.series);
    const name = `LONORA_${index}`;
    kc.registerIndicator({
      name,
      shortName: kind === "macd" ? "MACD" : `${indicator.name.toUpperCase()} ${indicator.period}`,
      precision: kind === "rsi" ? 2 : precision,
      figures: keys.map((key) => ({
        key,
        title: keys.length > 1 ? `${key}: ` : "",
        type: kind === "macd" && key === "histogram" ? "bar" : "line",
        baseValue: kind === "macd" && key === "histogram" ? 0 : undefined,
      })),
      calc: (dataList) =>
        dataList.map((_, i) => {
          const row = {};
          for (const key of keys) {
            const value = indicator.series[key][i];
            if (value !== null && value !== undefined) row[key] = value;
          }
          return row;
        }),
    });
    const lines = keys
      .filter((key) => !(kind === "macd" && key === "histogram"))
      .map((_, i) => ({ color: SERIES[i % SERIES.length], size: 1 }));
    return {
      create: { name, styles: { lines } },
      stacked: !OWN_PANE.has(kind),
    };
  }

  function frames(count) {
    return new Promise((resolve) => {
      const next = (left) => (left ? requestAnimationFrame(() => next(left - 1)) : resolve());
      next(count);
    });
  }

  // ---- end verbatim ----

  // ---- The app: its colours, a kept viewport, the owner's drawing tools and the bridge ----

  const BRIDGE = 1;
  const DRAFT = "lonora_draft";
  // The points each drawing type takes (overlayFor's shapes); the owner places them with taps.
  const POINTS = {
    price: 1,
    horizontal_line: 1,
    note: 1,
    trend_line: 2,
    arrow: 2,
    ray: 2,
    price_zone: 2,
    fibonacci: 2,
    channel: 3,
    scenario: 3,
  };
  const COLOUR = /^(#[0-9a-fA-F]{6}|rgba\(\d{1,3}, \d{1,3}, \d{1,3}, (0|1|0\.\d{1,3})\))$/;
  const THEME = [
    "background",
    "grid",
    "axis",
    "text",
    "muted",
    "up",
    "down",
    "crosshair",
    "onCrosshair",
    "accent",
  ];
  // A touch-size candle: a phone shows fewer of the last 160 bars than a capture, pinch shows more.
  const MIN_BAR_SPACE = 4;

  function post(message) {
    if (window.LonoraChartHost)
      window.LonoraChartHost.postMessage(JSON.stringify({ v: BRIDGE, ...message }));
  }

  function zone() {
    try {
      return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
    } catch (_) {
      return "UTC";
    }
  }

  // The chart: in the device's time zone (the app shows local times), with the crosshair the
  // owner reads candles with; its colours come with the theme.
  const chart = kc.init(surface, {
    timezone: zone(),
    locale: "en-US",
    styles: { crosshair: { show: true } },
  });

  function stylesFor(t) {
    const marks = { upColor: t.up, downColor: t.down, noChangeColor: t.muted };
    const axis = {
      axisLine: { color: t.axis },
      tickLine: { color: t.axis },
      tickText: { color: t.muted },
    };
    const cross = {
      line: { color: t.muted },
      text: { color: t.onCrosshair, backgroundColor: t.crosshair, borderColor: t.crosshair },
    };
    return {
      grid: { horizontal: { color: t.grid }, vertical: { color: t.grid } },
      candle: {
        bar: {
          ...marks,
          upBorderColor: t.up,
          downBorderColor: t.down,
          noChangeBorderColor: t.muted,
          upWickColor: t.up,
          downWickColor: t.down,
          noChangeWickColor: t.muted,
        },
        priceMark: { high: { color: t.muted }, low: { color: t.muted }, last: marks },
        // On a phone the candle's lines would cover the top of its pane: shown while reading one.
        tooltip: {
          showRule: "follow_cross",
          showType: "standard",
          title: { color: t.text },
          legend: { color: t.muted },
        },
      },
      indicator: {
        ohlc: marks,
        bars: [
          {
            style: "fill",
            borderStyle: "solid",
            borderSize: 1,
            borderDashedValue: [2, 2],
            ...marks,
          },
        ],
        tooltip: { showRule: "always", title: { color: t.muted }, legend: { color: t.muted } },
      },
      xAxis: axis,
      yAxis: axis,
      separator: { color: t.axis },
      crosshair: { show: true, horizontal: cross, vertical: cross },
      overlay: {
        point: {
          color: t.accent,
          borderColor: t.accent,
          activeColor: t.accent,
          activeBorderColor: t.accent,
        },
      },
    };
  }

  function setTheme(theme) {
    if (!theme || typeof theme !== "object" || !THEME.every((key) => COLOUR.test(theme[key])))
      return;
    document.documentElement.style.setProperty("--chart-background", theme.background);
    chart.setStyles(stylesFor(theme));
  }

  // ---- The scene, drawn as the server's renderer draws it ----

  let accepted = null;
  let applying = 0;
  let view = null; // the scene on screen: its chart, timeframe, bar times, bar step, precision
  let waiting = null; // a scene that came while the owner was placing a drawing
  let drafting = false;
  let held = null; // the owner's placed drawing, until Flutter has saved it
  let pending = null; // a tool that came before the first scene was drawn, armed once it is

  // Where the owner is in the bars: following the latest, or the right-most bar they scrolled to.
  function viewport() {
    const list = chart.getDataList();
    const range = chart.getVisibleRange();
    const right = list[Math.max(0, Math.min(list.length - 1, range.realTo - 2))];
    return {
      space: chart.getBarSpace().bar,
      following: range.realTo >= list.length,
      right: right ? right.timestamp : null,
    };
  }

  function heldOverlay(at) {
    return {
      ...held,
      points: held.points.map((p) => ({
        dataIndex: at(new Date(p.timestamp).toISOString()),
        value: p.value,
      })),
    };
  }

  async function apply(scene, accountId, locale) {
    const attempt = ++applying;
    applyLocale(locale);
    surface.hidden = false;
    chart.resize();
    chart.setLocale(chartLocale(locale));
    const kept =
      view && view.chart_id === scene.chart_id && view.timeframe === scene.timeframe
        ? viewport()
        : null;
    chart.removeOverlay();
    chart.removeIndicator();

    const bars = scene.candles.map((candle) => ({
      timestamp: Date.parse(candle.time),
      open: Number(candle.open),
      high: Number(candle.high),
      low: Number(candle.low),
      close: Number(candle.close),
      volume: Number(candle.volume || 0),
    }));
    const precision = precisionOf(scene.candles);
    const frame = period(scene.timeframe);
    const step = frame.span * UNIT_MS[frame.type];
    const times = bars.map((bar) => bar.timestamp);
    const at = positions(times, step);

    let loaded;
    const ready = new Promise((resolve) => {
      loaded = resolve;
    });
    chart.setSymbol({ ticker: scene.symbol, pricePrecision: precision, volumePrecision: 0 });
    chart.setPeriod(frame);
    chart.setDataLoader({
      getBars: ({ type, callback }) => {
        callback(type === "init" ? bars : [], false);
        if (type === "init") loaded();
      },
    });
    await ready;
    for (let i = 0; i < 60 && chart.getDataList().length !== bars.length; i++) await frames(1);
    if (attempt !== applying) return;
    view = { chart_id: scene.chart_id, timeframe: scene.timeframe, times, step, precision };

    scene.indicators.forEach((indicator, index) => {
      const made = indicatorFor(indicator, index, precision);
      if (made.stacked) chart.createIndicator({ ...made.create, paneId: "candle_pane" }, true);
      else chart.createIndicator(made.create);
    });

    const drawings = scene.annotations
      .filter((drawing) => drawing && visible(drawing, scene, accountId))
      .map((drawing) => overlayFor(drawing, at, scene, precision))
      .filter(Boolean);

    if (kept) {
      // A live update keeps the owner's zoom and, unless they follow the latest bar, their place.
      chart.setBarSpace(kept.space);
      if (!kept.following && kept.right !== null) chart.scrollToTimestamp(kept.right, 0);
    } else {
      // Show the latest bars across the width, with room on the right for drawings that run
      // past the last bar (a scenario's target, a ray).
      const width = surface.clientWidth || 1280;
      const shown = Math.min(bars.length, 160);
      const space = Math.max(MIN_BAR_SPACE, Math.min(20, (width * 0.85) / shown));
      const furthest = Math.max(
        bars.length - 1,
        ...drawings.flatMap((drawing) => drawing.points.map((p) => p.dataIndex)),
      );
      chart.setBarSpace(space);
      chart.setOffsetRightDistance(
        Math.max(40, Math.min(width * 0.35, (furthest - (bars.length - 1) + 3) * space)),
      );
      chart.scrollToRealTime();
    }
    if (drawings.length) chart.createOverlay(drawings);
    if (held) chart.createOverlay(heldOverlay(at));
    if (pending) setTool(pending);

    await frames(3);
    if (attempt !== applying) return;
    post({
      type: "lonora.chart.applied",
      chart_id: scene.chart_id,
      scene_version: scene.scene_version,
      data_revision: scene.data_revision,
    });
  }

  function showScene(value) {
    const scene = value.scene;
    if (!acceptable(scene)) {
      post({
        type: "lonora.chart.failed",
        chart_id: scene && typeof scene.chart_id === "string" ? scene.chart_id : null,
        code: "chart_scene_refused",
      });
      return;
    }
    // An older scene of the same chart never replaces a newer one; the same one is drawn again
    // (new colours or language, the owner's saved drawings).
    if (
      accepted &&
      accepted.chart_id === scene.chart_id &&
      (accepted.scene_version > scene.scene_version || accepted.revision > scene.revision)
    )
      return;
    if (drafting) {
      waiting = value;
      return;
    }
    accepted = scene;
    const accountId = typeof value.account_id === "string" ? value.account_id : undefined;
    apply(scene, accountId, localeOf(value.locale)).catch(() =>
      post({ type: "lonora.chart.failed", chart_id: scene.chart_id, code: "chart_render_failed" }),
    );
  }

  // ---- The owner's drawing tools: placed with taps, drawn by figures() as they will be saved ----

  function draftFigures(args) {
    const { overlay, coordinates } = args;
    const drawing = overlay.extendData;
    const need = POINTS[drawing.type];
    if (coordinates.length < need)
      return coordinates.length > 1
        ? [line(coordinates[0], coordinates[1], lineStyle(drawing.color, drawing))]
        : [];
    const data = { ...drawing };
    const values = overlay.points.map((p) => p.value);
    if (drawing.type === "price" || drawing.type === "horizontal_line")
      data.text = formatted(values[0], view.precision);
    if (drawing.type === "fibonacci")
      data.levels = [0, 0.236, 0.382, 0.5, 0.618, 1].map((level) => [
        level,
        formatted(values[0] + (values[1] - values[0]) * level, view.precision),
      ]);
    return figures({ ...args, overlay: { ...overlay, extendData: data } });
  }

  for (const count of [1, 2, 3])
    kc.registerOverlay({
      name: `${DRAFT}_${count}`,
      totalStep: count + 1,
      needDefaultPointFigure: true,
      needDefaultXAxisFigure: false,
      needDefaultYAxisFigure: false,
      createPointFigures: draftFigures,
    });

  // A placed point in time: its bar's time, or past either end of the bars by whole bars.
  function timeAt(point) {
    let time = point.timestamp;
    if (!Number.isFinite(time)) {
      const { times, step } = view;
      const index = Math.round(point.dataIndex);
      const last = times.length - 1;
      time =
        index < 0
          ? times[0] + index * step
          : index > last
            ? times[last] + (index - last) * step
            : times[index];
    }
    return new Date(time).toISOString().replace(".000Z", "Z");
  }

  function geometry(type, points) {
    const price = (p) => Number(Number(p.value).toFixed(view.precision));
    const at = (p) => ({ time: timeAt(p), price: price(p) });
    switch (type) {
      case "price":
      case "horizontal_line":
        return { price: price(points[0]) };
      case "note":
        return at(points[0]);
      case "channel":
        return { start: at(points[0]), end: at(points[1]), parallel: at(points[2]) };
      case "scenario":
        return { start: at(points[0]), end: at(points[1]), stop: price(points[2]) };
      default:
        return { start: at(points[0]), end: at(points[1]) };
    }
  }

  // Whether a placed point is in time: on a bar, or past either end of the bars. A tap on the price
  // axis gives a price alone, which only a level and a scenario's stop need.
  function timed(point) {
    return Number.isFinite(point.timestamp) || Number.isFinite(point.dataIndex);
  }

  function complete(type, points) {
    if (
      points.length < POINTS[type] ||
      !points.every((p) => Number.isFinite(p.value) && p.value > 0)
    )
      return false;
    if (type === "price" || type === "horizontal_line") return true;
    return (type === "scenario" ? points.slice(0, 2) : points).every(timed);
  }

  // Why the server would refuse [drawing]'s points (lonora_core chart_annotations
  // `validate_annotations`), or null: two points at one time, a zone or Fibonacci without height,
  // a channel's parallel on its line, a scenario's stop not across the entry from its later target.
  function refusal(drawing) {
    const { type, start, end } = drawing;
    if (!start) return null;
    const from = Date.parse(start.time);
    const to = Date.parse(end.time);
    if (type === "scenario") {
      const across =
        (drawing.stop < start.price && start.price < end.price) ||
        (end.price < start.price && start.price < drawing.stop);
      return across && to > from ? null : "scenario_order";
    }
    if (from === to) return "same_time";
    if ((type === "price_zone" || type === "fibonacci") && start.price === end.price)
      return "same_price";
    if (type === "channel") {
      const { parallel } = drawing;
      const line =
        start.price +
        ((end.price - start.price) * (Date.parse(parallel.time) - from)) / (to - from);
      if (Number(line.toFixed(view.precision)) === parallel.price) return "on_line";
    }
    return null;
  }

  function placed(overlay) {
    const { type } = overlay.extendData;
    // A double tap ends a shape early and a tap on an axis misses its time: placed again.
    if (!complete(type, overlay.points)) {
      setTimeout(() => setTool(type));
      return;
    }
    const drawing = { type, ...geometry(type, overlay.points) };
    // A shape the server would refuse is placed again, and Flutter says why.
    const problem = refusal(drawing);
    if (problem) {
      post({ type: "lonora.chart.unplaced", tool: type, code: problem });
      setTimeout(() => setTool(type));
      return;
    }
    drafting = false;
    const last = view.times[view.times.length - 1];
    const points = overlay.points.map((p) => ({
      timestamp: timed(p) ? Date.parse(timeAt(p)) : last,
      value: p.value,
    }));
    held = {
      name: overlay.name,
      groupId: DRAFT,
      lock: true,
      extendData: overlay.extendData,
      points,
    };
    chart.overrideOverlay({ id: overlay.id, lock: true });
    post({ type: "lonora.chart.drawn", drawing });
    const next = waiting;
    waiting = null;
    if (next) showScene(next);
  }

  function setTool(tool) {
    chart.removeOverlay({ groupId: DRAFT });
    held = null;
    drafting = false;
    const known = typeof tool === "string" && Object.hasOwn(POINTS, tool);
    pending = known && !view ? tool : null;
    if (known && view) {
      drafting = true;
      chart.createOverlay({
        name: `${DRAFT}_${POINTS[tool]}`,
        groupId: DRAFT,
        extendData: { type: tool, style: {}, color: OWNER, text: "" },
        onDrawEnd: ({ overlay }) => placed(overlay),
      });
    }
    const next = waiting;
    waiting = drafting ? waiting : null;
    if (!drafting && next) showScene(next);
  }

  // ---- The bridge ----

  function receive(text) {
    let value;
    try {
      value = JSON.parse(text);
    } catch (_) {
      return;
    }
    if (!value || value.v !== BRIDGE) return;
    if (value.type === "lonora.chart.theme") setTheme(value.theme);
    else if (value.type === "lonora.chart.scene") showScene(value);
    else if (value.type === "lonora.chart.tool") setTool(value.tool);
  }

  Object.defineProperty(window, "lonoraChart", { value: Object.freeze({ receive }) });
  applyLocale("en");
  post({ type: "lonora.chart.ready", renderer: "klinecharts", version: kc.version() });
})();
