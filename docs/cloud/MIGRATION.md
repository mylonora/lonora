# الانتقال إلى Lonora الجديدة (لكل عميل)

ينقل المشغّل كل عميل وحده (الخطة: `docs/plans/lonora-plan.md` في Lonora الجديدة، الخطوة P8). الترتيب ثابت: التصدير، ثم القطع في النسخة القديمة مباشرة بعده كي لا يضيع ما يكتبه الوكلاء بينهما، ثم خطوات التطبيق الجديد. لا يتداول أي حساب على النظامين معاً.

الأسماء على خادم Lonora Cloud، حيث `H` اسم العميل (تُعرض كلها بالأمر `sudo docker ps --filter name=lonora-$H-`):

```
H=<الاسم>
C=lonora-$H-api
G=lonora-$H-gateway-1
```

النسخة التي يستضيفها صاحبها تستخدم الأوامر نفسها في حاويتي api وgateway لديها.

## 1. التصدير

```
sudo docker exec $C lonora-api --export /tmp/lonora-export
sudo docker cp $C:/tmp/lonora-export ./lonora-export-$H
sudo docker exec $C rm -rf /tmp/lonora-export
```

- يقرأ فقط ولا يكتب شيئاً في قاعدة البيانات. `--agent <المعرّف>` يصدّر وكيلاً واحداً.
- لكل وكيل أرشيف `<الاسم>-<أول 8 من المعرّف>.zip` بصيغة مجلد OpenClaw، وهي صيغة الاستيراد الوحيدة في التطبيق الجديد التي تحمل المهارات ووثائق الذاكرة. فيه: `IDENTITY.md` (الاسم والوصف)، و`AGENTS.md` (التعليمات)، و`MEMORY.md`، و`USER.md` (ملف المالك)، و`skills/<الاسم>/SKILL.md`، و`cron/jobs.json` (المهام المجدولة، وكلها متوقفة)، و`memory/conversations-YYYY-MM.md` (محادثاته، وثيقة لكل شهر).
- تبقى كل مهمة مجدولة على مواعيدها: الفاصل اليومي أو الأسبوعي يصير موعداً ثابتاً بتوقيت UTC من موعدها التالي. وما لا مقابل له في التطبيق الجديد (كل 90 دقيقة مثلاً، أو كل يومين، أو مرة واحدة لم تأتِ بعد) يُكتب بنصه وموعده في `memory/routines-to-recreate.md`، ويطبعه الأمر.
- `trade-journal.csv` سجل الصفقات كله. يبقى السجل أيضاً في التطبيق القديم.
- لا يدخل أي سر: كل قيمة محفوظة تُستبدل باسمها (`[secret:الاسم]`)، وكل نص بشكل مفتاح يصير `[redacted]`.
- يطبع الأمر ما قصّه أو تركه ليبقى ضمن حدود الاستيراد، مثل أقدم الأشهر.
- لا يُنقل: التفويضات، والمهام، ومراقبات السوق، ومحادثات المجموعات وسلاسل العمل، ونتائج الأدوات، والمهارات المدمجة، وملفات حزم المهارات، ومساحة العمل.
- في الأرشيفات بيانات العميل الخاصة: سلّمها له بطريق آمن، واحذفها بعد الاستيراد.

## 2. القطع في النسخة القديمة

```
sudo docker exec $C lonora-api --cutover --dry-run
sudo docker stop $G
sudo docker exec $C lonora-api --cutover
sudo docker start $G
sudo docker exec $C lonora-api --cutover --dry-run
```

