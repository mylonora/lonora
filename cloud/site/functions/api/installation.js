// POST /api/installation {op, ...}: an installation keeps its owner's website account in step, with its
// own key (_lib/installation.js), in the same action as the owner's change in the app (VISION Amendment 8):
//   password {hash}             the new password, as this site's own hash (never the password itself)
//   identity {provider, subject} a sign-in way the owner added; subject null removes it
//   workspace_start             start the calling installation's own workspace
//   workspace_start_program     start its workspace with room for its provider program
// It changes only the account of the calling installation, and gives nothing that signs in anywhere.
import { audit, json, nowIso, readJson } from "../_lib/core.js";
import { installation } from "../_lib/installation.js";
import { startWorkspace } from "../_lib/provision.js";

const HASH = /^pbkdf2-sha256\$\d{5,7}\$[0-9a-f]{16,64}\$[0-9a-f]{64}$/;
const SUBJECT = { google: /^[0-9A-Za-z_-]{1,255}$/, telegram: /^\d{1,20}$/ };

export async function onRequestPost({ request, env }) {
  const handle = await installation(request, env);
  if (!handle) return json({ ok: false, error: "unauthorized" }, 401);
  const account = await env.DB.prepare("SELECT id FROM accounts WHERE handle = ?").bind(handle).first();
  const body = await readJson(request);
  if (!account || !body) return json({ ok: false, error: "bad_request" }, 400);
  if (["workspace_start", "workspace_start_program"].includes(body.op)) {
    if (Object.keys(body).length !== 1) return json({ ok: false, error: "bad_request" }, 400);
    if (!await startWorkspace(env, handle, body.op === "workspace_start_program")) return json({ ok: false, error: "workspace_unavailable" }, 503);
    return json({ ok: true });
  }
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
