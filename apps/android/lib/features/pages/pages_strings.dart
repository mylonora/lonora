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
  'pg_pages': ['الصفحات', 'Pages'],
  'pg_agentWorks': ['الأعمال', 'Work'],
  'pg_pinned': ['مثبّتة', 'Pinned'],
  'pg_showMore': ['عرض المزيد', 'Show more'],
  'pg_private': ['أنت فقط', 'Only you'],
  'pg_people': ['أشخاص محددون', 'Specific people'],
  'pg_link': ['أي شخص لديه الرابط', 'Anyone with the link'],
  'pg_empty': [
    'الصفحات التي يبنيها هذا الوكيل لك تظهر هنا.',
    'Pages this agent builds for you appear here.',
  ],
  'pg_open': ['فتح', 'Open'],
  'pg_rename': ['إعادة التسمية', 'Rename'],
  'pg_title': ['العنوان', 'Title'],
  'pg_share': ['مشاركة', 'Share'],
  'pg_copyLink': ['نسخ الرابط', 'Copy link'],
  'pg_shareLink': ['مشاركة الرابط', 'Share link'],
  'pg_linkCopied': ['نُسخ الرابط', 'Link copied'],
  'pg_pin': ['تثبيت', 'Pin'],
  'pg_unpin': ['إلغاء التثبيت', 'Unpin'],
  'pg_delete': ['حذف', 'Delete'],
  'pg_deleteQ': ['حذف {0}؟', 'Delete {0}?'],
  'pg_deleted': ['حُذفت هذه الصفحة', 'This page was deleted'],
  'pg_email': ['البريد الإلكتروني', 'Email'],
  'pg_addPerson': ['إضافة', 'Add'],
  'pg_remove': ['إزالة', 'Remove'],
  'pg_sharedWithYou': ['صفحات مشتركة معك', 'Pages shared with you'],
  'pg_sharedEmpty': [
    'لا توجد صفحات مشتركة معك بعد.',
    'No pages shared with you yet.',
  ],
  'pg_sharedBy': ['من {0}', 'From {0}'],
  'pg_review': ['المراجعة', 'Review'],
  'pg_comments': ['التعليقات', 'Comments'],
  'pg_noComments': ['لا تعليقات بعد.', 'No comments yet.'],
  'pg_addComment': ['أضف تعليقاً', 'Add a comment'],
  'pg_section': ['القسم', 'Section'],
  'pg_goToSection': ['اذهب إلى القسم', 'Go to section'],
  'pg_resolve': ['تم الحل', 'Resolve'],
  'pg_resolved': ['محلول', 'Resolved'],
  'pg_askRevision': ['اطلب تعديلاً', 'Ask for a revision'],
  'pg_revisionAsked': ['طُلب التعديل', 'Revision asked for'],
  'pg_revisionPending': ['التعديل قيد التجهيز', 'Revision in progress'],
  'pg_revisionReady': ['المسودة جاهزة', 'Draft ready'],
  'pg_revisionFailed': ['تعذّر التعديل', "Revision didn't work"],
  'pg_draft': ['مراجعة مسودة', 'Draft revision'],
  'pg_publish': ['نشر المراجعة', 'Publish revision'],
  'pg_published': ['نُشرت المراجعة', 'Revision published'],
  'pg_backToLatest': ['العودة إلى الأحدث', 'Back to latest'],
  'pg_addToHome': ['أضف إلى الشاشة الرئيسية', 'Add to home screen'],
  'pg_removeFromHome': ['أزل من الشاشة الرئيسية', 'Remove from home screen'],
  'pg_addedToHome': ['أضيفت إلى الشاشة الرئيسية', 'Added to home screen'],
  'pg_removedFromHome': [
    'أزيلت من الشاشة الرئيسية',
    'Removed from home screen',
  ],
  'pg_cannotPin': [
    'لا يسمح هذا الهاتف بإضافة اختصارات',
    "This phone doesn't allow shortcuts",
  ],
};
