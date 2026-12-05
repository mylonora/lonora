// POST /api/installation {op, ...}: an installation keeps its owner's website account in step, with its
// own key (_lib/installation.js), in the same action as the owner's change in the app (VISION Amendment 8):
//   password {hash}             the new password, as this site's own hash (never the password itself)
//   identity {provider, subject} a sign-in way the owner added; subject null removes it
//   workspace_start             start the calling installation's own workspace
//   billing_sync {purchases_after, config_version, report}   its billing state (07 §4.10.3)
//   payment_submit {kind, option_id?, tx}                     a subscription or top-up transfer
// It changes only the account of the calling installation, and gives nothing that signs in anywhere.
import { audit, json, nowIso, randomToken, rateLimited, readJson } from "../_lib/core.js";
import { CURSOR, NETWORK, PAYMENT_COLUMNS, auditIn, currentConfig, subscriptionView, usdMicros } from "../_lib/billing.js";
import { installation } from "../_lib/installation.js";
import { TX } from "../_lib/payment.js";
import { startWorkspace } from "../_lib/provision.js";

const HASH = /^pbkdf2-sha256\$\d{5,7}\$[0-9a-f]{16,64}\$[0-9a-f]{64}$/;
const SUBJECT = { google: /^[0-9A-Za-z_-]{1,255}$/, telegram: /^\d{1,20}$/ };

export async function onRequestPost({ request, env }) {
  const handle = await installation(request, env);
  if (!handle) return json({ ok: false, error: "unauthorized" }, 401);
  const account = await env.DB.prepare("SELECT id FROM accounts WHERE handle = ?").bind(handle).first();
  const body = await readJson(request);
  if (!account || !body) return json({ ok: false, error: "bad_request" }, 400);
  if (body.op === "workspace_start") {
    if (Object.keys(body).length !== 1) return json({ ok: false, error: "bad_request" }, 400);
    if (!await startWorkspace(env, handle)) return json({ ok: false, error: "workspace_unavailable" }, 503);
    return json({ ok: true });
  }
  if (body.op === "billing_sync") return billingSync(env, account.id, body);
  if (body.op === "payment_submit") return paymentSubmit(env, account.id, body);
  if (body.op === "password") {
    if (typeof body.hash !== "string" || !HASH.test(body.hash)) return json({ ok: false, error: "bad_request" }, 400);
    await env.DB.prepare("UPDATE accounts SET password_hash = ? WHERE id = ?").bind(body.hash, account.id).run();
    await audit(env, "installation", "password_changed", account.id);
    return json({ ok: true });
  }
  if (body.op === "identity" && SUBJECT[body.provider]) {
    const { provider, subject } = body;
    if (subject === null) {
      await env.DB.prepare("DELETE FROM identities WHERE account_id = ? AND provider = ?").bind(account.id, provider).run();
    } else {
      if (typeof subject !== "string" || !SUBJECT[provider].test(subject)) return json({ ok: false, error: "bad_request" }, 400);
      const taken = await env.DB.prepare("SELECT account_id FROM identities WHERE provider = ? AND subject = ?").bind(provider, subject).first();
      if (taken && taken.account_id !== account.id) return json({ ok: false, error: "identity_taken" }, 409);
      await env.DB.prepare("DELETE FROM identities WHERE account_id = ? AND provider = ?").bind(account.id, provider).run();
      await env.DB.prepare("INSERT INTO identities (provider, subject, account_id, created_at) VALUES (?, ?, ?, ?)").bind(provider, subject, account.id, nowIso()).run();
    }
    await audit(env, "installation", subject === null ? "identity_removed" : "identity_added", account.id, { provider });
    return json({ ok: true });
  }
  return json({ ok: false, error: "bad_request" }, 400);
}

const FEED_PAGE = 200;
const exactKeys = (obj, keys) => obj && typeof obj === "object" && !Array.isArray(obj) && Object.keys(obj).sort().join() === [...keys].sort().join();
const int = (v) => Number.isSafeInteger(v);

