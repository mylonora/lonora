// The text tables of the @lonora/core modules the app shows, first ported from the sources named
// above each table; this file is now their Android source. The wording is Lonora's own
// (identical on Web and Mobile); a change here goes into the TS source too. Each added
// language translates these texts in its own file, keyed by the English (see [coreTexts]).
// ignore_for_file: non_constant_identifier_names, constant_identifier_names

import '../languages.dart';
import 'text.dart';

/// packages/core/src/agent-permission-errors.ts:1 `messages`
const Map<String, CoreText> agentPermissionMessages = {
  'analysis': CoreText(
    en: 'This agent can analyze and monitor but cannot trade. Choose a broader permission to allow trading.',
    ar: 'يمكن لهذا الوكيل التحليل والمتابعة، لكن لا يمكنه التداول. غيّر صلاحياته للسماح بالتداول.',
  ),
  'approval': CoreText(
    en: 'Your approval is required for this specific financial action.',
    ar: 'هذه العملية المالية المحددة تحتاج إلى موافقتك.',
  ),
  'authorization': CoreText(
    en: 'The trading authorization is no longer valid. Review the current scope and authorize it again.',
    ar: 'تفويض التداول لم يعد صالحًا. راجع النطاق الحالي ووقّع تفويضًا جديدًا.',
  ),
  'scope': CoreText(
    en: 'This action is outside the signed trading scope. Review the account, markets and permitted actions.',
    ar: 'هذه العملية خارج نطاق التفويض الموقّع. راجع الحساب والأسواق والعمليات المسموح بها.',
  ),
  'limits': CoreText(
    en: 'A limit in the signed authorization prevents this action. Review its configured limits.',
    ar: 'أحد حدود التفويض الموقّع يمنع هذه العملية. راجع الحدود التي حددتها.',
  ),
  'state': CoreText(
    en: 'The current permissions could not be verified. Reload them before making changes.',
    ar: 'تعذّر التحقق من الصلاحيات الحالية. أعد تحميلها قبل إجراء تغييرات.',
  ),
};

/// packages/core/src/agent-permission-errors.ts:28 `categories`
const Map<String, String> agentPermissionCategories = {
  'agent_analysis_only': 'analysis',
  'trade_approval_required': 'approval',
  'account_authority_required': 'authorization',
  'account_authority_unavailable': 'authorization',
  'account_authority_changed': 'authorization',
  'account_authority_expired_or_used': 'authorization',
  'account_authority_activation_unconfirmed': 'authorization',
  'account_authority_scope_changed': 'scope',
  'account_authority_scope_mismatch': 'scope',
  'account_authority_action_forbidden': 'scope',
  'account_authority_manual_permission_required': 'scope',
  'account_authority_volume_limit': 'limits',
  'account_authority_symbol_volume_limit': 'limits',
  'account_authority_position_limit': 'limits',
  'account_authority_pending_limit': 'limits',
  'account_authority_action_limit': 'limits',
  'account_authority_equity_floor': 'limits',
  'agent_permission_state_invalid': 'state',
  'agent_permission_scope_mismatch': 'state',
};

/// packages/core/src/financial-boundary.ts:15 `messages`
const Map<String, CoreText> financialBoundaryMessages = {
  'broker_reconciliation_required': CoreText(
    en: 'A previous operation on this market still needs broker verification, so this request was not sent. Closing positions, cancelling pending orders and tightening stops remain available.',
    ar: 'عملية سابقة على هذا السوق ما زالت تحتاج إلى تحقق من الوسيط، لذلك لم يُرسل هذا الطلب. يبقى إغلاق المراكز وإلغاء الأوامر المعلقة وتقريب وقف الخسارة متاحًا.',
  ),
  'broker_reconciliation_pending': CoreText(
    en: 'A previous operation on this market still needs broker verification, so this request was not sent. Closing positions, cancelling pending orders and tightening stops remain available.',
    ar: 'عملية سابقة على هذا السوق ما زالت تحتاج إلى تحقق من الوسيط، لذلك لم يُرسل هذا الطلب. يبقى إغلاق المراكز وإلغاء الأوامر المعلقة وتقريب وقف الخسارة متاحًا.',
  ),
  'broker_observation_unavailable': CoreText(
    en: 'The broker account state could not be verified, so new risk on this account is paused and this request was not sent. Closing positions, cancelling pending orders and tightening stops remain available.',
    ar: 'تعذّر التحقق من حالة حساب الوسيط، لذلك توقفت المخاطرة الجديدة على هذا الحساب ولم يُرسل هذا الطلب. يبقى إغلاق المراكز وإلغاء الأوامر المعلقة وتقريب وقف الخسارة متاحًا.',
  ),
  'batch_halted_after_unconfirmed_result': CoreText(
    en: 'Not sent: an earlier operation in this batch has no confirmed result yet.',
    ar: 'لم يُرسل: عملية سابقة في هذه الدفعة لا تملك نتيجة مؤكدة بعد.',
  ),
  'broker_state_changed': CoreText(
    en: 'The position or order changed after it was read (for example, its stop was moved), so this request was not sent.',
    ar: 'تغيّر المركز أو الأمر بعد قراءته (مثل تحريك وقف الخسارة)، لذلك لم يُرسل هذا الطلب.',
  ),
  'target_state_not_reached': CoreText(
    en: 'The broker shows the requested change was not applied.',
    ar: 'يُظهر الوسيط أن التغيير المطلوب لم يُطبّق.',
  ),
  'order_filled_before_cancel': CoreText(
    en: 'The order was filled before it could be cancelled. Check the resulting position.',
    ar: 'نُفّذ الأمر قبل إلغائه. تحقّق من المركز الناتج.',
  ),
  'delete_blocked_unresolved_operation': CoreText(
    en: 'This can’t be deleted yet: a trade linked to it still has no confirmed broker result. Settle that operation first; nothing was deleted.',
    ar: 'لا يمكن الحذف الآن: صفقة مرتبطة به ما زالت بلا نتيجة مؤكدة من الوسيط. احسم تلك العملية أولًا؛ لم يُحذف شيء.',
  ),
};

/// packages/core/src/financial-boundary.ts:66 `UNCONFIRMED`
const CoreText financialUnconfirmed = CoreText(
  en: 'The broker\'s answer was not confirmed, so this will not be sent again. Check your positions and orders before acting.',
  ar: 'لم يتأكد رد الوسيط، لذلك لن يُرسل هذا الطلب مجددًا. تحقّق من مراكزك وأوامرك قبل أي إجراء.',
);

/// packages/core/src/financial-boundary.ts:73 `uncertainMessages`
const Map<String, CoreText> financialUncertainMessages = {
  'broker_result_ambiguous': CoreText(
    en: 'The broker\'s answer was not confirmed, so this will not be sent again. Check your positions and orders before acting.',
    ar: 'لم يتأكد رد الوسيط، لذلك لن يُرسل هذا الطلب مجددًا. تحقّق من مراكزك وأوامرك قبل أي إجراء.',
  ),
  'execution_interrupted_after_send': CoreText(
    en: 'The request was interrupted after it was sent, so its result is not confirmed and it will not be sent again. Check your positions and orders before acting.',
    ar: 'انقطع الطلب بعد إرساله، فنتيجته غير مؤكدة ولن يُرسل مجددًا. تحقّق من مراكزك وأوامرك قبل أي إجراء.',
  ),
  'broker_result_mismatch': CoreText(
    en: 'The broker\'s answer did not match this request, so its result is not confirmed and it will not be sent again. Check your positions and orders before acting.',
    ar: 'لم يطابق رد الوسيط هذا الطلب، فنتيجته غير مؤكدة ولن يُرسل مجددًا. تحقّق من مراكزك وأوامرك قبل أي إجراء.',
  ),
  'operation_in_progress': CoreText(
    en: 'This request is still waiting for the broker\'s result. It will not be sent again.',
    ar: 'ما زال هذا الطلب بانتظار نتيجة الوسيط. لن يُرسل مجددًا.',
  ),
};

