// Billing on the site (docs/transformation/07 §4.10, tests C2, C5, C6, S7-S10): the billing config staff
// save, the provider keys installations get, an installation's billing_sync and payment_submit, the
// payments queue, and the upgrade of a database made before billing.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { beforeEach, describe, test } from "node:test";
import { fileURLToPath } from "node:url";
import { openDb } from "../../host/server.mjs";
import { addCalendarMonths } from "../functions/_lib/billing.js";
import { sha256 } from "../functions/_lib/core.js";
import { deliveredEnv } from "../functions/_lib/operator.js";
import { STAFF, call, goodSignup, installFetch, makeEnv, staff } from "./harness.js";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const FIXTURES = path.join(HERE, "../../../tests/fixtures/billing_config");
const SCRIPT = path.join(HERE, "../../host/customer.sh");
const fixture = (name) => JSON.parse(fs.readFileSync(path.join(FIXTURES, name), "utf8"));
const WALLET = "TQn9Y2khEsLJW1ChVWFMSMeRDow5KcbLSE";
const KEY = `sara.${"k".repeat(40)}`;
const SECRET = "sk-ant-recognisable-SECRET-0123456789";
const tx = (n) => n.toString(16).padStart(64, "0");

let env;
let home;

beforeEach(async () => {
  home = fs.mkdtempSync(path.join(os.tmpdir(), "lonora-billing-"));
  fs.mkdirSync(path.join(home, "site"));
  fs.mkdirSync(path.join(home, "broker-keys"));
  env = makeEnv({ SETTINGS_KEY: Buffer.alloc(32, 5).toString("base64"), BROKER_KEYS_DIR: path.join(home, "broker-keys"), OPERATOR_ENV: path.join(home, "site", "operator.env") });
  await installFetch();
  await call(env, "POST", "/api/register", { json: goodSignup() });
  env.DB.raw.prepare("UPDATE accounts SET status = 'active', handle = 'sara' WHERE email = 'sara@example.com'").run();
  fs.writeFileSync(path.join(home, "broker-keys", "sara"), await sha256(KEY));
});

const accountId = () => env.DB.raw.prepare("SELECT id FROM accounts WHERE email = 'sara@example.com'").get().id;
const body = async (res) => ({ status: res.status, ...(await res.json()) });
const installation = async (json, key = KEY) => body(await call(env, "POST", "/api/installation", { json, origin: null, headers: { authorization: `Bearer ${key}` } }));
const report = { balance_micros: 5_000_000, held_micros: 0, hold_reason: null };
const sync = (purchases_after = null, config_version = 0) => installation({ op: "billing_sync", purchases_after, config_version, report });
const submit = (fields) => installation({ op: "payment_submit", ...fields });
const setKey = async (name, value) => body(await staff(env, "POST", "/api/admin/operator", { json: { key: `provider_key_${name}`, value } }));
const save = async (config) => body(await staff(env, "POST", "/api/admin/billing", { json: { config } }));
const decide = async (id, action, reason) => body(await staff(env, "POST", "/api/admin/payments", { json: { id, action, reason } }));
const subscriptions = async (json) => body(await staff(env, "POST", "/api/admin/subscriptions", { json: { account: accountId(), ...json } }));

async function configured(config = fixture("valid_full.json")) {
  await setKey("anthropic", "anthropic-key-0001");
  await setKey("openai", "openai-key-0001");
  await staff(env, "POST", "/api/admin/settings", { json: { wallet: WALLET, price: "" } });
  return save(config);
}

