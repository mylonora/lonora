// Signing in with Google and Telegram (VISION Amendment 8): the website's own sign-up and sign-in, the
// app's locate route, the installation's sync route, and the delivery of the settings installations need.
// Google's keys and Telegram's key are test keys made here; no network.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { beforeEach, describe, test } from "node:test";
import { fileURLToPath } from "node:url";
import { hashPassword, sha256 } from "../functions/_lib/core.js";
import { lastSettingsJob } from "../functions/_lib/provision.js";
import { call, goodSignup, makeEnv, staff } from "./harness.js";

const SCRIPT = path.join(path.dirname(fileURLToPath(import.meta.url)), "../../host/customer.sh");
const CLIENT = "123-web.apps.googleusercontent.com";
const BOT = "777000111:AAEexampleexampleexampleexampleexample";
let env;
let home;
let google;
const ed = crypto.generateKeyPairSync("ed25519");
const edPublicHex = ed.publicKey.export({ format: "der", type: "spki" }).subarray(12).toString("hex");

async function googleKeys() {
  const pair = await crypto.subtle.generateKey({ name: "RSASSA-PKCS1-v1_5", modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]), hash: "SHA-256" }, true, ["sign", "verify"]);
  const jwk = { ...(await crypto.subtle.exportKey("jwk", pair.publicKey)), kid: `k${crypto.randomUUID()}`, alg: "RS256", use: "sig" };
  return { pair, jwk };
}

async function idToken(claims = {}, keys = google) {
  const now = Math.floor(Date.now() / 1000);
  const enc = (v) => Buffer.from(JSON.stringify(v)).toString("base64url");
  const head = enc({ alg: "RS256", kid: keys.jwk.kid, typ: "JWT" });
  const body = enc({ iss: "https://accounts.google.com", aud: CLIENT, sub: "g-1001", email: "sara@example.com", email_verified: true, iat: now, exp: now + 3600, ...claims });
  const sig = await crypto.subtle.sign("RSASSA-PKCS1-v1_5", keys.pair.privateKey, new TextEncoder().encode(`${head}.${body}`));
  return `${head}.${body}.${Buffer.from(sig).toString("base64url")}`;
}

// Telegram Mini App data as Telegram signs it (core.telegram.org/bots/webapps, third-party validation).
function initData({ id = 4242, start = "commit-1", authDate = Math.floor(Date.now() / 1000), key = ed.privateKey } = {}) {
  const fields = { auth_date: String(authDate), start_param: start, user: JSON.stringify({ id, first_name: "Sara" }) };
  const check = Object.entries(fields).map(([k, v]) => `${k}=${v}`).sort().join("\n");
  const signature = crypto.sign(null, Buffer.from(`${BOT.split(":")[0]}:WebAppData\n${check}`), key).toString("base64url");
  return new URLSearchParams({ ...fields, signature, hash: "unused-by-third-parties" }).toString();
}

function widget(id = 4242, authDate = Math.floor(Date.now() / 1000)) {
  const data = { id: String(id), first_name: "Sara", auth_date: String(authDate) };
  const check = Object.entries(data).map(([k, v]) => `${k}=${v}`).sort().join("\n");
  const secret = crypto.createHash("sha256").update(BOT).digest();
  return { ...data, hash: crypto.createHmac("sha256", secret).update(check).digest("hex") };
}

const json = async (res) => ({ status: res.status, body: await res.json() });
const locate = (body) => call(env, "POST", "/api/app/locate", { json: body, origin: null });
const account = (email = "sara@example.com") => env.DB.raw.prepare("SELECT * FROM accounts WHERE email = ?").get(email);
const ways = (id) => env.DB.raw.prepare("SELECT provider, subject FROM identities WHERE account_id = ? ORDER BY provider").all(id).map((r) => `${r.provider}=${r.subject}`);