/// packages/core/src/financial-boundary.ts:164 `statusTexts`
const Map<String, CoreText> operationStatusTexts = {
  'preparing': CoreText(
    en: 'Preparing — not sent',
    ar: 'قيد التحضير — لم يُرسل',
  ),
  'awaiting_broker': CoreText(
    en: 'Awaiting broker confirmation',
    ar: 'بانتظار تأكيد الوسيط',
  ),
  'acknowledged_unverified': CoreText(
    en: 'Broker acknowledged — resulting state unverified',
    ar: 'أقرّ الوسيط بالطلب — الحالة الناتجة غير مُتحقق منها',
  ),
  'confirmed': CoreText(en: 'Confirmed', ar: 'مؤكد'),
  'not_sent': CoreText(en: 'Not sent', ar: 'لم يُرسل'),
  'failed': CoreText(en: 'Failed', ar: 'فشل'),
  'uncertain': CoreText(
    en: 'Outcome uncertain — it will not be sent again',
    ar: 'نتيجة غير مؤكدة — لن تُرسل مجددًا',
  ),
  'resolved_by_owner': CoreText(en: 'Resolved by owner', ar: 'سوّاها المالك'),
  'resolved_position_closed': CoreText(
    en: 'Resolved — position no longer open',
    ar: 'سُوّيت — لم يعد المركز مفتوحًا',
  ),
  'resolved_order_gone': CoreText(
    en: 'Resolved — order no longer pending',
    ar: 'سُوّيت — لم يعد الأمر معلقًا',
  ),
  'resolved_target_changed': CoreText(
    en: 'Resolved — changed by another action; current state observed',
    ar: 'سُوّيت — غيّره إجراء آخر؛ رُصدت الحالة الحالية',
  ),
  'resolved_unconfirmed': CoreText(
    en: 'Resolved without broker confirmation',
    ar: 'سُوّيت دون تأكيد من الوسيط',
  ),
  'awaiting_reconciliation': CoreText(
    en: 'Awaiting reconciliation',
    ar: 'بانتظار المطابقة',
  ),
};

/// packages/core/src/financial-boundary.ts:203 `approvalTexts`
const Map<String, CoreText> approvalStatusTexts = {
  'pending': CoreText(en: 'Waiting for your approval', ar: 'بانتظار موافقتك'),
  'approved': CoreText(
    en: 'Approved — awaiting broker result',
    ar: 'تمت الموافقة — بانتظار نتيجة الوسيط',
  ),
  'rejected': CoreText(
    en: 'Rejected — nothing was sent',
    ar: 'مرفوض — لم يُرسل شيء',
  ),
  'cancelled': CoreText(en: 'Cancelled', ar: 'أُلغي'),
  'expired': CoreText(en: 'Expired', ar: 'انتهت صلاحيته'),
  'withdrawn': CoreText(
    en: 'Withdrawn — nothing was sent',
    ar: 'سُحب — لم يُرسل شيء',
  ),
  'drifted': CoreText(
    en: 'Price moved outside the tolerance — nothing was sent',
    ar: 'خرج السعر عن الهامش — لم يُرسل شيء',
  ),
  'completed': CoreText(en: 'Broker result', ar: 'نتيجة الوسيط'),
};

/// packages/core/src/financial-boundary.ts:270 `runTexts`
const Map<String, CoreText> runStatusTexts = {
  'queued': CoreText(en: 'Queued', ar: 'في الانتظار'),
  'leased': CoreText(en: 'Starting', ar: 'يبدأ العمل'),
  'running': CoreText(en: 'Working', ar: 'يعمل'),
  'waiting_input': CoreText(en: 'Waiting for your reply', ar: 'بانتظار ردك'),
  'waiting_takeover': CoreText(
    en: 'Waiting to resume',
    ar: 'بانتظار الاستئناف',
  ),
  'completed': CoreText(en: 'Completed', ar: 'مكتمل'),
  'failed': CoreText(en: 'Failed', ar: 'فشل'),
  'cancelled': CoreText(en: 'Cancelled', ar: 'أُلغي'),
  'paused': CoreText(en: 'Paused', ar: 'متوقف مؤقتًا'),
};

/// packages/core/src/owner-profile.ts:16 `channels`
const Map<String, CoreText> reachMeChannelTexts = {
  'notify': CoreText(en: 'Notify me', ar: 'أرسل لي تنبيهًا'),
  'message': CoreText(en: 'Message me', ar: 'راسلني'),
  'call': CoreText(en: 'Call me', ar: 'اتصل بي'),
};

/// packages/core/src/owner-profile.ts:23 `activityOnly`
const CoreText reachMeActivityOnly = CoreText(
  en: 'Activity only',
  ar: 'النشاط فقط',
);

/// packages/core/src/owner-profile.ts:25 `channelHints`
const Map<String, CoreText> reachMeHintTexts = {
  'notify': CoreText(
    en: 'Agents write to you in their conversation, and alerts Lonora raises stay in your inbox.',
    ar: 'يكتب لك الوكلاء في محادثتهم، وتبقى التنبيهات التي يرفعها لونورا في صندوقك.',
  ),
  'message': CoreText(
    en: 'Agents write to you in their conversation.',
    ar: 'يكتب لك الوكلاء في محادثتهم.',
  ),
  'call': CoreText(
    en: 'Agents can ring this device when your decision is needed, outside quiet hours.',
    ar: 'يمكن للوكلاء الاتصال بهذا الجهاز عند الحاجة إلى قرارك، خارج أوقات الهدوء.',
  ),
};

/// packages/core/src/owner-profile.ts:41 `languages`
const Map<String, CoreText> replyLanguageTexts = {
  'auto': CoreText(
    en: 'The language of my latest message',
    ar: 'لغة آخر رسالة مني',
  ),
  'ar': CoreText(en: 'Arabic', ar: 'العربية'),
  'en': CoreText(en: 'English', ar: 'الإنجليزية'),
  'de': CoreText(en: 'German', ar: 'الألمانية'),
  'es': CoreText(en: 'Spanish', ar: 'الإسبانية'),
  'fr': CoreText(en: 'French', ar: 'الفرنسية'),
  'he': CoreText(en: 'Hebrew', ar: 'العبرية'),
  'it': CoreText(en: 'Italian', ar: 'الإيطالية'),
  'ja': CoreText(en: 'Japanese', ar: 'اليابانية'),
  'ko': CoreText(en: 'Korean', ar: 'الكورية'),
  'nl': CoreText(en: 'Dutch', ar: 'الهولندية'),
  'pl': CoreText(en: 'Polish', ar: 'البولندية'),
  'pt-BR': CoreText(en: 'Portuguese (Brazil)', ar: 'البرتغالية (البرازيل)'),
  'ru': CoreText(en: 'Russian', ar: 'الروسية'),
  'tr': CoreText(en: 'Turkish', ar: 'التركية'),
  'zh-Hans': CoreText(en: 'Simplified Chinese', ar: 'الصينية المبسطة'),
};

