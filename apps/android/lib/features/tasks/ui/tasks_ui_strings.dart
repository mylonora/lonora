// Lonora · Tasks UI — the new screens' words, [ar, en]. Registered next to tasks_strings.dart.
//
// Rule (Ahmed): every system string — tab names, buttons, labels, states, empty states, menus,
// sheets, toasts — is concise, professional Modern Standard Arabic (فصحى), never dialect.
// What the agent itself writes (its messages, task titles, steps) is not in this file.

import '../../../l10n/l10n.dart';

void registerTasksUiStrings([L10n? l10n]) {
  final target = l10n ?? L10n.instance;
  if (target.has('tku_title')) return;
  target.register(_tasksUiStrings);
}

const Map<String, List<String>> _tasksUiStrings = {
  // Tab and list
  'tku_tab': ['المهام', 'Tasks'],
  'tku_title': ['المهام', 'Tasks'],
  'tku_today': ['اليوم', 'Today'],
  'tku_all': ['الكل', 'All'],
  'tku_noMatch': ['لا مهام مطابقة', 'No tasks match.'],
  'tku_addPh': ['أضف مهمة…', 'Add a task…'],
  'tku_addPhTo': ['أضف مهمة إلى {0}…', 'Add a task for {0}…'],
  'tku_addVoice': ['إضافة مهمة صوتيًا', 'Ask for a task by voice'],
  'tku_loading': ['جارٍ التحميل', 'Loading'],

  // State words (coloured in the row, the strip and the page header)
  'tku_running': ['قيد التنفيذ', 'Working'],
  'tku_queued': ['في الانتظار', 'Queued'],
  'tku_waiting': ['بانتظار ردّك', 'Needs you'],
  'tku_paused': ['متوقفة مؤقتًا', 'Paused'],
  'tku_done': ['مكتملة', 'Done'],
  'tku_failed': ['فشلت', 'Failed'],
  'tku_stopped': ['ملغاة', 'Stopped'],

  // Page and details sheet
  'tku_details': ['تفاصيل المهمة', 'Task details'],
  'tku_refresh': ['تحديث', 'Refresh'],
  'tku_more': ['المزيد', 'More'],
  'tku_steps': ['الخطوات', 'Steps'],
  'tku_stepsOf': ['{done} من {total} خطوات', '{done} of {total} steps'],
  'tku_happened': ['سجل النشاط', 'What happened'],
  'tku_made': ['النتائج', 'What it made'],
  'tku_updated': ['آخر تحديث {time}', 'Updated {time}'],
  'tku_pin': ['تثبيت', 'Pin'],
  'tku_unpin': ['إلغاء التثبيت', 'Unpin'],

  // ⋮ menu
  'tku_rename': ['إعادة تسمية', 'Rename'],
  'tku_pause': ['إيقاف مؤقت', 'Pause'],
  'tku_resume': ['استئناف', 'Resume'],
  'tku_stop': ['إلغاء المهمة', 'Cancel task'],
  'tku_stopYes': ['تأكيد الإلغاء', 'Cancel it'],

  // Timeline lines
  'tku_evRunStarted': ['بدأ العمل', 'Started working'],
  'tku_evRunDone': ['اكتملت جولة عمل', 'Finished a run'],
  'tku_evRunFailed': ['فشلت جولة عمل', 'A run failed'],
  'tku_evRunStopped': ['أُوقفت جولة عمل', 'A run was stopped'],
  'tku_evWaiting': ['بانتظار ردّك', 'Waiting for you'],
  'tku_evFailed': ['توقفت المهمة بسبب خطأ', 'Stopped on an error'],
  'tku_evComment': ['تعليق', 'Comment'],
  'tku_evRetry': ['أُعيدت المحاولة', 'Tried again'],
  'tku_evApprovalAsked': ['طُلبت موافقتك', 'Asked for your approval'],
  'tku_evApproved': ['وافقتَ على الطلب', 'You approved'],
  'tku_evDenied': ['رُفض الطلب', 'Declined'],
};
