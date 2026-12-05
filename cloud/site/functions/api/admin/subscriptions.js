// GET /api/admin/subscriptions?account=<id>: one account's billing (07 §4.10.5): its subscription, the
// last report from its installation (stale after ten minutes), its payments and balance adjustments.
// POST /api/admin/subscriptions {account, action, ...}:
//   cancel_subscription {reason}   the subscription ends now; the balance is untouched
//   adjust {micros, reason}        a signed balance correction the installation pulls with billing_sync
// Billing never suspends or deletes an installation.
import { json, nowIso, randomToken, readJson, sameOrigin } from "../../_lib/core.js";
import { PAYMENT_COLUMNS, STALE_REPORT_MS, auditIn, nextFeedAt, subscriptionView } from "../../_lib/billing.js";

const MAX_ADJUST = 10_000_000_000;

export async function onRequestGet({ request, env }) {
  const id = new URL(request.url).searchParams.get("account");
  const account = id && (await env.DB.prepare("SELECT id, email, name, handle, status FROM accounts WHERE id = ?").bind(id).first());
  if (!account) return json({ ok: false, error: "not_found" }, 404);
  const now = nowIso();
  const sub = await env.DB.prepare("SELECT * FROM subscriptions WHERE account_id = ?").bind(id).first();
  const report = await env.DB.prepare("SELECT balance_micros, held_micros, hold_reason, config_version, reported_at FROM installation_billing WHERE account_id = ?").bind(id).first();
  const { results: payments } = await env.DB.prepare(`SELECT ${PAYMENT_COLUMNS}, decided_by FROM payments WHERE account_id = ? ORDER BY submitted_at DESC LIMIT 100`).bind(id).all();
  const { results: adjustments } = await env.DB.prepare("SELECT id, micros, reason, created_by, created_at FROM balance_adjustments WHERE account_id = ? ORDER BY created_at DESC LIMIT 100").bind(id).all();
  return json({
    ok: true,
    account,
    subscription: { ...subscriptionView(sub, now), updated_at: sub?.updated_at || null, updated_by: sub?.updated_by || null },
    report: report ? { ...report, stale: Date.parse(now) - Date.parse(report.reported_at) > STALE_REPORT_MS } : null,
    payments,
    adjustments,
  });
}

export async function onRequestPost({ request, env, data }) {
  if (!sameOrigin(request, env)) return json({ ok: false, error: "origin" }, 403);
  const body = await readJson(request);
  if (!body || typeof body.account !== "string" || !["cancel_subscription", "adjust"].includes(body.action)) return json({ ok: false, error: "bad_request" }, 400);
  const reason = typeof body.reason === "string" ? body.reason.trim() : "";
  if (!reason || reason.length > 500) return json({ ok: false, error: "reason_required" }, 400);
  const { micros } = body;
  if (body.action === "adjust" && (!Number.isSafeInteger(micros) || micros === 0 || Math.abs(micros) > MAX_ADJUST)) return json({ ok: false, error: "micros" }, 400);
  const error = env.DB.transaction((tx) => {
    if (!tx.get("SELECT 1 FROM accounts WHERE id = ?", body.account)) return "not_found";
    const now = nowIso();
    if (body.action === "cancel_subscription") {
      tx.run(
        `INSERT INTO subscriptions (account_id, status, current_period_end, updated_at, updated_by) VALUES (?, 'cancelled', ?, ?, ?)
         ON CONFLICT (account_id) DO UPDATE SET status = 'cancelled', current_period_end = excluded.current_period_end, updated_at = excluded.updated_at, updated_by = excluded.updated_by`,
        body.account, now, now, data.staff,
      );
      auditIn(tx, data.staff, "subscription_cancelled", body.account, { reason }, now);
      return null;
    }
    const id = randomToken(16);
    tx.run(
      "INSERT INTO balance_adjustments (id, account_id, micros, reason, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?)",
      id, body.account, micros, reason, data.staff, nextFeedAt(tx, body.account, now),
    );
    auditIn(tx, data.staff, "balance_adjusted", body.account, { id, micros }, now);
    return null;
  });
  if (error) return json({ ok: false, error }, 404);
  return onRequestGet({ request: new Request(`${new URL(request.url).origin}/api/admin/subscriptions?account=${encodeURIComponent(body.account)}`), env });
}
