// The Arabic and English catalogs, the app's source of truth since the Expo app was removed: the
// same keys in both languages and the counts first ported.
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

Map<String, String> catalog(String lang) =>
    (jsonDecode(File('assets/l10n/$lang.json').readAsStringSync()) as Map)
        .cast<String, String>();

final Map<String, dynamic> manifest = jsonDecode(
  File('test/l10n/fixtures/catalog_manifest.json').readAsStringSync(),
) as Map<String, dynamic>;

void main() {
  final ar = catalog('ar');
  final en = catalog('en');

  test('every key is in both catalogs, in the same order', () {
    expect(ar.keys.toList(), en.keys.toList());
  });

  test('key counts per catalog equal the source counts', () {
    final sources = (manifest['sources'] as Map).cast<String, dynamic>();
    int count(String path) => (sources[path] as Map)['keys'] as int;
    expect(count('apps/mobile/lib/i18n.ts'), 590);
    expect(count('apps/mobile/lib/labels-shell.ts'), 176);
    expect(count('apps/mobile/lib/labels-shell-extra.ts'), 2);
    expect(count('apps/mobile/lib/incoming-call-labels.json'), 16);
    expect(count('apps/mobile/lib/attention-labels.ts'), 27 + 4);

    const nativeLabels = 58;
    const nativeAttentionLabels = 1;
    // Ported keys deleted since: voice_transport_unconfigured (v2 has no voice provider setting).
    const retired = 1;
    // Attention items are gone (push kinds replace them): their 31 labels and every
    // `attention.` key.
    const retiredAttentionLabels = 31;
    const retiredAttentionKeys = 31 + nativeAttentionLabels;
    // The status line under the agent's name is gone, with its setting and its limit line.
    const retiredStatusLine = 3;
    const retiredProviderAndModelLabels = 54;
    for (final lang in [ar, en]) {
      final keys = lang.keys;
      expect(keys.length, manifest['total']);
      expect(
        keys.length,
        590 +
            176 +
            2 +
            16 +
            31 +
            nativeLabels +
            nativeAttentionLabels -
            retired -
            retiredAttentionLabels -
            retiredAttentionKeys -
            retiredStatusLine -
            retiredProviderAndModelLabels,
      );
      expect(keys.where((k) => k.startsWith('sh_')).length, 176 + 2);
      expect(keys.where((k) => k.startsWith('incoming.')).length, 16);
      expect(
        keys.where((k) => k.startsWith('attention.')).length,
        31 + nativeAttentionLabels - retiredAttentionKeys,
      );
      expect(
        keys.where((k) => !k.contains('.') && !k.startsWith('sh_')).length,
        590 +
            nativeLabels -
            retired -
            retiredAttentionLabels -
            retiredStatusLine -
            retiredProviderAndModelLabels,
      );
    }
  });

  test('no empty text, and both languages have the same placeholders', () {
    final placeholder = RegExp(r'\{\w+\}');
    Set<String> of(String text) =>
        placeholder.allMatches(text).map((m) => m[0]!).toSet();
    for (final key in en.keys) {
      expect(en[key]!.trim(), isNotEmpty, reason: key);
      expect(ar[key]!.trim(), isNotEmpty, reason: key);
      expect(of(ar[key]!), of(en[key]!), reason: key);
    }
  });
}
