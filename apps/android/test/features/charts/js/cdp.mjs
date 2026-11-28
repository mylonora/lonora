// A small Chrome DevTools Protocol client for the chart page test: headless Chrome with a phone's
// viewport and touch, the app's `LonoraChartHost` channel, evaluation, taps and screenshots.
import { spawn, spawnSync } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

/** The Chrome to run, or null: $CHROME, else google-chrome, chromium or chromium-browser. */
export function findChrome() {
  for (const name of [process.env.CHROME, "google-chrome", "chromium", "chromium-browser"]) {
    if (name && spawnSync(name, ["--version"], { stdio: "ignore" }).status === 0) return name;
  }
  return null;
}

// What the WebView's JavaScript channel gives the page: `LonoraChartHost.postMessage(text)`.
// A wrapper of `klinecharts.init` keeps the chart for the test's own checks.
const HOST = `(() => {
  window.__messages = [];
  window.LonoraChartHost = { postMessage: (text) => window.__messages.push(JSON.parse(text)) };
  let kc;
  Object.defineProperty(window, "klinecharts", {
    configurable: true,
    get: () => kc && new Proxy(kc, { get: (target, key) => key === "init"
      ? (...args) => (window.__chart = target.init(...args)) : target[key] }),
    set: (value) => { kc = value; },
  });
  window.__violations = [];
  document.addEventListener("securitypolicyviolation", (e) => window.__violations.push(e.violatedDirective));
})();`;

export async function launch(chrome, { width = 400, height = 420 } = {}) {
  const dir = mkdtempSync(join(tmpdir(), "lc-")); // short: Chrome puts a socket in it;
  const proc = spawn(
    chrome,
    [
      "--headless=new",
      "--no-sandbox",
      "--disable-gpu",
      "--remote-debugging-port=0",
      `--user-data-dir=${dir}`,
      "--no-first-run",
      "about:blank",
    ],
    {
      stdio: ["ignore", "ignore", "pipe"],
      // Chrome's own sockets go under TMPDIR; a long one is past the socket path limit.
      env: { ...process.env, TMPDIR: "" },
      // Its own process group: a launcher script may run Chrome as a child, which close() ends
      // with the group.
      detached: true,
    },
  );
  const socketUrl = await new Promise((resolve, reject) => {
    let text = "";
    const timer = setTimeout(
      () => reject(new Error(`Chrome did not start: ${text.slice(-500)}`)),
      20000,
    );
    proc.stderr.on("data", (chunk) => {
      text += chunk;
      const found = /DevTools listening on (ws:\/\/\S+)/.exec(text);
      if (found) {
        clearTimeout(timer);
        resolve(found[1]);
      }
    });
  });
  const targets = await (await fetch(`http://127.0.0.1:${new URL(socketUrl).port}/json`)).json();
  const socket = new WebSocket(targets.find((t) => t.type === "page").webSocketDebuggerUrl);
  await new Promise((resolve) => socket.addEventListener("open", resolve, { once: true }));
  let id = 0;
  const pending = new Map();
  const events = [];
  socket.addEventListener("message", (event) => {
    const message = JSON.parse(event.data);
    const waiter = pending.get(message.id);
    if (waiter) {
      pending.delete(message.id);
      if (message.error) waiter.reject(new Error(JSON.stringify(message.error)));
      else waiter.resolve(message.result);
    } else events.push(message);
  });
  const send = (method, params = {}) =>
    new Promise((resolve, reject) => {
      pending.set(++id, { resolve, reject });
      socket.send(JSON.stringify({ id, method, params }));
    });
  await send("Page.enable");
  await send("Runtime.enable");
  await send("Emulation.setDeviceMetricsOverride", {
    width,
    height,
    deviceScaleFactor: 2,
    mobile: true,
  });
  await send("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 2 });
  await send("Page.addScriptToEvaluateOnNewDocument", { source: HOST });
  const page = {
    events,
    async open(url) {
      await send("Page.navigate", { url });
      await page.until("document.readyState === 'complete'");
    },
    async eval(expression) {
      const result = await send("Runtime.evaluate", {
        expression,
        awaitPromise: true,
        returnByValue: true,
      });
      if (result.exceptionDetails) throw new Error(JSON.stringify(result.exceptionDetails));
      return result.result.value;
    },
    /** Waits until [expression] is truthy and returns its value. */
    async until(expression, timeout = 5000) {
      const end = Date.now() + timeout;
      for (;;) {
        const value = await page.eval(expression).catch(() => undefined);
        if (value) return value;
        if (Date.now() > end) throw new Error(`timed out: ${expression}`);
        await new Promise((resolve) => setTimeout(resolve, 25));
      }
    },
    /** Hands [message] to the page as Flutter does. */
    send: (message) =>
      page.eval(`window.lonoraChart.receive(${JSON.stringify(JSON.stringify(message))})`),
    messages: (type) =>
      page.eval(`window.__messages.filter((m) => m.type === ${JSON.stringify(type)})`),
    async tap(x, y) {
      await send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x, y }] });
      await send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
      await new Promise((resolve) => setTimeout(resolve, 60));
    },
    async screenshot(path) {
      const shot = await send("Page.captureScreenshot", { format: "png" });
      writeFileSync(path, Buffer.from(shot.data, "base64"));
    },
    // Chrome closes itself (it drops the DevTools connection as it goes), whatever is left of
    // its process group is killed, so nothing writes to the profile any more, and the profile goes.
    // A profile that cannot be removed is not a test failure.
    async close() {
      const closed = new Promise((resolve) => {
        socket.addEventListener("close", resolve, { once: true });
        setTimeout(resolve, 5000);
      });
      await send("Browser.close").catch(() => {});
      await closed;
      try {
        process.kill(-proc.pid, "SIGKILL");
      } catch (_) {
        // The group has ended already.
      }
      try {
        rmSync(dir, { recursive: true, force: true, maxRetries: 20, retryDelay: 100 });
      } catch (_) {
        // A file still held open; each run's profile is a new folder.
      }
    },
  };
  return page;
}
