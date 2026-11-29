// POST /api/broker {op, ...}: Lonora Cloud's broker provisioning service (VISION Amendment 3 item 10,
// docs/plans/lonora-plan.md 1.2). The only reader of the company MetaApi token. A customer's installation
// calls it with its own key (customer.sh writes the key into the installation's .env and its SHA-256
// into BROKER_KEYS_DIR/<handle>) to create, deploy, undeploy, update and remove its own MetaApi accounts,
// and gets back a token narrowed to those accounts. It acts only on accounts it recorded for that
// installation, reads nothing of an account beyond its connection state, and never trades. The broker
// password passes once, in memory, to MetaApi: it is never stored, queued, audited or logged. Every
// call writes one audit row (time, installation, operation, account, result) that the owner can list.
import fs from "node:fs";
import path from "node:path";
import { clientIp, json, nowIso, randomToken, rateLimited, readJson, sha256, timingSafeEqual } from "../_lib/core.js";
import { MetaApiError, describe, metaApi } from "../_lib/metaapi.js";
import { operatorValue } from "../_lib/operator.js";
import { validHandle } from "../_lib/provision.js";

const KEYS_DIR = "/srv/lonora/broker-keys";
const ACCOUNT_ID = /^[A-Za-z0-9-]{1,64}$/;
const LOGIN = /^\d{1,20}$/;
const SERVER = /^[\w .-]{2,80}$/;
const ACTIONS = { deploy: "deploy", undeploy: "undeploy", redeploy: "redeploy" };

// The installation a key belongs to: "<handle>.<secret>", checked against the hash customer.sh wrote,
// for an account that is active.
async function installation(request, env) {
  const key = /^Bearer (\S{20,200})$/.exec(request.headers.get("authorization") || "")?.[1];
  const handle = key?.split(".")[0];
  if (!handle || !validHandle(handle)) return null;
  let stored;
  try {
    stored = fs.readFileSync(path.join(env.BROKER_KEYS_DIR || KEYS_DIR, handle), "utf8").trim();
  } catch {
    return null;
  }
  if (!timingSafeEqual(await sha256(key), stored)) return null;
  const account = await env.DB.prepare("SELECT status FROM accounts WHERE handle = ?").bind(handle).first();
  return account?.status === "active" ? handle : null;
}

async function owned(env, handle) {
  const { results } = await env.DB.prepare("SELECT account_id FROM broker_accounts WHERE handle = ? ORDER BY created_at").bind(handle).all();
  return results.map((r) => r.account_id);
}

async function mine(env, handle, accountId) {
  if (typeof accountId !== "string" || !ACCOUNT_ID.test(accountId)) throw new MetaApiError("bad_request", 400);
  const row = await env.DB.prepare("SELECT handle FROM broker_accounts WHERE account_id = ?").bind(accountId).first();
  // Another installation's account, or one never made here, answers as unknown.
  if (row?.handle !== handle) throw new MetaApiError("broker_account_not_found", 404);
  return accountId;
}

async function find(api, env, handle, login, server) {
  const found = [];
  for (const id of await owned(env, handle)) {
    try {
      const account = describe(await api.entity(id));
      if (account.login === login && (account.server || "").toLowerCase() === server.toLowerCase()) found.push(account);
    } catch (error) {
      if (error?.code !== "broker_account_not_found") throw error;
    }
  }
  return found.sort((a, b) => (a.state === "DEPLOYED" ? 0 : 1) - (b.state === "DEPLOYED" ? 0 : 1) || a.account_id.localeCompare(b.account_id))[0] || null;
}

async function token(api, env, handle) {
  const ids = await owned(env, handle);
  return ids.length ? api.narrow(ids) : null;
}

const text = (v) => (typeof v === "string" ? v.trim() : "");

