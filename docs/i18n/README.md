# Lonora's languages

Fifteen languages, Arabic first (VISION 17): `ar`, `en`, `de`, `es`, `fr`, `he`, `it`, `ja`,
`ko`, `nl`, `pl`, `pt-BR`, `ru`, `tr`, `zh-Hans`. Arabic and Hebrew read right to left. Every
added language uses the fixed words of [glossary.md](glossary.md).

## Where the words live

Arabic and English are written where they are used; each added language is one file per part
of the product, translating all of it.

| Part | Arabic and English | Each added language |
|---|---|---|
| Android app | `apps/android/assets/l10n/{ar,en}.json` (the catalog), `'key': ['ar', 'en']` tables features register in code, and the core tables in `lib/l10n/core/core_tables.g.dart` | `apps/android/assets/l10n/<tag>.json`: `texts` (catalog and registered keys), `core` (core texts, keyed by their English), `plurals` (count phrases by plural category) |
| Server | `say(locale, "English", "Arabic")` in the code, and `packages/bus/src/lonora_bus/attention_messages.json` | `packages/contracts/src/lonora_contracts/languages/<tag>.json`: `text` (keyed by the English), `attention` (by code) |
| Chart (both copies) | the shared verbatim block of `apps/android/assets/chart/lonora-chart.js` and `apps/chart-renderer/chart-runtime/renderer.js` | the same block, `TOOLTIP_WORDS` |
| Cloud public page | `<span class="ar">` / `<span class="en">` pairs in `cloud/site/public/index.html` | `cloud/site/public/i18n/<tag>.json`, keyed by the English span's HTML |

The staff admin panel stays Arabic. A text a language's file lacks reads in English.

The catalogs were first ported from the removed Expo app by a converter that no longer exists;
the committed files are now the source. `apps/android/test/l10n/fixtures` keep the outputs the
TS functions gave then, for the ported functions' tests.

## Adding or changing a text

1. Write it in Arabic and English where it is used (a catalog key, a registered table, a core
   table, or `say(...)` on the server).
2. Add its translation to each added language's file. The language tests say what is missing:
   `apps/android/test/l10n/languages_test.dart`, `tests/test_owner_languages.py` and the Cloud
   site's `tests/languages.test.js`.
3. Placeholders (`{name}`, `{0}`, `{count}`) stay exactly as in English; HTML tags on the
   Cloud page too.

A count phrase that changes with the number goes into `pluralSources`
(`lib/l10n/plurals.dart`) and each file's `plurals`, one form per plural category of the
language (CLDR): `one`/`other`, Hebrew `one`/`two`/`other`, Polish and Russian
`one`/`few`/`many`/`other`, Japanese, Korean and Chinese `other`.
