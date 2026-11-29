// Sign-in proofs the website checks (VISION Amendment 8): a Google ID token, Telegram's login widget
// (signed with the sign-in bot's token, which only this site holds) and Telegram Mini App data (signed by
// Telegram itself, checkable with Telegram's public key and the bot's public id). Each answers the
// identity it proves, or null. Nothing here logs.
import crypto from "node:crypto";
import { operatorValue } from "./operator.js";

const GOOGLE_KEYS = "https://www.googleapis.com/oauth2/v3/certs";
const GOOGLE_ISSUERS = new Set(["accounts.google.com", "https://accounts.google.com"]);
// Telegram's Ed25519 key for Mini App data (core.telegram.org/bots/webapps, production).
export const TELEGRAM_KEY = "e7bf03a2fa4602af4580703d88dda5bb59f32ed8b02a56c187fe7d34caed242d";
const FRESH_SECONDS = 600;
let googleKeys = { at: 0, keys: [] };

function b64url(text) {
  return Buffer.from(text, "base64url");
}

async function googleKey(kid) {
  if (Date.now() - googleKeys.at > 3_600_000 || !googleKeys.keys.some((k) => k.kid === kid)) {
    const res = await fetch(GOOGLE_KEYS, { signal: AbortSignal.timeout(10_000) });
    if (!res.ok) return null;
    googleKeys = { at: Date.now(), keys: (await res.json()).keys || [] };
  }
  return googleKeys.keys.find((k) => k.kid === kid) || null;
}

// A Google ID token for this site's client id: { subject, email (verified only), nonce }.
export async function googleIdentity(env, token) {
  const clientId = await operatorValue(env, "google_client_id");
  if (!clientId || typeof token !== "string" || token.length > 4096) return null;
  const [head, body, signature] = token.split(".");
  try {
    const header = JSON.parse(b64url(head).toString("utf8"));
    const claims = JSON.parse(b64url(body).toString("utf8"));
    if (header.alg !== "RS256") return null;
    const jwk = await googleKey(header.kid);
    if (!jwk) return null;
    const key = await crypto.subtle.importKey("jwk", jwk, { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }, false, ["verify"]);
    const ok = await crypto.subtle.verify("RSASSA-PKCS1-v1_5", key, b64url(signature), new TextEncoder().encode(`${head}.${body}`));
    const now = Date.now() / 1000;
    if (!ok || !GOOGLE_ISSUERS.has(claims.iss) || claims.aud !== clientId || !(claims.exp > now) || typeof claims.sub !== "string") return null;
    return { subject: claims.sub, email: claims.email_verified === true && typeof claims.email === "string" ? claims.email.toLowerCase() : null, nonce: claims.nonce ?? null };
  } catch {
    return null;
  }
}

async function botToken(env) {
  const token = await operatorValue(env, "telegram_bot_token");
  return token && /^\d+:[\w-]{20,}$/.test(token) ? token : null;
}

// Telegram's login widget on this website: { subject } for a fresh, correctly signed answer.
export async function telegramWidgetIdentity(env, data) {
  const token = await botToken(env);
  if (!token || !data || typeof data !== "object" || typeof data.hash !== "string") return null;
  const fields = Object.entries(data).filter(([k, v]) => k !== "hash" && v !== undefined && v !== null);
  if (fields.some(([k, v]) => !/^[a-z_]{1,20}$/.test(k) || String(v).length > 512)) return null;
  const check = fields.map(([k, v]) => `${k}=${v}`).sort().join("\n");
  const secret = crypto.createHash("sha256").update(token).digest();
  const expected = crypto.createHmac("sha256", secret).update(check).digest("hex");
  const fresh = Date.now() / 1000 - Number(data.auth_date) < 86_400;
  const same = expected.length === data.hash.length && crypto.timingSafeEqual(Buffer.from(expected), Buffer.from(data.hash));
  return same && fresh && /^\d{1,20}$/.test(String(data.id)) ? { subject: String(data.id) } : null;
}

// Telegram Mini App data (its raw query string) for the sign-in bot: { subject, start } when Telegram's
// own signature holds and it is fresh. `start` is the Mini App's start parameter.
export async function telegramAppIdentity(env, initData) {
  const token = await botToken(env);
  if (!token || typeof initData !== "string" || initData.length > 4096) return null;
  return checkMiniAppData(initData, token.split(":")[0], env.TELEGRAM_PUBLIC_KEY || TELEGRAM_KEY);
}

export function checkMiniAppData(initData, botId, publicKeyHex) {
  const params = new URLSearchParams(initData);
  const signature = params.get("signature");
  if (!signature) return null;
  const check = [...params.entries()].filter(([k]) => k !== "hash" && k !== "signature").map(([k, v]) => `${k}=${v}`).sort().join("\n");
  const key = crypto.createPublicKey({ key: Buffer.concat([Buffer.from("302a300506032b6570032100", "hex"), Buffer.from(publicKeyHex, "hex")]), format: "der", type: "spki" });
  try {
    if (!crypto.verify(null, Buffer.from(`${botId}:WebAppData\n${check}`), key, b64url(signature))) return null;
    const user = JSON.parse(params.get("user") || "{}");
    if (!(Date.now() / 1000 - Number(params.get("auth_date")) < FRESH_SECONDS) || !Number.isSafeInteger(user.id)) return null;
    return { subject: String(user.id), start: params.get("start_param") };
  } catch {
    return null;
  }
}

export async function accountByIdentity(env, provider, subject) {
  return env.DB.prepare("SELECT a.* FROM identities i JOIN accounts a ON a.id = i.account_id WHERE i.provider = ? AND i.subject = ?").bind(provider, subject).first();
}
