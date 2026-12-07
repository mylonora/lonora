/// Lonora's words on Android in fifteen languages ([appLanguages]), Arabic first (default `ar`,
/// right to left like Hebrew). Arabic and English are the catalogs assets/l10n/{ar,en}.json plus
/// the tables features register in code; each added language is one file,
/// `assets/l10n/<tag>.json`, translating all of it: `texts` (catalog and registered keys), `core`
/// (the @lonora/core tables, keyed by their English) and `plurals` (count phrases by plural
/// category). A text missing in a language reads in English.
///
/// ```dart
/// final l10n = await L10n.load();                 // once, before runApp
/// MaterialApp(locale: l10n.locale, localizationsDelegates: [l10n.delegate, ...]);
/// context.t('sh_unreadN', const [], {'count': 3}); // «3 غير مقروءة»
/// ```
library;

import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';

import 'core/text.dart';
import 'core/time_separators.dart';
import 'errors.dart';
import 'fill.dart';
import 'format.dart';
import 'languages.dart';
import 'plurals.dart' as plurals;

export 'attention.dart';
export 'bidi.dart';
export 'core/core.dart';
export 'errors.dart';
export 'fill.dart';
export 'format.dart';
export 'languages.dart';
export 'plurals.dart';

/// [key]'s text, decoded on the current isolate: [AssetBundle.loadString] moves a payload over
/// 10 KB to a worker isolate, which every language file (bigger than that) would trigger. One
/// decode of a few hundred KB, once per language, costs it here instead.
Future<String> _readAsset(AssetBundle bundle, String key) async =>
    utf8.decode((await bundle.load(key)).buffer.asUint8List());

/// The app's labels in its fifteen languages, the current locale, and the Expo app's helpers
/// bound to it.
class L10n {
  /// Catalogs given directly (tests, previews). The app uses [load].
  L10n({
    required Map<String, String> ar,
    required Map<String, String> en,
    Locale locale = defaultLocale,
  }) : _catalogs = {'ar': Map.of(ar), 'en': Map.of(en)},
       _locale = ValueNotifier(normalize(locale));

  /// Arabic is the default and first language.
  static const Locale defaultLocale = Locale('ar');

  /// The fifteen languages, in the picker's order.
  static final List<Locale> supportedLocales = [
    for (final tag in appLanguages) localeOf(tag),
  ];

  static const String arAsset = 'assets/l10n/ar.json';
  static const String enAsset = 'assets/l10n/en.json';

  /// The file of an added language.
  static String assetOf(String tag) => 'assets/l10n/$tag.json';

  /// The Flutter locale of one of the fifteen tags.
  static Locale localeOf(String tag) => switch (tag) {
    'pt-BR' => const Locale('pt', 'BR'),
    'zh-Hans' => const Locale.fromSubtags(
      languageCode: 'zh',
      scriptCode: 'Hans',
    ),
    _ => Locale(tag),
  };

  /// The tag of [locale] among the fifteen, English when it is none of them.
  static String tagOf(Locale locale) => appLanguage(locale.toLanguageTag());

  static L10n? _instance;

  /// The instance [load] made, for code without a BuildContext.
  static L10n get instance =>
      _instance ?? (throw StateError('L10n.load() has not run yet'));
  static set instance(L10n value) => _instance = value;

  /// The instance, or null before [load] (tests that need no words).
  static L10n? get maybeInstance => _instance;

  /// Loads both catalogs and the date symbols, once at startup, and makes the result
  /// [instance]. [locale] is the saved choice (the app store keeps it), `ar` by default.
  static Future<L10n> load({
    AssetBundle? bundle,
    Locale locale = defaultLocale,
  }) async {
    final assets = bundle ?? rootBundle;
    final texts = await Future.wait([
      _readAsset(assets, arAsset),
      _readAsset(assets, enAsset),
    ]);
    await ensureDateFormatting();
    Map<String, String> read(String text) =>
        (jsonDecode(text) as Map<String, dynamic>).cast<String, String>();
    final l10n = L10n(ar: read(texts[0]), en: read(texts[1]), locale: locale);
    await l10n.useLanguage(l10n.lang, bundle: assets);
    return _instance = l10n;
  }

  /// [locale] as one of the fifteen ([tagOf]).
  static Locale normalize(Locale locale) => localeOf(tagOf(locale));

  final Map<String, Map<String, String>> _catalogs;
  final ValueNotifier<Locale> _locale;
  final Set<String> _missing = {};

  /// The current locale, one of [supportedLocales].
  Locale get locale => _locale.value;

  /// Notifies when the locale changes (the app rebuilds with it).
  ValueListenable<Locale> get localeListenable => _locale;

  /// The current language's tag (`ar`, `en`, `de`, `pt-BR`…): the `locale` the TS functions take.
  String get lang => tagOf(_locale.value);

  /// Arabic and Hebrew read right to left.
  bool get isRtl => isRtlLanguage(lang);
  TextDirection get textDirection =>
      isRtl ? TextDirection.rtl : TextDirection.ltr;

  /// Switches the language; persisting the choice is the app store's job, and an added
  /// language's file is loaded first by [useLanguage] (until then its texts read in English).
  void setLocale(Locale locale) => _locale.value = normalize(locale);

  /// Whether [tag]'s texts are here (Arabic and English always; an added language once loaded).
  bool hasLanguage(String tag) => _catalogs.containsKey(appLanguage(tag));

  /// Loads [tag]'s file once, when it is an added language (Arabic and English are always here).
  Future<void> useLanguage(String tag, {AssetBundle? bundle}) async {
    if (_catalogs.containsKey(tag) || !appLanguages.contains(tag)) return;
    final text = await _readAsset(bundle ?? rootBundle, assetOf(tag));
    addLanguage(tag, jsonDecode(text) as Map<String, dynamic>);
  }

