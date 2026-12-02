Superseded by VISION.md

# Lonora

نظام وكلاء تداول بالذكاء الاصطناعي دائمين، بخادم Python وتطبيق Android أصلي (Flutter، في `apps/android`). المحادثة هي مساحة العمل: قائمة الوكلاء والمجموعات، محادثة مستمرة لكل وكيل، وهوية كل وكيل وذاكرته ومهامه المجدولة. تشغيل الوكلاء يبقى على الخادم عند إغلاق التطبيق.

إشعارات المصادر والتراخيص في [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

الواجهات المولَّدة (lonora-ui v2) يركّبها الوكيل نفسه داخل المحادثة من مكونات نظام التصميم الواحد، وتُعرض أصليًا في تطبيق Android. تفاصيل الصيغة والتحقق والإرسال والحفظ في [docs/genui.md](docs/genui.md).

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

## توصيل النماذج والصوت والتداول

افتح إعدادات النظام لإضافة مفاتيح المزودين إلى مخزن الخادم المشفر واختيار التوجيه العالمي. المزودون المعتمدون: OpenAI وAnthropic وDeepSeek وZ.ai وOpenRouter. نماذج كل مزود قائمة ثابتة تأتي مع Lonora وتتغير مع إصداراته فقط (قائمة Rakazo من حزمة `@earendil-works/pi-ai` 1.6.0)؛ لا يُسأل أي مزود عن قائمة نماذجه، إلا نقطة النهاية المتوافقة مع OpenAI التي يملكها المالك. إنشاء الوكيل يحتاج الاسم والصورة واللون فقط؛ تعليماته مستقلة، وإعداد النماذج عالمي.

يمكن لصاحب اشتراك ChatGPT Plus أو Pro استخدامه على Lonora Cloud. يفتح تسجيل الدخول الرسمي من OpenAI ‏(Sign in with ChatGPT) من البطاقة السرية في المحادثة، ويلصق في البطاقة عنوان الصفحة التي يصل إليها بعد الموافقة. تبقى رموز الدخول مشفّرة في نسخته ولا يراها الوكيل.

Owners with ChatGPT Plus or Pro can use their plan on Lonora Cloud. Open Sign in with ChatGPT from the Secret card in chat, sign in with OpenAI and paste the address the browser reaches after approval into the card. The owner’s tokens are encrypted in their installation and kept out of the agent's context.

[مسار الصوت](docs/GPT_LIVE.md) يستخدم GPT-Live وWebRTC مباشرةً؛ يتطلب مفتاح OpenAI يملك وصولًا إلى Live API، وتُفوّض المهام إلى نفس وكيل Lonora والمحادثة والأدوات. يتطلب التداول حساب MetaApi فعليًا أو بيانات محاكاة مستوردة صراحة. ضوابط OFF/ON والإيقاف الطارئ وسجل العمليات والمصالحة تُطبق على الخادم. لا يتضمن المشروع مفاتيح مزود أو حساب وسيط أو بيانات أسعار افتراضية.

## تطبيق Android

```sh
cd apps/android
flutter pub get --enforce-lockfile
flutter analyze
flutter test
flutter build apk --debug
```

تطبيق Flutter أصلي (الحزمة `ai.lonora.android`، Android 8.0 / API 26 فأحدث)، وهو عميل فقط: الوكلاء والجداول ومفاتيح المزودين وقرارات التداول تبقى على الخادم، ولا يحفظ الهاتف أي سر لمزود أو وسيط. جلسة الهاتف محفوظة في Android Keystore وقابلة للإبطال من الخادم. البناء الموقّع وتحديثات التطبيق واختبارات الخادم الحقيقي في [apps/android/README.md](apps/android/README.md)، والبنية في [apps/android/ARCHITECTURE.md](apps/android/ARCHITECTURE.md).

## التحقق والنشر

```sh
bash scripts/build.sh
bash scripts/migrate.sh
bash scripts/gate.sh
```

يشمل البناء Ruff وPyright وفحوص السياسة ومرجع الأدوات وكتالوج الواجهات المولَّدة، وBiome وفحص أنواع حزم TypeScript المشتركة (`packages/core` و`packages/contracts` و`packages/ui-tokens`). `scripts/gate.sh` هي البوابة الواحدة قبل كل دمج، ويشغلها CI نفسها: البناء، ثم pytest كاملًا وفحوص الأساس كلٌّ على قاعدة جديدة، ثم اختبارات TypeScript في `tests/core`. تحتاج `LONORA_DATABASE_URL` لخادم PostgreSQL غير إنتاجي يسمح دوره بإنشاء القواعد، وتحذف ما أنشأته عند انتهائها؛ التجهيز لمرة واحدة في رأس الملف. فحوص تطبيق Android منفصلة (`flutter test`، وفي CI ‏`.github/workflows/android.yml`). اختبارات CI الوظيفية تستخدم PostgreSQL ونماذج اختبار صريحة، وليست دليلًا على اتصال حسابات مزود أو وسيط حقيقية.

التثبيت على خادم إنتاج، والتحديث بأمر `lonora update` مع الرجوع التلقائي، والنسخ الاحتياطية المشفرة واختبار استعادتها: راجع [docs/operations.md](docs/operations.md).

تعريف الإنتاج الوحيد هو `infra/compose/docker-compose.prod.yml`، ويُثبَّت ويُحدَّث فقط بالمثبّت والأمر `lonora` من صورة الخادم المثبّتة ببصمتها؛ لا يوجد مسار نشر بالبناء من المصدر على الخادم. صورة الخادم تشمل Python وصفحة رسم الرسوم البيانية (`apps/chart-renderer`)؛ تطبيق Android يُبنى بصورة مستقلة. لا تشغل أدوات تقوية المضيف على بيئة التطوير السحابية.

اختبارات العملاء والبث المحفوظة في المستودع:

```sh
pnpm test:clients
pnpm test:streaming
```

تتطلب هذه الأوامر تعيين `LONORA_DATABASE_URL` صراحة لقاعدة PostgreSQL مهاجرة ينتهي اسمها بـ `_ci` أو `_test` أو `_verify`، وترفض قاعدة التشغيل. عند استخدام حساب اختبار موجود، اضبط `LONORA_UI_TEST_EMAIL` و`LONORA_UI_TEST_PASSWORD` في بيئتك الخاصة. تُستخدم بيانات CI الاختبارية فقط افتراضيًا، ولا توجد كلمة مرور تشغيل افتراضية. التقاطات الرسوم البيانية الحقيقية في الاختبارات تستخدم Chromium مثبتًا يُحدَّد عبر `LONORA_UI_TEST_BROWSER_PATH`، أو متصفح Playwright المثبت بواسطة `.venv/bin/python -m playwright install chromium`.

تُحفظ معاينة الرد الجاري مع رقم دور النموذج وسياج العامل وتسلسل المقاطع، وتستعيدها الواجهة بعد التحديث أو إعادة الاتصال. لا يزيل وصول الرد النهائي الرسائل الأقدم التي حمّلتها. طلبات البوتات ونتائجها تظهر في المحادثتين المستمرتين، وتستعيد خدمة المصالحة النتائج إذا انقطع العامل بعد إكمال المهمة. `test:streaming` يتحقق من هذه الضمانات على PostgreSQL.