/// packages/core/src/owner-profile.ts:47 `labels`
const Map<String, CoreText> ownerProfileLabels = {
  'title': CoreText(en: 'About you', ar: 'عنك'),
  'shared': CoreText(
    en: 'Every agent reads this profile. Each change keeps who made it, and you can undo any change; later changes stay.',
    ar: 'يقرأ كل وكيل هذا الملف. يُحفظ مع كل تغيير من أجراه، ويمكنك التراجع عن أي تغيير مع بقاء التغييرات اللاحقة.',
  ),
  'profile': CoreText(
    en: 'What agents know about you',
    ar: 'ما يعرفه الوكلاء عنك',
  ),
  'reachMe': CoreText(en: 'How to reach you', ar: 'كيف نتواصل معك'),
  'replyLanguage': CoreText(en: 'Reply language', ar: 'لغة الردود'),
  'inAppOnly': CoreText(
    en: 'Delivered inside Lonora for now; alerts on a closed phone are not set up yet.',
    ar: 'يصل داخل لونورا حاليًا؛ التنبيهات على هاتف مغلق غير مهيأة بعد.',
  ),
  'device': CoreText(en: 'Device to ring', ar: 'الجهاز الذي يرن'),
  'noDevice': CoreText(
    en: 'Register a device with your passkey before choosing calls.',
    ar: 'سجّل جهازًا بمفتاح المرور قبل اختيار الاتصال.',
  ),
  'registerThisDevice': CoreText(
    en: 'Register this device',
    ar: 'سجّل هذا الجهاز',
  ),
  'deviceRegistered': CoreText(
    en: 'This device is registered.',
    ar: 'تم تسجيل هذا الجهاز.',
  ),
  'quietHours': CoreText(en: 'Quiet hours', ar: 'أوقات الهدوء'),
  'quietStart': CoreText(en: 'From (hour 0–23)', ar: 'من (الساعة 0–23)'),
  'quietEnd': CoreText(en: 'Until (hour 0–23)', ar: 'حتى (الساعة 0–23)'),
  'actionRequiredCalls': CoreText(
    en: 'Call when my decision is needed',
    ar: 'اتصل عند الحاجة إلى قراري',
  ),
  'opportunityCalls': CoreText(
    en: 'Also call for opportunities',
    ar: 'اتصل أيضًا عند الفرص',
  ),
  'save': CoreText(en: 'Save', ar: 'حفظ'),
  'saved': CoreText(en: 'Saved', ar: 'تم الحفظ'),
  'history': CoreText(en: 'Changes', ar: 'التغييرات'),
  'noHistory': CoreText(en: 'No changes yet.', ar: 'لا توجد تغييرات بعد.'),
  'restore': CoreText(en: 'Undo this change', ar: 'تراجع عن هذا التغيير'),
  'restoreSettings': CoreText(
    en: 'Undo this change to your settings',
    ar: 'تراجع عن هذا التغيير في إعداداتك',
  ),
  'restored': CoreText(
    en: 'Undone. Later changes were kept.',
    ar: 'تم التراجع، وبقيت التغييرات اللاحقة.',
  ),
  'byOwner': CoreText(en: 'You', ar: 'أنت'),
  'bySystem': CoreText(
    en: 'Lonora, when profiles were merged',
    ar: 'لونورا، عند دمج الملفات',
  ),
  'removedAgent': CoreText(en: 'A removed agent', ar: 'وكيل محذوف'),
  'fromYourMessage': CoreText(en: 'from your message', ar: 'من رسالتك'),
  'restoredChange': CoreText(
    en: 'undid an earlier change',
    ar: 'تراجع عن تغيير سابق',
  ),
  'restoredVersion': CoreText(
    en: 'went back to an earlier version',
    ar: 'رجع إلى إصدار سابق',
  ),
  'added': CoreText(en: 'Added', ar: 'أُضيف'),
  'removed': CoreText(en: 'Removed', ar: 'حُذف'),
  'more': CoreText(en: 'More lines changed', ar: 'تغيّرت أسطر أخرى'),
  'notSet': CoreText(en: 'Not set', ar: 'غير محدد'),
  'on': CoreText(en: 'On', ar: 'مفعّل'),
  'off': CoreText(en: 'Off', ar: 'متوقف'),
};

/// packages/core/src/owner-profile.ts:99 `fields`
const Map<String, CoreText> preferenceFieldTexts = {
  'name': CoreText(en: 'Name', ar: 'الاسم'),
  'address': CoreText(en: 'Form of address', ar: 'طريقة المخاطبة'),
  'reply_language': CoreText(en: 'Reply language', ar: 'لغة الردود'),
  'reach_me': CoreText(en: 'How to reach you', ar: 'كيف نتواصل معك'),
  'quiet_hours': CoreText(en: 'Quiet hours', ar: 'ساعات الهدوء'),
  'timezone': CoreText(en: 'Time zone', ar: 'المنطقة الزمنية'),
  'opportunity_calls': CoreText(
    en: 'Calls for opportunities',
    ar: 'الاتصال عند الفرص',
  ),
  'action_required_calls': CoreText(
    en: 'Calls when your input is needed',
    ar: 'الاتصال عند الحاجة إلى ردك',
  ),
};

/// packages/core/src/owner-profile.ts:113 `errors`
const Map<String, CoreText> ownerProfileErrors = {
  'memory_user_section_moved': CoreText(
    en: 'Preferences about you now live in your profile under Knowledge, shared by every agent. Remove the USER.md section here and add it to your profile.',
    ar: 'أصبحت تفضيلاتك في ملفك ضمن المعرفة، ويشترك فيه كل الوكلاء. احذف قسم USER.md من هنا وأضفه إلى ملفك.',
  ),
  'owner_profile_too_large': CoreText(
    en: 'Your profile is too long. Shorten or summarize it and save again.',
    ar: 'ملفك طويل جدًا. اختصره أو لخّصه ثم احفظ مجددًا.',
  ),
  'memory_revision_not_found': CoreText(
    en: 'This change is no longer in the history. Reload the list.',
    ar: 'لم يعد هذا التغيير في السجل. حدّث القائمة.',
  ),
  'incoming_call_channel_conflict': CoreText(
    en: 'Choose one way to reach you, then save again.',
    ar: 'اختر طريقة واحدة للتواصل معك ثم احفظ مجددًا.',
  ),
  'incoming_call_device_required': CoreText(
    en: 'Register a device with your passkey before choosing calls.',
    ar: 'سجّل جهازًا بمفتاح المرور قبل اختيار الاتصال.',
  ),
  'incoming_call_device_unavailable': CoreText(
    en: 'The chosen device is no longer registered. Choose another device or another way to reach you.',
    ar: 'لم يعد الجهاز المختار مسجلًا. اختر جهازًا آخر أو طريقة أخرى للتواصل معك.',
  ),
  'device_already_registered': CoreText(
    en: 'This device is already registered.',
    ar: 'هذا الجهاز مسجّل من قبل.',
  ),
  'incoming_call_quiet_hours_incomplete': CoreText(
    en: 'Set both the start and the end of quiet hours, or clear both.',
    ar: 'حدّد بداية أوقات الهدوء ونهايتها معًا، أو امسحهما معًا.',
  ),
  'incoming_call_quiet_hours_empty': CoreText(
    en: 'Quiet hours must start and end at different times.',
    ar: 'يجب أن تبدأ ساعات الهدوء وتنتهي في وقتين مختلفين.',
  ),
  'invalid_timezone': CoreText(
    en: 'Choose a valid time zone, such as Asia/Riyadh.',
    ar: 'اختر منطقة زمنية صحيحة، مثل Asia/Riyadh.',
  ),
  'reach_me_choice_removed': CoreText(
    en: '“Activity only” is no longer a choice, so nothing was undone. Choose another way to reach you.',
    ar: 'لم يعد «النشاط فقط» خيارًا متاحًا، فلم يُتراجع عن شيء. اختر طريقة أخرى للتواصل معك.',
  ),
  'memory_revert_conflict': CoreText(
    en: 'A later change edited the same lines, so nothing was undone. Undo that later change first, or edit the text directly.',
    ar: 'عدّل تغيير لاحق الأسطر نفسها، فلم يُتراجع عن شيء. تراجع عن ذلك التغيير اللاحق أولًا، أو عدّل النص مباشرة.',
  ),
};

/// packages/core/src/chatgpt-plan.ts:21 `chatgptLabels`
class ChatGptText {
  const ChatGptText._(this._v);
  final Map<String, String> _v;

  /// A label by its source key (for keys that come from server values); null if unknown.
  String? operator [](String key) => _v[key];

  /// Every source key, in source order.
  Iterable<String> get keys => _v.keys;

  String get name => _v['name']!;
  String get title => _v['title']!;
  String get plan => _v['plan']!;
  String get stepSignIn => _v['stepSignIn']!;
  String get stepPaste => _v['stepPaste']!;
  String get hint => _v['hint']!;
  String get continue_ => _v['continue']!;
  String get address => _v['address']!;
  String get connect => _v['connect']!;
  String get continuingAs => _v['continuingAs']!;
  String get otherAccount => _v['otherAccount']!;
  String get connected => _v['connected']!;
  String get connectedNoAccount => _v['connectedNoAccount']!;
  String get usingPlan => _v['usingPlan']!;
  String get planNotUsed => _v['planNotUsed']!;
  String get manageUsage => _v['manageUsage']!;
  String get signOut => _v['signOut']!;
  String get signedOut => _v['signedOut']!;
  String get revocationUnconfirmed => _v['revocationUnconfirmed']!;
  String get signInAgain => _v['signInAgain']!;
  String get planLimitTitle => _v['planLimitTitle']!;
  String get planLimitLine => _v['planLimitLine']!;
}

