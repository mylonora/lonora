// An installation's own key for the operator's services (customer.sh writes it into the installation's
// .env as LONORA_BROKER_PROVISIONER_KEY and its SHA-256 into BROKER_KEYS_DIR/<handle>): "<handle>.<secret>".
import fs from "node:fs";
import path from "node:path";
import { sha256, timingSafeEqual } from "./core.js";
import { validHandle } from "./provision.js";

const KEYS_DIR = "/srv/lonora/broker-keys";

// The installation a key belongs to: "<handle>.<secret>", checked against the hash customer.sh wrote,
// for an account that is active.
export async function installation(request, env) {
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

