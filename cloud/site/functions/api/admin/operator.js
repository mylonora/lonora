// GET|POST /api/admin/operator {key, value}: the settings the operator pastes in the admin panel
// (_lib/operator.js). A secret one is never returned; the audit records which setting changed, never
// its value.
import { audit, json, readJson, sameOrigin } from "../../_lib/core.js";
import { operatorSettings, setOperatorSetting } from "../../_lib/operator.js";
import { deliverSettings, lastSettingsJob } from "../../_lib/provision.js";

export async function onRequestGet({ env }) {
  return json({ ok: true, settings: await operatorSettings(env), delivery: await lastSettingsJob(env) });
}

export async function onRequestPost({ request, env, data }) {
  if (!sameOrigin(request, env)) return json({ ok: false, error: "origin" }, 403);
  const body = await readJson(request, 16384);
  if (!body || typeof body.key !== "string") return json({ ok: false, error: "bad_request" }, 400);
  const error = await setOperatorSetting(env, body.key, body.value, data.staff);
  if (error) return json({ ok: false, error }, 400);
  await audit(env, data.staff, "operator_setting", null, { key: body.key, cleared: !String(body.value ?? "").trim() });
  // Installations that need it get it: one job updates every one of them.
  await deliverSettings(env, data.staff);
  return json({ ok: true, settings: await operatorSettings(env), delivery: await lastSettingsJob(env) });
}