beforeEach(async () => {
  home = fs.mkdtempSync(path.join(os.tmpdir(), "lonora-signin-"));
  fs.mkdirSync(path.join(home, "site"));
  fs.writeFileSync(path.join(home, "host.env"), "BASE_DOMAIN=lonora.test\n");
  fs.writeFileSync(path.join(home, "release.env"), "LONORA_IMAGE=127.0.0.1:5055/lonora@sha256:r1\n");
  process.env.LONORA_HOST_HOME = home;
  google = await googleKeys();
  env = makeEnv({
    TURNSTILE_SECRET: "",
    SETTINGS_KEY: Buffer.alloc(32, 3).toString("base64"),
    TELEGRAM_PUBLIC_KEY: edPublicHex,
    HOST_SCRIPT: SCRIPT,
    HOST_DRY_RUN: "1",
    BASE_DOMAIN: "lonora.test",
    BROKER_KEYS_DIR: path.join(home, "broker-keys"),
    OPERATOR_ENV: path.join(home, "site", "operator.env"),
  });
  globalThis.fetch = async (url) => {
    assert.equal(String(url), "https://www.googleapis.com/oauth2/v3/certs");
    return new Response(JSON.stringify({ keys: [google.jwk] }));
  };
  for (const [key, value] of [["google_client_id", CLIENT], ["telegram_bot_token", BOT], ["telegram_bot_username", "LonoraSignInBot"]]) {
    assert.equal((await staff(env, "POST", "/api/admin/operator", { json: { key, value } })).status, 200);
  }
});

describe("the website's own sign-up and sign-in", () => {
  test("sign-up with Google takes the verified email, keeps no password, and records the identity", async () => {
    const res = await call(env, "POST", "/api/register", { json: { ...goodSignup({ email: "ignored@example.com", password: undefined }), google: await idToken() } });
    assert.equal(res.status, 202);
    const a = account();
    assert.equal(a.password_hash, "none");
    assert.deepEqual(ways(a.id), ["google=g-1001"]);
    // The same identity again changes nothing and answers the same.
    assert.equal((await call(env, "POST", "/api/register", { json: { ...goodSignup({ email: "x@example.com" }), google: await idToken({ email: "other@example.com" }) } })).status, 202);
    assert.equal(account("other@example.com"), undefined);
  });

  test("sign-up with Telegram records the identity; a forged widget answer is refused", async () => {
    assert.equal((await call(env, "POST", "/api/register", { json: { ...goodSignup({ password: undefined }), telegram: { ...widget(), first_name: "Eve" } } })).status, 400);
    assert.equal((await call(env, "POST", "/api/register", { json: { ...goodSignup({ password: undefined }), telegram: widget() } })).status, 202);
    assert.deepEqual(ways(account().id), ["telegram=4242"]);
  });

  test("sign-in with Google joins the account with the same verified email; Telegram signs in only a known identity", async () => {
    await call(env, "POST", "/api/register", { json: goodSignup() });
    const res = await call(env, "POST", "/api/login", { json: { google: await idToken() } });
    assert.equal(res.status, 200);
    assert.match(res.headers.get("set-cookie"), /__Host-lonora_session=/);
    assert.deepEqual(ways(account().id), ["google=g-1001"]);
    assert.equal((await call(env, "POST", "/api/login", { json: { telegram: widget(99) } })).status, 401);
    assert.equal((await call(env, "POST", "/api/login", { json: { google: await idToken({ aud: "someone-else.apps.googleusercontent.com" }) } })).status, 401);
  });
});

