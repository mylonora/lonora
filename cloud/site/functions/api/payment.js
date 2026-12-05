// POST /api/payment {tx}: the signed-in customer sends the id of their USDT (TRC-20) transfer for the
// first month while the account waits for activation (07 §4.10.4). They can correct it until staff
// decide; one transfer pays once.
import { currentAccount, json, nowIso, randomToken, rateLimited, readJson, sameOrigin } from "../_lib/core.js";
import { auditIn, currentConfig } from "../_lib/billing.js";
import { TX, WAITING, customerPayment } from "../_lib/payment.js";

export async function onRequestPost({ request, env }) {
  if (!sameOrigin(request, env)) return json({ ok: false, error: "origin" }, 403);
  const account = await currentAccount(request, env);
  if (!account) return json({ ok: false, error: "signed_out" }, 401);
  if (await rateLimited(env, "payment", account.id, 10, 3600)) return json({ ok: false, error: "rate_limited" }, 429);
  if (!WAITING.includes(account.status) || !(await customerPayment(env, account))) return json({ ok: false, error: "bad_state" }, 409);
  const body = await readJson(request);
  const tx = typeof body?.tx === "string" ? body.tx.trim().toLowerCase().replace(/^0x/, "") : "";
  if (!TX.test(tx)) return json({ ok: false, error: "tx" }, 400);
  const error = env.DB.transaction((db) => {
    if (db.get("SELECT 1 FROM payments WHERE tx = ? AND NOT (account_id = ? AND kind = 'subscription' AND status = 'submitted')", tx, account.id)) return "tx_used";
    const now = nowIso();
    const open = db.get("SELECT id FROM payments WHERE account_id = ? AND kind = 'subscription' AND status = 'submitted' ORDER BY submitted_at DESC LIMIT 1", account.id);
    if (open) {
      db.run("UPDATE payments SET tx = ?, submitted_at = ? WHERE id = ?", tx, now, open.id);
    } else {
      const config = currentConfig(db);
      const price = config ? config.subscription.price_usd : db.get("SELECT value FROM settings WHERE key = 'price'")?.value || "";
      db.run(
        "INSERT INTO payments (id, account_id, kind, price_usd, months, tx, status, submitted_at) VALUES (?, ?, 'subscription', ?, 1, ?, 'submitted', ?)",
        randomToken(16), account.id, price, tx, now,
      );
    }
    auditIn(db, "customer", "payment_submitted", account.id, { kind: "subscription", tx }, now);
    return null;
  });
  if (error) return json({ ok: false, error }, 409);
  return json({ ok: true, payment: await customerPayment(env, account) });
}
