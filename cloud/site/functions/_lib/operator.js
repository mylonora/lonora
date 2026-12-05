// What the operator pastes in the admin panel, and only there (docs/plans/lonora-plan.md 1.1). Each
// setting is public (shown as entered) or secret: sealed with SETTINGS_KEY from site.env (root-only,
// 32 bytes in base64), never shown again; the page and the API say only whether it is set and when.
// A secret value never reaches the audit, the CSV export or a log line.
import { nowIso } from "./core.js";

// key: { secret, max, pattern, publish }. The company MetaApi token is read only by the broker service
// (broker.js). A published one is in the public settings the app and the website read (api/config.js).
export const OPERATOR_SETTINGS = {
  metaapi_token: { secret: true, max: 4096 },
  // Sign-in with Google (Amendment 8): the OAuth client id of the web client, public by design.
  google_client_id: { secret: false, max: 200, pattern: /^[\w.-]+\.apps\.googleusercontent\.com$/, publish: true },
  // The Telegram sign-in bot: its token stays on this site; its username is public.
  telegram_bot_token: { secret: true, max: 200, pattern: /^\d{3,20}:[\w-]{20,}$/ },
  telegram_bot_username: { secret: false, max: 64, pattern: /^[A-Za-z][A-Za-z0-9_]{3,31}$/, publish: true },
  // The owner's own Telegram account (Amendment 6): the application's API id and hash from
  // my.telegram.org. They identify the application, not an owner; both reach every installation.
  telegram_api_id: { secret: false, max: 12, pattern: /^\d{3,12}$/ },
  telegram_api_hash: { secret: true, max: 64, pattern: /^[0-9a-f]{32}$/ },
};

// The company's model provider keys (07 §4.2.4): a family of secret settings provider_key_<name>, each
// delivered to every installation as LONORA_PROVIDER_KEY_<NAME>. A billing config offering names its key
// by that env name. The characters are the ones customer.sh merges into a customer's .env.
const PROVIDER_KEY = /^provider_key_[a-z0-9_]{1,40}$/;
const PROVIDER_KEY_SPEC = { secret: true, max: 4096, pattern: /^[A-Za-z0-9._:-]{8,4096}$/ };
const PREFIX = "provider_key_";
const settingSpec = (key) => OPERATOR_SETTINGS[key] || (PROVIDER_KEY.test(key) ? PROVIDER_KEY_SPEC : null);
export const providerKeySetting = (envName) => PREFIX + envName.slice("LONORA_PROVIDER_KEY_".length).toLowerCase();
const providerKeyEnv = (key) => `LONORA_PROVIDER_KEY_${key.slice(PREFIX.length).toUpperCase()}`;

// Every provider key ever saved (a cleared one stays as an empty row, so its delivery clears it).
export async function providerKeys(env) {
  const { results } = await env.DB.prepare("SELECT key, value, updated_at FROM settings WHERE key LIKE 'provider\\_key\\_%' ESCAPE '\\' ORDER BY key").all();
  return results.filter((r) => PROVIDER_KEY.test(r.key)).map((r) => ({ key: r.key, name: providerKeyEnv(r.key), set: Boolean(r.value), updated_at: r.updated_at }));
}

// What every installation needs, as its .env lines (customer.sh merges only these names): an empty
// value clears one. The bot's id is the public part of its token.
export async function deliveredEnv(env) {
  const bot = await operatorValue(env, "telegram_bot_token");
  const out = {
    LONORA_GOOGLE_CLIENT_ID: (await operatorValue(env, "google_client_id")) || "",
    LONORA_TELEGRAM_LOGIN_BOT_ID: bot ? bot.split(":")[0] : "",
    LONORA_TELEGRAM_API_ID: (await operatorValue(env, "telegram_api_id")) || "",
    LONORA_TELEGRAM_API_HASH: (await operatorValue(env, "telegram_api_hash")) || "",
  };
  for (const k of await providerKeys(env)) out[k.name] = (await operatorValue(env, k.key)) || "";
  return out;
}

// The public settings: what the app and the website show sign-in with.
export async function publishedSettings(env) {
  const out = {};
  for (const [key, spec] of Object.entries(OPERATOR_SETTINGS)) if (spec.publish) out[key] = (await operatorValue(env, key)) || null;
  return out;
}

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
  const fixed = names.map((key) => {
    const { secret } = OPERATOR_SETTINGS[key];
    const row = saved[key];
    return { key, secret, set: Boolean(row?.value), updated_at: row?.updated_at || null, ...(secret ? {} : { value: row?.value || "" }) };
  });
  const providers = (await providerKeys(env)).map((k) => ({ key: k.key, secret: true, provider_key: k.name, set: k.set, updated_at: k.updated_at }));
  return [...fixed, ...providers];
}

// Saves one setting (an empty value clears it). Returns null or an error code.
export async function setOperatorSetting(env, key, value, staff) {
  const spec = settingSpec(key);
  if (!spec) return "setting";
  const text = typeof value === "string" ? value.trim() : "";
  if (text.length > spec.max || /[\u0000-\u001f\u007f]/.test(text) || (text && spec.pattern && !spec.pattern.test(text))) return "setting_value";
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
  return settingSpec(key)?.secret ? unseal(env, key, row.value) : row.value;
}
