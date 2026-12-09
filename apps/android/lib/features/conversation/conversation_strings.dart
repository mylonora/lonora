import '../../l10n/l10n.dart';

final Expando<bool> _registered = Expando('conversation strings');

/// Android-only conversation labels (Lonora's catalog has no counterpart). Everything else in
/// the conversation uses Lonora's own keys. Registers once per [L10n] (default
/// [L10n.instance]); the screen calls it on its first build.
void registerConversationStrings([L10n? l10n]) {
  final target = l10n ?? L10n.instance;
  if (_registered[target] == true) return;
  _registered[target] = true;
  target.register({
    // Message long-press menu: Reply · Copy · Select text · ….
    'conv_selectText': ['تحديد النص', 'Select text'],
    // Attach menu: Camera · Photos · Files · Web search.
    'conv_camera': ['الكاميرا', 'Camera'],
    // Confirmation before an unsent message is removed from this device.
    'conv_discardUnsentQ': [
      'حذف الرسالة غير المرسلة؟',
      'Delete the unsent message?',
    ],
    'conv_discardUnsentBody': [
      'لم تصل هذه الرسالة إلى الخادم، وستُحذف من هذا الجهاز فقط.',
      'This message never reached the server; it is removed from this device only.',
    ],
    // A thread or an agent that no longer exists.
    'conv_unavailable': [
      'هذه المحادثة لم تعد متاحة.',
      'This conversation is no longer available.',
    ],
    'conv_agentUnavailable': [
      'هذا الوكيل لم يعد متاحًا.',
      'This agent is no longer available.',
    ],
    // The composer hint of a direct conversation names its agent.
    'conv_messageTo': ['أرسل رسالة إلى {0}', 'Message {0}'],
    'conv_replyTo': ['الرد على {0}', 'Replying to {0}'],
    'conv_replyToYou': ['الرد على رسالتك', 'Replying to yourself'],
    'conv_newMessages': ['رسائل جديدة', 'New messages'],
    'conv_newMessagesCount': ['رسائل جديدة: {0}', 'New messages: {0}'],
    'conv_find': ['البحث في المحادثة', 'Search this conversation'],
    'conv_findCount': ['{0} من {1}', '{0} of {1}'],
    'conv_findNone': ['لا نتائج', 'No results'],
    'conv_findOlder': ['النتيجة الأقدم', 'Older result'],
    'conv_findNewer': ['النتيجة الأحدث', 'Newer result'],
    'conv_findClose': ['إغلاق البحث', 'Close search'],
    // A finished reply's folded steps: «تم · 3 خطوات · 9 ث».
    'conv_stepsDone': ['تم', 'Done'],
    'conv_stepsSeconds': ['{0} ث', '{0} s'],
    'conv_stepsMinutes': ['{0} د', '{0} min'],
    'conv_stepsEarlier': ['+{0} خطوات سابقة', '+{0} earlier steps'],
    'conv_stepFailed': ['فشل', 'failed'],
    'conv_stepWebSearch': ['بحث في الويب', 'Web search'],
    'conv_stepWebFetch': ['قراءة صفحة', 'Reading a page'],
    'conv_stepBrowser': ['تصفّح موقع', 'Browsing a site'],
    'conv_stepComputer': ['استخدام الحاسوب', 'Using the computer'],
    'conv_stepFiles': ['العمل على الملفات', 'Working with files'],
    'conv_stepShell': ['تشغيل أمر', 'Running a command'],
    'conv_stepMemory': ['حفظ في الذاكرة', 'Saved to memory'],
    'conv_stepHistory': ['البحث في المحادثات', 'Searching chats'],
    'conv_stepAsk': ['سؤالك', 'Asking you'],
    'conv_stepQuote': ['جلب السعر', 'Getting the price'],
    'conv_stepCandles': ['قراءة الشموع', 'Reading candles'],
    'conv_stepMarket': ['ملخص السوق', 'Market snapshot'],
    'conv_stepAccount': ['عرض الحساب', 'Reading the account'],
    'conv_stepTrade': ['تنفيذ صفقة', 'Placing a trade'],
    'conv_stepClose': ['إغلاق صفقات', 'Closing positions'],
    'conv_stepTask': ['تحديث المهام', 'Updating tasks'],
    'conv_stepSchedule': ['ضبط موعد', 'Scheduling'],
    'conv_stepAgent': ['التواصل مع وكيل', 'Talking to an agent'],
    'conv_stepSubagent': ['تشغيل مساعد', 'Running a helper'],
    'conv_stepTool': ['أداة', 'A tool'],
    // The empty, unfocused composer: a long press records a voice note, a tap types.
    'conv_holdToTalk': [
      'اضغط مطولاً للتحدث، انقر للكتابة',
      'Hold to talk, tap to type',
    ],
    // The first row of the header capsule's actions menu (a direct conversation).
    'conv_agentProfile': ['ملف الوكيل', 'Agent profile'],
    // The header capsule's hint and menu name in a group conversation (`actions` names an
    // agent's).
    // Pulled up from the bottom of a chat: the agent's info sheet and its actions.
    'conv_agentInfo': ['معلومات الوكيل', 'Agent info'],
    'conv_infoMessage': ['مراسلة', 'Message'],
    'conv_infoCall': ['اتصال', 'Call'],
    'conv_groupActions': ['إجراءات المجموعة', 'Group actions'],
    // The composer's @ list (Lonora Web's wording, apps/web/src/i18n/locales/ar/messages.po).
    'conv_mentionList': ['الإشارة إلى وكيل', 'Mention an agent'],
    'conv_groupMembers': ['أعضاء المجموعة', 'Group members'],
    'conv_bringAgent': [
      'إشراك وكيل في المحادثة',
      'Bring an agent into the conversation',
    ],
    'conv_lead': ['القائد', 'Lead'],
    // The «@الكل» token and row.
    'conv_all': ['الكل', 'all'],
    // The «/» list (Web's wording).
    'conv_noCommand': ['لا يوجد أمر بهذا الاسم', 'No command by that name'],
    'conv_skillsOf': ['مهارات {0}', "{0}'s skills"],
    // The safety sheet's button on an operation awaiting the broker: it opens the operation's
    // resolve card (Web's wording, AgentSheet.tsx).
    'conv_resolve': ['حسم', 'Resolve'],
    // Its spoken label, naming the operation: «حسم: شراء XAUUSD».
    'conv_resolveOp': ['حسم: {0}', 'Resolve: {0}'],
    // The agent's status line under the header, as TalkBack reads it (Web's wording,
    // AgentSheet.tsx `StatusLine`): «الحالة: يراقب XAUUSD».
    'conv_status': ['الحالة: {0}', 'Status: {0}'],
    // Agents talking among themselves: the folded row in the chat and its read-only page.
    'conv_discussion': ['نقاش بين {0} و{1}', 'Discussion between {0} and {1}'],
    'conv_viewOnly': ['للاطّلاع فقط', 'View only'],
    'conv_discussionLive': ['يتناقشون', 'Talking'],
    'conv_discussionWriting': ['يكتب إلى {0}…', 'Writing to {0}…'],
    'conv_discussionOpen': ['فتح النقاش', 'Open the discussion'],
    'conv_discussionNote': [
      'نقاش بين الوكلاء للاطّلاع فقط، ولا يمكن الرد فيه.',
      'A discussion between the agents. You can read it, but not reply.',
    ],
  });
}

/// A discussion's message count: «رسالة واحدة», «رسالتان», «٣ رسائل», «١١ رسالة».
String discussionMessagesWord(String locale, int count) {
  if (locale != 'ar') return count == 1 ? 'one message' : '$count messages';
  if (count == 1) return 'رسالة واحدة';
  if (count == 2) return 'رسالتان';
  return count <= 10 ? '$count رسائل' : '$count رسالة';
}
