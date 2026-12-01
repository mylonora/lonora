// The broker provisioning service (api/broker.js) and the operator settings it reads (admin/operator.js),
// against a fake MetaApi that answers in place of fetch.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, test } from "node:test";
import { fileURLToPath } from "node:url";
import { openDb } from "../../host/server.mjs";
import { sha256 } from "../functions/_lib/core.js";
import { call, makeEnv, staff } from "./harness.js";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const COMPANY = "company-token-SENTINEL-6a1f";
const PASSWORD = "broker-password-SENTINEL-93c2";
let env;
let dir;
let metaapi;
let printed;
const keys = {};
const consoles = {};

// MetaApi's provisioning and profile APIs, in memory. A create resent with the same transaction id is
// the same account; `lose` drops the next create's answer after MetaApi made the account.
function fakeMetaApi() {
  const state = { accounts: new Map(), transactions: new Map(), creates: 0, narrowed: [], lose: false, seen: [] };
  globalThis.fetch = async (url, init = {}) => {
    const u = new URL(String(url));
    state.seen.push({ host: u.host, auth: init.headers?.["auth-token"], body: init.body || "" });
    assert.equal(init.headers["auth-token"], COMPANY);
    const body = init.body ? JSON.parse(init.body) : null;
    const reply = (status, value) => new Response(value === undefined ? null : JSON.stringify(value), { status });
    if (u.host === "profile.test" && u.pathname === "/users/current/narrow-down-auth-token") {
      state.narrowed.push({ ids: body.resources.map((r) => r.id), hours: Number(u.searchParams.get("validity-in-hours")) });
      const exp = Math.floor(Date.now() / 1000) + 336 * 3600;
      return reply(200, { token: `h.${Buffer.from(JSON.stringify({ exp })).toString("base64url")}.s${state.narrowed.length}` });
    }
    assert.equal(u.host, "provisioning.test");
    const m = /^\/users\/current\/accounts(?:\/([^/]+))?(?:\/(deploy|undeploy|redeploy))?$/.exec(u.pathname);
    assert.ok(m, u.pathname);
    const [, id, action] = m;
    if (!id && init.method === "POST") {
      const tx = init.headers["transaction-id"];
      assert.match(tx, /^[a-p]{32}$/);
      let made = state.transactions.get(tx);
      if (!made) {
        state.creates += 1;
        made = `acc-${state.creates}`;
        state.transactions.set(tx, made);
        state.accounts.set(made, { _id: made, login: body.login, server: body.server, version: 5, region: "london", state: "UNDEPLOYED", connectionStatus: "DISCONNECTED", password: body.password });
      }
      if (state.lose) {
        state.lose = false;
        throw new TypeError("fetch failed");
      }
      return reply(201, { id: made, state: "DRAFT" });
    }
    const account = state.accounts.get(id);
    if (!account) return reply(404, { error: "NotFoundError" });
    if (action) {
      account.state = action === "undeploy" ? "UNDEPLOYED" : "DEPLOYED";
      account.connectionStatus = action === "undeploy" ? "DISCONNECTED" : "CONNECTED";
      return reply(204);
    }
    if (init.method === "PUT") {
      Object.assign(account, body);
      return reply(204);
    }
    if (init.method === "DELETE") {
      state.accounts.delete(id);
      return reply(204);
    }
    const { password: _, ...shown } = account;
    return reply(200, shown);
  };
  return state;
}

async function activeAccount(handle) {
  env.DB.raw
    .prepare("INSERT INTO accounts (id, email, name, handle, country, lang, password_hash, status, terms_version, risk_version, privacy_version, created_at) VALUES (?, ?, ?, ?, 'AE', 'ar', 'x', 'active', 't1', 'r1', 'p1', ?)")
    .run(`id-${handle}`, `${handle}@example.com`, handle, handle, new Date().toISOString());
  keys[handle] = `${handle}.${"k".repeat(40)}${handle}`;
  fs.writeFileSync(path.join(dir, "keys", handle), `${await sha256(keys[handle])}\n`);
}

const broker = (handle, json) => call(env, "POST", "/api/broker", { json, origin: null, headers: { authorization: `Bearer ${keys[handle]}` } });
const ok = async (res) => {
  const out = await res.json();
  assert.equal(out.ok, true, JSON.stringify(out));
  return out;
};
const connect = (handle, extra = {}) => broker(handle, { op: "create", login: "5550101", server: "Broker-MT5Demo", platform: "mt5", password: PASSWORD, request_key: "card-1", ...extra });