// The installation reports its balance and pulls what changed: its subscription, a newer billing
// config, and the verified top-ups and adjustments after its cursor, oldest first (07 §4.10.3).
function billingSync(env, accountId, body) {
  const { purchases_after: after, config_version: version, report } = body;
  if (!exactKeys(body, ["op", "purchases_after", "config_version", "report"]) || !exactKeys(report, ["balance_micros", "held_micros", "hold_reason"])) return json({ ok: false, error: "bad_request" }, 400);
  if (!(after === null || (typeof after === "string" && CURSOR.test(after))) || !int(version) || version < 0) return json({ ok: false, error: "bad_request" }, 400);
  if (!int(report.balance_micros) || !int(report.held_micros) || report.held_micros < 0 || ![null, "balance", "subscription"].includes(report.hold_reason)) return json({ ok: false, error: "bad_request" }, 400);
  const [, afterAt = "", afterId = ""] = after ? CURSOR.exec(after) : [];
  const out = env.DB.transaction((tx) => {
    const now = nowIso();
    tx.run(
      `INSERT INTO installation_billing (account_id, balance_micros, held_micros, hold_reason, config_version, reported_at) VALUES (?, ?, ?, ?, ?, ?)
       ON CONFLICT (account_id) DO UPDATE SET balance_micros = excluded.balance_micros, held_micros = excluded.held_micros,
         hold_reason = excluded.hold_reason, config_version = excluded.config_version, reported_at = excluded.reported_at`,
      accountId, report.balance_micros, report.held_micros, report.hold_reason, version, now,
    );
    const row = tx.get("SELECT status, current_period_end FROM subscriptions WHERE account_id = ?", accountId);
    const subscription = subscriptionView(row, now);
    if (row && row.status !== subscription.status) {
      tx.run("UPDATE subscriptions SET status = 'expired', updated_at = ?, updated_by = 'system' WHERE account_id = ? AND status = 'active'", now, accountId);
    }
    const config = currentConfig(tx);
    const items = tx.all(
      `SELECT * FROM (
         SELECT 'purchase' AS type, id, decided_at AS at, credit_micros AS micros, NULL AS reason, NULL AS created_by
           FROM payments WHERE account_id = ? AND kind = 'balance' AND status = 'verified'
         UNION ALL
         SELECT 'adjustment', id, created_at, micros, reason, created_by FROM balance_adjustments WHERE account_id = ?)
       WHERE at > ? OR (at = ? AND id > ?) ORDER BY at, id LIMIT ?`,
      accountId, accountId, afterAt, afterAt, afterId, FEED_PAGE + 1,
    );
    const more = items.length > FEED_PAGE;
    const page = items.slice(0, FEED_PAGE);
    const last = page[page.length - 1];
    const wallet = tx.get("SELECT value FROM settings WHERE key = 'wallet'")?.value;
    return {
      ok: true,
      subscription,
      config: config && config.version > version ? config : null,
      purchases: page.filter((i) => i.type === "purchase").map((i) => ({ id: i.id, kind: "balance", credit_micros: i.micros, verified_at: i.at })),
      adjustments: page.filter((i) => i.type === "adjustment").map((i) => ({ id: i.id, micros: i.micros, reason: i.reason, created_by: i.created_by, created_at: i.at })),
      cursor: last ? `${last.at}|${last.id}` : after,
      more,
      payment: wallet ? { wallet, network: NETWORK } : null,
      payments: tx.all(`SELECT ${PAYMENT_COLUMNS} FROM payments WHERE account_id = ? ORDER BY submitted_at DESC, id DESC LIMIT 20`, accountId),
    };
  });
  return json(out);
}

// A transfer the owner made from the app: a subscription month or a top-up option of the current
// config, at the price (and credit) of that config. Staff verify it on the site (07 §4.10.4).
async function paymentSubmit(env, accountId, body) {
  const keys = Object.keys(body);
  if (!keys.every((k) => ["op", "kind", "option_id", "tx"].includes(k)) || !["subscription", "balance"].includes(body.kind)) return json({ ok: false, error: "bad_request" }, 400);
  if (await rateLimited(env, "payment", accountId, 10, 3600)) return json({ ok: false, error: "rate_limited" }, 429);
  const tx = typeof body.tx === "string" ? body.tx.trim().toLowerCase().replace(/^0x/, "") : "";
  if (!TX.test(tx)) return json({ ok: false, error: "tx" }, 400);
  const out = env.DB.transaction((db) => {
    if (db.get("SELECT 1 FROM payments WHERE tx = ?", tx)) return [409, "tx_used"];
    if (!db.get("SELECT value FROM settings WHERE key = 'wallet' AND value <> ''")) return [409, "no_wallet"];
    const config = currentConfig(db);
    if (!config) return [409, "no_config"];
    let option = null;
    if (body.kind === "balance") {
      option = config.topups.find((t) => t.id === body.option_id);
      if (!option) return [400, "option"];
    } else if ("option_id" in body) {
      return [400, "option"];
    }
    const now = nowIso();
    const id = randomToken(16);
    db.run(
      `INSERT INTO payments (id, account_id, kind, option_id, price_usd, credit_micros, months, tx, status, submitted_at)
       VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'submitted', ?)`,
      id, accountId, body.kind, option?.id ?? null, option ? option.price_usd : config.subscription.price_usd,
      option ? usdMicros(option.credit_usd) : null, option ? null : 1, tx, now,
    );
    auditIn(db, "installation", "payment_submitted", accountId, { kind: body.kind, option_id: option?.id ?? null, tx }, now);
    return [200, db.get(`SELECT ${PAYMENT_COLUMNS} FROM payments WHERE id = ?`, id)];
  });
  const [status, result] = out;
  return status === 200 ? json({ ok: true, payment: result }) : json({ ok: false, error: result }, status);
}
