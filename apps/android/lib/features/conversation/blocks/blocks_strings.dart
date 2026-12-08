import '../../../l10n/l10n.dart';

final Expando<bool> _registered = Expando('block strings');

/// The words of protocol 2 message blocks the server leaves to the app (11 §11.5).
void registerBlockStrings([L10n? l10n]) {
  final target = l10n ?? L10n.instance;
  if (_registered[target] == true) return;
  _registered[target] = true;
  target.register({
    // Approval card actions.
    'blk_allow': ['اسمح مرة', 'Allow once'],
    'blk_always': ['اسمح دائماً', 'Always allow'],
    'blk_deny': ['ارفض', 'Deny'],
    'blk_expired': ['انتهت المهلة ولم يُنفّذ', 'Expired, not done'],
    'blk_dismissed': ['أُغلق دون إجابة', 'Closed without an answer'],
    'blk_answered': ['الإجابة: {0}', 'Answer: {0}'],
    'blk_allowed': ['سُمح به', 'Allowed'],
    'blk_denied': ['رُفض', 'Denied'],
    // A helper the agent started for a side task.
    'blk_helperRunning': ['قيد العمل', 'Working'],
    'blk_helperDone': ['اكتمل', 'Done'],
    'blk_helperFailed': ['لم يكتمل', 'Did not finish'],
    'blk_helperStop': ['إيقاف', 'Stop'],
    // The agent's own words on a trade approval.
    'blk_agentWords': ['كلام الوكيل', "The agent's words"],
    // Trade order facts.
    'blk_account': ['الحساب', 'Account'],
    'blk_symbol': ['الرمز', 'Symbol'],
    'blk_side': ['الاتجاه', 'Side'],
    'blk_buy': ['شراء', 'Buy'],
    'blk_sell': ['بيع', 'Sell'],
    'blk_volume': ['الحجم', 'Volume'],
    'blk_entry': ['سعر الدخول', 'Entry'],
    'blk_price': ['السعر', 'Price'],
    'blk_stopLoss': ['وقف الخسارة', 'Stop loss'],
    'blk_takeProfit': ['جني الأرباح', 'Take profit'],
    'blk_ticket': ['رقم التذكرة', 'Ticket'],
    'blk_simulation': ['محاكاة', 'Simulation'],
    // Settle card: what happened to an operation whose result is unknown.
    'blk_executed': ['نُفّذ', 'Executed'],
    'blk_notExecuted': ['لم يُنفّذ', 'Not executed'],
    'blk_unknown': ['لا أعرف', "I don't know"],
    'blk_unknownKept': [
      'سيبقى السؤال معلّقًا حتى يتأكد لونورا من الوسيط.',
      'The question stays open until Lonora confirms with the broker.',
    ],
    'blk_settledByBroker': ['حسمه الوسيط', 'Settled by the broker'],
    // Secret ask.
    'blk_enterSecret': ['أدخل القيمة', 'Enter it'],
    'blk_secretField': ['القيمة', 'Value'],
    'blk_send': ['أرسل', 'Send'],
    'blk_secretSent': ['أُرسلت القيمة', 'Sent'],
    // Billing notice (07 §4.11.6 keys; the server's English is the source).
    'billing.notice.balance': [
      'لم يبدأ العمل: الرصيد غير كافٍ. اشحن الرصيد ثم أرسل رسالتك من جديد.',
      'Not started: your balance is too low. Top up to continue, then send your message again.',
    ],
    'billing.notice.subscription': [
      'لم يبدأ العمل: انتهى الاشتراك. جدّده ثم أرسل رسالتك من جديد.',
      'Not started: your subscription has ended. Renew it to continue, then send your message again.',
    ],
    'billing.notice.balance.run': [
      'توقّف العمل: الرصيد غير كافٍ. ما أُنجز يبقى كما هو. اشحن الرصيد ثم أرسل طلبك من جديد.',
      'Stopped: your balance is too low. What was already done stays done. Top up, then send your request again.',
    ],
    'billing.notice.subscription.run': [
      'توقّف العمل: انتهى الاشتراك. ما أُنجز يبقى كما هو. جدّده ثم أرسل طلبك من جديد.',
      'Stopped: your subscription has ended. What was already done stays done. Renew it, then send your request again.',
    ],
    'billing.notice.balance.approval': [
      'لم يُنفّذ بعد: الرصيد غير كافٍ. اشحن الرصيد ثم اضغط «اسمح» مرة أخرى.',
      'Not done yet: your balance is too low. Top up, then tap Allow again.',
    ],
    'billing.notice.subscription.approval': [
      'لم يُنفّذ بعد: انتهى الاشتراك. جدّده ثم اضغط «اسمح» مرة أخرى.',
      'Not done yet: your subscription has ended. Renew it, then tap Allow again.',
    ],
    'blk_topUp': ['اشحن الرصيد', 'Top up'],
    'blk_renew': ['جدّد الاشتراك', 'Renew'],
  });
}

/// The catalog key of a billing notice's sentence (11 §3.5.2).
String billingNoticeKey(String reason, String stopped) {
  final base = reason == 'subscription'
      ? 'billing.notice.subscription'
      : 'billing.notice.balance';
  return stopped == 'message' ? base : '$base.$stopped';
}
