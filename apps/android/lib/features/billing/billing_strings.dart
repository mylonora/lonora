import '../../l10n/l10n.dart';

/// The Billing screen's, payment sheet's and hold banner's labels (11 §11.6.3).
void registerBillingStrings([L10n? l10n]) {
  final target = l10n ?? L10n.instance;
  if (target.has('bl_title')) return;
  target.register(_billingStrings);
}

/// The label of an operation kind (07); an unknown kind shows as it is.
String operationKindKey(String kind) => switch (kind) {
  'answer' ||
  'setup' ||
  'retrieval' ||
  'subagent' ||
  'compaction' ||
  'review' ||
  'voice' => 'bl_op_$kind',
  _ => '',
};

/// The message of a payment error code shown in the sheet.
String paymentErrorKey(String code) => switch (code) {
  'tx' ||
  'option' ||
  'tx_used' ||
  'no_wallet' ||
  'no_config' ||
  'rate_limited' ||
  'billing_site_unavailable' => 'bl_err_$code',
  _ => 'bl_err_other',
};

const Map<String, List<String>> _billingStrings = {
  'bl_title': ['الاشتراك والرصيد', 'Subscription and balance'],
  'bl_overview': ['نظرة عامة', 'Overview'],
  'bl_usage': ['الاستهلاك', 'Usage'],
  'bl_payments': ['المدفوعات', 'Payments'],
  'bl_subscription': ['الاشتراك الشهري', 'Monthly subscription'],
  'bl_active': ['فعّال', 'Active'],
  'bl_expired': ['منتهٍ', 'Expired'],
  'bl_cancelled': ['ملغى', 'Cancelled'],
  'bl_unknown': ['غير معروف', 'Unknown'],
  'bl_endsOn': ['ينتهي في {0}', 'Ends on {0}'],
  'bl_endedOn': ['انتهى في {0}', 'Ended on {0}'],
  'bl_perMonth': ['{0} USD شهرياً', '{0} USD a month'],
  'bl_renew': ['جدّد', 'Renew'],
  'bl_balance': ['الرصيد', 'Balance'],
  'bl_available': ['المتاح', 'Available'],
  'bl_held': ['المحجوز', 'On hold'],
  'bl_topUp': ['اشحن', 'Top up'],
  'bl_topUpOptions': ['خيارات الشحن', 'Top-up options'],
  'bl_topUpRow': [
    'ادفع {0} USDT ← رصيد {1} USD',
    'Pay {0} USDT → {1} USD credit',
  ],
  'bl_model': ['النموذج', 'Model'],
  'bl_siteDown': [
    'تعذّر الوصول إلى موقع الفوترة، ويُعرض آخر وضع معروف.',
    "The billing site couldn't be reached; showing the last known state.",
  ],
  'bl_total': ['الإجمالي', 'Total'],
  'bl_byDay': ['حسب اليوم', 'By day'],
  'bl_byAgent': ['حسب الوكيل', 'By agent'],
  'bl_byKind': ['حسب نوع العملية', 'By operation'],
  'bl_noUsage': ['لا استهلاك في هذه الفترة.', 'No usage in this period.'],
  'bl_range': ['الفترة', 'Period'],
  'bl_pickRange': ['اختر الفترة', 'Choose the period'],
  'bl_done': ['تم', 'Done'],
  'bl_exportCsv': ['تصدير CSV', 'Export CSV'],
  'bl_otherAgent': ['وكيل محذوف', 'Deleted agent'],
  'bl_noAgent': ['بلا وكيل', 'No agent'],
  'bl_op_answer': ['الردود', 'Answers'],
  'bl_op_setup': ['الإعداد', 'Setup'],
  'bl_op_retrieval': ['البحث في الذاكرة', 'Memory search'],
  'bl_op_subagent': ['الوكلاء المساعدون', 'Helper agents'],
  'bl_op_compaction': ['تلخيص المحادثات', 'Conversation summaries'],
  'bl_op_review': ['مراجعة الموافقات', 'Approval checks'],
  'bl_op_voice': ['الصوت', 'Voice'],
  'bl_noPayments': ['لا مدفوعات بعد.', 'No payments yet.'],
  'bl_kindSubscription': ['اشتراك شهر', 'One month subscription'],
  'bl_kindTopUp': ['شحن رصيد', 'Balance top-up'],
  'bl_submitted': ['قيد المراجعة', 'Submitted'],
  'bl_verified': ['مؤكَّد', 'Verified'],
  'bl_rejected': ['مرفوض', 'Rejected'],
  'bl_submittedOn': ['أُرسل في {0}', 'Sent on {0}'],
  'bl_decidedOn': ['رُوجع في {0}', 'Reviewed on {0}'],
  'bl_txCopied': ['نُسخ معرّف التحويل', 'Transfer id copied'],
  'bl_pay': ['الدفع', 'Payment'],
  'bl_paying': ['المبلغ', 'Amount'],
  'bl_payAmount': ['{0} USDT', '{0} USDT'],
  'bl_credit': ['يُضاف إلى الرصيد {0} USD', '{0} USD is added to your balance'],
  'bl_wallet': ['عنوان المحفظة', 'Wallet address'],
  'bl_network': ['الشبكة', 'Network'],
  'bl_networkOnly': [
    'أرسل USDT على شبكة TRON (TRC-20) فقط',
    'Send USDT on the TRON (TRC-20) network only',
  ],
  'bl_copy': ['نسخ', 'Copy'],
  'bl_walletCopied': ['نُسخ العنوان', 'Address copied'],
  'bl_next': ['التالي', 'Next'],
  'bl_back': ['رجوع', 'Back'],
  'bl_tx': ['معرّف التحويل', 'Transfer id'],
  'bl_txHint': [
    '64 حرفاً من 0 إلى 9 ومن a إلى f',
    '64 characters, 0 to 9 and a to f',
  ],
  'bl_submit': ['إرسال', 'Submit'],
  'bl_unavailable': [
    'الدفع غير متاح الآن',
    'Payment is not available right now',
  ],
  'bl_sent': ['أُرسل التحويل للمراجعة', 'Transfer sent for review'],
  'bl_err_tx': ['معرّف التحويل غير صالح', 'This transfer id is not valid'],
  'bl_err_option': [
    'خيار الشحن هذا لم يعد متاحاً',
    'This top-up option is no longer offered',
  ],
  'bl_err_tx_used': [
    'استُخدم معرّف التحويل هذا من قبل',
    'This transfer id was already used',
  ],
  'bl_err_no_wallet': [
    'الدفع غير متاح الآن',
    'Payment is not available right now',
  ],
  'bl_err_no_config': [
    'الدفع غير متاح الآن',
    'Payment is not available right now',
  ],
  'bl_err_rate_limited': [
    'محاولات كثيرة، حاول بعد قليل',
    'Too many tries; try again in a moment',
  ],
  'bl_err_billing_site_unavailable': [
    'تعذّر الوصول إلى موقع الفوترة، حاول بعد قليل',
    "The billing site couldn't be reached; try again in a moment",
  ],
  'bl_err_other': ['تعذّر إرسال التحويل', "The transfer couldn't be sent"],
  'bl_holdBalance': [
    'توقّف لونورا: نفد الرصيد المدفوع مسبقاً',
    'Lonora is paused: your prepaid balance is used up',
  ],
  'bl_holdSubscription': [
    'توقّف لونورا: انتهى الاشتراك الشهري',
    'Lonora is paused: your monthly subscription has ended',
  ],
  'bl_holdKept': [
    'لا يُحذف شيء، وتبقى المحادثات والصفحات والحسابات كما هي',
    'Nothing is deleted.',
  ],
};