describe("billing config", () => {
  test("a config needs its provider keys first; each save is the next version, audited without values", async () => {
    const config = fixture("valid_full.json");
    assert.deepEqual(await save(config), { status: 400, ok: false, error: "credential_env", path: "offerings.0.credential_env" });
    assert.equal((await setKey("anthropic", "bad key with spaces")).error, "setting_value");
    assert.equal((await setKey("anthropic", "anthropic-key-0001")).status, 200);
    assert.equal((await save(config)).path, "offerings.1.credential_env");
    assert.equal((await setKey("openai", "openai-key-0001")).status, 200);
    assert.equal((await save(config)).version, 1);
    const second = await save({ ...config, margin_bps: 2000 });
    assert.equal(second.version, 2);
    assert.equal(second.config.version, 2);
    assert.deepEqual(second.versions.map((v) => v.version), [2, 1]);
    assert.deepEqual(second.provider_keys.map((k) => [k.name, k.set]), [["LONORA_PROVIDER_KEY_ANTHROPIC", true], ["LONORA_PROVIDER_KEY_OPENAI", true]]);
    for (const text of [JSON.stringify(second), JSON.stringify(await (await staff(env, "GET", "/api/admin/operator")).json())]) {
      assert.ok(!text.includes("anthropic-key-0001") && !text.includes("openai-key-0001"));
    }
    const audits = env.DB.raw.prepare("SELECT details FROM audit WHERE action = 'billing_config_saved' ORDER BY at").all();
    assert.deepEqual(audits.map((a) => JSON.parse(a.details)), [{ version: 1 }, { version: 2 }]);
    // The site assigns the version, and only staff save.
    assert.deepEqual(await save({ version: 9, ...config }), { status: 400, ok: false, error: "billing_config", path: "version" });
    assert.equal((await call(env, "POST", "/api/admin/billing", { json: { config } })).status, 403);
  });

  test("each shared fixture is accepted or refused with its field path, and an error never echoes a value", async () => {
    await setKey("anthropic", "anthropic-key-0001");
    await setKey("openai", "openai-key-0001");
    for (const name of fs.readdirSync(FIXTURES)) {
      const data = fixture(name);
      const res = await staff(env, "POST", "/api/admin/billing", { json: { config: name.startsWith("valid") ? data : data.config } });
      const text = await res.text();
      if (name.startsWith("valid")) {
        assert.equal(res.status, 200, `${name}: ${text}`);
      } else {
        assert.equal(res.status, 400, name);
        assert.deepEqual(JSON.parse(text), { ok: false, error: "billing_config", path: data.path }, name);
        assert.ok(!text.includes(SECRET), name);
      }
    }
    const logged = env.DB.raw.prepare("SELECT group_concat(details) AS d FROM audit").get().d || "";
    assert.ok(!logged.includes(SECRET));
  });

  test("provider keys reach every installation's .env, and a cleared one is emptied", async () => {
    await setKey("anthropic", "anthropic-key-0001");
    assert.equal((await deliveredEnv(env)).LONORA_PROVIDER_KEY_ANTHROPIC, "anthropic-key-0001");
    const operator = fs.readFileSync(env.OPERATOR_ENV, "utf8");
    assert.match(operator, /^LONORA_PROVIDER_KEY_ANTHROPIC=anthropic-key-0001$/m);
    const host = (...args) => spawnSync("bash", [SCRIPT, "--dry-run", ...args], { encoding: "utf8", env: { ...process.env, LONORA_HOST_HOME: home } });
    fs.writeFileSync(path.join(home, "host.env"), "BASE_DOMAIN=lonora.test\n");
    fs.writeFileSync(path.join(home, "release.env"), "LONORA_IMAGE=127.0.0.1:5055/lonora@sha256:r1\n");
    assert.equal(host("create", "bob").status, 0);
    const settings = host("settings");
    assert.equal(settings.status, 0, settings.stderr);
    assert.match(fs.readFileSync(path.join(home, "customers/bob/.env"), "utf8"), /^LONORA_PROVIDER_KEY_ANTHROPIC=anthropic-key-0001$/m);
    assert.equal((await setKey("anthropic", "")).status, 200);
    assert.equal((await deliveredEnv(env)).LONORA_PROVIDER_KEY_ANTHROPIC, "");
    assert.match(fs.readFileSync(env.OPERATOR_ENV, "utf8"), /^LONORA_PROVIDER_KEY_ANTHROPIC=$/m);
    assert.equal((await setKey("Bad-Name", "anthropic-key-0001")).error, "setting");
  });
});

