// Every text the app shows, in English with its Arabic: what each added language's file
// (assets/l10n/<tag>.json) must translate, part by part. The language tests check the files
// against it.
import 'dart:convert';
import 'dart:io';

import 'package:lonora/app/app_strings.dart';
import 'package:lonora/avatar/src/avatar_faces.dart';
import 'package:lonora/l10n/core/core_tables.g.dart';
import 'package:lonora/l10n/l10n.dart';

typedef Pair = ({String en, String ar});

/// `texts`: every catalog and registered key; `core`: the English-keyed texts (the core
/// tables, the ports' own words, the avatar, the server error texts); `plurals`: the count
/// phrases' English forms.
typedef LanguageSources = ({
  Map<String, Pair> texts,
  Map<String, String> core,
  Map<String, Map<String, String>> plurals,
});

Map<String, String> _catalog(String lang) =>
    (jsonDecode(File('assets/l10n/$lang.json').readAsStringSync()) as Map)
        .cast<String, String>();

LanguageSources languageSources() {
  final l10n = L10n(ar: _catalog('ar'), en: _catalog('en'));
  L10n.instance = l10n;
  registerAllStrings();
  final core = coreTexts();
  for (final face in avatarFaces) {
    core[face.en] = face.ar;
  }
  for (final word in avatarWords.values) {
    core[word.en] = word.ar;
  }
  for (final text in serverErrorTexts.values) {
    core[text[1]] = text[0];
  }
  return (
    texts: {
      for (final key in l10n.keys)
        key: (en: l10n.translate(key, 'en'), ar: l10n.translate(key, 'ar')),
    },
    core: core,
    plurals: pluralSources,
  );
}

/// An added language's file.
Map<String, dynamic> languageFile(String tag) =>
    jsonDecode(File('assets/l10n/$tag.json').readAsStringSync())
        as Map<String, dynamic>;
