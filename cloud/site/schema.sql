-- Lonora Cloud website: portal accounts waiting for staff approval (D46).
-- cloud/host/server.mjs applies it to its SQLite database at every start.
CREATE TABLE IF NOT EXISTS accounts (
  id TEXT PRIMARY KEY,
  email TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  handle TEXT UNIQUE,
  country TEXT NOT NULL,
  lang TEXT NOT NULL CHECK (lang IN ('ar', 'en')),
  -- One of the fifteen languages (plan Phase 4); `lang` keeps Arabic or English for older readers.
  language TEXT,
  broker TEXT,
  uses TEXT NOT NULL DEFAULT '[]',
  password_hash TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'provisioning', 'active', 'rejected', 'suspended')),
  instance_url TEXT,
  setup_link TEXT,
  reason TEXT,
  terms_version TEXT NOT NULL,
  risk_version TEXT NOT NULL,
  privacy_version TEXT NOT NULL,
  created_at TEXT NOT NULL,
  decided_at TEXT,
  decided_by TEXT
);
CREATE INDEX IF NOT EXISTS accounts_status_created ON accounts (status, created_at);
CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY,
  account_id TEXT NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_account ON sessions (account_id);
CREATE TABLE IF NOT EXISTS audit (
  id TEXT PRIMARY KEY,
  at TEXT NOT NULL,
  actor TEXT NOT NULL,
  action TEXT NOT NULL,
  account_id TEXT,
  details TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS audit_account ON audit (account_id, at);
CREATE TABLE IF NOT EXISTS rate (
  bucket TEXT PRIMARY KEY,
  count INTEGER NOT NULL,
  expires_at INTEGER NOT NULL
);
-- One-click activation: each attempt to create a customer's installation on the host (PW-T7, D48).
-- server_id is the customer's Compose project there (lonora-<handle>).
CREATE TABLE IF NOT EXISTS provision_jobs (
  id TEXT PRIMARY KEY,
  account_id TEXT NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
  handle TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('creating', 'ready', 'failed', 'removed')),
  server_id TEXT,
  error TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS provision_jobs_account ON provision_jobs (account_id, created_at);
-- Paying in USDT on TRON (owner, 2026-11-27; billing, 07 §4.10): staff set the wallet in the admin
-- panel (settings) and every price in the billing config (settings key billing_config, one row of
-- billing_config_versions per saved version). A customer pays the monthly subscription or a balance
-- top-up and sends the transfer's id (payments); staff check it on tronscan.org and verify or reject
-- it. A transfer pays once. The ledger lives in each installation: it pulls verified top-ups and
-- adjustments with billing_sync (api/installation.js) and reports its balance (installation_billing).
CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  updated_by TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS payments (
  id TEXT PRIMARY KEY,
  account_id TEXT NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK (kind IN ('subscription', 'balance')),
  option_id TEXT,
  price_usd TEXT NOT NULL,
  credit_micros INTEGER,
  months INTEGER,
  tx TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL DEFAULT 'submitted' CHECK (status IN ('submitted', 'verified', 'rejected')),
  reason TEXT,
  submitted_at TEXT NOT NULL,
  decided_at TEXT,
  decided_by TEXT,
  CHECK ((kind = 'balance' AND option_id IS NOT NULL AND credit_micros > 0 AND months IS NULL)
      OR (kind = 'subscription' AND credit_micros IS NULL AND months = 1)),
  CHECK ((status = 'submitted') = (decided_at IS NULL))
);
CREATE INDEX IF NOT EXISTS payments_account ON payments (account_id, submitted_at);
CREATE INDEX IF NOT EXISTS payments_status ON payments (status, submitted_at);
CREATE INDEX IF NOT EXISTS payments_feed ON payments (account_id, decided_at, id)
  WHERE kind = 'balance' AND status = 'verified';
CREATE TABLE IF NOT EXISTS subscriptions (
  account_id TEXT PRIMARY KEY REFERENCES accounts (id) ON DELETE CASCADE,
  status TEXT NOT NULL CHECK (status IN ('active', 'expired', 'cancelled')),
  current_period_end TEXT,
  updated_at TEXT NOT NULL,
  updated_by TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS balance_adjustments (
  id TEXT PRIMARY KEY,
  account_id TEXT NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
  micros INTEGER NOT NULL CHECK (micros <> 0),
  reason TEXT NOT NULL CHECK (length(reason) BETWEEN 1 AND 500),
  created_by TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS balance_adjustments_feed ON balance_adjustments (account_id, created_at, id);
CREATE TABLE IF NOT EXISTS installation_billing (
  account_id TEXT PRIMARY KEY REFERENCES accounts (id) ON DELETE CASCADE,
  balance_micros INTEGER NOT NULL,
  held_micros INTEGER NOT NULL,
  hold_reason TEXT CHECK (hold_reason IN ('balance', 'subscription')),
  config_version INTEGER NOT NULL,
  reported_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS billing_config_versions (
  version INTEGER PRIMARY KEY CHECK (version >= 1),
  config TEXT NOT NULL,
  created_by TEXT NOT NULL,
  created_at TEXT NOT NULL
);
-- Broker connections through the company's MetaApi account (VISION Amendment 3 item 10, api/broker.js):
-- which installation each MetaApi account belongs to (nothing else of the account is kept), and one audit
-- row per call (no password, no token, ever). The company token itself is a sealed setting.
CREATE TABLE IF NOT EXISTS broker_accounts (
  account_id TEXT PRIMARY KEY,
  handle TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS broker_accounts_handle ON broker_accounts (handle, created_at);
CREATE TABLE IF NOT EXISTS broker_audit (
  id TEXT PRIMARY KEY,
  at TEXT NOT NULL,
  handle TEXT NOT NULL,
  op TEXT NOT NULL,
  account_id TEXT,
  result TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS broker_audit_handle ON broker_audit (handle, at);
-- One run of `customer.sh settings` after the operator changed a setting installations need
-- (_lib/provision.js deliverSettings): it puts the settings into every customer's .env.
CREATE TABLE IF NOT EXISTS settings_jobs (
  id TEXT PRIMARY KEY,
  status TEXT NOT NULL CHECK (status IN ('running', 'done', 'failed')),
  error TEXT,
  created_by TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
-- The ways an account signs in besides its password (VISION Amendment 8): one Google identity and one
-- Telegram identity at most. An account made with one of them has no password ("none").
CREATE TABLE IF NOT EXISTS identities (
  provider TEXT NOT NULL CHECK (provider IN ('google', 'telegram')),
  subject TEXT NOT NULL,
  account_id TEXT NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
  created_at TEXT NOT NULL,
  PRIMARY KEY (provider, subject),
  UNIQUE (account_id, provider)
);
