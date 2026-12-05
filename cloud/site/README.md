# Lonora Cloud website: registration, approval and activation

The company website, the customer's portal account and the staff admin panel (docs/cloud/DECISIONS.md D46). Billing follows D55–D61. Since D48 everything runs on **one server**: the website, the admin panel, the build of each release and every customer's own installation.

- `cloud/site/`: the pages (`public/`), the handlers (`functions/`), the database tables (`schema.sql`) and the tests.
- `cloud/host/`: what runs them on the server. `server.mjs` (the website), `compose.yml` (shared: Caddy with automatic TLS, PostgreSQL, SearXNG), `customer.yml` (one customer's Lonora), `customer.sh` (create, update, remove, release), `Caddyfile`, `lonora-site.service`.

The Cloud site runs from this repository. The Lonora image excludes `cloud/` (`VISION.md`, A hosted service).

## بالعربية

**ما يفعله:** الزائر ينشئ حساباً (الاسم، البريد، كلمة المرور، الدولة، اللغة، والموافقة على الشروط وإفصاح المخاطر) فيبقى «بانتظار الموافقة». من لوحة الإدارة توافق أو ترفض بسبب يراه العميل. زر **«تفعيل بضغطة واحدة»** ينشئ نسخة Lonora الخاصة بالعميل على الخادم نفسه في أقل من دقيقة: قاعدة بيانات ودور خاصان به، ومفتاح تشفير خاص به، وخادم Lonora وعامله، وعنوانه `اسمه.lonora.app` بشهادة TLS تلقائية. ويصبح حساب الموقع مالك نسخته بكلمة المرور التي سجّل بها (D7)، فيرى العميل «افتح في التطبيق» ويدخل بنفس البريد وكلمة المرور، دون تسجيل ثانٍ. كل قرار يُسجَّل باسم الموظف. الشركة لا تدخل إلى نسخة العميل. وتدير الشركة نماذج الذكاء الاصطناعي ومزوّديها ومفاتيحها مركزياً من لوحة الإدارة، ولا يضع العميل أي مفتاح.

### مرة واحدة: تجهيز الخادم (Hostinger KVM 4، Ubuntu 24.04)

1. **النطاق:** عند مزوّد النطاق سجلّا A إلى عنوان الخادم: `lonora.app` و`*.lonora.app`.
2. **الأدوات:**
   ```
   curl -fsSL https://get.docker.com | sudo sh
   curl -fsSL https://deb.nodesource.com/setup_22.x | sudo bash - && sudo apt-get install -y nodejs git
   sudo git clone https://github.com/mylonora/lonora /srv/lonora/src
   ```
3. **إعدادات الخادم** في `/srv/lonora/host.env`: `BASE_DOMAIN=lonora.app` و`SITE_DOMAIN=lonora.app` و`ACME_EMAIL=بريدك`.
4. **دخول الموظفين:** لكل موظف سطر «البريد ثم البصمة» في `/srv/lonora/caddy/staff`. البصمة من:
   ```
   sudo docker run --rm -it caddy:2.10-alpine caddy hash-password
   ```
5. **إعدادات الموقع** في `/srv/lonora/site.env` (لا يقرؤها غير الجذر): `SITE_ORIGIN=https://lonora.app`، `BASE_DOMAIN=lonora.app`، `ADMIN_EMAILS=` (البريد نفسه، وبينها فاصلة)، و`TERMS_VERSION` و`RISK_VERSION` و`PRIVACY_VERSION`، و`SETTINGS_KEY=` من الأمر `openssl rand -base64 32` (يشفّر به الموقع المفاتيح التي تلصقها في لوحة الإدارة؛ احتفظ بنسخة منه، فبدونه لا تُقرأ).
6. **التشغيل:**
   ```
   sudo /srv/lonora/src/cloud/host/customer.sh init
   sudo /srv/lonora/src/cloud/host/customer.sh release <رقم الالتزام الكامل>
   ```
   الأول يشغّل الخدمات المشتركة والموقع. الثاني يبني صورة Lonora مرة واحدة.

### مفاتيح المشغّل (مرة واحدة، ثم عند تغييرها)

كل مفتاح أو معرّف تزوّده الشركة يُلصق في لوحة الإدارة فقط، في قسم **«مفاتيح المشغّل»** أعلى الصفحة، ولا يدخله العميل أبداً. المفتاح السري يُحفظ مشفّراً ولا يُعرض بعد حفظه؛ تظهر حالته فقط («محفوظ» وتاريخه). لحذفه احفظ قيمة فارغة.

- **رمز MetaApi الخاص بالشركة:** من حساب الشركة على metaapi.cloud (صفحة API access token). الصقه في «رمز MetaApi الخاص بالشركة» واضغط «حفظ». بعده يربط كل عميل حسابه MT5 من المحادثة برقم الحساب والخادم وكلمة المرور فقط، دون رمز. كلمة المرور تمر مرة واحدة إلى MetaApi ولا تُحفظ عندنا. الموقع وحده يقرأ رمز الشركة، ولا يصل إلى أي نسخة؛ تأخذ كل نسخة رمزاً مقيّداً بحساباتها هي، صالحاً 14 يوماً ويتجدد كل 3 أيام. ويرى العميل كل استخدام في صفحة حساب التداول في التطبيق.
- **النسخ الموجودة قبل هذا:** `sudo customer.sh update <الاسم>` لكل عميل (أو إصدار جديد بـ `release`) يعطي نسخته مفتاحها لخدمة الربط. النسخة التي ربط صاحبها حسابه برمزه الخاص تبقى كما هي.
- **الدخول بـ Google:** في Google Cloud Console أنشئ مشروعاً، ثم من «APIs & Services ← Credentials» عميلَي OAuth: الأول من نوع **Web application** وأضف في «Authorized JavaScript origins» عنوان الموقع (`https://lonora.app`)، والثاني من نوع **Android** باسم الحزمة `ai.lonora.android` وبصمة SHA-1 لمفتاح توقيع التطبيق (من `keytool -list -v -keystore /srv/lonora/keys/android-upload.p12`). الصق **Web client ID** (ينتهي بـ `apps.googleusercontent.com`) في «معرّف عميل Google». يصل إلى كل النسخ تلقائياً.
- **الدخول بـ Telegram:** من @BotFather أنشئ بوتاً للدخول (`/newbot`)، ثم `/setdomain` واكتب `lonora.app` (لزر الدخول في الموقع)، ثم من «Bot Settings ← Configure Mini App» فعّل التطبيق المصغر بالعنوان `https://lonora.app/telegram/` (لدخول التطبيق). الصق رمز البوت في «رمز بوت الدخول في Telegram» واسمه (دون @) في «اسم بوت الدخول في Telegram». الرمز يبقى في الموقع فقط؛ النسخ تأخذ رقم البوت العام وحده.
- **قراءة قنوات Telegram من حساب العميل:** ادخل my.telegram.org بحساب Telegram خاص بالشركة، ثم «API development tools» وأنشئ تطبيقاً. الصق **api_id** في «Telegram API ID» و**api_hash** في «Telegram API hash». يصلان إلى كل النسخ تلقائياً؛ كل عميل يربط حسابه هو من هاتفه.
- **مفاتيح مزوّدي النماذج:** في أسفل «مفاتيح المشغّل» اكتب اسماً للمزوّد (مثل `anthropic`) والصق مفتاح الشركة عنده، ثم «إضافة مفتاح مزوّد». يصل إلى كل النسخ باسم `LONORA_PROVIDER_KEY_ANTHROPIC` ولا يظهر بعد حفظه. احفظ المفتاح قبل إعدادات الفوترة التي تسمّيه؛ الموقع يرفض العكس.
- **إعدادات الفوترة:** في قسم «إعدادات الفوترة» نص JSON واحد: سعر الاشتراك الشهري، باقات الشحن، الهامش، الحد الأدنى للرصيد، والنماذج (كل نموذج بسعر تكلفته واسم مفتاحه). كل حفظ نسخة جديدة تصل إلى كل نسخة عند مزامنتها التالية. الخطأ يذكر اسم الحقل فقط. قبل أول حفظ لا يعمل أي نموذج عند العملاء.
- **مرة واحدة بعد هذا التحديث:** `sudo customer.sh init` لكي يسمح الخادم للموقع بتحديث العملاء بهذه الإعدادات (`customer.sh settings`)، ثم `sudo customer.sh app-release <الالتزام>` لكي يحمل التطبيق عنوان Lonora Cloud ولا يسأل عن خادم.

### كل يوم

- **طابور المدفوعات:** كل تحويل أرسله عميل (الشهر الأول من صفحة حسابه، أو اشتراك وشحن من تطبيقه) ينتظر هنا. تحقّق منه على tronscan.org ثم «تأكيد» (يضيف شهراً أو يضيف الرصيد) أو «رفض» بسبب. وفي تفاصيل كل حساب قسم «الفوترة»: اشتراكه ورصيده كما أبلغت نسخته، وتصحيح الرصيد بسبب، وإلغاء الاشتراك.
- **مراجعة الحسابات:** `https://lonora.app/admin`. موافقة، أو رفض بسبب، ثم **تفعيل بضغطة واحدة** (بعد تأكيد دفع الشهر الأول). إن فشل التفعيل يُحذف ما أُنشئ، ويظهر السبب وزر **إعادة المحاولة**. التفعيل اليدوي بعنوان ورابط ما زال متاحاً.
- **إصدار جديد لكل العملاء:** `sudo /srv/lonora/src/cloud/host/customer.sh release <رقم الالتزام>`: بناء واحد، ثم ينتقل كل عميل في ثوانٍ.
- **مساحة العمل والمتصفح** يعملان عند الطلب بحد 1 GiB لكل منهما. يشغّلها الأمر `customer.sh workspace <الاسم> start` ويوقفها `stop`.
- **إيقاف مؤقت:** يخص حساب الموقع فقط، ولا يمس صفقاته ولا وكلاءه (التعديل 3، البند 9).
- **حذف شخص بطلبه:** «حذف بطلبه» يحذف الحساب، ونسخته بكل بياناتها إن وُجدت. يبقى في السجل أثر مشفّر فقط.
- **تصدير CSV:** تُعطَّل الخلايا التي قد تعمل كمعادلة.
- **نسخة من قائمة الحسابات:** `sudo sqlite3 /srv/lonora/site/site.db ".backup /root/lonora-site.db"`.

الاتساع: نحو ستة عملاء براحة وثمانية على الأكثر، ثم يُرفع الخادم إلى KVM 8. يُقاس استهلاك الذاكرة الحقيقي على الخادم قبل أول عميل.

## English

**What it does:** a visitor registers and waits as `pending`. Staff approve or reject in the admin panel. **"Activate in one click"** runs `customer.sh create <handle>`, which in under a minute creates the customer's own database and role in the shared PostgreSQL, an env file (mode 600) with the customer's own encryption key and database password, the customer's Lonora server and worker from the current release image, the website account as its owner (with the password the customer signed up with, D7), and the route `https://<handle>.<BASE_DOMAIN>` in Caddy. It waits until `/ready` answers there. The account then turns active and the customer sees "Open in the app" and signs in with the same email and password: there is no second sign-up. If any step fails, `customer.sh remove` undoes it, the account returns to `approved` with the script's message, and "Retry" appears.

### One-time host setup

The Arabic steps above, in short: A records for `lonora.app` and `*.lonora.app`; Docker, Node 22 and git; the repository in `/srv/lonora/src`; `host.env` (`BASE_DOMAIN`, `SITE_DOMAIN`, `ACME_EMAIL`, optional `WORKSPACE_DISK`, default `10g`); one `email bcrypt-hash` line per staff member in `/srv/lonora/caddy/staff`; `site.env` (`SITE_ORIGIN`, `BASE_DOMAIN`, `ADMIN_EMAILS`, Turnstile keys, document versions, and `SETTINGS_KEY` from `openssl rand -base64 32`, which seals the keys pasted in the admin panel: keep a copy, without it they cannot be read); then `customer.sh init` and `customer.sh release <full commit id>`.

`init` widens Docker's network pools once (`/etc/docker/daemon.json`: 256 networks of /24 in `10.201.0.0/16`, since the default of about 30 would stop new customers after nine or ten), starts the shared services, creates the `lonora-site` user, installs `lonora-site.service` and the nightly `lonora-backup.timer`, and allows the site to run `customer.sh create *`, `customer.sh remove *`, `customer.sh settings` and `customer.sh workspace * start` (`/etc/sudoers.d/lonora-site`). The website listens only on a Unix socket that Caddy reaches.

### Operator keys

Every key and identifier the company supplies is pasted in the admin panel only, under **«مفاتيح المشغّل»**, never by a customer. A secret one is sealed with `SETTINGS_KEY` and never shown again; the panel shows only whether it is set and when, and the audit names the setting, never its value.

- **The company MetaApi token** (`metaapi_token`): with it, customers connect an MT5 account in chat with the account number, server and password only (`VISION.md`, Standing owner decisions). The broker service (`functions/api/broker.js`) is its only reader: each installation calls it with its own key (`customer.sh` writes the key into the installation's `.env` and its SHA-256 into `/srv/lonora/broker-keys/<handle>`) to create, deploy, undeploy, update and remove its own MetaApi accounts, and gets back a token narrowed to them (14 days, renewed every 3 days). The password passes once, in memory, to MetaApi; every call is audited (time, installation, operation, account, result) and the owner sees the list in the app. `customer.sh update <handle>` gives an older installation its key; one whose owner entered their own MetaApi token keeps using it.

### Sign-in with Google and Telegram

The app carries the site's address (`customer.sh app-release` builds it with `LONORA_CLOUD_URL`), so sign-in asks for no server. `/api/app/locate` answers the account's state and, once active, its installation's address, after an email and password, a Google ID token or Telegram Mini App data; the installation then checks the sign-in itself. The website's own sign-up and sign-in offer the same three ways. Settings in the admin panel: `google_client_id` (public; delivered to installations as `LONORA_GOOGLE_CLIENT_ID` and published by `/api/config`), `telegram_bot_token` (secret, this site only; installations get only the bot's public id, `LONORA_TELEGRAM_LOGIN_BOT_ID`) and `telegram_bot_username` (public). Saving a delivered setting writes `/srv/lonora/site/operator.env` and runs `customer.sh settings`, which merges only those names into every customer's `.env` and restarts it. The bot's Mini App (BotFather) is `https://<SITE_DOMAIN>/telegram/`; its domain for the login widget is the site's. An installation keeps its owner's website account in step through `/api/installation` (a new password as the site's own hash, a sign-in way added or removed), with its own key.

### The owner's own Telegram account

Each owner may link their own Telegram account in the app (Settings → Integrations → Telegram account) so their agents can read and watch the broadcast channels they choose. The application identity comes from my.telegram.org (API development tools): `telegram_api_id` (public) and `telegram_api_hash` (secret) in the admin panel, delivered to every installation as `LONORA_TELEGRAM_API_ID` and `LONORA_TELEGRAM_API_HASH` by `customer.sh settings`. They identify the application, not an owner; the owner's Telegram session stays in their own installation's vault.

### Daily use

- **Billing (docs/transformation/07 §4.10):** a monthly subscription plus a prepaid balance, paid in USDT on TRON (TRC-20) to the wallet set under «الدفع بـ USDT». Prices, top-ups, margin and the models come from the versioned billing config under «إعدادات الفوترة»; each model names its provider key (`LONORA_PROVIDER_KEY_<NAME>`, a sealed operator setting delivered by `customer.sh settings`). A waiting customer sends the first month's transfer id from the account page; an owner pays a month or a top-up from the app (`/api/installation` `payment_submit`). Staff check each transfer on tronscan.org in «طابور المدفوعات» and verify or reject it. Each installation pulls its subscription, a newer config and the verified top-ups and balance corrections with `billing_sync`, and keeps its own ledger. One transfer id pays once. Billing never suspends or deletes an installation.
- **Activate:** the admin panel. If the panel cannot, `sudo customer.sh create <handle>` (nothing on stdin) prints a one-time setup link for a manual activation.
- **Ship a release:** `sudo customer.sh release <git ref>` builds the image once (`infra/compose/build-from-source.sh`, capped at 2 CPUs and 3 GB) and switches every customer with `update`. Each Lonora runs its migrations as it starts.
- **Workspace and browser.** Both start on demand with a 1 GiB limit each. Use `customer.sh workspace <handle> start|stop` to start or stop them by hand.
- **Delete on request:** removes the account and, with confirmation, the customer's installation and data (`customer.sh remove`).
- **Android app:** the app is built and signed on this host and served at `https://<SITE_DOMAIN>/download/` (`lonora.apk`, the versioned APK and `lonora-android.json`, the update manifest the installed apps read). Once: install Flutter 3.47.9, JDK 17 or 21 and the Android SDK (platform 36, build-tools 36) so that `flutter` is on root's PATH and `flutter doctor` finds the SDK, then `sudo customer.sh app-key` makes the signing key in `/srv/lonora/keys` (mode 700; the nightly backup keeps it; keep one more copy off the server, since without it no customer can update). Each release: `sudo customer.sh app-release <git ref>`.
- **Backups:** every night at 02:17 UTC, `customer.sh backup` writes `/srv/lonora/backups/<date>/` (mode 700): `postgres.sql.gz` (every customer's database and role), `site.db` (accounts and decisions) and `keys.tar.gz` (each customer's `.env` with its encryption key, `host.env`, `site.env`, `release.env`, `caddy/`). Without the keys the database copy cannot be read, so both are kept together. The last 7 nights stay on this disk; turn on the provider's server backup (Hostinger: weekly, in hPanel) for a copy off this disk. Backups exclude workspaces. Run it by hand any time: `sudo customer.sh backup`.
- **Restore:** stop the site and the customers, then `gunzip -c postgres.sql.gz | docker exec -i lonora-postgres psql -U postgres`, `tar -xzf keys.tar.gz -C /srv/lonora`, copy `site.db` to `/srv/lonora/site/` (owner `lonora-site`), and start everything again (`customer.sh update <handle>` for each customer).
- **New staff member:** add the line to `caddy/staff`, the email to `ADMIN_EMAILS`, then `docker exec lonora-caddy caddy reload --config /etc/caddy/Caddyfile` and `systemctl restart lonora-site`. The staff file must never be empty, or Caddy refuses its configuration.

### Security notes

- Staff sign in at Caddy (`basic_auth` on `/admin` and `/api/admin`). Caddy passes the name in `X-Staff-Email` and removes that header from every other request; the site also checks it against `ADMIN_EMAILS`.
- Customers are separated by database role (`REVOKE ALL … FROM PUBLIC`), by their own keys, and by container names on the shared networks. The database network has no route out. Each workspace runs behind its own network guard on its own fixed-size disk and cannot reach this host's addresses.
- Registration, sign-in, sessions, headers and logs work as before: same-origin POSTs, honeypot, rate limits, no account enumeration, hashed `__Host-` session tokens, and no body, email, password or token in any log. Cloudflare Turnstile is off by default (D48: no Cloudflare); setting `TURNSTILE_SITE_KEY` and `TURNSTILE_SECRET` turns it back on. Signups still wait for staff approval (D46).

### Tests

`npm test` runs 74 tests with Node's built-in runner: the site through `server.mjs` with an in-memory SQLite, and activation with the real `customer.sh` in dry-run mode (`--dry-run` prints every Docker and system command instead of running it; files go to `LONORA_HOST_HOME`). Turnstile is stubbed. The legal texts are drafts until counsel reviews them (D20).
