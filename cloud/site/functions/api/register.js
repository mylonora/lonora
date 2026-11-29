// POST /api/register: a normal account that waits for staff approval (docs/cloud/DECISIONS.md D46), made
// with a password, or with Google (`google`: an ID token; its verified email is the account's) or
// Telegram (`telegram`: the login widget's answer) instead (VISION Amendment 8). Every outcome a visitor
// can cause with an email or an identity that already exists returns the same answer as a new one, so
// the form cannot tell whether either is registered.
import {
  audit, clientIp, hashPassword, json, nowIso, randomToken, rateLimited, readJson, sameOrigin, turnstileOk, validateRegistration,
} from "../_lib/core.js";
import { googleIdentity, telegramWidgetIdentity } from "../_lib/identity.js";

const ACCEPTED = { ok: true, next: "signin" };

export async function onRequestPost({ request, env }) {
  if (!sameOrigin(request, env)) return json({ ok: false, error: "origin" }, 403);
  const ip = clientIp(request);
  if (await rateLimited(env, "register", ip, 5, 3600)) return json({ ok: false, error: "rate_limited" }, 429);
  const body = await readJson(request);
  if (!body) return json({ ok: false, error: "bad_request" }, 400);
  // Honeypot: a field people never see. A bot that fills it gets the normal answer and nothing is stored.
  if (typeof body.website === "string" && body.website !== "") return json(ACCEPTED, 202);
  if (!(await turnstileOk(env, body.turnstile, ip))) return json({ ok: false, error: "challenge" }, 400);
  let way = null;
  if (body.google !== undefined) {
    const google = await googleIdentity(env, body.google);
    if (!google?.email) return json({ ok: false, error: "invalid", field: "google" }, 400);
    way = { provider: "google", subject: google.subject };
    body.email = google.email;
  } else if (body.telegram !== undefined) {
    const telegram = await telegramWidgetIdentity(env, body.telegram);
    if (!telegram) return json({ ok: false, error: "invalid", field: "telegram" }, 400);
    way = { provider: "telegram", subject: telegram.subject };
  }
  const checked = validateRegistration(body, { password: !way });
  if (checked.error) return json({ ok: false, error: "invalid", field: checked.error }, 400);
  const v = checked.value;
  if (way && (await env.DB.prepare("SELECT 1 FROM identities WHERE provider = ? AND subject = ?").bind(way.provider, way.subject).first())) {
    return json(ACCEPTED, 202);
  }
  const id = randomToken(16);
  const result = await env.DB.prepare(
    `INSERT INTO accounts (id, email, name, country, lang, language, broker, uses, password_hash, status,
       terms_version, risk_version, privacy_version, created_at)
     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?) ON CONFLICT(email) DO NOTHING`,
  )
    .bind(
      id, v.email, v.name, v.country, v.lang, v.language, v.broker, JSON.stringify(v.uses), way ? "none" : await hashPassword(v.password),
      env.TERMS_VERSION || "draft", env.RISK_VERSION || "draft", env.PRIVACY_VERSION || "draft", nowIso(),
    )
    .run();
  if (result.meta?.changes === 1) {
    if (way) await env.DB.prepare("INSERT INTO identities (provider, subject, account_id, created_at) VALUES (?, ?, ?, ?)").bind(way.provider, way.subject, id, nowIso()).run();
    await audit(env, "visitor", "registered", id, { country: v.country, lang: v.language, ...(way ? { way: way.provider } : {}) });
  }
  return json(ACCEPTED, 202);
}