describe("an installation's billing", () => {
  test("only an active installation with its own key syncs, and only with the known keys", async () => {
    assert.equal((await installation({ op: "billing_sync", purchases_after: null, config_version: 0, report }, `bob.${"k".repeat(40)}`)).status, 401);
    assert.equal((await installation({ op: "billing_sync", purchases_after: null, config_version: 0, report, extra: 1 })).status, 400);
    assert.equal((await installation({ op: "billing_sync", purchases_after: "nope", config_version: 0, report })).status, 400);
    assert.equal((await installation({ op: "billing_sync", purchases_after: null, config_version: 0, report: { ...report, hold_reason: "other" } })).status, 400);
    const first = await sync();
    assert.equal(first.status, 200);
    assert.deepEqual([first.subscription, first.config, first.cursor, first.more, first.payment], [{ status: "expired", current_period_end: null }, null, null, false, null]);
    assert.equal(env.DB.raw.prepare("SELECT balance_micros FROM installation_billing").get().balance_micros, 5_000_000);
    await configured();
    const second = await sync();
    assert.equal(second.config.version, 1);
    assert.deepEqual(second.payment, { wallet: WALLET, network: "TRON (TRC-20)" });
    assert.equal((await sync(null, 1)).config, null);
    env.DB.raw.prepare("UPDATE accounts SET status = 'suspended' WHERE id = ?").run(accountId());
    assert.equal((await sync()).status, 401);
  });

  test("a top-up keeps its price and credit when the config changes, and reaches the feed once verified", async () => {
    assert.equal((await submit({ kind: "balance", option_id: "fifty", tx: tx(1) })).error, "no_wallet");
    await configured();
    assert.equal((await submit({ kind: "balance", option_id: "nope", tx: tx(1) })).error, "option");
    assert.equal((await submit({ kind: "subscription", option_id: "ten", tx: tx(1) })).error, "option");
    assert.equal((await submit({ kind: "balance", option_id: "fifty", tx: "0x123" })).error, "tx");
    const sent = await submit({ kind: "balance", option_id: "fifty", tx: `0x${tx(1).toUpperCase()}` });
    assert.equal(sent.status, 200);
    assert.deepEqual([sent.payment.price_usd, sent.payment.credit_micros, sent.payment.status, sent.payment.tx], ["50", 52_500_000, "submitted", tx(1)]);
    assert.equal((await submit({ kind: "subscription", tx: tx(1) })).error, "tx_used");
    const cheaper = fixture("valid_full.json");
    cheaper.topups[1] = { id: "fifty", price_usd: "40", credit_usd: "40" };
    assert.equal((await save(cheaper)).version, 2);
    assert.equal((await sync(null, 2)).purchases.length, 0);
    assert.equal((await decide(sent.payment.id, "verify")).payment.status, "verified");
    const after = await sync(null, 2);
    assert.deepEqual(after.purchases.map((p) => [p.id, p.kind, p.credit_micros]), [[sent.payment.id, "balance", 52_500_000]]);
    assert.equal(after.payments[0].price_usd, "50");
    assert.equal((await sync(after.cursor, 2)).purchases.length, 0);
    assert.equal((await decide(sent.payment.id, "verify")).error, "bad_state");
  });

  test("a verified subscription month starts now or at the period's end; a rejection needs a reason", async () => {
    await configured();
    const first = (await submit({ kind: "subscription", tx: tx(2) })).payment;
    assert.deepEqual([first.price_usd, first.months, first.credit_micros], ["30", 1, null]);
    assert.equal((await decide(first.id, "reject")).error, "reason_required");
    assert.equal((await decide(first.id, "verify")).status, 200);
    const one = (await sync()).subscription;
    assert.equal(one.status, "active");
    const second = (await submit({ kind: "subscription", tx: tx(3) })).payment;
    await decide(second.id, "verify");
    assert.equal((await sync()).subscription.current_period_end, addCalendarMonths(one.current_period_end, 1));
    const third = (await submit({ kind: "subscription", tx: tx(4) })).payment;
    assert.equal((await decide(third.id, "reject", "No transfer with this id")).payment.status, "rejected");
    const queue = await (await staff(env, "GET", "/api/admin/payments", { query: "?status=rejected" })).json();
    assert.deepEqual(queue.payments.map((p) => [p.tx, p.reason, p.email]), [[tx(4), "No transfer with this id", "sara@example.com"]]);
    // A period that ended reads as expired, and the site records it.
    env.DB.raw.prepare("UPDATE subscriptions SET current_period_end = '2020-01-01T00:00:00.000Z'").run();
    assert.equal((await sync()).subscription.status, "expired");
    assert.equal(env.DB.raw.prepare("SELECT status, updated_by FROM subscriptions").get().updated_by, "system");
    const listed = (await (await staff(env, "GET", "/api/admin/accounts", { query: "?status=active" })).json()).accounts[0];
    assert.equal(listed.subscription.status, "expired");
  });

  test("calendar months clamp to the month's last day", () => {
    assert.equal(addCalendarMonths("2027-01-31T10:00:00.000Z", 1), "2027-02-28T10:00:00.000Z");
    assert.equal(addCalendarMonths("2028-01-31T10:00:00.000Z", 1), "2028-02-29T10:00:00.000Z");
    assert.equal(addCalendarMonths("2027-12-15T00:00:00.000Z", 1), "2028-01-15T00:00:00.000Z");
  });

  test("staff cancel a subscription and correct a balance; the correction reaches the feed", async () => {
    assert.equal((await subscriptions({ action: "adjust", micros: 0, reason: "x" })).error, "micros");
    assert.equal((await subscriptions({ action: "adjust", micros: 5_000_000 })).error, "reason_required");
    const plus = await subscriptions({ action: "adjust", micros: 5_000_000, reason: "Goodwill" });
    assert.equal(plus.adjustments.length, 1);
    await subscriptions({ action: "adjust", micros: -2_000_000, reason: "Correction" });
    const feed = await sync();
    assert.deepEqual(feed.adjustments.map((a) => [a.micros, a.reason, a.created_by]), [[5_000_000, "Goodwill", STAFF], [-2_000_000, "Correction", STAFF]]);
    const cancelled = await subscriptions({ action: "cancel_subscription", reason: "Asked to stop" });
    assert.equal(cancelled.subscription.status, "cancelled");
    assert.equal((await sync()).subscription.status, "cancelled");
    assert.equal(cancelled.report.balance_micros, 5_000_000);
    assert.equal(cancelled.report.stale, false);
  });

  test("the feed pages 200 items at a time in (at, id) order and a repeated cursor returns nothing", async () => {
    const id = accountId();
    const at = new Date().toISOString();
    const insertAdj = env.DB.raw.prepare("INSERT INTO balance_adjustments (id, account_id, micros, reason, created_by, created_at) VALUES (?, ?, 1, 'fixture', 'staff', ?)");
    const insertPay = env.DB.raw.prepare(
      "INSERT INTO payments (id, account_id, kind, option_id, price_usd, credit_micros, months, tx, status, submitted_at, decided_at) VALUES (?, ?, 'balance', 'ten', '10', 1, NULL, ?, 'verified', ?, ?)",
    );
    for (let i = 0; i < 450; i++) {
      const item = i.toString(16).padStart(32, "0");
      // Many in the same millisecond: the id breaks the tie.
      const when = new Date(Date.parse(at) + Math.floor(i / 7)).toISOString();
      if (i % 3) insertAdj.run(item, id, when); else insertPay.run(item, id, tx(1000 + i), when, when);
    }
    const pages = [];
    let cursor = null;
    let more = true;
    while (more) {
      const page = await sync(cursor);
      const items = [...page.purchases.map((p) => `${p.verified_at}|${p.id}`), ...page.adjustments.map((a) => `${a.created_at}|${a.id}`)].sort();
      pages.push([items.length, page.more]);
      assert.equal(page.cursor, items[items.length - 1]);
      if (cursor) assert.ok(items[0] > cursor);
      ({ cursor, more } = page);
    }
    assert.deepEqual(pages, [[200, true], [200, true], [50, false]]);
    const again = await sync(cursor);
    assert.deepEqual([again.purchases.length, again.adjustments.length, again.cursor, again.more], [0, 0, cursor, false]);
  });
});