  /// Adds an added language from its file's contents (`texts`, `core`, `plurals`).
  void addLanguage(String tag, Map<String, dynamic> file) {
    Map<String, dynamic> part(String name) =>
        (file[name] as Map<String, dynamic>?) ?? const {};
    _catalogs[tag] = part('texts').cast<String, String>();
    coreTranslations[tag] = part('core').cast<String, String>();
    plurals.pluralTranslations[tag] = {
      for (final MapEntry(:key, :value) in part('plurals').entries)
        key: (value as Map<String, dynamic>).cast<String, String>(),
    };
    coreTranslationsVersion++;
  }

  /// The delegate to give MaterialApp (with the Global*Localizations delegates).
  LocalizationsDelegate<L10n> get delegate => L10nDelegate(this);

  /// Whether the catalog has [key] (in either language).
  bool has(String key) =>
      _catalogs['ar']!.containsKey(key) || _catalogs['en']!.containsKey(key);

  /// Every key, in source order.
  Iterable<String> get keys => _catalogs['en']!.keys;

  /// The raw label of [key] in [language] (a tag, default the current one): a key missing there
  /// reads in English, a key missing everywhere reads as itself, and both are reported in debug
  /// builds.
  String translate(String key, [String? language]) {
    final lang = language ?? this.lang;
    final own = _catalogs[lang]?[key];
    if (own != null) return own;
    final english = _catalogs['en']![key];
    assert(() {
      if (_missing.add('$lang:$key')) {
        debugPrint(
          english == null
              ? 'L10n: missing key "$key"'
              : 'L10n: "$key" has no $lang text; showing English',
        );
      }
      return true;
    }());
    return english ?? key;
  }

  /// The keys looked up and not found, as `lang:key` (debug builds only).
  @visibleForTesting
  Set<String> get debugMissingKeys => Set.unmodifiable(_missing);

  /// The label of [key] in the current language with its `{0}` `{1}` … filled from
  /// [positional] and its `{name}` placeholders from [named], as the TS `fill()`.
  String t(
    String key, [
    List<Object?> positional = const [],
    Map<String, Object?> named = const {},
  ]) {
    final template = translate(key);
    if (positional.isEmpty && named.isEmpty) return template;
    return fill(
      template,
      positional.isEmpty ? null : positional,
      named.isEmpty ? null : named,
    );
  }

  /// Adds a feature's own labels, as `'key': ['ar text', 'en text']`, for Android-only UI; each
  /// added language's file translates them under the same key. Lonora's existing labels are
  /// never replaced: reuse them instead (a different text for an existing key fails an assert in
  /// debug builds and is ignored).
  void register(Map<String, List<String>> table) {
    for (final MapEntry(:key, :value) in table.entries) {
      if (value.length != 2) {
        throw ArgumentError.value(value, key, 'expected [ar, en]');
      }
      final ar = _catalogs['ar']!;
      final en = _catalogs['en']!;
      if (ar.containsKey(key) || en.containsKey(key)) {
        assert(
          ar[key] == value[0] && en[key] == value[1],
          'L10n.register: "$key" is already a label with other words',
        );
        continue;
      }
      ar[key] = value[0];
      en[key] = value[1];
    }
  }

  /// The owner text of an API error code; null [code] (no HTTP answer) reads `network`. See
  /// [errorTextFor] for the order.
  String errorText(String? code, {String? fallback}) => errorTextFor(
    code,
    lang,
    label: translate,
    hasLabel: has,
    fallback: fallback,
  );

  /// A conversation's time separator: the time alone today («٩:٠٥ ص»), else the date and the
  /// time («٢٤ نوفمبر ٧:٥٤ م»).
  String timeSeparator(Object createdAt, {DateTime? now}) =>
      formatTimeSeparator(createdAt, lang, now: now);

  /// «محادثة واحدة», «محادثتان», «3 محادثات», «11 محادثة».
  String chatsWord(int count) => plurals.chatsWord(lang, count);
  String stepsWord(int count) => plurals.stepsWord(lang, count);

  /// «وكيل واحد», «وكيلان», «3 وكلاء», «11 وكيلًا», «100 وكيل».
  String agentsWord(int count) => plurals.agentsWord(lang, count);

  /// The toast after the offline queue went out by itself.
  String waitingSentText(int count) => plurals.waitingSentText(lang, count);

  /// The offline strip's queued count ('' when nothing waits).
  String networkWaitingText(int count) =>
      plurals.networkWaitingText(lang, count);
}

/// Gives [L10n] to the widget tree and keeps its locale in step with the app's.
class L10nDelegate extends LocalizationsDelegate<L10n> {
  const L10nDelegate(this.l10n);

  final L10n l10n;

  @override
  bool isSupported(Locale locale) =>
      matchLanguage(locale.toLanguageTag()) != null;

  @override
  Future<L10n> load(Locale locale) {
    final tag = L10n.tagOf(locale);
    if (l10n._catalogs.containsKey(tag)) {
      l10n.setLocale(locale);
      return SynchronousFuture(l10n);
    }
    return l10n.useLanguage(tag).then((_) {
      l10n.setLocale(locale);
      return l10n;
    });
  }

  @override
  bool shouldReload(L10nDelegate old) => old.l10n != l10n;
}

/// `context.l10n` and `context.t(…)`.
extension L10nContext on BuildContext {
  /// The tree's [L10n] (rebuilding this widget when the locale changes), else [L10n.instance].
  L10n get l10n => Localizations.of<L10n>(this, L10n) ?? L10n.instance;

  /// [L10n.t] in this context.
  String t(
    String key, [
    List<Object?> positional = const [],
    Map<String, Object?> named = const {},
  ]) => l10n.t(key, positional, named);
}
