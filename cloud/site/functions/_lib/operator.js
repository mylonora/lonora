// What the operator pastes in the admin panel, and only there (docs/plans/lonora-plan.md 1.1). Each
// setting is public (shown as entered) or secret: sealed with SETTINGS_KEY from site.env (root-only,
// 32 bytes in base64), never shown again; the page and the API say only whether it is set and when.
// A secret value never reaches the audit, the CSV export or a log line.
import { nowIso } from "./core.js";

// key: { secret, max }. The company MetaApi token is read only by the broker service (broker.js).
export const OPERATOR_SETTINGS = {
  metaapi_token: { secret: true, max: 4096 },
};

const enc = new TextEncoder();
const dec = new TextDecoder();
const b64 = (bytes) => Buffer.from(bytes).toString("base64");

async function sealingKey(env) {
  const raw = Buffer.from(String(env.SETTINGS_KEY || ""), "base64");
  return raw.length === 32 ? crypto.subtle.importKey("raw", raw, "AES-GCM", false, ["encrypt", "decrypt"]) : null;
}

// AES-256-GCM, bound to the setting's name, so a sealed value cannot be moved to another setting.
async function seal(env, name, value) {
  const key = await sealingKey(env);
  if (!key) return null;
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const sealed = await crypto.subtle.encrypt({ name: "AES-GCM", iv, additionalData: enc.encode(name) }, key, enc.encode(value));
  return `v1.${b64(iv)}.${b64(sealed)}`;
}

async function unseal(env, name, stored) {
  const key = await sealingKey(env);
  const [version, iv, sealed] = String(stored).split(".");
  if (!key || version !== "v1") return null;
  try {
    const plain = await crypto.subtle.decrypt({ name: "AES-GCM", iv: Buffer.from(iv, "base64"), additionalData: enc.encode(name) }, key, Buffer.from(sealed, "base64"));
    return dec.decode(plain);
  } catch {
    return null;
  }
}

// The panel's list: every setting with whether it is set and when; a public one with its value.
export async function operatorSettings(env) {
  const names = Object.keys(OPERATOR_SETTINGS);
  const { results } = await env.DB.prepare(`SELECT key, value, updated_at FROM settings WHERE key IN (${names.map(() => "?").join(", ")})`)
    .bind(...names)
    .all();
  const saved = Object.fromEntries(results.map((r) => [r.key, r]));
  return names.map((key) => {
    const { secret } = OPERATOR_SETTINGS[key];
    const row = saved[key];
    return { key, secret, set: Boolean(row?.value), updated_at: row?.updated_at || null, ...(secret ? {} : { value: row?.value || "" }) };
  });
}

// Saves one setting (an empty value clears it). Returns null or an error code.
export async function setOperatorSetting(env, key, value, staff) {
  const spec = OPERATOR_SETTINGS[key];
  if (!spec) return "setting";
  const text = typeof value === "string" ? value.trim() : "";
  if (text.length > spec.max || /[\u0000-\u001f\u007f]/.test(text)) return "setting_value";
  let stored = text;
  if (spec.secret && text) {
    stored = await seal(env, key, text);
    if (!stored) return "settings_key";
  }
  await env.DB.prepare(
    "INSERT INTO settings (key, value, updated_at, updated_by) VALUES (?, ?, ?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at, updated_by = excluded.updated_by",
  )
    .bind(key, stored, nowIso(), staff)
    .run();
  return null;
}

// A setting's value for the code that needs it, or null when it is not set (or cannot be unsealed).
export async function operatorValue(env, key) {
  const row = await env.DB.prepare("SELECT value FROM settings WHERE key = ?").bind(key).first();
  if (!row?.value) return null;
  return OPERATOR_SETTINGS[key]?.secret ? unseal(env, key, row.value) : row.value;
}