/// packages/core/src/chatgpt-plan.ts:21 `chatgptLabels`
const Map<String, ChatGptText> chatgptLabels = {
  'en': ChatGptText._({
    'name': 'ChatGPT',
    'title': 'Use your ChatGPT plan',
    'plan': 'Eligible requests use your ChatGPT Plus or Pro plan, managed in ChatGPT settings.',
    'stepSignIn':
        '1. Continue with ChatGPT, sign in and allow Lonora to use your plan.',
    'stepPaste': '2. You will reach a page that does not open. Copy its whole address from the address bar and paste it here.',
    'hint': 'The sign-in is kept encrypted on your Lonora server. It never enters the chat, and no agent sees it.',
    'continue': 'Continue with ChatGPT',
    'address': 'The page\'s address',
    'connect': 'Connect',
    'continuingAs': 'Signing in as {account}.',
    'otherAccount': 'Use a different ChatGPT account',
    'connected': 'Connected: {account}',
    'connectedNoAccount': 'Connected to your ChatGPT plan.',
    'usingPlan': 'Using ChatGPT plan',
    'planNotUsed': 'Signed in, but Lonora is not using your ChatGPT plan.',
    'manageUsage': 'Manage usage',
    'signOut': 'Sign out',
    'signedOut': 'Signed out. Lonora no longer uses your ChatGPT plan.',
    'revocationUnconfirmed': 'Signed out on your server, but OpenAI did not confirm it. To end Lonora\'s access there, disconnect it in ChatGPT settings.',
    'signInAgain': 'Sign in with ChatGPT again to keep using your plan.',
    'planLimitTitle': 'ChatGPT plan limit reached',
    'planLimitLine': 'Your ChatGPT plan, or its limit for Lonora, is used up for now. Review it in ChatGPT settings, or choose another model.',
  }),
  'ar': ChatGptText._({
    'name': 'ChatGPT',
    'title': 'استخدم اشتراك ChatGPT',
    'plan': 'تستخدم الطلبات المؤهلة اشتراك ChatGPT Plus أو Pro الخاص بك، وتُدار من إعدادات ChatGPT.',
    'stepSignIn': '١. تابع باستخدام ChatGPT، وسجّل الدخول، واسمح للونورا باستخدام اشتراكك.',
    'stepPaste': '٢. ستصل إلى صفحة لا تفتح. انسخ عنوانها كاملاً من شريط العنوان والصقه هنا.',
    'hint': 'يُحفظ تسجيل الدخول مشفّرًا على خادم لونورا. لا يدخل المحادثة، ولا يراه أي وكيل.',
    'continue': 'المتابعة باستخدام ChatGPT',
    'address': 'عنوان الصفحة',
    'connect': 'ربط',
    'continuingAs': 'تسجيل الدخول باسم {account}.',
    'otherAccount': 'استخدم حساب ChatGPT آخر',
    'connected': 'متصل: {account}',
    'connectedNoAccount': 'متصل باشتراك ChatGPT.',
    'usingPlan': 'يستخدم اشتراك ChatGPT',
    'planNotUsed': 'مسجّل الدخول، لكن لونورا لا تستخدم اشتراك ChatGPT.',
    'manageUsage': 'إدارة الاستخدام',
    'signOut': 'تسجيل الخروج',
    'signedOut': 'تم تسجيل الخروج. لم تعد لونورا تستخدم اشتراك ChatGPT.',
    'revocationUnconfirmed': 'سُجّل الخروج على خادمك، لكن OpenAI لم تؤكد ذلك. لإنهاء وصول لونورا هناك، افصلها من إعدادات ChatGPT.',
    'signInAgain':
        'سجّل الدخول باستخدام ChatGPT مجددًا لتواصل استخدام اشتراكك.',
    'planLimitTitle': 'بلغت حد اشتراك ChatGPT',
    'planLimitLine': 'استُنفد اشتراك ChatGPT أو حدّه المخصص للونورا حاليًا. راجعه من إعدادات ChatGPT، أو اختر نموذجًا آخر.',
  }),
};

/// packages/core/src/chatgpt-plan.ts:185 `errors`
const Map<String, CoreText> chatgptErrors = {
  'chatgpt_sign_in_unavailable': CoreText(
    en: 'This Lonora does not offer Sign in with ChatGPT. Connect an OpenAI API key instead.',
    ar: 'لا تتيح لونورا هذه تسجيل الدخول باستخدام ChatGPT. اربط مفتاح OpenAI API بدلًا منه.',
  ),
  'chatgpt_sign_in_required': CoreText(
    en: 'This card signs in with ChatGPT: tap Continue with ChatGPT.',
    ar: 'هذه البطاقة تسجّل الدخول باستخدام ChatGPT: اضغط المتابعة باستخدام ChatGPT.',
  ),
  'chatgpt_sign_in_expired': CoreText(
    en: 'This sign-in is no longer waiting. Tap Continue with ChatGPT to start again.',
    ar: 'لم يعد تسجيل الدخول هذا بانتظارك. اضغط المتابعة باستخدام ChatGPT للبدء من جديد.',
  ),
  'chatgpt_address_invalid': CoreText(
    en: 'This is not the address of that page. Copy the whole address from the address bar, starting with http://127.0.0.1:1455/auth/callback.',
    ar: 'هذا ليس عنوان تلك الصفحة. انسخ العنوان كاملًا من شريط العنوان، وهو يبدأ بـ http://127.0.0.1:1455/auth/callback.',
  ),
  'chatgpt_state_mismatch': CoreText(
    en: 'This address is from another sign-in. Paste the address of the last one you started.',
    ar: 'هذا العنوان من تسجيل دخول آخر. الصق عنوان آخر تسجيل دخول بدأته.',
  ),
  'chatgpt_sign_in_declined': CoreText(
    en: 'Lonora was not approved in ChatGPT. Tap Continue with ChatGPT to try again.',
    ar: 'لم تتم الموافقة على لونورا في ChatGPT. اضغط المتابعة باستخدام ChatGPT للمحاولة مجددًا.',
  ),
  'chatgpt_sign_in_failed': CoreText(
    en: 'ChatGPT could not finish this sign-in. Nothing was saved. Start again.',
    ar: 'تعذّر على ChatGPT إتمام تسجيل الدخول هذا. لم يُحفظ شيء. ابدأ من جديد.',
  ),
  'chatgpt_sign_in_code_expired': CoreText(
    en: 'This sign-in was already used or took too long. Tap Continue with ChatGPT again.',
    ar: 'استُخدم تسجيل الدخول هذا من قبل أو طال وقته. اضغط المتابعة باستخدام ChatGPT مجددًا.',
  ),
  'chatgpt_client_mismatch': CoreText(
    en: 'ChatGPT answered for another registration of Lonora. Nothing was saved. Start again.',
    ar: 'أجاب ChatGPT لتسجيل آخر للونورا. لم يُحفظ شيء. ابدأ من جديد.',
  ),
  'chatgpt_identity_invalid': CoreText(
    en: 'ChatGPT\'s answer could not be verified. Nothing was saved. Start again.',
    ar: 'تعذّر التحقق من إجابة ChatGPT. لم يُحفظ شيء. ابدأ من جديد.',
  ),
  'chatgpt_other_account': CoreText(
    en: 'You signed in with another ChatGPT account than the one Lonora is registered with. Sign in with that account, or tap Use a different ChatGPT account.',
    ar: 'سجّلت الدخول بحساب ChatGPT غير الحساب المسجّلة به لونورا. سجّل الدخول بذلك الحساب، أو اضغط استخدم حساب ChatGPT آخر.',
  ),
  'chatgpt_plan_use_declined': CoreText(
    en: 'You signed in, but did not allow Lonora to use your plan. Tap Continue with ChatGPT and allow it, or connect an OpenAI API key.',
    ar: 'سجّلت الدخول لكنك لم تسمح للونورا باستخدام اشتراكك. اضغط المتابعة باستخدام ChatGPT واسمح بذلك، أو اربط مفتاح OpenAI API.',
  ),
  'chatgpt_unreachable': CoreText(
    en: 'Lonora could not reach ChatGPT. Tap Continue with ChatGPT to start again shortly.',
    ar: 'تعذّر على لونورا الوصول إلى ChatGPT. اضغط المتابعة باستخدام ChatGPT للبدء من جديد بعد قليل.',
  ),
  'owner_action_not_chatgpt': CoreText(
    en: 'This card does not sign in with ChatGPT.',
    ar: 'هذه البطاقة لا تسجّل الدخول باستخدام ChatGPT.',
  ),
};

/// packages/core/src/agent-status.ts:19 `agentStatusLabels`
class AgentStatusText {
  const AgentStatusText._(this._v);
  final Map<String, String> _v;