beforeEach(async () => {
  dir = fs.mkdtempSync(path.join(os.tmpdir(), "lonora-broker-"));
  fs.mkdirSync(path.join(dir, "keys"));
  env = makeEnv({
    DB: openDb(path.join(dir, "site.db")),
    SETTINGS_KEY: Buffer.alloc(32, 7).toString("base64"),
    BROKER_KEYS_DIR: path.join(dir, "keys"),
    METAAPI_PROVISIONING_URL: "https://provisioning.test",
    METAAPI_PROFILE_URL: "https://profile.test",
  });
  metaapi = fakeMetaApi();
  printed = [];
  for (const name of ["log", "info", "warn", "error", "debug"]) {
    consoles[name] = console[name];
    console[name] = (...args) => printed.push(args.join(" "));
  }
  await activeAccount("alice");
  await activeAccount("bob");
  assert.equal((await staff(env, "POST", "/api/admin/operator", { json: { key: "metaapi_token", value: COMPANY } })).status, 200);
});

afterEach(() => {
  for (const [name, fn] of Object.entries(consoles)) console[name] = fn;
  env.DB.raw.close();
});

const files = () => fs.readdirSync(dir).filter((f) => f.startsWith("site.db")).map((f) => fs.readFileSync(path.join(dir, f)).toString("latin1")).join("\n");

describe("operator settings", () => {
  test("the company token is never returned and is unreadable in the database file", async () => {
    const out = await ok(await staff(env, "GET", "/api/admin/operator"));
    const token = out.settings.find((s) => s.key === "metaapi_token");
    assert.deepEqual({ ...token, updated_at: undefined }, { key: "metaapi_token", secret: true, set: true, updated_at: undefined });
    assert.ok(token.updated_at);
    assert.ok(!JSON.stringify(out).includes(COMPANY));
    env.DB.raw.exec("PRAGMA wal_checkpoint(FULL)");
    assert.ok(!files().includes(COMPANY));
    const audit = await ok(await staff(env, "GET", "/api/admin/audit"));
    assert.ok(!JSON.stringify(audit).includes(COMPANY));
    assert.equal(audit.entries[0].action, "operator_setting");
    assert.deepEqual(audit.entries[0].details, { key: "metaapi_token", cleared: false });
  });

  test("only staff, from the site, may set a known setting; without SETTINGS_KEY a secret is refused", async () => {
    assert.equal((await call(env, "POST", "/api/admin/operator", { json: { key: "metaapi_token", value: "x" } })).status, 403);
    assert.equal((await staff(env, "POST", "/api/admin/operator", { json: { key: "metaapi_token", value: "x" }, origin: "https://evil.test" })).status, 403);
    assert.equal((await (await staff(env, "POST", "/api/admin/operator", { json: { key: "nope", value: "x" } })).json()).error, "setting");
    env.SETTINGS_KEY = "";
    assert.equal((await (await staff(env, "POST", "/api/admin/operator", { json: { key: "metaapi_token", value: "x" } })).json()).error, "settings_key");
  });
});

