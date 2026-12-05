// Paying in USDT on TRON (TRC-20) (owner, 2026-11-27; billing, 07 §4.10). Staff set the wallet in the
// admin panel and the prices in the billing config; a customer sends the transfer's id; staff check it
// and verify it (api/admin/payments.js).
import { NETWORK } from "./billing.js";

export const WALLET = /^T[1-9A-HJ-NP-Za-km-z]{33}$/;
export const TX = /^[0-9a-f]{64}$/;
export const WAITING = ["pending", "approved"];

export async function paymentSettings(env) {
  const { results } = await env.DB.prepare("SELECT key, value FROM settings WHERE key IN ('wallet', 'price', 'billing_config')").all();
  const s = Object.fromEntries(results.map((r) => [r.key, r.value]));
  return { wallet: s.wallet || null, price: s.price || null, configured: Boolean(s.billing_config) };
}

// The subscription price the website shows: the billing config's, or the old price text before one.
async function subscriptionPrice(env) {
  const { price, configured } = await paymentSettings(env);
  if (!configured) return price;
  const row = await env.DB.prepare("SELECT value FROM settings WHERE key = 'billing_config'").first();
  return `${JSON.parse(row.value).subscription.price_usd} USDT`;
}

// What the customer's account page shows: only while the account waits, and only once a wallet is set.
// The transfer is the account's latest subscription payment (its activation payment).
export async function customerPayment(env, account) {
  if (!WAITING.includes(account.status)) return null;
  const { wallet } = await paymentSettings(env);
  if (!wallet) return null;
  const paid = await latestSubscriptionPayment(env, account.id);
  return { wallet, price: await subscriptionPrice(env), network: NETWORK, tx: paid?.tx || null, submitted_at: paid?.submitted_at || null };
}

export function latestSubscriptionPayment(env, accountId) {
  return env.DB.prepare("SELECT id, tx, status, submitted_at FROM payments WHERE account_id = ? AND kind = 'subscription' ORDER BY submitted_at DESC, id DESC LIMIT 1")
    .bind(accountId)
    .first();
}