  /// A label by its source key (for keys that come from server values); null if unknown.
  String? operator [](String key) => _v[key];

  /// Every source key, in source order.
  Iterable<String> get keys => _v.keys;

  String get idle => _v['idle']!;
  String get working => _v['working']!;
  String get waiting => _v['waiting']!;
  String get action_required => _v['action_required']!;
  String get awaiting_broker => _v['awaiting_broker']!;
  String get uncertain => _v['uncertain']!;
  String get uncertainMany => _v['uncertainMany']!;
  String get degraded => _v['degraded']!;
  String get paused => _v['paused']!;
  String get monitoring => _v['monitoring']!;
  String get analysing => _v['analysing']!;
  String get searching => _v['searching']!;
  String get until => _v['until']!;
  String get more => _v['more']!;
  String get watches => _v['watches']!;
  String get cancel => _v['cancel']!;
  String get noExpiry => _v['noExpiry']!;
  String get above => _v['above']!;
  String get below => _v['below']!;
  String get cross_above => _v['cross_above']!;
  String get cross_below => _v['cross_below']!;
  String get changed => _v['changed']!;
  String get closed => _v['closed']!;
  String get opened => _v['opened']!;
  String get due => _v['due']!;
  String get position => _v['position']!;
  String get account => _v['account']!;
  String get calendar => _v['calendar']!;
  String get pattern => _v['pattern']!;
  String get balance => _v['balance']!;
  String get equity => _v['equity']!;
  String get margin => _v['margin']!;
  String get free_margin => _v['free_margin']!;
  String get profit => _v['profit']!;
  String get volume => _v['volume']!;
}

/// packages/core/src/agent-status.ts:19 `agentStatusLabels`
const Map<String, AgentStatusText> agentStatusLabels = {
  'en': AgentStatusText._({
    'idle': 'Active',
    'working': 'Working',
    'waiting': 'Waiting',
    'action_required': 'Waiting for your decision',
    'awaiting_broker': 'Awaiting broker confirmation',
    'uncertain': 'Unconfirmed operation',
    'uncertainMany': 'unconfirmed operations',
    'degraded': 'Service needs attention',
    'paused': 'Paused',
    'monitoring': 'Monitoring',
    'analysing': 'Analysing',
    'searching': 'Searching',
    'until': 'until',
    'more': 'more',
    'watches': 'Watching',
    'cancel': 'Cancel',
    'noExpiry': 'until cancelled',
    'above': 'above',
    'below': 'below',
    'cross_above': 'crosses above',
    'cross_below': 'crosses below',
    'changed': 'changes',
    'closed': 'closes',
    'opened': 'opens',
    'due': 'event due',
    'position': 'Position',
    'account': 'Account',
    'calendar': 'Economic calendar',
    'pattern': 'pattern',
    'balance': 'balance',
    'equity': 'equity',
    'margin': 'margin',
    'free_margin': 'free margin',
    'profit': 'profit',
    'volume': 'volume',
  }),
  'ar': AgentStatusText._({
    'idle': 'نشط',
    'working': 'يعمل',
    'waiting': 'ينتظر',
    'action_required': 'بانتظار قرارك',
    'awaiting_broker': 'بانتظار تأكيد الوسيط',
    'uncertain': 'عملية غير مؤكَّدة',
    'uncertainMany': 'غير مؤكَّدة',
    'degraded': 'الخدمة تحتاج إلى انتباه',
    'paused': 'متوقف مؤقتًا',
    'monitoring': 'يراقب',
    'analysing': 'يحلّل',
    'searching': 'يبحث',
    'until': 'حتى',
    'more': 'أخرى',
    'watches': 'يراقب',
    'cancel': 'إلغاء',
    'noExpiry': 'حتى الإلغاء',
    'above': 'فوق',
    'below': 'تحت',
    'cross_above': 'يتجاوز صعودًا',
    'cross_below': 'يكسر هبوطًا',
    'changed': 'يتغير',
    'closed': 'يُغلق',
    'opened': 'يُفتح',
    'due': 'حدث مستحق',
    'position': 'المركز',
    'account': 'الحساب',
    'calendar': 'المفكرة الاقتصادية',
    'pattern': 'نمط',
    'balance': 'الرصيد',
    'equity': 'حقوق الملكية',
    'margin': 'الهامش',
    'free_margin': 'الهامش الحر',
    'profit': 'الربح',
    'volume': 'الحجم',
  }),
};

/// packages/core/src/agent-status.ts:102 `METRICS`
const List<String> agentStatusMetrics = [
  'balance',
  'equity',
  'margin',
  'free_margin',
  'profit',
  'volume',
];

/// packages/core/src/agent-model.ts:18 `agentModelLabels`
class AgentModelText {
  const AgentModelText._(this._v);
  final Map<String, String> _v;

  /// A label by its source key (for keys that come from server values); null if unknown.
  String? operator [](String key) => _v[key];

  /// Every source key, in source order.
  Iterable<String> get keys => _v.keys;

  String get title => _v['title']!;
  String get ownerOnly => _v['ownerOnly']!;
  String get chooseModel => _v['chooseModel']!;
  String get backToDefault => _v['backToDefault']!;
  String get defaultModel => _v['defaultModel']!;
  String get answering => _v['answering']!;
  String get chosenByYou => _v['chosenByYou']!;
  String get inherited => _v['inherited']!;
  String get save => _v['save']!;
  String get saved => _v['saved']!;
  String get noModels => _v['noModels']!;
  String get usageDays => _v['usageDays']!;
  String get usageLine => _v['usageLine']!;
  String get noUsage => _v['noUsage']!;
  String get usageTitle => _v['usageTitle']!;
  String get usageHint => _v['usageHint']!;
  String get agent => _v['agent']!;
  String get unattributed => _v['unattributed']!;
}

/// packages/core/src/agent-model.ts:18 `agentModelLabels`
const Map<String, AgentModelText> agentModelLabels = {
  'en': AgentModelText._({
    'title': 'Model',
    'ownerOnly': 'Only you choose its model: here, or by naming one in chat.',
    'chooseModel': 'Choose a model',
    'backToDefault': 'Back to your default model',
    'defaultModel': 'your default model',
    'answering': 'Answering now',
    'chosenByYou': 'Chosen by you',
    'inherited': 'Lonora\'s model when it was created',
    'save': 'Save model',
    'saved': 'Saved',
    'noModels': 'Connect a model provider first: its models then appear here.',
    'usageDays': 'Last {days} days',
    'usageLine': '{input} in · {output} out · {requests} requests',
    'noUsage': 'No model use in the last {days} days.',
    'usageTitle': 'Usage per agent',
    'usageHint': 'Tokens your agents used. There is no spending cap.',
    'agent': 'Agent',
    'unattributed': 'Not tied to an agent',
  }),
  'ar': AgentModelText._({
    'title': 'النموذج',
    'ownerOnly': 'أنت وحدك تختار نموذجه: من هنا، أو بتسمية نموذج في المحادثة.',
    'chooseModel': 'اختر نموذجًا',
    'backToDefault': 'العودة إلى نموذجك الافتراضي',
    'defaultModel': 'نموذجك الافتراضي',
    'answering': 'يجيب الآن',
    'chosenByYou': 'اخترته أنت',
    'inherited': 'نموذج لونورا عند إنشائه',
    'save': 'حفظ النموذج',
    'saved': 'حُفظ',
    'noModels': 'صِل مزوّد نماذج أولًا، فتظهر نماذجه هنا.',
    'usageDays': 'آخر {days} يومًا',
    'usageLine': '{input} دخل · {output} خرج · {requests} طلب',
    'noUsage': 'لا استخدام للنماذج في آخر {days} يومًا.',
    'usageTitle': 'الاستخدام لكل وكيل',
    'usageHint': 'الرموز التي استخدمها وكلاؤك. لا يوجد سقف للإنفاق.',
    'agent': 'الوكيل',
    'unattributed': 'غير مرتبط بوكيل',
  }),
};

/// packages/core/src/capabilities.ts:21 `capabilityLabels`
class CapabilityText {
  const CapabilityText._(this._v);
  final Map<String, String> _v;

  /// A label by its source key (for keys that come from server values); null if unknown.
  String? operator [](String key) => _v[key];

  /// Every source key, in source order.
  Iterable<String> get keys => _v.keys;

