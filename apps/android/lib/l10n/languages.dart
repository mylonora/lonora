/// Lonora's fifteen languages: their tags, their own names, which read right to left, and how
/// any locale (the phone's, a saved choice, a server's) maps onto one of them.
library;

/// The fifteen tags, Arabic first (VISION 17), in the order the picker shows them.
const List<String> appLanguages = [
  'ar',
  'en',
  'de',
  'es',
  'fr',
  'he',
  'it',
  'ja',
  'ko',
  'nl',
  'pl',
  'pt-BR',
  'ru',
  'tr',
  'zh-Hans',
];

/// Each language in its own name, as the picker shows it.
const Map<String, String> languageNames = {
  'ar': 'العربية',
  'en': 'English',
  'de': 'Deutsch',
  'es': 'Español',
  'fr': 'Français',
  'he': 'עברית',
  'it': 'Italiano',
  'ja': '日本語',
  'ko': '한국어',
  'nl': 'Nederlands',
  'pl': 'Polski',
  'pt-BR': 'Português (Brasil)',
  'ru': 'Русский',
  'tr': 'Türkçe',
  'zh-Hans': '简体中文',
};

/// Whether [tag] reads right to left (Arabic and Hebrew).
bool isRtlLanguage(String tag) => tag == 'ar' || tag == 'he';

/// The language of [locale] among the fifteen, or null: matched by language, so any Portuguese
/// reads Português (Brasil) and any Chinese reads 简体中文; `iw` is Hebrew's old code.
String? matchLanguage(String locale) {
  final code = locale.split(RegExp('[-_]')).first.toLowerCase();
  return switch (code) {
    'pt' => 'pt-BR',
    'zh' => 'zh-Hans',
    'iw' => 'he',
    _ => appLanguages.contains(code) ? code : null,
  };
}

/// [locale] as one of the fifteen tags, English when it is none of them.
String appLanguage(String locale) => matchLanguage(locale) ?? 'en';

/// The locale `intl` formats [tag]'s dates and numbers with.
String intlLocale(String tag) => switch (tag) {
  'pt-BR' => 'pt_BR',
  'zh-Hans' => 'zh',
  _ => tag,
};
