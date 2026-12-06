import '../../l10n/l10n.dart';

/// The Pages screens' labels (11 §11.6.2).
void registerPagesStrings([L10n? l10n]) {
  final target = l10n ?? L10n.instance;
  if (target.has('pg_page')) return;
  target.register(_pagesStrings);
}

const Map<String, List<String>> _pagesStrings = {
  'pg_page': ['صفحة', 'Page'],
  'pg_gone': ['هذه الصفحة لم تعد متاحة', "This page isn't available"],
  'pg_failed': ['تعذّر عرض هذه الصفحة.', "This page couldn't be shown."],
  'pg_offline': [
    'تُعرض النسخة المحفوظة على هذا الهاتف.',
    'Showing the copy saved on this phone.',
  ],
  'pg_openLinkQ': ['فتح هذا الرابط؟', 'Open this link?'],
  'pg_openLink': ['فتح', 'Open'],
};