  String get title => _v['title']!;
  String get intro => _v['intro']!;
  String get trustedSources => _v['trustedSources']!;
  String get skills => _v['skills']!;
  String get servers => _v['servers']!;
  String get integrations => _v['integrations']!;
  String get builtIn => _v['builtIn']!;
  String get none => _v['none']!;
  String get github => _v['github']!;
  String get github_owner => _v['github_owner']!;
  String get github_repo => _v['github_repo']!;
  String get mcp_server => _v['mcp_server']!;
  String get feed_domain => _v['feed_domain']!;
  String get default_ => _v['default']!;
  String get operator => _v['operator']!;
  String get owner_ui => _v['owner_ui']!;
  String get owner_card => _v['owner_card']!;
  String get owner_message => _v['owner_message']!;
  String get read => _v['read']!;
  String get write_nonfinancial => _v['write_nonfinancial']!;
  String get ready => _v['ready']!;
  String get not_connected => _v['not_connected']!;
  String get web_search => _v['web_search']!;
  String get web_fetch => _v['web_fetch']!;
  String get web_browse => _v['web_browse']!;
  String get news_feeds => _v['news_feeds']!;
  String get economic_calendar => _v['economic_calendar']!;
  String get workspace_files => _v['workspace_files']!;
  String get workspace_execution => _v['workspace_execution']!;
  String get chart_images => _v['chart_images']!;
  String get mcp_tools => _v['mcp_tools']!;
  String get brave_search => _v['brave_search']!;
  String get news_feed => _v['news_feed']!;
  String get telegram => _v['telegram']!;
  String get telegram_account => _v['telegram_account']!;
  String get webhook => _v['webhook']!;
  String get external => _v['external']!;
  String get agent_authored => _v['agent_authored']!;
  String get owner => _v['owner']!;
  String get bundled => _v['bundled']!;
  String get unverified => _v['unverified']!;
  String get tools => _v['tools']!;
  String get blocked => _v['blocked']!;
  String get lastUsed => _v['lastUsed']!;
  String get removedState => _v['removedState']!;
  String get on => _v['on']!;
  String get off => _v['off']!;
  String get notTrusted => _v['notTrusted']!;
  String get deliversTo => _v['deliversTo']!;
  String get remove => _v['remove']!;
  String get restore => _v['restore']!;
  String get undo => _v['undo']!;
  String get review => _v['review']!;
  String get trust => _v['trust']!;
  String get trustRead => _v['trustRead']!;
  String get trustWrite => _v['trustWrite']!;
  String get neverMoney => _v['neverMoney']!;
  String get writes => _v['writes']!;
  String get needWrites => _v['needWrites']!;
  String get needsReview => _v['needsReview']!;
  String get undone => _v['undone']!;
  String get setUp => _v['setUp']!;
  String get unnamed => _v['unnamed']!;
}

/// packages/core/src/capabilities.ts:21 `capabilityLabels`
const Map<String, CapabilityText> capabilityLabels = {
  'en': CapabilityText._({
    'title': 'Capabilities',
    'intro': 'Everything your agents can use now. Inside your trusted sources they install and use things without asking; a trade that adds risk waits for your approval unless you switch that agent to Full.',
    'trustedSources': 'Trusted sources',
    'skills': 'Skills',
    'servers': 'MCP servers',
    'integrations': 'Integrations and feeds',
    'builtIn': 'Built in',
    'none': 'None yet.',
    'github': 'All public GitHub repositories',
    'github_owner': 'GitHub publisher',
    'github_repo': 'GitHub repository',
    'mcp_server': 'MCP server',
    'feed_domain': 'News feed site',
    'default': 'trusted by default',
    'operator': 'declared by the server operator',
    'owner_ui': 'added by you',
    'owner_card': 'added from your card',
    'owner_message': 'added from your message',
    'read': 'read only',
    'write_nonfinancial': 'non-financial writes',
    'ready': 'Ready',
    'not_connected': 'Not connected',
    'web_search': 'Web search',
    'web_fetch': 'Reading web pages',
    'web_browse': 'Browsing pages',
    'news_feeds': 'News and RSS feeds',
    'economic_calendar': 'Economic calendar',
    'workspace_files': 'Workspace files',
    'workspace_execution': 'Running commands in the workspace',
    'chart_images': 'Chart images',
    'mcp_tools': 'MCP tools',
    'brave_search': 'Brave web search',
    'news_feed': 'News feed',
    'telegram': 'Telegram',
    'telegram_account': 'Telegram account',
    'webhook': 'Signed webhook',
    'external': 'from',
    'agent_authored': 'written by its agent',
    'owner': 'yours',
    'bundled': 'built in',
    'unverified': 'unverified',
    'tools': 'tools',
    'blocked': 'blocked',
    'lastUsed': 'last used',
    'removedState': 'removed',
    'on': 'on',
    'off': 'off',
    'notTrusted': 'tools not trusted yet',
    'deliversTo': 'delivers to',
    'remove': 'Remove',
    'restore': 'Restore',
    'undo': 'Undo',
    'review': 'Review and trust',
    'trust': 'Trust',
    'trustRead': 'Trust: read only',
    'trustWrite': 'Trust: non-financial writes',
    'neverMoney': 'Tools that look like they trade or move money are blocked and never run. A trade goes through that agent\'s mode, Ask or Full.',
    'writes': 'may change something (only with non-financial writes)',
    'needWrites': 'need non-financial writes',
    'needsReview': 'declaration removed, review it to keep using it',
    'undone': 'undone',
    'setUp': 'Set up integrations on the web',
    'unnamed': 'Unnamed',
  }),
  'ar': CapabilityText._({
    'title': 'القدرات',
    'intro': 'كل ما يستطيع وكلاؤك استخدامه الآن. ضمن مصادرك الموثوقة يثبّتون ويستخدمون دون أن يسألوك؛ وكل صفقة تزيد المخاطرة تنتظر موافقتك إلا إذا وكّلت ذلك الوكيل.',
    'trustedSources': 'المصادر الموثوقة',
    'skills': 'المهارات',
    'servers': 'خوادم MCP',
    'integrations': 'التكاملات والموجزات',
    'builtIn': 'مدمجة',
    'none': 'لا شيء بعد.',
    'github': 'كل المستودعات العامة على GitHub',
    'github_owner': 'ناشر على GitHub',
    'github_repo': 'مستودع على GitHub',
    'mcp_server': 'خادم MCP',
    'feed_domain': 'موقع موجز أخبار',
    'default': 'موثوق افتراضيًا',
    'operator': 'أعلنه مشغّل الخادم',
    'owner_ui': 'أضفته أنت',
    'owner_card': 'أُضيف من بطاقتك',
    'owner_message': 'أُضيف من رسالتك',
    'read': 'قراءة فقط',
    'write_nonfinancial': 'كتابة غير مالية',
    'ready': 'جاهز',
    'not_connected': 'غير مربوط',
    'web_search': 'البحث على الويب',
    'web_fetch': 'قراءة صفحات الويب',
    'web_browse': 'تصفح الصفحات',
    'news_feeds': 'موجزات الأخبار وRSS',
    'economic_calendar': 'التقويم الاقتصادي',
    'workspace_files': 'ملفات مساحة العمل',
    'workspace_execution': 'تشغيل الأوامر في مساحة العمل',
    'chart_images': 'صور الرسوم البيانية',
    'mcp_tools': 'أدوات MCP',
    'brave_search': 'بحث Brave',
    'news_feed': 'موجز أخبار',
    'telegram': 'تيليجرام',
    'telegram_account': 'حساب تيليجرام',
    'webhook': 'خطاف ويب موقّع',
    'external': 'من',
    'agent_authored': 'كتبها وكيلها',
    'owner': 'لك',
    'bundled': 'مدمجة',
    'unverified': 'غير موثّقة',
    'tools': 'أدوات',
    'blocked': 'محظورة',
    'lastUsed': 'آخر استخدام',
    'removedState': 'أُزيل',
    'on': 'تعمل',
    'off': 'متوقفة',
    'notTrusted': 'أدواته غير موثوقة بعد',
    'deliversTo': 'يوصل إلى',
    'remove': 'إزالة',
    'restore': 'استعادة',
    'undo': 'تراجع',
    'review': 'مراجعة ووثوق',
    'trust': 'ثقة',
    'trustRead': 'ثقة: قراءة فقط',
    'trustWrite': 'ثقة: كتابة غير مالية',
    'neverMoney': 'الأدوات التي يبدو أنها تتداول أو تحرّك المال محظورة ولا تعمل أبدًا. الصفقة تمر بتفويض ذلك الوكيل: يستأذن أو وكّله.',
    'writes': 'قد تغيّر شيئًا (مع الكتابة غير المالية فقط)',
    'needWrites': 'تحتاج الكتابة غير المالية',
    'needsReview': 'أُزيل الإعلان، راجعه لتواصل استخدامه',
    'undone': 'تم التراجع',
    'setUp': 'إعداد التكاملات على الويب',
    'unnamed': 'بلا اسم',
  }),
};

