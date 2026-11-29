// POST /api/app/locate {method, ...}: where the owner's own Lonora is, for the app (VISION Amendment 8
// item 2). Only after a proof of who they are: `password` (email, password), `google` (id_token) or
// `telegram` (init_data, Telegram's Mini App data). It answers the account's state and, once active,
// its installation's address, and issues nothing: the installation checks the sign-in itself. An unknown
// account, a wrong password and a bad proof are the same answer, so a stranger cannot list customers.
import { DUMMY_HASH, clientIp, json, rateLimited, readJson, verifyPassword } from "../../_lib/core.js";
import { accountByIdentity, googleIdentity, telegramAppIdentity } from "../../_lib/identity.js";

const STATE = { pending: "pending", approved: "pending", provisioning: "pending", active: "active", suspended: "suspended", rejected: "rejected" };

async function proven(env, body) {
  if (body.method === "google") {
    const google = await googleIdentity(env, body.id_token);
    return google ? accountByIdentity(env, "google", google.subject) : null;
  }
  if (body.method === "telegram") {
    const telegram = await telegramAppIdentity(env, body.init_data);
    return telegram ? accountByIdentity(env, "telegram", telegram.subject) : null;
  }
  if (body.method !== "password" || typeof body.email !== "string" || typeof body.password !== "string") return null;
  const email = body.email.trim().toLowerCase().slice(0, 254);
  if (await rateLimited(env, "locate-email", email, 8, 900)) return "rate_limited";
  const account = await env.DB.prepare("SELECT * FROM accounts WHERE email = ?").bind(email).first();
  const good = await verifyPassword(body.password.slice(0, 128), account ? account.password_hash : DUMMY_HASH);
  return account && good ? account : null;
}

export async function onRequestPost({ request, env }) {
  if (await rateLimited(env, "locate-ip", clientIp(request), 30, 900)) return json({ ok: false, error: "rate_limited" }, 429);
  const body = await readJson(request);
  const account = body ? await proven(env, body) : null;
  if (account === "rate_limited") return json({ ok: false, error: "rate_limited" }, 429);
  if (!account) return json({ ok: false, error: "credentials" }, 401);
  const state = STATE[account.status] || "pending";
  return json({ ok: true, state, instance_url: state === "active" ? account.instance_url : null, account_url: `${env.SITE_ORIGIN}/#account` });
}