- الأمر الأول يعرض ما سيحدث ولا يغيّر شيئاً. الأخير يجب أن يقول `Nothing to do`.
- القطع يوقف كل الوكلاء، ويطفئ كل حساب MetaApi في النسخة (حساب المحاكاة يبقى)، ويحذف قيم الوسيط منها: رمز MetaApi وسجل صلاحيته وكلمات المرور المحفوظة. ثم يضع العلامة `metaapi_cutover` فلا تطلب النسخة رمزاً من خدمة الربط بعدها أبداً، ويسجّل الحدث `broker.cutover`.
- لا يرسل شيئاً إلى MetaApi ولا إلى الوسيط: تبقى الحسابات كما هي ليستخدمها التطبيق الجديد. ولا يمس رمز الشركة، فهو في الموقع وحده.
- يُرفض دون أي تغيير ما دامت عملية بلا نتيجة مؤكدة، أو بطاقة ما زالت تربط حساباً أو تحذفه. انتظر ثم أعد الأمر. وإن توقف في منتصفه (`Stopped: ...`) فأعده بعد زوال السبب، فهو يكمل من حيث توقف.
- إيقاف gateway يغلق اتصاله بـ MetaApi ويمنع تجديد الرمز أثناء القطع. وبعد تشغيله لا يفتح اتصالاً، فالحسابات مطفأة.

ما يبقى بعده:

- الرمز المحصور يبقى صالحاً عند MetaApi حتى ينتهي (14 يوماً على الأكثر)، لكن لا شيء في النسخة يحمله. والنسخ الاحتياطية الليلية تحفظ نسخة منه 7 ليالٍ.
- رمز MetaApi الذي أدخله المالك بنفسه يُحذف من النسخة فقط، ويستطيع إلغاءه من metaapi.cloud إن أراد.
- لا تراجع: خدمة الربط متوقفة لهذه النسخة نهائياً.

## 3. في التطبيق الجديد

1. **الوكلاء:** من قائمة الوكلاء «Import an agent» ثم «OpenClaw» ثم «Choose backup» واختر أرشيف الوكيل، ثم راجع واضغط «Create». في مراجعة الوكيل الأول اختر لـ `USER.md` «All bots» (أي المساحة، فالاختيار المبدئي «Only this bot»)، ثم ألغِ اختياره عند استيراد بقية الوكلاء.
2. **الحسابات:** يربط المالك كل حساب. حساب Lonora Cloud يُعاد استخدامه بعد تحديث كلمة المرور وإعادة النشر، فيتحقق منه الوسيط من جديد. الحساب على رمز المالك الخاص يُربط من جديد.
3. **الموافقات:** يختار المالك وضع الموافقة والقواعد لكل وكيل، فالتفويضات لا تُنقل.
4. **المهام المجدولة:** تصل متوقفة، فيراجعها المالك ويشغّلها، ويعيد إنشاء ما في وثيقة الذاكرة `routines-to-recreate` إن وُجدت.

## English

Per customer, in this order, with the cutover right after the export, and no account trades on both systems. The commands are the ones above: `--export DIR` (read-only; `--agent ID` for one agent) writes one OpenClaw-home zip per agent and `trade-journal.csv`, with every stored value replaced by `[secret:NAME]` and key-shaped text by `[redacted]`. Each routine keeps its times (a daily or weekly interval becomes a fixed UTC time from its next run); one the new app has no schedule for (every 90 minutes, every 2 days, a one-off still to come) goes with its prompt into `memory/routines-to-recreate.md`, and the command prints it. Copy it out with `docker cp`, delete it in the container, and delete the copies once the owner has imported them. `--cutover --dry-run` prints the plan and changes nothing. With the gateway stopped, `--cutover` pauses every agent, switches off every MetaApi connection, deletes the installation's broker values and writes `metaapi_cutover`, so the installation never asks the provisioning service for a token again, and records a `broker.cutover` event. It sends nothing to MetaApi, the broker or the provisioning service, and refuses, changing nothing, while an operation has no confirmed outcome or a card is still connecting or removing an account. Stopping the gateway closes its MetaApi connections and keeps a token renewal from landing midway; started again, it opens none, since the accounts are off. Then confirm that a dry run says `Nothing to do`. The narrowed token stays valid at MetaApi until it expires (14 days at most) and in nightly backups for 7 nights; an owner's own token is deleted here only. In the new app: import each archive (Import an agent, OpenClaw, Choose backup; in the first agent's review set `USER.md` to All bots, the Space, since it starts on Only this bot, and untick it for the rest), connect the accounts, choose the approval mode and rules, then turn routines on and recreate any in `routines-to-recreate`.
