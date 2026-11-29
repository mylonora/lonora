import '../../l10n/l10n.dart';

/// Android-only labels of the sign-in, server and connect screens. Everything else on those
/// screens uses Lonora's own catalog (apps/mobile/lib/i18n.ts keys). The two error-code keys
/// (`invalid_email`, `invalid_password`) are the server's own codes for `POST /onboarding`, so
/// `L10n.errorText` finds them.
void registerAuthStrings([L10n? l10n]) {
  final target = l10n ?? L10n.instance;
  if (target.has('auth_sessionEnded')) return;
  target.register(_authStrings);
}

const Map<String, List<String>> _authStrings = {
  // Web wording «انتهت جلستك» (apps/web AuthFlow.tsx:167) with the next step.
  'auth_sessionEnded': [
    'انتهت جلستك. سجّل الدخول مجددًا.',
    'Your session ended. Sign in again.',
  ],
  'auth_change': ['تغيير', 'Change'],
  'auth_continue': ['متابعة', 'Continue'],
  'auth_checking': ['جارٍ التحقق من الخادم…', 'Checking the server…'],
  'auth_httpsRequired': [
    'يجب أن يبدأ عنوان الخادم بـ https://. يُقبل http:// للعناوين المحلية فقط.',
    'The server address must start with https://. http:// is accepted only for local addresses.',
  ],
  'auth_notLonora': [
    'لم يُجب هذا العنوان كخادم Lonora. تحقق من العنوان.',
    'This address did not answer as a Lonora server. Check the address.',
  ],
  'auth_showPassword': ['إظهار كلمة المرور', 'Show password'],
  'auth_hidePassword': ['إخفاء كلمة المرور', 'Hide password'],
  'auth_switchLanguage': ['تغيير اللغة', 'Change language'],
  // Under «تسجيل الدخول»: a Lonora Cloud account is made on the website (the second part opens
  // https://lonora.io/#start in the browser).
  'auth_noAccount': ['ما عندك حساب؟', 'No account?'],
  // Lonora Cloud's sign-in (VISION Amendment 8): no server address; email and password, Google or
  // Telegram; the account is made on the website.
  'auth_cloudHint': [
    'ادخل بالحساب الذي أنشأته على موقع Lonora.',
    'Sign in with the account you made on the Lonora website.',
  ],
  'auth_google': ['المتابعة باستخدام Google', 'Continue with Google'],
  'auth_telegram': ['المتابعة باستخدام Telegram', 'Continue with Telegram'],
  'auth_createAccount': ['أنشئ حسابًا', 'Create an account'],
  'auth_telegramWaiting': [
    'أكمل في Telegram، ثم عُد إلى Lonora.',
    'Finish in Telegram, then come back to Lonora.',
  ],
  'auth_telegramTimeout': [
    'لم يصل الرد من Telegram. حاول مرة أخرى.',
    'No answer came from Telegram. Try again.',
  ],
  'auth_pending': [
    'حسابك بانتظار الموافقة. تجد حالته في حسابك على الموقع.',
    'Your account is waiting for approval. Its state is on your account on the website.',
  ],
  'auth_suspended': [
    'حسابك موقوف. افتح حسابك على الموقع لمعرفة السبب.',
    'Your account is suspended. Open your account on the website to see why.',
  ],
  'auth_rejected': [
    'لم تتم الموافقة على حسابك. افتح حسابك على الموقع لمعرفة السبب.',
    'Your account was not approved. Open your account on the website to see why.',
  ],
  'auth_account': ['الحساب', 'Account'],
  'auth_wayUnknown': [
    'هذا الحساب غير مربوط بحساب Lonora. ادخل بالبريد وكلمة المرور، ثم أضفه من الإعدادات.',
    'This account is not linked to Lonora. Sign in with your email and password, then add it in Settings.',
  ],
  // Settings: the owner's ways to sign in.
  'auth_ways': ['طرق تسجيل الدخول', 'Ways to sign in'],
  'auth_wayPassword': ['كلمة المرور', 'Password'],
  'auth_wayGoogle': ['Google', 'Google'],
  'auth_wayTelegram': ['Telegram', 'Telegram'],
  'auth_wayOn': ['مضاف', 'Added'],
  'auth_wayOff': ['غير مضاف', 'Not added'],
  'auth_wayAdd': ['إضافة', 'Add'],
  'auth_wayRemove': ['إزالة', 'Remove'],
  'auth_wayRemoveTitle': ['إزالة طريقة الدخول؟', 'Remove this way to sign in?'],
  'auth_wayRemoveBody': [
    'لن تستطيع الدخول بها بعد الآن، هنا وعلى الموقع.',
    'You will no longer sign in with it, here and on the website.',
  ],
  'auth_wayAdded': ['أُضيفت طريقة الدخول.', 'Way to sign in added.'],
  'auth_wayRemoved': ['أُزيلت طريقة الدخول.', 'Way to sign in removed.'],
  'auth_changePassword': ['تغيير كلمة المرور', 'Change password'],
  'auth_setPassword': ['تعيين كلمة مرور', 'Set a password'],
  'auth_currentPassword': ['كلمة المرور الحالية', 'Current password'],
  'auth_newPassword': ['كلمة المرور الجديدة', 'New password'],
  'auth_passwordChanged': [
    'تغيرت كلمة المرور، هنا وعلى الموقع.',
    'Password changed, here and on the website.',
  ],
  'auth_save': ['حفظ', 'Save'],
  'sign_in_last_way': [
    'لا تُزال آخر طريقة لتسجيل الدخول.',
    'The last way to sign in cannot be removed.',
  ],
  'sign_in_way_taken': [
    'هذا الحساب مربوط بحساب Lonora آخر.',
    'This account is linked to another Lonora account.',
  ],
  'cloud_account_unavailable': [
    'تعذّر الوصول إلى حسابك على Lonora Cloud، ولم يتغير شيء. حاول بعد قليل.',
    'Lonora Cloud could not be reached, and nothing changed. Try again shortly.',
  ],
  'sign_in_unavailable': [
    'هذه الطريقة غير متاحة الآن.',
    'This way to sign in is not available now.',
  ],
  'auth_signUpAt': ['سجّل من lonora.io', 'Sign up at lonora.io'],
  'invalid_email': [
    'أدخل بريدًا إلكترونيًا صحيحًا.',
    'Enter a valid email address.',
  ],
  'invalid_password': [
    'كلمة المرور 12 حرفًا على الأقل.',
    'The password must be at least 12 characters.',
  ],
};
