// Labels of the app lock. The wording is Lonora's Web client's (apps/web/src/shell/settings
// AppLock.tsx and DevicePages.tsx, with their Arabic in apps/web/src/i18n/locales/ar/messages.po);
// the tries left take their Arabic dual and singular, and what to do when the code is forgotten
// and the line when the phone's fingerprints changed are Android's own.
import '../../l10n/l10n.dart';

L10n? _registeredFor;

/// Registers the lock labels once per catalog (idempotent).
void registerLockStrings([L10n? l10n]) {
  final target = l10n ?? L10n.instance;
  if (identical(_registeredFor, target)) return;
  _registeredFor = target;
  target.register(_strings);
}

const _strings = <String, List<String>>{
  'lk_title': ['قفل التطبيق', 'App lock'],
  // The lock page.
  'lk_enterCode': ['أدخل رمز القفل', 'Enter the lock code'],
  'lk_chooseCode': ['اختر رمزًا من 4 أرقام', 'Choose a 4-digit code'],
  'lk_enterAgain': ['أعد إدخال الرمز', 'Enter the code again'],
  'lk_mismatch': [
    'الرمزان غير متطابقين. اختر رمزًا جديدًا',
    'The codes do not match. Choose a new code',
  ],
  'lk_wrong': ['رمز غير صحيح', 'Wrong code'],
  'lk_wrongLeft': [
    'رمز غير صحيح. بقيت {0} محاولات',
    'Wrong code. {0} tries left',
  ],
  'lk_wrongTwoLeft': [
    'رمز غير صحيح. بقيت محاولتان',
    'Wrong code. 2 tries left',
  ],
  'lk_wrongOneLeft': [
    'رمز غير صحيح. بقيت محاولة واحدة',
    'Wrong code. 1 try left',
  ],
  'lk_verifying': ['جارٍ التحقق…', 'Verifying…'],
  'lk_cooldown': [
    'محاولات كثيرة. حاول بعد {0} ث',
    'Too many tries. Try again in {0} s',
  ],
  'lk_entered': ['{0} من 4', '{0} of 4'],
  'lk_bio': ['الفتح بالبصمة أو الوجه', 'Unlock with fingerprint or face'],
  // The phone's own prompt, under its title.
  'lk_bioHint': ['تحقّق من هويتك', 'Verify it is you'],
  // A fingerprint added to the phone (or all removed) since fingerprint unlock was turned on.
  'lk_bioChanged': [
    'تغيّرت بصمات الهاتف، فأُوقف الفتح بالبصمة. أدخل الرمز.',
    'The phone\'s fingerprints changed, so fingerprint unlock is off. Enter the code.',
  ],
  // Forgotten code.
  'lk_forgot': ['نسيت الرمز؟', 'Forgot the code?'],
  'lk_forgotBody': [
    'سجّل الخروج ثم سجّل الدخول مرة أخرى بحسابك: يزيل ذلك قفل التطبيق من هذا الهاتف. لا يُحذف شيء من Lonora، أما الرسائل التي لم تُرسَل بعد من هذا الهاتف والمسودات فتُحذف.',
    'Sign out, then sign in again with your account: that removes the app lock from this phone. Nothing is deleted from Lonora; messages not yet sent from this phone and drafts are discarded.',
  ],
  // Settings.
  'lk_lockWithCode': ['قفل التطبيق برمز', 'Lock the app with a code'],
  'lk_onSub': [
    'يُطلب الرمز عند فتح Lonora',
    'The code is asked when Lonora opens',
  ],
  'lk_offSub': [
    'احمِ محادثاتك برمز من 4 أرقام',
    'Protect your conversations with a 4-digit code',
  ],
  'lk_bioSub': ['بدل كتابة الرمز', 'Instead of typing the code'],
  'lk_autoLock': ['القفل التلقائي', 'Auto-lock'],
  'lk_immediately': ['فورًا', 'Immediately'],
  'lk_after1m': ['بعد دقيقة', 'After a minute'],
  'lk_after15m': ['بعد 15 دقيقة', 'After 15 minutes'],
  'lk_changeCode': ['تغيير الرمز', 'Change the code'],
  'lk_forgotNote': [
    'إذا نسيت الرمز فسجّل الخروج ثم سجّل الدخول مرة أخرى: يزيل ذلك القفل من هذا الهاتف، ولا يُحذف شيء من Lonora.',
    'If you forget the code, sign out and sign in again: that removes the lock from this phone, and nothing is deleted from Lonora.',
  ],
  'lk_turnedOn': ['فُعّل قفل التطبيق', 'App lock turned on'],
  'lk_turnedOff': ['أُوقف قفل التطبيق', 'App lock turned off'],
  'lk_changed': ['غُيّر رمز القفل', 'The lock code was changed'],
  'lk_bioOn': [
    'فُعّل الفتح بالبصمة أو الوجه',
    'Fingerprint or face unlock is on',
  ],
  'lk_bioFailed': [
    'لم يؤكّد الجهاز. حاول مرة أخرى.',
    'The device did not confirm. Try again.',
  ],
};
