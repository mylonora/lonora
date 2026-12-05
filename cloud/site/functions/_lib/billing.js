// Billing on the site (docs/transformation/07 §4.10): the versioned billing config staff save, the
// subscription each account pays monthly, and the feed of verified top-ups and balance adjustments that
// each installation pulls into its own ledger. Amounts are decimal strings (USD) or integer micros.
import fs from "node:fs";
import { randomToken } from "./core.js";

const SCHEMA = JSON.parse(fs.readFileSync(new URL("./billing-config.schema.json", import.meta.url), "utf8"));
export const NETWORK = "TRON (TRC-20)";
export const STALE_REPORT_MS = 10 * 60_000;

// "52.5" -> 52500000. The schema has already checked the shape (at most 9 + 6 digits, so it is exact).
export function usdMicros(usd) {
  const [whole, frac = ""] = String(usd).split(".");
  return Number(whole) * 1_000_000 + Number(frac.padEnd(6, "0"));
}

// UTC, with the day clamped to the target month's last day: Jan 31 + 1 month = Feb 28 (or 29).
export function addCalendarMonths(iso, months) {
  const d = new Date(iso);
  const y = d.getUTCFullYear();
  const m = d.getUTCMonth() + months;
  const last = new Date(Date.UTC(y, m + 1, 0)).getUTCDate();
  return new Date(Date.UTC(y, m, Math.min(d.getUTCDate(), last), d.getUTCHours(), d.getUTCMinutes(), d.getUTCSeconds(), d.getUTCMilliseconds())).toISOString();
}

// ---- Billing config validation (07 §4.2.2). Errors name the field path only, never a value.

const typeOf = (v) => (v === null ? "null" : Array.isArray(v) ? "array" : Number.isSafeInteger(v) ? "integer" : typeof v);

function check(schema, value, path) {
  if (schema.$ref) return check(SCHEMA.$defs[schema.$ref.split("/").pop()], value, path);
  if (schema.enum) return schema.enum.includes(value) ? null : path;
  if (schema.type) {
    const types = [].concat(schema.type);
    const t = typeOf(value);
    if (!types.includes(t) && !(t === "integer" && types.includes("number"))) return path;
    if (t === "null") return null;
  }
  if (typeof value === "string") {
    const n = [...value].length;
    if ((schema.minLength !== undefined && n < schema.minLength) || (schema.maxLength !== undefined && n > schema.maxLength)) return path;
    if (schema.pattern && !new RegExp(schema.pattern, "u").test(value)) return path;
  }
  if (typeof value === "number" && ((schema.minimum !== undefined && value < schema.minimum) || (schema.maximum !== undefined && value > schema.maximum))) return path;
  if (Array.isArray(value)) {
    if ((schema.minItems !== undefined && value.length < schema.minItems) || (schema.maxItems !== undefined && value.length > schema.maxItems)) return path;
    for (let i = 0; i < value.length; i++) {
      const bad = check(schema.items, value[i], [...path, i]);
      if (bad) return bad;
    }
  }
  if (typeOf(value) === "object") {
    const props = schema.properties || {};
    for (const key of Object.keys(value)) if (!(key in props) && schema.additionalProperties === false) return [...path, key];
    for (const key of schema.required || []) if (!(key in value)) return [...path, key];
    for (const [key, sub] of Object.entries(props)) {
      if (!(key in value)) continue;
      const bad = check(sub, value[key], [...path, key]);
      if (bad) return bad;
    }
  }
  return null;
}

// A credential pasted into the config by mistake is refused (07 §4.2.2).
const SECRET = [/(^|[^A-Za-z0-9])sk-[A-Za-z0-9_-]{8,}/, /bearer\s/i, /eyJ[\w-]{5,}\.[\w-]{5,}\.[\w-]{5,}/];
const BASE64_RUN = /[A-Za-z0-9+/]{32,}/;

function secretPath(value, path) {
  if (typeof value === "string") {
    const url = path[path.length - 1] === "base_url";
    return SECRET.some((re) => re.test(value)) || (!url && BASE64_RUN.test(value)) ? path : null;
  }
  if (value && typeof value === "object") {
    for (const [k, v] of Object.entries(value)) {
      const bad = secretPath(v, [...path, Array.isArray(value) ? Number(k) : k]);
      if (bad) return bad;
    }
  }
  return null;
}

