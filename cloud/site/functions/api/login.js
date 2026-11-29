// POST /api/login: the portal account only. It never signs anyone in to their Lonora (D7). With an email
// and a password, with Google (`google`: an ID token) or with Telegram (`telegram`: the login widget's
// answer) (VISION Amendment 8). A Google identity not yet on an account joins the account with its
// verified email. Every failure is the same answer.
import {
  DUMMY_HASH, SESSION_DAYS, clientIp, json, nowIso, randomToken, rateLimited, readJson, sameOrigin, sessionCookie, sha256,
  turnstileOk, verifyPassword,
} from "../_lib/core.js";
import { accountByIdentity, googleIdentity, telegramWidgetIdentity } from "../_lib/identity.js";

async function proven(env, body) {
  if (body.google !== undefined) {
    const google = await googleIdentity(env, body.google);
    if (!google) return null;
    const known = await accountByIdentity(env, "google", google.subject);
    if (known || !google.email) return known;
    const same = await env.DB.prepare("SELECT id FROM accounts WHERE email = ?").bind(google.email).first();
    if (same) {
      await env.DB.prepare("INSERT OR IGNORE INTO identities (provider, subject, account_id, created_at) VALUES ('google', ?, ?, ?)").bind(google.subject, same.id, nowIso()).run();
    }
    return accountByIdentity(env, "google", google.subject);
  }
  if (body.telegram !== undefined) {
    const telegram = await telegramWidgetIdentity(env, body.telegram);
    return telegram ? accountByIdentity(env, "telegram", telegram.subject) : null;
  }
  if (typeof body.email !== "string" || typeof body.password !== "string") return undefined;
  const email = body.email.trim().toLowerCase().slice(0, 254);
  if (await rateLimited(env, "login-email", email, 8, 900)) return "rate_limited";
  const account = await env.DB.prepare("SELECT id, password_hash FROM accounts WHERE email = ?").bind(email).first();
  const good = await verifyPassword(body.password.slice(0, 128), account ? account.password_hash : DUMMY_HASH);
  return account && good ? account : null;
}

export async function onRequestPost({ request, env }) {
  if (!sameOrigin(request, env)) return json({ ok: false, error: "origin" }, 403);
  const ip = clientIp(request);
  const body = await readJson(request);
  if (!body) return json({ ok: false, error: "bad_request" }, 400);
  if (await rateLimited(env, "login-ip", ip, 20, 900)) return json({ ok: false, error: "rate_limited" }, 429);
  if (!(await turnstileOk(env, body.turnstile, ip))) return json({ ok: false, error: "challenge" }, 400);
  const account = await proven(env, body);
  if (account === undefined) return json({ ok: false, error: "bad_request" }, 400);
  if (account === "rate_limited") return json({ ok: false, error: "rate_limited" }, 429);
  if (!account) return json({ ok: false, error: "credentials" }, 401);
  const token = randomToken(32);
  const expires = new Date(Date.now() + SESSION_DAYS * 86400_000).toISOString();
  await env.DB.prepare("INSERT INTO sessions (token_hash, account_id, created_at, expires_at) VALUES (?, ?, ?, ?)")
    .bind(await sha256(token), account.id, nowIso(), expires)
    .run();
  return json({ ok: true }, 200, { "set-cookie": sessionCookie(token, SESSION_DAYS * 86400) });
}