/// packages/core/src/trade-action-labels.ts:2 `tradeActionLabels`
class TradeActionText {
  const TradeActionText._(this._v);
  final Map<String, String> _v;

  /// A label by its source key (for keys that come from server values); null if unknown.
  String? operator [](String key) => _v[key];

  /// Every source key, in source order.
  Iterable<String> get keys => _v.keys;

  String get buy => _v['buy']!;
  String get sell => _v['sell']!;
  String get buy_limit => _v['buy_limit']!;
  String get sell_limit => _v['sell_limit']!;
  String get buy_stop => _v['buy_stop']!;
  String get sell_stop => _v['sell_stop']!;
  String get close_position => _v['close_position']!;
  String get modify_position => _v['modify_position']!;
  String get cancel_order => _v['cancel_order']!;
  String get modify_order => _v['modify_order']!;
}

/// packages/core/src/trade-action-labels.ts:2 `tradeActionLabels`
const Map<String, TradeActionText> tradeActionLabels = {
  'en': TradeActionText._({
    'buy': 'Market buy',
    'sell': 'Market sell',
    'buy_limit': 'Buy limit',
    'sell_limit': 'Sell limit',
    'buy_stop': 'Buy stop',
    'sell_stop': 'Sell stop',
    'close_position': 'Close position',
    'modify_position': 'Modify position',
    'cancel_order': 'Cancel pending order',
    'modify_order': 'Modify pending order',
  }),
  'ar': TradeActionText._({
    'buy': 'شراء سوقي',
    'sell': 'بيع سوقي',
    'buy_limit': 'شراء محدد',
    'sell_limit': 'بيع محدد',
    'buy_stop': 'شراء إيقاف',
    'sell_stop': 'بيع إيقاف',
    'close_position': 'إغلاق صفقة',
    'modify_position': 'تعديل صفقة',
    'cancel_order': 'إلغاء أمر معلّق',
    'modify_order': 'تعديل أمر معلّق',
  }),
};

/// packages/core/src/order-line.ts:43 `orderLineLabels`
class OrderLineText {
  const OrderLineText._(this._v);
  final Map<String, String> _v;

  /// A label by its source key (for keys that come from server values); null if unknown.
  String? operator [](String key) => _v[key];

  /// Every source key, in source order.
  Iterable<String> get keys => _v.keys;

  String get requested => _v['requested']!;
  String get sent => _v['sent']!;
  String get accepted => _v['accepted']!;
  String get partial => _v['partial']!;
  String get filled => _v['filled']!;
  String get rejected => _v['rejected']!;
  String get cancelled => _v['cancelled']!;
  String get blocked => _v['blocked']!;
  String get uncertain => _v['uncertain']!;
}

/// packages/core/src/order-line.ts:43 `orderLineLabels`
const Map<String, OrderLineText> orderLineLabels = {
  'en': OrderLineText._({
    'requested': 'Requested',
    'sent': 'Sent',
    'accepted': 'Accepted by the broker',
    'partial': 'Partially filled',
    'filled': 'Filled',
    'rejected': 'Rejected',
    'cancelled': 'Cancelled',
    'blocked': 'Blocked before sending',
    'uncertain': 'Unconfirmed',
  }),
  'ar': OrderLineText._({
    'requested': 'مطلوب',
    'sent': 'مُرسَل',
    'accepted': 'مقبول لدى الوسيط',
    'partial': 'منفَّذ جزئيًا',
    'filled': 'منفَّذ',
    'rejected': 'مرفوض',
    'cancelled': 'ملغى',
    'blocked': 'أُوقف قبل الإرسال',
    'uncertain': 'غير مؤكَّد',
  }),
};

/// packages/core/src/turn-activity.ts:229 `callLabels`
const Map<String, Map<String, CoreText>> activityCallLabels = {
  'trading': {
    'read': CoreText(en: 'Checking trades', ar: 'يراجع الصفقات'),
    'change': CoreText(
      en: 'Updating trading safeguards',
      ar: 'يحدّث ضوابط التداول',
    ),
    'financial': CoreText(
      en: 'Placing a trade action',
      ar: 'ينفّذ إجراء تداول',
    ),
  },
  'market': {
    'read': CoreText(en: 'Reading market data', ar: 'يقرأ بيانات السوق'),
    'change': CoreText(en: 'Setting a market watch', ar: 'يضبط مراقبة للسوق'),
  },
  'charts': {
    'read': CoreText(en: 'Reading a chart', ar: 'يقرأ رسمًا بيانيًا'),
    'change': CoreText(en: 'Working on a chart', ar: 'يعمل على رسم بياني'),
  },
  'account': {'read': CoreText(en: 'Reading the account', ar: 'يقرأ الحساب')},
  'research': {
    'read': CoreText(en: 'Searching sources', ar: 'يبحث في المصادر'),
  },
  'intelligence': {
    'read': CoreText(en: 'Reviewing analysis', ar: 'يراجع التحليل'),
    'change': CoreText(en: 'Recording analysis', ar: 'يسجّل التحليل'),
  },
  'memory': {
    'read': CoreText(en: 'Recalling', ar: 'يسترجع من الذاكرة'),
    'change': CoreText(en: 'Saving to memory', ar: 'يحفظ في الذاكرة'),
  },
  'files': {
    'read': CoreText(en: 'Reading files', ar: 'يقرأ الملفات'),
    'change': CoreText(
      en: 'Working in the workspace',
      ar: 'يعمل في مساحة العمل',
    ),
  },
  'tasks': {
    'read': CoreText(en: 'Checking tasks', ar: 'يراجع المهام'),
    'change': CoreText(en: 'Updating tasks', ar: 'يحدّث المهام'),
  },
  'collaboration': {
    'read': CoreText(en: 'Checking with agents', ar: 'يراجع الوكلاء'),
    'change': CoreText(en: 'Messaging agents', ar: 'يراسل الوكلاء'),
  },
  'voice': {
    'read': CoreText(en: 'Checking what needs you', ar: 'يراجع ما ينتظرك'),
    'change': CoreText(en: 'Notifying you', ar: 'يرسل لك تنبيهًا'),
  },
};

/// packages/core/src/turn-activity.ts:272 `genericCall`
const CoreText activityGenericCall = CoreText(
  en: 'Using a tool',
  ar: 'يستخدم أداة',
);

