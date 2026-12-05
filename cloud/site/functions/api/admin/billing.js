// GET|POST /api/admin/billing {config}: the billing config staff edit (07 §4.10.1): prices, top-ups,
// margin, minimum balance, the models customers' agents use, and voice. Every save is a new version;
// installations pick it up at their next billing_sync. The config never holds a key: an offering names
// its provider key by env name, and the key itself is a sealed operator setting (_lib/operator.js).
import { json, nowIso, readJson, sameOrigin } from "../../_lib/core.js";
import { auditIn, billingConfigError, credentialEnvs, currentConfig } from "../../_lib/billing.js";
import { providerKeySetting, providerKeys } from "../../_lib/operator.js";

async function view(env) {
  const { results: versions } = await env.DB.prepare("SELECT version, created_by, created_at FROM billing_config_versions ORDER BY version DESC").all();
  const keys = (await providerKeys(env)).map((k) => ({ name: k.name, set: k.set, updated_at: k.updated_at }));
  return { ok: true, config: env.DB.transaction(currentConfig), versions, provider_keys: keys };
}

export async function onRequestGet({ env }) {
  return json(await view(env));
}

export async function onRequestPost({ request, env, data }) {
  if (!sameOrigin(request, env)) return json({ ok: false, error: "origin" }, 403);
  const body = await readJson(request, 65536);
  const config = body?.config;
  if (!config || typeof config !== "object" || Array.isArray(config)) return json({ ok: false, error: "bad_request" }, 400);
  // The site assigns the version.
  if ("version" in config) return json({ ok: false, error: "billing_config", path: "version" }, 400);
  const path = billingConfigError(config);
  if (path) return json({ ok: false, error: "billing_config", path }, 400);
  const set = new Set((await providerKeys(env)).filter((k) => k.set).map((k) => k.key));
  for (const [name, at] of credentialEnvs(config)) {
    if (!set.has(providerKeySetting(name))) return json({ ok: false, error: "credential_env", path: at }, 400);
  }
  const version = env.DB.transaction((tx) => {
    const now = nowIso();
    const next = (tx.get("SELECT max(version) AS v FROM billing_config_versions")?.v || 0) + 1;
    const text = JSON.stringify({ version: next, ...config });
    tx.run("INSERT INTO billing_config_versions (version, config, created_by, created_at) VALUES (?, ?, ?, ?)", next, text, data.staff, now);
    tx.run(
      "INSERT INTO settings (key, value, updated_at, updated_by) VALUES ('billing_config', ?, ?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at, updated_by = excluded.updated_by",
      text, now, data.staff,
    );
    auditIn(tx, data.staff, "billing_config_saved", null, { version: next }, now);
    return next;
  });
  return json({ ...(await view(env)), version });
}