const positive = (usd) => /[1-9]/.test(usd);

function crossPath(c) {
  const enabled = new Set();
  const seen = new Set();
  for (const [i, o] of c.offerings.entries()) {
    if (seen.has(o.id)) return ["offerings", i, "id"];
    seen.add(o.id);
    if (o.enabled) enabled.add(o.id);
    if (!positive(o.cost.input)) return ["offerings", i, "cost", "input"];
  }
  const topups = new Set();
  for (const [i, t] of c.topups.entries()) {
    if (topups.has(t.id)) return ["topups", i, "id"];
    topups.add(t.id);
    if (!positive(t.price_usd)) return ["topups", i, "price_usd"];
    if (!positive(t.credit_usd)) return ["topups", i, "credit_usd"];
  }
  if (!positive(c.subscription.price_usd)) return ["subscription", "price_usd"];
  if (!enabled.has(c.default_offering_id)) return ["default_offering_id"];
  const fallbacks = new Set();
  for (const [i, id] of (c.fallback_offering_ids || []).entries()) {
    if (!enabled.has(id) || id === c.default_offering_id || fallbacks.has(id)) return ["fallback_offering_ids", i];
    fallbacks.add(id);
  }
  for (const [role, id] of Object.entries(c.roles || {})) if (!enabled.has(id)) return ["roles", role];
  if (c.voice) {
    if (!positive(c.voice.stt_cost_per_minute_usd)) return ["voice", "stt_cost_per_minute_usd"];
    if (!positive(c.voice.tts_cost_per_million_chars_usd)) return ["voice", "tts_cost_per_million_chars_usd"];
  }
  return null;
}

// null when valid, else the dotted path of the first bad field ("offerings.0.cost.input").
export function billingConfigError(config) {
  const bad = check(SCHEMA, config, []) || secretPath(config, []) || crossPath(config);
  return bad ? bad.join(".") || "config" : null;
}

// Every credential the config names, with its path: each needs its provider key stored on the site.
export function credentialEnvs(config) {
  const out = config.offerings.map((o, i) => [o.credential_env, `offerings.${i}.credential_env`]);
  if (config.voice) out.push([config.voice.credential_env, "voice.credential_env"]);
  return out;
}

// ---- Subscription and feed

// What the installation and staff see: an active row whose period ended reads as expired.
export function subscriptionView(row, now) {
  if (!row) return { status: "expired", current_period_end: null };
  const status = row.status === "active" && !(row.current_period_end > now) ? "expired" : row.status;
  return { status, current_period_end: row.current_period_end };
}

export const CURSOR = /^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z)\|([0-9a-f]{32})$/;

// The next feed time of an account (a verified top-up's decided_at, an adjustment's created_at): now, but
// always after its last item, so a cursor never skips an item written later in the same millisecond.
export function nextFeedAt(tx, accountId, now) {
  const last = tx.get(
    `SELECT max(at) AS at FROM (
       SELECT decided_at AS at FROM payments WHERE account_id = ? AND kind = 'balance' AND status = 'verified'
       UNION ALL SELECT created_at FROM balance_adjustments WHERE account_id = ?)`,
    accountId,
    accountId,
  )?.at;
  return last && last >= now ? new Date(Date.parse(last) + 1).toISOString() : now;
}

export const PAYMENT_COLUMNS = "id, kind, option_id, price_usd, credit_micros, months, tx, status, reason, submitted_at, decided_at";

export function auditIn(tx, actor, action, accountId, details, at) {
  tx.run("INSERT INTO audit (id, at, actor, action, account_id, details) VALUES (?, ?, ?, ?, ?, ?)", randomToken(16), at, actor, action, accountId, JSON.stringify(details));
}

// The current config (with its version), or null before staff saved the first one.
export function currentConfig(tx) {
  const row = tx.get("SELECT value FROM settings WHERE key = 'billing_config'");
  return row?.value ? JSON.parse(row.value) : null;
}