describe("broker provisioning service", () => {
  test("one installation can connect six accounts and renew a token for all six", async () => {
    const other = await ok(await connect("bob"));
    const aliceIds = [];
    for (let i = 1; i <= 6; i += 1) {
      const created = await ok(await connect("alice", { login: String(5550101 + i), request_key: `card-${i}` }));
      assert.equal(created.created, true);
      const deployed = await ok(await broker("alice", { op: "deploy", account_id: created.account_id }));
      assert.equal(deployed.account.state, "DEPLOYED");
      aliceIds.push(created.account_id);
    }
    const { accounts } = await ok(await broker("alice", { op: "accounts" }));
    assert.deepEqual(new Set(accounts.map((account) => account.account_id)), new Set(aliceIds));
    await ok(await broker("alice", { op: "renew" }));
    assert.deepEqual(new Set(metaapi.narrowed.at(-1).ids), new Set(aliceIds));
    assert.ok(!metaapi.narrowed.at(-1).ids.includes(other.account_id));
  });

  test("an installation creates its account and gets a token narrowed to its own accounts", async () => {
    const out = await ok(await connect("alice"));
    assert.equal(out.created, true);
    assert.deepEqual(out.account, { account_id: "acc-1", login: "5550101", server: "Broker-MT5Demo", platform: "mt5", region: "london", state: "UNDEPLOYED", connection_status: "DISCONNECTED" });
    assert.match(out.token.value, /^h\./);
    assert.ok(Date.parse(out.token.expires_at) > Date.now() + 13 * 86_400_000);
    assert.deepEqual(metaapi.narrowed.at(-1), { ids: ["acc-1"], hours: 336 });
    const deployed = await ok(await broker("alice", { op: "deploy", account_id: "acc-1" }));
    assert.equal(deployed.account.state, "DEPLOYED");
    await ok(await broker("bob", { op: "create", login: "777", server: "Other-MT5", platform: "mt5", password: "p", request_key: "card-9" }));
    assert.deepEqual(metaapi.narrowed.at(-1).ids, ["acc-2"]);
  });

  test("installation A cannot act on installation B's account", async () => {
    await ok(await connect("bob"));
    for (const op of ["state", "deploy", "undeploy", "redeploy", "remove"]) {
      const res = await broker("alice", { op, account_id: "acc-1" });
      assert.equal(res.status, 404, op);
      assert.equal((await res.json()).error, "broker_account_not_found");
    }
    assert.equal((await broker("alice", { op: "password", account_id: "acc-1", password: "x" })).status, 404);
    assert.deepEqual((await ok(await broker("alice", { op: "accounts" }))).accounts, []);
    assert.equal((await ok(await broker("alice", { op: "find", login: "5550101", server: "Broker-MT5Demo" }))).account, null);
    assert.equal(metaapi.accounts.get("acc-1").state, "UNDEPLOYED");
    assert.ok(metaapi.accounts.has("acc-1"));
  });

  test("a retried create makes one account, also when MetaApi's first answer was lost", async () => {
    metaapi.lose = true;
    const lost = await connect("alice");
    assert.equal(lost.status, 502);
    assert.equal((await lost.json()).error, "broker_provisioning_unavailable");
    const again = await ok(await connect("alice"));
    assert.equal(again.account_id, "acc-1");
    const third = await ok(await connect("alice", { request_key: "card-2" }));
    assert.equal(third.created, false); // the same login and server is found, never made twice
    assert.equal(metaapi.creates, 1);
  });

  test("the broker password appears in no database file, audit row or log line", async () => {
    await ok(await connect("alice"));
    await ok(await broker("alice", { op: "password", account_id: "acc-1", password: `${PASSWORD}-2`, server: "Broker-MT5Live" }));
    assert.equal(metaapi.accounts.get("acc-1").password, `${PASSWORD}-2`);
    assert.equal(metaapi.accounts.get("acc-1").server, "Broker-MT5Live");
    env.DB.raw.exec("PRAGMA wal_checkpoint(FULL)");
    assert.ok(!files().includes(PASSWORD));
    assert.ok(!files().includes(COMPANY));
    const rows = (await ok(await broker("alice", { op: "audit" }))).rows;
    assert.deepEqual(rows.map((r) => [r.op, r.account_id, r.result]), [["password", "acc-1", "ok"], ["create", "acc-1", "ok"]]);
    assert.ok(!JSON.stringify(rows).includes(PASSWORD));
    assert.ok(!printed.join("\n").includes(PASSWORD));
    assert.ok(!printed.join("\n").includes(COMPANY));
  });

  test("removing an account forgets it, and the next token leaves it out", async () => {
    await ok(await connect("alice"));
    await ok(await connect("alice", { login: "5550102", request_key: "card-2" }));
    const out = await ok(await broker("alice", { op: "remove", account_id: "acc-1" }));
    assert.deepEqual(metaapi.narrowed.at(-1).ids, ["acc-2"]);
    assert.ok(out.token);
    assert.ok(!metaapi.accounts.has("acc-1"));
    const last = await ok(await broker("alice", { op: "remove", account_id: "acc-2" }));
    assert.equal(last.token, null);
    assert.equal((await broker("alice", { op: "state", account_id: "acc-1" })).status, 404);
  });

  test("a wrong key, an unknown installation or a suspended account is refused", async () => {
    keys.mallory = `alice.${"x".repeat(40)}`;
    assert.equal((await broker("mallory", { op: "accounts" })).status, 401);
    keys.carol = `carol.${"k".repeat(40)}`;
    assert.equal((await broker("carol", { op: "accounts" })).status, 401);
    env.DB.raw.prepare("UPDATE accounts SET status = 'suspended' WHERE handle = 'bob'").run();
    assert.equal((await broker("bob", { op: "accounts" })).status, 401);
    assert.equal((await call(env, "POST", "/api/broker", { json: { op: "accounts" }, origin: null })).status, 401);
  });

  test("without the company token the service answers unavailable and calls nothing", async () => {
    await ok(await staff(env, "POST", "/api/admin/operator", { json: { key: "metaapi_token", value: "" } }));
    metaapi.seen.length = 0;
    const res = await connect("alice");
    assert.equal(res.status, 503);
    assert.equal(metaapi.seen.length, 0);
  });

  test("the service reaches only MetaApi's provisioning and profile APIs, and never a trading host", () => {
    const source = fs.readFileSync(path.join(HERE, "../functions/_lib/metaapi.js"), "utf8") + fs.readFileSync(path.join(HERE, "../functions/api/broker.js"), "utf8");
    const hosts = [...source.matchAll(/https:\/\/([a-z0-9.-]+)/g)].map((m) => m[1]);
    assert.deepEqual([...new Set(hosts)].sort(), ["mt-provisioning-api-v1.agiliumtrade.agiliumtrade.ai", "profile-api-v1.agiliumtrade.agiliumtrade.ai"]);
    assert.ok(!/mt-client-api|market-data|console\.|trade\(|createMarket/.test(source));
  });
});
