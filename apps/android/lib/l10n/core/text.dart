/// The shared shape of @lonora/core text: one sentence in English and Arabic, and in each added
/// language from that language's file (its `core` part, keyed by the English sentence).
library;

import '../languages.dart';

/// Whether @lonora/core writes [locale] the Arabic way: Arabic for any `ar*` locale, else
/// English (every module's `language(locale)`, e.g. packages/core/src/financial-boundary.ts:50-52).
/// Digits, separators and isolation follow it; words follow [coreIn].
String language(String locale) => locale.startsWith('ar') ? 'ar' : 'en';

/// The added languages' core texts, tag → English → translation. [L10n] fills a language's
/// entry when it loads that language's file.
final Map<String, Map<String, String>> coreTranslations = {};

/// Bumped whenever [coreTranslations] changes, so tables built from it are built again.
int coreTranslationsVersion = 0;

/// [en] in [locale]'s language: [ar] in Arabic, the language file's translation in an added
/// language, else [en].
String coreIn(String locale, String en, String ar) {
  final tag = appLanguage(locale);
  if (tag == 'ar') return ar;
  if (tag == 'en') return en;
  return coreTranslations[tag]?[en] ?? en;
}

/// `{ en, ar }` of a @lonora/core table (the TS `Text` type).
class CoreText {
  const CoreText({required this.en, required this.ar});

  final String en;
  final String ar;

  /// The text in [locale]'s language (the TS `pick`).
  String pick(String locale) => coreIn(locale, en, ar);
}
