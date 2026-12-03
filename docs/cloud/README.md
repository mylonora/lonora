# Lonora Cloud

يستخدم كل عميل تطبيق Lonora على أندرويد ونسخة خاصة به على خادم Lonora Cloud. يدير الموقع التسجيل والحساب، ويوافق الموظفون على الطلبات ويفعّلون النسخ من لوحة الإدارة. تتولى كل نسخة التحقق من دخول صاحبها وتحتفظ بقاعدة بياناتها ومفاتيحها ومساحة عملها الخاصة.

- يحمّل العميل التطبيق من الموقع ويسجّل الدخول بالبريد وكلمة المرور أو بحسابه في Google أو Telegram.
- يربط العميل في المحادثة أي عدد من حسابات MetaTrader 5. يكفي رقم الحساب وخادم الوسيط وكلمة المرور في البطاقة السرية. يدفع المشغّل تكلفة كل اتصال لـMetaApi.
- توفر خدمة الربط لكل نسخة رمزاً محصوراً بحساباتها. تنفّذ النسخة أوامر الوكلاء من خلال باب التنفيذ وفق وضع كل وكيل.
- يجلب العميل حسابات مزوّدي النماذج. مرحلة الاشتراكات في الخطة تضيف اختيار الحساب والنموذج ومستوى الاستدلال والبدائل لكل وكيل.

## Files

| File | Purpose |
|---|---|
| [DECISIONS.md](DECISIONS.md) | Current owner decisions, standing rejections, and open company and legal decisions. |
| [JOURNEY.md](JOURNEY.md) | Website registration, app sign-in, model access and broker connection. |
| [MIGRATION.md](MIGRATION.md) | Moving a customer to the new Lonora: agent export, trade journal CSV and the cutover. |
| [Lonora work plan](../plans/lonora-plan.md) | Current work, checks and owner checklist. |
| [Cloud site runbook](../../cloud/site/README.md) | Shared host configuration, activation, releases, site, admin panel and backups. |
| [PLAN.md](PLAN.md) | Original hosting design, with the current broker provisioning path in §3.8. |
| [PHASES.md](PHASES.md) | Original task breakdown. |
| [AMENDMENT-3-DRAFT.md](AMENDMENT-3-DRAFT.md) | Historical draft. The adopted amendments are in [VISION.md](../../VISION.md). |

## Working on Cloud

1. Read `VISION.md`, `AGENTS.md`, `CLAUDE.md`, the current decisions and the work plan.
2. Keep the Cloud site and admin panel under `cloud/`, outside the installation image.
3. Preserve the installation's ownership and execution boundaries. The site verifies a customer to look up their installation. The installation checks its own sign-ins. The broker provisioner manages the connection lifecycle and gives the installation a token scoped to its accounts. Each order goes through the installation's execution door.
4. Use fakes and fixtures for testing. Keep credentials and owner data out of logs and commits. Follow the work plan for local gates and merging.
5. Design and check owner-facing interfaces in Arabic and right-to-left first.
