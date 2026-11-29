// The company's MetaApi account, for the broker service (api/broker.js) only: account-entity calls on
// MetaApi's provisioning API and token narrowing on its profile API, with the company token the operator
// pasted in the admin panel. It never calls a trading, streaming or account-data host, and never sends
// an order. Requests carrying a password are never logged; nothing here logs at all.
import { sha256 } from "./core.js";

const PROVISIONING = "https://mt-provisioning-api-v1.agiliumtrade.agiliumtrade.ai";
const PROFILE = "https://profile-api-v1.agiliumtrade.agiliumtrade.ai";
// What an installation's narrowed token may use: its own accounts' entity (read), and the terminal
// it trades and streams through (D31). Checked on the first real run (Owner checklist).
const APPLICATIONS = ["trading-account-management-api", "metaapi-rest-api", "metaapi-rpc-api", "metaapi-real-time-streaming-api"];
const ROLES = ["reader", "writer"];
// D31: 14 days, or the longest MetaApi grants when it refuses that (each step is tried once).
export const VALIDITY_HOURS = [336, 168, 72, 24];
// Fields of MetaApi's account update (a PUT), each sent again with its stored value, so a new password
// never resets an account's other settings (as packages/adapters/.../metaapi_provisioning.py does).
const UPDATE_FIELDS = ["name", "server", "magic", "manualTrades", "slippage", "quoteStreamingIntervalInSeconds", "tags", "metadata", "resourceSlots", "copyFactoryResourceSlots"];
const BUSY = /\bis in the process of being (?:un|re)?deployed\b/i;
const WAIT_MS = 50_000;

export class MetaApiError extends Error {
  constructor(code, status) {
    super(code);
    Object.assign(this, { code, status });
  }
}

// MetaApi's answer as Lonora's broker codes, the way the installation maps the SDK's errors. Only codes
// and MetaApi's busy phrase are read from the answer: anything else can echo a request field.
function failure(status, body) {
  const details = Array.isArray(body?.details) ? body.details : [body?.details];
  const codes = new Set(details.map((d) => (d && typeof d === "object" ? d.code : d)).filter((c) => typeof c === "string"));
  const texts = [body?.message, ...details.map((d) => (d && typeof d === "object" ? d.message : d))].filter((t) => typeof t === "string");
  if (status === 400) {
    if (codes.has("E_AUTH")) return new MetaApiError("broker_password_rejected", 422);
    if (codes.has("E_SRV_NOT_FOUND")) return new MetaApiError("broker_server_not_found", 422);
    if (texts.some((t) => BUSY.test(t))) return new MetaApiError("broker_provisioning_busy", 409);
    return new MetaApiError("broker_provisioning_rejected", 422);
  }
  // The company token refused: the operator's problem, never the owner's token.
  if (status === 401 || status === 403) return new MetaApiError("broker_provisioning_unavailable", 502);
  if (status === 404) return new MetaApiError("broker_account_not_found", 404);
  if (status === 409) return new MetaApiError("broker_provisioning_conflict", 409);
  if (status === 429) return new MetaApiError("broker_rate_limited", 429);
  return new MetaApiError("broker_provisioning_unavailable", 502);
}

export function metaApi(env, token) {
  const provisioning = env.METAAPI_PROVISIONING_URL || PROVISIONING;
  const profile = env.METAAPI_PROFILE_URL || PROFILE;

  // One request; MetaApi's long-running 202 is waited for (its retry-after) up to WAIT_MS, then reported
  // as a timeout: the installation asks again, and a create asked again is the same transaction.
  async function request(method, url, body, headers = {}) {
    const until = Date.now() + WAIT_MS;
    for (;;) {
      let res;
      try {
        res = await fetch(url, {
          method,
          headers: { "auth-token": token, ...(body ? { "content-type": "application/json" } : {}), ...headers },
          body: body ? JSON.stringify(body) : undefined,
          signal: AbortSignal.timeout(60_000),
        });
      } catch (error) {
        throw new MetaApiError(error?.name === "TimeoutError" ? "broker_provisioning_timeout" : "broker_provisioning_unavailable", error?.name === "TimeoutError" ? 504 : 502);
      }
      const text = await res.text();
      let out = null;
      try {
        out = text ? JSON.parse(text) : null;
      } catch {
        out = null;
      }
      if (res.status === 202) {
        const wait = Math.min(Math.max(Number(res.headers.get("retry-after")) || 5, 1) * 1000, until - Date.now());
        if (wait <= 0) throw new MetaApiError("broker_provisioning_timeout", 504);
        await new Promise((resolve) => setTimeout(resolve, wait));
        continue;
      }
      if (!res.ok) throw failure(res.status, out);
      return out;
    }
  }

  const accounts = `${provisioning}/users/current/accounts`;
  return {
    entity: (id) => request("GET", `${accounts}/${encodeURIComponent(id)}`),
    // MetaApi's own create, with a stable transaction id: a create sent again is the same account.
    async create(account, requestKey) {
      const digest = await sha256(`lonora-create:${requestKey}`);
      const transaction = [...digest.slice(0, 32)].map((c) => String.fromCharCode(97 + parseInt(c, 16))).join("");
      return request("POST", accounts, account, { "transaction-id": transaction });
    },
    act: (id, action) => request("POST", `${accounts}/${encodeURIComponent(id)}/${action}`),
    async update(id, password, server) {
      const stored = (await request("GET", `${accounts}/${encodeURIComponent(id)}`)) || {};
      const update = Object.fromEntries(UPDATE_FIELDS.filter((k) => stored[k] !== undefined && stored[k] !== null).map((k) => [k, stored[k]]));
      update.password = password;
      if (server && server.trim().toLowerCase() !== String(stored.server || "").toLowerCase()) update.server = server.trim();
      return request("PUT", `${accounts}/${encodeURIComponent(id)}`, update);
    },
    remove: (id) => request("DELETE", `${accounts}/${encodeURIComponent(id)}`),
    // A token for these accounts only, with its expiry (read from the token when MetaApi gives one).
    async narrow(ids) {
      const rules = { applications: APPLICATIONS, roles: ROLES, resources: ids.map((id) => ({ entity: "account", id })) };
      let last;
      for (const hours of VALIDITY_HOURS) {
        try {
          const out = await request("POST", `${profile}/users/current/narrow-down-auth-token?validity-in-hours=${hours}`, rules);
          if (typeof out?.token !== "string" || !out.token) throw new MetaApiError("broker_provisioning_unavailable", 502);
          return { value: out.token, expires_at: expiry(out.token) || new Date(Date.now() + hours * 3_600_000).toISOString() };
        } catch (error) {
          last = error;
          if (error?.code !== "broker_provisioning_rejected") throw error;
        }
      }
      throw last;
    },
  };
}

// The exp claim of a JWT, as an ISO time; null when the token says none.
function expiry(token) {
  try {
    const claims = JSON.parse(Buffer.from(token.split(".")[1], "base64url").toString("utf8"));
    return Number.isFinite(claims.exp) ? new Date(claims.exp * 1000).toISOString() : null;
  } catch {
    return null;
  }
}

// What the installation reads of an account entity: never a password, nothing beyond connection state.
export function describe(entity) {
  const version = String(entity?.version ?? "");
  const text = (v) => (v === undefined || v === null ? null : String(v).trim());
  return {
    account_id: String(entity?._id ?? entity?.id ?? ""),
    login: text(entity?.login),
    server: text(entity?.server),
    platform: version === "4" || version === "5" ? `mt${version}` : null,
    region: text(entity?.region),
    state: text(entity?.state),
    connection_status: text(entity?.connectionStatus),
  };
}