describe("upgrading a site made before billing", () => {
  test("old payments become subscription payments, active accounts get a month, and a second start changes nothing", async () => {
    const file = path.join(home, "site.db");
    const old = makeEnv({ DB: openDb(file) });
    await call(old, "POST", "/api/register", { json: goodSignup() });
    await call(old, "POST", "/api/register", { json: goodSignup({ email: "omar@example.com" }), ip: "198.51.100.9" });
    const raw = old.DB.raw;
    raw.prepare("UPDATE accounts SET status = 'active', decided_at = '2026-11-01T00:00:00.000Z', decided_by = 'staff' WHERE email = 'sara@example.com'").run();
    raw.prepare("UPDATE accounts SET status = 'approved' WHERE email = 'omar@example.com'").run();
    raw.exec("DROP TABLE payments; CREATE TABLE payments (account_id TEXT PRIMARY KEY REFERENCES accounts (id) ON DELETE CASCADE, tx TEXT NOT NULL UNIQUE, submitted_at TEXT NOT NULL)");
    raw.prepare("INSERT INTO settings (key, value, updated_at, updated_by) VALUES ('price', '30 USDT', '2026-11-01T00:00:00.000Z', 'staff')").run();
    for (const [email, n] of [["sara@example.com", 1], ["omar@example.com", 2]]) {
      raw.prepare("INSERT INTO payments SELECT id, ?, '2026-10-30T00:00:00.000Z' FROM accounts WHERE email = ?").run(tx(n), email);
    }
    raw.close();

    const snapshot = (db) => ({
      payments: db.prepare("SELECT a.email, p.kind, p.price_usd, p.months, p.tx, p.status FROM payments p JOIN accounts a ON a.id = p.account_id ORDER BY a.email").all().map((r) => ({ ...r })),
      subscriptions: db.prepare("SELECT s.status, s.current_period_end FROM subscriptions s").all().map((r) => ({ ...r })),
      audits: db.prepare("SELECT count(*) AS n FROM audit WHERE action = 'billing_migrated'").get().n,
    });
    const upgraded = openDb(file);
    const first = snapshot(upgraded.raw);
    assert.deepEqual(first.payments, [
      { email: "omar@example.com", kind: "subscription", price_usd: "30 USDT", months: 1, tx: tx(2), status: "submitted" },
      { email: "sara@example.com", kind: "subscription", price_usd: "30 USDT", months: 1, tx: tx(1), status: "verified" },
    ]);
    assert.equal(first.subscriptions.length, 1);
    assert.equal(first.subscriptions[0].status, "active");
    const days = (Date.parse(first.subscriptions[0].current_period_end) - Date.now()) / 86_400_000;
    assert.ok(days > 27 && days < 32, String(days));
    assert.equal(first.audits, 1);
    assert.equal(upgraded.raw.prepare("SELECT 1 FROM sqlite_master WHERE name = 'payments_v1'").get(), undefined);
    upgraded.raw.close();
    const again = openDb(file);
    assert.deepEqual(snapshot(again.raw), first);
    again.raw.close();
  });
});
