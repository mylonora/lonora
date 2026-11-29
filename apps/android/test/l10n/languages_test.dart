// Each added language's file (assets/l10n/<tag>.json) against every text the app shows: exactly the
// same keys as English, the same placeholders in each text, no empty text, every count phrase in
// the language's own plural forms; lookups read the file and fall back to English; Hebrew reads
// right to left.
import 'package:flutter/widgets.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/l10n/l10n.dart';

import 'language_sources.dart';

final _placeholder = RegExp(r'\{[^{}]*\}');

/// A text's placeholders: the name, and for `{dir:above|below}` how many words it chooses from.
List<String> placeholders(String text) => [
  for (final match in _placeholder.allMatches(text))
    switch (match[0]!.substring(1, match[0]!.length - 1).split(':')) {
      [final name, final spec] => '$name:${'|'.allMatches(spec).length}',
      final parts => parts.first,
    },
]..sort();

/// Each language's plural categories (CLDR cardinals).
const pluralCategories = {
  'de': {'one', 'other'},
  'es': {'one', 'other'},
  'fr': {'one', 'other'},
  'he': {'one', 'two', 'other'},
  'it': {'one', 'other'},
  'ja': {'other'},
  'ko': {'other'},
  'nl': {'one', 'other'},
  'pl': {'one', 'few', 'many', 'other'},
  'pt-BR': {'one', 'other'},
  'ru': {'one', 'few', 'many', 'other'},
  'tr': {'one', 'other'},
  'zh-Hans': {'other'},
};

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final sources = languageSources();
  final added = [
    for (final tag in appLanguages)
      if (tag != 'ar' && tag != 'en') tag,
  ];

  test('the thirteen added languages, each with its plural categories', () {
    expect(added, hasLength(13));
    expect(pluralCategories.keys.toSet(), added.toSet());
  });

  for (final tag in added) {
    group(tag, () {
      final file = languageFile(tag);
      final texts = (file['texts'] as Map).cast<String, String>();
      final core = (file['core'] as Map).cast<String, String>();
      final plurals = (file['plurals'] as Map).map(
        (id, forms) =>
            MapEntry(id as String, (forms as Map).cast<String, String>()),
      );

      test('has exactly the keys English has', () {
        expect(texts.keys.toSet(), sources.texts.keys.toSet());
        expect(core.keys.toSet(), sources.core.keys.toSet());
        expect(plurals.keys.toSet(), sources.plurals.keys.toSet());
      });

      test('keeps every placeholder and leaves no text empty', () {
        for (final MapEntry(:key, :value) in texts.entries) {
          final english = sources.texts[key]!.en;
          expect(value.trim().isEmpty, english.trim().isEmpty, reason: key);
          expect(placeholders(value), placeholders(english), reason: key);
        }
        for (final MapEntry(:key, :value) in core.entries) {
          expect(value.trim().isEmpty, key.trim().isEmpty, reason: key);
          expect(placeholders(value), placeholders(key), reason: key);
        }
      });

      test('writes each count phrase in its own plural forms', () {
        for (final MapEntry(key: id, value: forms) in plurals.entries) {
          expect(
            forms.keys.toSet(),
            containsAll(pluralCategories[tag]!),
            reason: id,
          );
          for (final form in forms.values) {
            expect(form, contains('{count}'), reason: id);
          }
        }
      });
    });
  }

  group('lookup', () {
    late L10n l10n;
    setUp(() {
      l10n = L10n(
        ar: {'hello': 'مرحبًا {name}', 'only': 'فقط'},
        en: {'hello': 'Hello {name}', 'only': 'Only'},
      );
      l10n.addLanguage('de', {
        'texts': {'hello': 'Hallo {name}'},
        'core': {'Broker ticket': 'Broker-Ticket'},
        'plurals': {
          'chats': {'one': '{count} Chat', 'other': '{count} Chats'},
        },
      });
      l10n.setLocale(const Locale('de'));
    });
    tearDown(() {
      coreTranslations.remove('de');
      pluralTranslations.remove('de');
    });

    test('an added language reads its file and falls back to English', () {
      expect(l10n.lang, 'de');
      expect(l10n.t('hello', const [], {'name': 'Sara'}), 'Hallo Sara');
      expect(l10n.t('only'), 'Only');
      expect(brokerTicketLabel('de'), 'Broker-Ticket');
      expect(brokerPriceLabel('price', 'de'), 'Broker price');
      expect(l10n.chatsWord(1), '1 Chat');
      expect(l10n.chatsWord(3), '3 Chats');
      expect(l10n.agentsWord(3), '3 agents');
    });

    test('a language outside the fifteen reads English', () {
      l10n.setLocale(const Locale('sv'));
      expect(l10n.lang, 'en');
      expect(l10n.t('hello', const [], {'name': 'Sara'}), 'Hello Sara');
    });
  });

  group('right to left', () {
    testWidgets('Hebrew reads right to left, as Arabic does', (tester) async {
      final l10n = await L10n.load(locale: const Locale('he'));
      expect(l10n.isRtl, isTrue);
      expect(l10n.textDirection, TextDirection.rtl);
      late TextDirection direction;
      await tester.pumpWidget(
        Localizations(
          locale: const Locale('he'),
          delegates: [l10n.delegate, GlobalWidgetsLocalizations.delegate],
          child: Builder(
            builder: (context) {
              direction = Directionality.of(context);
              return Text(context.t('today'), textDirection: direction);
            },
          ),
        ),
      );
      expect(direction, TextDirection.rtl);
      expect(
        find.text(languageFile('he')['texts']['today'] as String),
        findsOneWidget,
      );
      for (final tag in ['de', 'ja', 'ru']) {
        expect(isRtlLanguage(tag), isFalse, reason: tag);
      }
    });
  });

  group('plural categories', () {
    // CLDR's cardinal rules, as `intl` applies them: the forms each count takes.
    const cases = {
      'ru': {1: 'one', 2: 'few', 5: 'many', 11: 'many', 21: 'one', 22: 'few'},
      'pl': {1: 'one', 2: 'few', 5: 'many', 12: 'many', 22: 'few', 25: 'many'},
      'he': {1: 'one', 2: 'two', 3: 'other', 10: 'other'},
      'de': {0: 'other', 1: 'one', 2: 'other'},
      'fr': {0: 'one', 1: 'one', 2: 'other'},
      'pt-BR': {0: 'one', 1: 'one', 2: 'other'},
      'ja': {1: 'other', 2: 'other'},
      'zh-Hans': {1: 'other', 5: 'other'},
    };
    for (final MapEntry(key: tag, value: counts) in cases.entries) {
      test(tag, () {
        for (final MapEntry(key: count, value: category) in counts.entries) {
          expect(pluralCategory(tag, count), category, reason: '$tag $count');
        }
      });
    }

    test('each language\'s file gives each count its own form', () {
      for (final tag in added) {
        final forms = ((languageFile(tag)['plurals'] as Map)['chats'] as Map)
            .cast<String, String>();
        final l10n = L10n(ar: const {}, en: const {})
          ..addLanguage(tag, languageFile(tag));
        for (final count in [1, 2, 3, 5, 11, 21, 22, 100]) {
          final category = pluralCategory(tag, count);
          expect(
            chatsWord(tag, count),
            (forms[category] ?? forms['other']!).replaceAll(
              '{count}',
              '$count',
            ),
            reason: '$tag $count',
          );
        }
        coreTranslations.remove(tag);
        pluralTranslations.remove(tag);
        expect(l10n.hasLanguage(tag), isTrue);
      }
    });
  });
}
