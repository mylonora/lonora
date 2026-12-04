# Lonora Cloud

Lonora Cloud runs one isolated Lonora installation for each customer and manages all of them
from one place: the company website, the customer's portal account, and the staff admin
panel. Customers use the Android app; their installation keeps its own database, keys and
computer.

- Customers register on the website; staff approve them, verify the first subscription
  payment and activate their installation.
- Customers connect any number of MetaTrader 5 accounts in chat with the account number,
  server and password. The company pays MetaApi for every connection.
- The company manages the models, providers and keys in the admin panel. Customers pay a
  monthly subscription plus a prepaid model balance, both by USDT (TRC-20) transfer that
  staff verify; every model call is charged to the balance.

## Files

| File | Purpose |
|---|---|
| [DECISIONS.md](DECISIONS.md) | Current Lonora Cloud decisions, standing rejections, and open company and legal decisions. |
| [Cloud site runbook](../../cloud/site/README.md) | Host setup, activation, releases, site, admin panel, billing and backups. |
| [Architecture](../ARCHITECTURE.md) | The installation and its link to Lonora Cloud. |

## Working on Cloud

1. Read `VISION.md`, `AGENTS.md`, `docs/ARCHITECTURE.md` and the decisions.
2. Keep the site and the admin panel under `cloud/`, outside the installation image.
3. Preserve the installation's ownership and execution boundaries. The site verifies a customer
   to look up their installation; the installation checks its own sign-ins; the broker
   provisioner gives each installation a token scoped to its accounts; every order goes
   through the installation's execution door. The site holds the subscription and verifies
   payments; the installation holds the ledger and the billing hold.
4. Use fakes and fixtures for testing. Keep credentials and customer data out of logs and
   commits.
5. Design and check customer-facing interfaces in Arabic and right to left first.