/// packages/core/src/turn-activity.ts:279 `toolLabels`
const Map<String, CoreText> activityToolLabels = {
  'owner_call_request': CoreText(en: 'Preparing a call', ar: 'يجهّز اتصالًا'),
  'owner_action_propose': CoreText(
    en: 'Preparing a card for you',
    ar: 'يجهّز بطاقة لك',
  ),
  'wait_for_input': CoreText(en: 'Waiting for your reply', ar: 'ينتظر ردك'),
  'group_silence': CoreText(
    en: 'Staying quiet in the group',
    ar: 'يلتزم الصمت في المجموعة',
  ),
  'message_react': CoreText(en: 'Reacting to a message', ar: 'يتفاعل مع رسالة'),
  'market_position_size': CoreText(
    en: 'Sizing a position',
    ar: 'يحسب حجم المركز',
  ),
  'market_candles_to_workspace': CoreText(
    en: 'Copying market data to the workspace',
    ar: 'ينسخ بيانات السوق إلى مساحة العمل',
  ),
  'consult_model': CoreText(
    en: 'Consulting another model',
    ar: 'يستشير نموذجًا آخر',
  ),
  'model_request': CoreText(en: 'Changing its model', ar: 'يغيّر نموذجه'),
  'model_list': CoreText(en: 'Checking its models', ar: 'يراجع نماذجه'),
  'mcp_execute': CoreText(
    en: 'Using a connected tool',
    ar: 'يستخدم أداة متصلة',
  ),
  'agent_create': CoreText(en: 'Creating an agent', ar: 'ينشئ وكيلًا'),
  'agent_inspect': CoreText(
    en: 'Reviewing an agent\'s work',
    ar: 'يراجع عمل وكيل',
  ),
  'agent_control': CoreText(
    en: 'Steering an agent\'s work',
    ar: 'يوجّه عمل وكيل',
  ),
  'news_feed_subscribe': CoreText(
    en: 'Subscribing to a news feed',
    ar: 'يشترك في موجز أخبار',
  ),
  'capabilities_list': CoreText(
    en: 'Checking capabilities',
    ar: 'يراجع القدرات',
  ),
  'secrets_list': CoreText(
    en: 'Checking your saved secrets',
    ar: 'يراجع أسرارك المحفوظة',
  ),
  'secret_delete': CoreText(
    en: 'Removing a saved secret',
    ar: 'يحذف سرًّا محفوظًا',
  ),
  'watch_cancel': CoreText(
    en: 'Updating a market watch',
    ar: 'يحدّث مراقبة للسوق',
  ),
  'watch_pause': CoreText(
    en: 'Updating a market watch',
    ar: 'يحدّث مراقبة للسوق',
  ),
  'watch_resume': CoreText(
    en: 'Updating a market watch',
    ar: 'يحدّث مراقبة للسوق',
  ),
  'watch_update': CoreText(
    en: 'Updating a market watch',
    ar: 'يحدّث مراقبة للسوق',
  ),
  'subagent_spawn': CoreText(
    en: 'Starting a helper agent',
    ar: 'يبدأ وكيلًا مساعدًا',
  ),
  'skill_package_control': CoreText(
    en: 'Working on a skill',
    ar: 'يعمل على مهارة',
  ),
  'skill_package_create': CoreText(
    en: 'Working on a skill',
    ar: 'يعمل على مهارة',
  ),
  'skill_package_import': CoreText(
    en: 'Working on a skill',
    ar: 'يعمل على مهارة',
  ),
  'skill_package_validate': CoreText(
    en: 'Working on a skill',
    ar: 'يعمل على مهارة',
  ),
  'skill_repository_inspect': CoreText(
    en: 'Reviewing skills',
    ar: 'يراجع المهارات',
  ),
  'skill_view': CoreText(en: 'Reviewing skills', ar: 'يراجع المهارات'),
  'skills_list': CoreText(en: 'Reviewing skills', ar: 'يراجع المهارات'),
};

/// packages/core/src/turn-activity.ts:34 `statuses`
const Map<String, String> activityRunStatuses = {
  'run.queued': 'queued',
  'run.leased': 'leased',
  'run.recovered': 'leased',
  'run.running': 'running',
  'run.waiting_input': 'waiting_input',
  'run.waiting_takeover': 'waiting_takeover',
  'run.completed': 'completed',
  'run.failed': 'failed',
  'run.cancelled': 'cancelled',
};

/// packages/core/src/turn-activity.ts:134 `avatar`
const Map<String, String> activityAvatar = {
  'queued': 'waiting',
  'preparing': 'thinking',
  'thinking': 'thinking',
  'searching': 'searching',
  'reading': 'inspecting',
  'analyzing': 'analyzing',
  'executing': 'executing',
  'learning': 'learning',
  'sending': 'sending',
  'writing': 'writing',
  'waiting_input': 'reviewing',
  'waiting_external': 'reviewing',
  'completed': 'success',
  'failed': 'error',
  'cancelled': 'waiting',
};

// The added languages.

/// Words the Android ports write themselves (not in a TS table), keyed for [coreTexts].
const Map<String, CoreText> androidCoreTexts = {
  // financial_boundary.dart (financial-boundary.ts:244-268).
  'financial.brokerTicket': CoreText(en: 'Broker ticket', ar: 'تذكرة الوسيط'),
  'financial.executionPrice': CoreText(
    en: 'Execution price',
    ar: 'سعر التنفيذ',
  ),
  'financial.brokerPrice': CoreText(en: 'Broker price', ar: 'سعر الوسيط'),
  'financial.notCarriedOut': CoreText(
    en: 'This request was not carried out.',
    ar: 'لم يُنفَّذ هذا الطلب.',
  ),
  'financial.brokerWords': CoreText(
    en: "In the broker's words",
    ar: 'بكلمات الوسيط',
  ),
  // order_line.dart: a market order's action.
  'order.buy': CoreText(en: 'Buy', ar: 'شراء'),
  'order.sell': CoreText(en: 'Sell', ar: 'بيع'),
  // genui/functions.dart DayLabel.
  'genui.today': CoreText(en: 'Today', ar: 'اليوم'),
  'genui.tomorrow': CoreText(en: 'Tomorrow', ar: 'غدًا'),
};

final Map<Object, (int, String, Object)> _built = {};

/// [table]'s text in [locale]'s language: its own entry for Arabic and English, else the English
/// entry with each text translated by the language's file (built once per language).
T _localized<T extends Object>(
  Map<String, T> table,
  String locale,
  Map<String, String> Function(T) values,
  T Function(Map<String, String>) make,
) {
  final tag = appLanguage(locale);
  final own = table[tag];
  if (own != null) return own;
  final built = _built[table];
  if (built != null && built.$1 == coreTranslationsVersion && built.$2 == tag) {
    return built.$3 as T;
  }
  final words = coreTranslations[tag] ?? const {};
  final made = make({
    for (final MapEntry(:key, :value) in values(table['en']!).entries)
      key: words[value] ?? value,
  });
  _built[table] = (coreTranslationsVersion, tag, made);
  return made;
}

/// [chatgptLabels] in [locale]'s language.
ChatGptText chatgptTextOf(String locale) =>
    _localized(chatgptLabels, locale, (text) => text._v, ChatGptText._);

/// [agentStatusLabels] in [locale]'s language.
AgentStatusText agentStatusTextOf(String locale) =>
    _localized(agentStatusLabels, locale, (text) => text._v, AgentStatusText._);

/// [agentModelLabels] in [locale]'s language.
AgentModelText agentModelTextOf(String locale) =>
    _localized(agentModelLabels, locale, (text) => text._v, AgentModelText._);

/// [capabilityLabels] in [locale]'s language.
CapabilityText capabilityTextOf(String locale) =>
    _localized(capabilityLabels, locale, (text) => text._v, CapabilityText._);

/// [tradeActionLabels] in [locale]'s language.
TradeActionText tradeActionTextOf(String locale) =>
    _localized(tradeActionLabels, locale, (text) => text._v, TradeActionText._);

/// [orderLineLabels] in [locale]'s language.
OrderLineText orderLineTextOf(String locale) =>
    _localized(orderLineLabels, locale, (text) => text._v, OrderLineText._);

/// Every text of these tables, English → Arabic: what an added language's file translates (its
/// `core` part, keyed by the English) and what the language tests check it against.
Map<String, String> coreTexts() {
  final texts = <String, String>{};
  void add(CoreText text) => texts[text.en] = text.ar;
  for (final table in <Map<String, CoreText>>[
    agentPermissionMessages,
    financialBoundaryMessages,
    financialUncertainMessages,
    operationStatusTexts,
    approvalStatusTexts,
    runStatusTexts,
    reachMeChannelTexts,
    reachMeHintTexts,
    replyLanguageTexts,
    ownerProfileLabels,
    preferenceFieldTexts,
    ownerProfileErrors,
    chatgptErrors,
    activityToolLabels,
    androidCoreTexts,
    ...activityCallLabels.values,
  ]) {
    table.values.forEach(add);
  }
  add(financialUnconfirmed);
  add(reachMeActivityOnly);
  add(activityGenericCall);
  void pair(Map<String, String> en, Map<String, String> ar) {
    for (final key in en.keys) {
      texts[en[key]!] = ar[key]!;
    }
  }

  pair(chatgptLabels['en']!._v, chatgptLabels['ar']!._v);
  pair(agentStatusLabels['en']!._v, agentStatusLabels['ar']!._v);
  pair(agentModelLabels['en']!._v, agentModelLabels['ar']!._v);
  pair(capabilityLabels['en']!._v, capabilityLabels['ar']!._v);
  pair(tradeActionLabels['en']!._v, tradeActionLabels['ar']!._v);
  pair(orderLineLabels['en']!._v, orderLineLabels['ar']!._v);
  return texts;
}