describe("the app's locate route", () => {
  beforeEach(async () => {
    await call(env, "POST", "/api/register", { json: goodSignup() });
    env.DB.raw.prepare("UPDATE accounts SET status = 'active', handle = 'sara', instance_url = 'https://sara.lonora.test/' WHERE email = 'sara@example.com'").run();
    const id = account().id;
    env.DB.raw.prepare("INSERT INTO identities (provider, subject, account_id, created_at) VALUES ('google', 'g-1001', ?, 'now'), ('telegram', '4242', ?, 'now')").run(id, id);
  });

  test("an address only after a valid proof, each of the three ways", async () => {
    const want = { status: 200, body: { ok: true, state: "active", instance_url: "https://sara.lonora.test/", account_url: "https://lonora.test/#account" } };
    assert.deepEqual(await json(await locate({ method: "password", email: "Sara@Example.com", password: "correct horse battery" })), want);
    assert.deepEqual(await json(await locate({ method: "google", id_token: await idToken() })), want);
    assert.deepEqual(await json(await locate({ method: "telegram", init_data: initData() })), want);
  });

  test("an unknown account, a wrong password and a bad proof are the same answer", async () => {
    const refused = { status: 401, body: { ok: false, error: "credentials" } };
    const other = await googleKeys();
    for (const body of [
      { method: "password", email: "nobody@example.com", password: "correct horse battery" },
      { method: "password", email: "sara@example.com", password: "wrong horse battery" },
      { method: "google", id_token: await idToken({ aud: "someone-else.apps.googleusercontent.com" }) },
      { method: "google", id_token: await idToken({ exp: Math.floor(Date.now() / 1000) - 10 }) },
      { method: "google", id_token: await idToken({}, { pair: other.pair, jwk: google.jwk }) },
      { method: "google", id_token: await idToken({ sub: "g-unknown" }) },
      { method: "telegram", init_data: initData({ id: 99 }) },
      { method: "telegram", init_data: initData({ authDate: Math.floor(Date.now() / 1000) - 3600 }) },
      { method: "telegram", init_data: initData({ key: crypto.generateKeyPairSync("ed25519").privateKey }) },
      { method: "nope" },
    ]) {
      assert.deepEqual(await json(await locate(body)), refused, JSON.stringify(body).slice(0, 80));
    }
  });

  test("a waiting, suspended or rejected account says so, with no address", async () => {
    for (const [status, state] of [["pending", "pending"], ["approved", "pending"], ["provisioning", "pending"], ["suspended", "suspended"], ["rejected", "rejected"]]) {
      env.DB.raw.prepare("UPDATE accounts SET status = ? WHERE email = 'sara@example.com'").run(status);
      const out = await json(await locate({ method: "google", id_token: await idToken() }));
      assert.equal(out.body.state, state);
      assert.equal(out.body.instance_url, null);
    }
  });
});

describe("the installation keeps the website account in step", () => {
  let key;
  beforeEach(async () => {
    await call(env, "POST", "/api/register", { json: goodSignup() });
    await call(env, "POST", "/api/register", { json: goodSignup({ email: "omar@example.com" }) });
    env.DB.raw.prepare("UPDATE accounts SET status = 'active', handle = 'sara' WHERE email = 'sara@example.com'").run();
    env.DB.raw.prepare("UPDATE accounts SET status = 'active', handle = 'omar' WHERE email = 'omar@example.com'").run();
    key = `sara.${"s".repeat(40)}`;
    fs.mkdirSync(env.BROKER_KEYS_DIR, { recursive: true });
    fs.writeFileSync(path.join(env.BROKER_KEYS_DIR, "sara"), await sha256(key));
  });
  const sync = (body, k = key) => call(env, "POST", "/api/installation", { json: body, origin: null, headers: { authorization: `Bearer ${k}` } });

  test("a new password hash and the sign-in ways change only the calling installation's account", async () => {
    const hash = await hashPassword("a brand new password");
    assert.equal((await sync({ op: "password", hash })).status, 200);
    assert.equal(account().password_hash, hash);
    assert.notEqual(account("omar@example.com").password_hash, hash);
    assert.equal((await call(env, "POST", "/api/login", { json: { email: "sara@example.com", password: "a brand new password" } })).status, 200);
    assert.equal((await sync({ op: "password", hash: "a plain password" })).status, 400);
    assert.equal((await sync({ op: "identity", provider: "telegram", subject: "4242" })).status, 200);
    assert.deepEqual(ways(account().id), ["telegram=4242"]);
    assert.equal((await sync({ op: "identity", provider: "telegram", subject: null })).status, 200);
    assert.deepEqual(ways(account().id), []);
  });

  test("an identity another account holds is refused, and a wrong key changes nothing", async () => {
    env.DB.raw.prepare("INSERT INTO identities (provider, subject, account_id, created_at) VALUES ('google', 'g-omar', ?, 'now')").run(account("omar@example.com").id);
    assert.equal((await sync({ op: "identity", provider: "google", subject: "g-omar" })).status, 409);
    assert.equal((await sync({ op: "identity", provider: "google", subject: "g-x" }, `sara.${"x".repeat(40)}`)).status, 401);
    assert.deepEqual(ways(account().id), []);
  });
});

