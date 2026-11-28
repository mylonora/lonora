// The chart page bundled as app assets (assets/chart): KLineChart is the server renderer's own
// vendored build, byte for byte, with its licence files and the SHA-256 THIRD_PARTY_NOTICES.md
// records; the page's scene mapping is renderer.js's, unchanged; it loads nothing but its own
// files, under a strict Content Security Policy; and the assets are bundled. The page's behaviour
// in a browser is test/features/charts/js/chart_page_test.mjs.
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:flutter/foundation.dart' show LicenseRegistry;
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/features/charts/charts_strings.dart';
import 'package:lonora/l10n/l10n.dart';

const _assets = 'assets/chart';
const _server = '../chart-renderer/chart-runtime';

String _read(String path) => File(path).readAsStringSync();

/// The top-level blocks of [region] (separated by blank lines at two-space indentation).
List<String> _blocks(String region) => [
  for (final block in region.split(RegExp(r'\n\s*\n')))
    if (block.trim().isNotEmpty) block.trimRight(),
];

/// The names of the functions [source] declares at its top level.
Set<String> _functions(String source) => {
  for (final m in RegExp(
    r'^  (?:async )?function (\w+)\(',
    multiLine: true,
  ).allMatches(source))
    m.group(1)!,
};

/// The source of the top-level function [name] of [source].
String _function(String source, String name) {
  final start = source.indexOf(
    RegExp('^  (?:async )?function $name\\(', multiLine: true),
  );
  return source.substring(start, source.indexOf('\n  }\n', start) + 4);
}

/// The text of [source] from [start] to the first [end] after it.
String _between(String source, String start, String end) {
  final from = source.indexOf(start);
  expect(from, isNonNegative, reason: start);
  return source.substring(from, source.indexOf(end, from) + end.length);
}

void main() {
  test(
    'KLineChart is the server renderer\'s vendored build, byte for byte',
    () {
      for (final name in [
        'klinecharts.min.js',
        'LICENSE',
        'NOTICE',
        'LICENSE-lightweight-charts',
      ]) {
        final ours = File('$_assets/vendor/$name').readAsBytesSync();
        final theirs = File('$_server/vendor/$name').readAsBytesSync();
        expect(sha256.convert(ours), sha256.convert(theirs), reason: name);
      }
      final digest = sha256
          .convert(File('$_assets/vendor/klinecharts.min.js').readAsBytesSync())
          .toString();
      expect(
        digest,
        '18fc369aa3ba17a9e190559e12c2c8b60270087817d3b06df78fd7dc77977ad3',
      );
      final notices = _read('../../THIRD_PARTY_NOTICES.md');
      expect(notices, contains(digest));
      expect(notices, contains('apps/android/assets/chart/vendor'));
      expect(
        _read('$_assets/vendor/klinecharts.min.js'),
        contains('KLineChart v10.1.1'),
      );
    },
  );

  test('the scene mapping is renderer.js\'s, unchanged', () {
    final page = _read('$_assets/lonora-chart.js');
    final renderer = _read('$_server/renderer.js');
    const open =
        '  // ---- verbatim: apps/chart-renderer/chart-runtime/renderer.js ----';
    const close = '  // ---- end verbatim ----';
    final region = page.substring(
      page.indexOf(open) + open.length,
      page.indexOf(close),
    );
    final blocks = _blocks(region);
    expect(blocks.length, greaterThan(20));
    for (final block in blocks) {
      expect(renderer, contains(block), reason: block.split('\n').first);
    }
    // Every function of the renderer is here, but those that talk to its own host and its own
    // chart (the page has its own bridge and keeps the owner's viewport), and period().
    expect(_functions(renderer).difference(_functions(region)), {
      'notify',
      'apply',
      'period',
    });
    // Outside the copied part, none of its functions is declared again.
    final rest = page.replaceFirst(region, '');
    expect(_functions(rest).intersection(_functions(region)), isEmpty);
    // period() is renderer.js's, taking the server's monthly `1mn` as well: renderer.js refuses
    // it. Once renderer.js has the same function, it goes back to the copied part.
    final ours = _function(page, 'period');
    expect(ours, isNot(_function(renderer, 'period')));
    expect(ours, contains(r'/^(\d{1,3})(mn|[mhdwM])$/'));
    // The page's apply() keeps the owner's viewport, but maps the candles, the indicators and the
    // drawings with renderer.js's own statements.
    for (final (start, end) in const [
      ('const bars = scene.candles.map(', '}));'),
      ('scene.indicators.forEach(', '});'),
      ('const drawings = scene.annotations', '.filter(Boolean);'),
    ]) {
      final statement = _between(_function(renderer, 'apply'), start, end);
      expect(statement.split('\n').length, greaterThan(3), reason: start);
      expect(_function(page, 'apply'), contains(statement), reason: start);
    }
  });

  test('the page loads its own files alone, under a strict policy', () {
    final html = _read('$_assets/index.html');
    final policy = RegExp(
      r'http-equiv="Content-Security-Policy"\s+content="([^"]+)"',
    ).firstMatch(html)!.group(1)!;
    final directives = {
      for (final d in policy.split(';').map((d) => d.trim()))
        d.split(' ').first: d.split(' ').skip(1).toList(),
    };
    expect(directives['default-src'], ["'none'"]);
    expect(directives['script-src'], ["'self'"]);
    expect(directives['style-src'], ["'self'"]);
    expect(directives['base-uri'], ["'none'"]);
    expect(directives['form-action'], ["'none'"]);
    expect(policy, isNot(contains('unsafe')));
    expect(RegExp(r'(src|href)="([^"]+)"').allMatches(html).map((m) => m[2]), [
      'chart.css',
      'vendor/klinecharts.min.js',
      'lonora-chart.js',
    ]);
    for (final file in ['index.html', 'chart.css', 'lonora-chart.js']) {
      expect(
        _read('$_assets/$file'),
        isNot(matches(RegExp(r'https?://|//[a-z0-9.-]+\.[a-z]{2,}/'))),
        reason: file,
      );
    }
    // No inline script or style for the policy to allow.
    expect(html, isNot(contains('<script>')));
    expect(html, isNot(contains('style=')));
  });

  test('the page is bundled', () {
    final pubspec = _read('pubspec.yaml');
    expect(pubspec, contains('    - assets/chart/\n'));
    expect(pubspec, contains('    - assets/chart/vendor/\n'));
  });

  test(
    'its licences are listed with the app\'s (About), from start-up',
    () async {
      TestWidgetsFlutterBinding.ensureInitialized();
      // registerAllStrings runs this at start-up.
      registerChartsStrings(await L10n.load());
      Future<List<String>> listed() async => [
        await for (final e in LicenseRegistry.licenses)
          if (e.packages.contains('klinecharts'))
            e.paragraphs.map((p) => p.text).join('\n'),
      ];
      final texts = await listed();
      expect(texts, hasLength(chartLicenseFiles.length));
      for (final (i, file) in chartLicenseFiles.indexed) {
        expect(
          texts[i].replaceAll(RegExp(r'\s+'), ' '),
          _read('$_assets/vendor/$file').replaceAll(RegExp(r'\s+'), ' ').trim(),
          reason: file,
        );
      }
      // Once only.
      registerChartLicenses();
      expect(await listed(), hasLength(chartLicenseFiles.length));
      expect(texts.first, contains('KLineChart'));
    },
  );
}
