# Lonora

لونورا خدمة مستضافة لوكلاء متخصصين في تداول حسابات MetaTrader. يعمل الخادم بـ Python ويستخدم المالك تطبيق Android المبني بـ Flutter في `apps/android`. يواصل الوكلاء العمل على الخادم عند إغلاق التطبيق.

[رؤية المنتج](VISION.md) · [البنية](docs/ARCHITECTURE.md) · [قواعد المستودع](AGENTS.md) · [إشعارات المصادر والتراخيص](THIRD_PARTY_NOTICES.md)

## التشغيل المحلي

المتطلبات: Python 3.12، Node.js 22.22 أو أحدث، pnpm 11.25.0، وDocker مع Compose. أدوات تطبيق Android (Flutter وJDK وAndroid SDK) في [apps/android/README.md](apps/android/README.md).

```sh
bash scripts/install.sh
bash scripts/dev.sh
```

التثبيت يحفظ إعدادات `.env` الموجودة ويولد مفاتيح الإعداد والتشفير الناقصة محليًا. يبدأ أمر التطوير PostgreSQL، يطبق الترحيلات، ويشغل FastAPI على المنفذ 8000 والعامل المقيم. أدخل في تطبيق Android عنوان خادم يصل إليه الهاتف (HTTPS، أو HTTP لعنوان محلي فقط)، وأنشئ حساب المالك باستخدام `LONORA_BOOTSTRAP_TOKEN` الموجود في ملف `.env` الخاص. لا توجد كلمات مرور افتراضية أو تسجيل عام.

```sh
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/ready
```

تتحقق الجاهزية من قاعدة البيانات ونبض العامل المقيم. سجلات التشغيل في `.runtime/api.log` و`.runtime/gateway.log`.

## تطبيق Android

```sh
cd apps/android
flutter pub get --enforce-lockfile
flutter analyze
flutter test
flutter build apk --debug
```

تطبيق Flutter أصلي (الحزمة `ai.lonora.android`، Android 8.0 / API 26 فأحدث)، وهو عميل فقط: الوكلاء والجداول وقرارات التداول تبقى على الخادم، ولا يحفظ الهاتف أي سر لمزود أو وسيط. جلسة الهاتف محفوظة في Android Keystore وقابلة للإبطال من الخادم. البناء الموقّع وتحديثات التطبيق واختبارات الخادم الحقيقي في [apps/android/README.md](apps/android/README.md)، والبنية في [apps/android/ARCHITECTURE.md](apps/android/ARCHITECTURE.md).

## التحقق والنشر

```sh
bash scripts/build.sh
bash scripts/migrate.sh
bash scripts/gate.sh
```

يشمل البناء Ruff وPyright وفحوص السياسة ومرجع الأدوات وكتالوج الواجهات المولَّدة، وBiome وفحص أنواع حزم TypeScript المشتركة (`packages/core` و`packages/contracts` و`packages/ui-tokens`). `scripts/gate.sh` هي البوابة الواحدة قبل كل دمج، ويشغلها CI نفسها: البناء، ثم pytest كاملًا وفحوص الأساس كلٌّ على قاعدة جديدة، ثم اختبارات TypeScript في `tests/core`. تحتاج `LONORA_DATABASE_URL` لخادم PostgreSQL غير إنتاجي يسمح دوره بإنشاء القواعد، وتحذف ما أنشأته عند انتهائها؛ التجهيز لمرة واحدة في رأس الملف. فحوص تطبيق Android منفصلة (`flutter test`، وفي CI ‏`.github/workflows/android.yml`). اختبارات CI الوظيفية تستخدم PostgreSQL ونماذج اختبار صريحة، وليست دليلًا على اتصال حسابات مزود أو وسيط حقيقية.

التثبيت على خادم إنتاج، والتحديث بأمر `lonora update` مع الرجوع التلقائي، والنسخ الاحتياطية المشفرة واختبار استعادتها: راجع [أرشيف أدلة التشغيل](docs/archive/README.md).

تعريف الإنتاج الوحيد هو `infra/compose/docker-compose.prod.yml`، ويُثبَّت ويُحدَّث فقط بالمثبّت والأمر `lonora` من صورة الخادم المثبّتة ببصمتها؛ لا يوجد مسار نشر بالبناء من المصدر على الخادم. صورة الخادم تشمل Python وصفحة رسم الرسوم البيانية (`apps/chart-renderer`)؛ تطبيق Android يُبنى بصورة مستقلة. لا تشغل أدوات تقوية المضيف على بيئة التطوير السحابية.

اختبارات العملاء والبث المحفوظة في المستودع:

```sh
pnpm test:clients
pnpm test:streaming
```

تتطلب هذه الأوامر تعيين `LONORA_DATABASE_URL` صراحة لقاعدة PostgreSQL مهاجرة ينتهي اسمها بـ `_ci` أو `_test` أو `_verify`، وترفض قاعدة التشغيل. عند استخدام حساب اختبار موجود، اضبط `LONORA_UI_TEST_EMAIL` و`LONORA_UI_TEST_PASSWORD` في بيئتك الخاصة. تُستخدم بيانات CI الاختبارية فقط افتراضيًا، ولا توجد كلمة مرور تشغيل افتراضية. التقاطات الرسوم البيانية الحقيقية في الاختبارات تستخدم Chromium مثبتًا يُحدَّد عبر `LONORA_UI_TEST_BROWSER_PATH`، أو متصفح Playwright المثبت بواسطة `.venv/bin/python -m playwright install chromium`.

يتحقق `test:streaming` على PostgreSQL من استعادة الرد الجاري بعد إعادة الاتصال وحفظ الرسائل بعد اكتماله.
