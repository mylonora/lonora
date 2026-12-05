// GET /api/admin/payments?status=submitted|verified|rejected&account=<id>: the payments queue.
// POST /api/admin/payments {id, action: "verify" | "reject", reason?}: staff checked the transfer on
// tronscan.org (07 §4.10.4). A verified subscription payment adds one calendar month from the later of
// now and the period's end; a verified top-up becomes a purchase the installation pulls with
// billing_sync. Only a submitted payment can be decided, and a verified one is never undone.
import { json, nowIso, readJson, sameOrigin } from "../../_lib/core.js";
import { addCalendarMonths, auditIn, nextFeedAt } from "../../_lib/billing.js";

const STATUSES = ["submitted", "verified", "rejected"];

export async function onRequestGet({ request, env }) {
  const url = new URL(request.url);
  const status = STATUSES.includes(url.searchParams.get("status")) ? url.searchParams.get("status") : "submitted";
  const account = url.searchParams.get("account");
  const { results } = await env.DB.prepare(
    `SELECT p.*, a.email, a.name, a.handle FROM payments p JOIN accounts a ON a.id = p.account_id
     WHERE p.status = ? ${account ? "AND p.account_id = ?" : ""}
     ORDER BY p.submitted_at ${status === "submitted" ? "ASC" : "DESC"} LIMIT 200`,
  ).bind(...[status, account].filter(Boolean)).all();
  return json({ ok: true, payments: results });
}

export async function onRequestPost({ request, env, data }) {
  if (!sameOrigin(request, env)) return json({ ok: false, error: "origin" }, 403);
  const body = await readJson(request);
  if (!body || typeof body.id !== "string" || !["verify", "reject"].includes(body.action)) return json({ ok: false, error: "bad_request" }, 400);
  const reason = typeof body.reason === "string" ? body.reason.trim() : "";
  if (body.action === "reject" && (!reason || reason.length > 500)) return json({ ok: false, error: "reason_required" }, 400);
  const out = env.DB.transaction((tx) => {
    const p = tx.get("SELECT * FROM payments WHERE id = ?", body.id);
    if (!p) return [404, "not_found"];
    if (p.status !== "submitted") return [409, "bad_state"];
    const now = nowIso();
    if (body.action === "reject") {
      tx.run("UPDATE payments SET status = 'rejected', reason = ?, decided_at = ?, decided_by = ? WHERE id = ?", reason, now, data.staff, p.id);
      auditIn(tx, data.staff, "payment_rejected", p.account_id, { id: p.id, kind: p.kind, reason }, now);
      return [200, null];
    }
    if (p.kind === "subscription") {
      const sub = tx.get("SELECT current_period_end FROM subscriptions WHERE account_id = ?", p.account_id);
      const from = sub?.current_period_end && sub.current_period_end > now ? sub.current_period_end : now;
      const end = addCalendarMonths(from, p.months);
      tx.run(
        `INSERT INTO subscriptions (account_id, status, current_period_end, updated_at, updated_by) VALUES (?, 'active', ?, ?, ?)
         ON CONFLICT (account_id) DO UPDATE SET status = 'active', current_period_end = excluded.current_period_end, updated_at = excluded.updated_at, updated_by = excluded.updated_by`,
        p.account_id, end, now, data.staff,
      );
    }
    const decided = p.kind === "balance" ? nextFeedAt(tx, p.account_id, now) : now;
    tx.run("UPDATE payments SET status = 'verified', decided_at = ?, decided_by = ? WHERE id = ?", decided, data.staff, p.id);
    auditIn(tx, data.staff, "payment_verified", p.account_id, { id: p.id, kind: p.kind }, now);
    return [200, null];
  });
  const [status, error] = out;
  if (error) return json({ ok: false, error }, status);
  return json({ ok: true, payment: await env.DB.prepare("SELECT * FROM payments WHERE id = ?").bind(body.id).first() });
}