async function run(op, body, api, env, handle) {
  if (op === "accounts") {
    const out = [];
    for (const id of await owned(env, handle)) out.push(describe(await api.entity(id)));
    return { accounts: out };
  }
  if (op === "find" || op === "create") {
    const login = text(body.login);
    const server = text(body.server);
    if (!LOGIN.test(login) || !SERVER.test(server)) throw new MetaApiError("bad_request", 400);
    const existing = await find(api, env, handle, login, server);
    if (op === "find") return { account: existing, account_id: existing?.account_id ?? null };
    if (existing) return { account: existing, created: false, account_id: existing.account_id, token: await token(api, env, handle) };
    const platform = text(body.platform).toLowerCase();
    if (platform !== "mt4" && platform !== "mt5") throw new MetaApiError("broker_platform_required", 422);
    const requestKey = text(body.request_key);
    if (!/^[\w:-]{1,120}$/.test(requestKey) || typeof body.password !== "string" || !body.password || body.password.length > 200) throw new MetaApiError("bad_request", 400);
    const answer = await api.create(
      { login, password: body.password, server, platform, name: `Lonora ${server}`, magic: 0, reliability: "regular", type: "cloud-g2", tags: [`lonora:${handle}`] },
      `${handle}:${requestKey}`,
    );
    const accountId = String(answer?.id ?? "");
    if (!ACCOUNT_ID.test(accountId)) throw new MetaApiError("broker_provisioning_unavailable", 502);
    const taken = await env.DB.prepare("SELECT handle FROM broker_accounts WHERE account_id = ?").bind(accountId).first();
    if (taken && taken.handle !== handle) throw new MetaApiError("broker_provisioning_conflict", 409);
    await env.DB.prepare("INSERT OR IGNORE INTO broker_accounts (account_id, handle, created_at) VALUES (?, ?, ?)").bind(accountId, handle, nowIso()).run();
    return { account: describe(await api.entity(accountId)), created: true, account_id: accountId, token: await token(api, env, handle) };
  }
  if (op === "state") {
    const id = await mine(env, handle, body.account_id);
    return { account: describe(await api.entity(id)), account_id: id };
  }
  if (ACTIONS[op]) {
    const id = await mine(env, handle, body.account_id);
    await api.act(id, ACTIONS[op]);
    return { account: describe(await api.entity(id)), account_id: id, token: await token(api, env, handle) };
  }
  if (op === "password") {
    const id = await mine(env, handle, body.account_id);
    if (typeof body.password !== "string" || !body.password || body.password.length > 200) throw new MetaApiError("bad_request", 400);
    const server = text(body.server);
    if (server && !SERVER.test(server)) throw new MetaApiError("bad_request", 400);
    await api.update(id, body.password, server || null);
    return { account: describe(await api.entity(id)), account_id: id, token: await token(api, env, handle) };
  }
  if (op === "remove") {
    const id = await mine(env, handle, body.account_id);
    try {
      await api.remove(id);
    } catch (error) {
      if (error?.code !== "broker_account_not_found") throw error;
    }
    await env.DB.prepare("DELETE FROM broker_accounts WHERE account_id = ?").bind(id).run();
    return { account_id: id, token: await token(api, env, handle) };
  }
  if (op === "renew") return { token: await token(api, env, handle) };
  throw new MetaApiError("bad_request", 400);
}

export async function onRequestPost({ request, env }) {
  const handle = await installation(request, env);
  if (!handle) {
    const limited = await rateLimited(env, "broker-key", clientIp(request), 20, 60);
    return json({ ok: false, error: limited ? "rate_limited" : "unauthorized" }, limited ? 429 : 401);
  }
  const body = await readJson(request);
  const op = typeof body?.op === "string" ? body.op : "";
  if (op === "audit") {
    const { results } = await env.DB.prepare("SELECT at, op, account_id, result FROM broker_audit WHERE handle = ? ORDER BY at DESC, id DESC LIMIT 200").bind(handle).all();
    return json({ ok: true, rows: results });
  }
  let out;
  let result = "ok";
  try {
    const companyToken = await operatorValue(env, "metaapi_token");
    if (!companyToken) throw new MetaApiError("broker_provisioning_unavailable", 503);
    out = await run(op, body || {}, metaApi(env, companyToken), env, handle);
  } catch (error) {
    const known = error instanceof MetaApiError;
    result = known ? error.code : "broker_provisioning_unavailable";
    out = { error: result, status: known ? error.status : 502 };
  }
  const accountId = out.account_id ?? (typeof body?.account_id === "string" && ACCOUNT_ID.test(body.account_id) ? body.account_id : null);
  await env.DB.prepare("INSERT INTO broker_audit (id, at, handle, op, account_id, result) VALUES (?, ?, ?, ?, ?, ?)")
    .bind(randomToken(16), nowIso(), handle, /^[a-z]{1,20}$/.test(op) ? op : "unknown", accountId, result)
    .run();
  if (out.error) return json({ ok: false, error: out.error }, out.status);
  return json({ ok: true, ...out });
}
