> **Archived — not authoritative.** This document describes Lonora before the Rakazo-based
> transformation. It was superseded on 2026-12-04 by `docs/ARCHITECTURE.md`, `VISION.md`,
> `AGENTS.md` and the package in `docs/transformation/`. Nothing here requires keeping,
> restoring or extending a system those documents delete. Financial guarantees it describes
> that still hold are restated in `docs/transformation/10_*` and enforced by tests.

# Lonora Cloud customer journey

| الخطوة | ما يراه العميل | المرجع |
|---|---|---|
| التسجيل | ينشئ حساباً على الموقع بالبريد وكلمة المرور أو باستخدام Google أو Telegram، ثم يرى حالة طلبه. | D46، D50 |
| الموافقة والتفعيل | يوافق الموظف على الطلب ويفعّل النسخة الخاصة بالعميل من لوحة الإدارة. تظهر للعميل حالة التفعيل على الموقع. | D46، D48 |
| الدفع إن ظهر | إذا فعّل المشغّل خيار الدفع على الموقع، يرسل العميل معرّف التحويل من صفحة حسابه. | D39، [دليل الموقع](../../cloud/site/README.md) |
| تثبيت التطبيق | يحمّل تطبيق أندرويد من الموقع. | D49، [دليل الموقع](../../cloud/site/README.md) |
| الدخول | يسجّل العميل الدخول بالطريقة نفسها. يصل التطبيق إلى نسخته من دون كتابة عنوان الخادم، وتتحقق النسخة من تسجيل الدخول. | D7، D50 |
| ربط مزوّد نموذج | يقدّم العميل مفتاح API في بطاقة سرية. تضيف المرحلة الخامسة من خطة العمل الاشتراكات وخيارات اختيار الحساب والنموذج لكل وكيل. | D6، D41، D52–D54 |
| ربط حساب تداول | يطلب من Lonora ربط حساب MetaTrader 5 في المحادثة. يرسل الرقم والخادم، ويكتب كلمة المرور في البطاقة السرية. | D27، D30، D31 |
| ربط حسابات إضافية | يكرّر الخطوة لكل حساب يريد ربطه. يمكنه ربط أي عدد من الحسابات، والمشغّل يدفع تكلفة الاتصالات لـMetaApi. | D28، VISION Amendment 11 |
| عمل الوكلاء | يكلّف العميل وكلاءه بالمهام. تظهر طلبات الموافقة على التداول في التطبيق بحسب وضع الوكيل. يمكنه ربط Telegram لمتابعة قنوات يختارها. | VISION §4 و§11، D51 |