describe("activation and the operator's settings", () => {
  const script = (...args) => spawnSync("bash", [SCRIPT, "--dry-run", ...args], { encoding: "utf8", env: { ...process.env, LONORA_HOST_HOME: home } });
  const envFile = (handle) => fs.readFileSync(path.join(home, "customers", handle, ".env"), "utf8");

  async function until(check) {
    for (let i = 0; i < 200; i++) {
      const value = await check();
      if (value) return value;
      await new Promise((r) => setTimeout(r, 25));
    }
    throw new Error("timed out");
  }

  test("an account made with Google is activated with its identity and no password", async () => {
    await call(env, "POST", "/api/register", { json: { ...goodSignup({ password: undefined }), google: await idToken() } });
    const res = await staff(env, "POST", "/api/admin/decide", { json: { id: account().id, action: "activate" } });
    assert.equal(res.status, 200, JSON.stringify(await res.clone().json()));
    assert.equal(account().status, "active");
  });

  test("the Telegram API id and hash reach every installation; the hash is shown nowhere", async () => {
    await call(env, "POST", "/api/register", { json: goodSignup() });
    await staff(env, "POST", "/api/admin/decide", { json: { id: account().id, action: "activate" } });
    const hash = "0123456789abcdef0123456789abcdef";
    assert.equal((await staff(env, "POST", "/api/admin/operator", { json: { key: "telegram_api_id", value: "123456" } })).status, 200);
    assert.equal((await staff(env, "POST", "/api/admin/operator", { json: { key: "telegram_api_hash", value: hash } })).status, 200);
    const out = await (await staff(env, "GET", "/api/admin/operator")).json();
    assert.ok(!JSON.stringify(out).includes(hash));
    await until(async () => (await lastSettingsJob(env))?.status === "done" && fs.readFileSync(path.join(home, "customers", "sara", ".env"), "utf8").includes(hash));
    assert.match(envFile("sara"), /^LONORA_TELEGRAM_API_ID=123456$/m);
    assert.match(envFile("sara"), new RegExp(`^LONORA_TELEGRAM_API_HASH=${hash}$`, "m"));
  });

  test("the settings installations need reach every customer's .env, and only those names", async () => {
    await call(env, "POST", "/api/register", { json: goodSignup() });
    await staff(env, "POST", "/api/admin/decide", { json: { id: account().id, action: "activate" } });
    // Saving a delivered setting writes operator.env and runs one job that updates every customer.
    assert.equal((await staff(env, "POST", "/api/admin/operator", { json: { key: "google_client_id", value: "456-web.apps.googleusercontent.com" } })).status, 200);
    const job = await until(async () => {
      const last = await lastSettingsJob(env);
      return last?.status !== "running" && last;
    });
    assert.equal(job.status, "done", job.error);
    assert.match(envFile("sara"), /^LONORA_GOOGLE_CLIENT_ID=456-web\.apps\.googleusercontent\.com$/m);
    assert.match(envFile("sara"), /^LONORA_TELEGRAM_LOGIN_BOT_ID=777000111$/m);
    assert.doesNotMatch(envFile("sara"), /AAEexample/);
    // A name customer.sh does not deliver never reaches a customer, whatever the file says.
    fs.appendFileSync(env.OPERATOR_ENV, "LONORA_DATABASE_URL=postgresql://evil\nLONORA_GOOGLE_CLIENT_ID=bad value\n");
    assert.equal(script("settings").status, 0);
    assert.doesNotMatch(envFile("sara"), /evil|bad value/);
    assert.equal(envFile("sara").match(/^LONORA_GOOGLE_CLIENT_ID=/gm).length, 1);
    // The public settings the app and the website read.
    const config = await (await call(env, "GET", "/api/config")).json();
    assert.deepEqual(config, { turnstile_site_key: "site-key", google_client_id: "456-web.apps.googleusercontent.com", telegram_bot_username: "LonoraSignInBot" });
  });
});
