// The viewer document the app builds is byte-identical to the server's (viewer.py), read from
// the shared fixture tests/fixtures/pages/viewer_documents.json; the bridge parsers refuse what
// the host must not take, as tests/test_page_viewer.py does.
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/features/pages/page_viewer_document.dart';

void main() {
  test('every fixture document is built byte for byte', () {
    final cases = jsonDecode(
      File('../../tests/fixtures/pages/viewer_documents.json')
          .readAsStringSync(),
    ) as List;
    expect(cases, isNotEmpty);
    for (final c in cases.cast<Map<String, dynamic>>()) {
      final i = c['inputs'] as Map<String, dynamic>;
      final html = pageViewerDocument(
        runtimeJs: i['runtime_js'] as String,
        code: i['code'] as String,
        theme: i['theme'] as String,
        lang: i['lang'] as String,
        images: (i['images'] as Map).cast<String, String>(),
        state: (i['state'] as Map?)?.cast<String, Object?>(),
        review: i['review'] as bool,
        reviewAnchor: i['review_anchor'] as String?,
        reviewAnchorOccurrence: i['review_anchor_occurrence'] as int?,
        touch: i['touch'] as bool,
        reply: i['reply'] as bool,
        ask: i['ask'] as bool,
        confirmActions: i['confirm_actions'] as bool,
        bottomInsetPx: i['bottom_inset_px'] as int,
      );
      expect(html, c['html']);
      expect(html, contains(sandboxedPageCsp));
    }
  });

  test('the bridge parsers refuse what the host must not take', () {
    expect(pageReplyText('  two \n words '), 'two words');
    expect(pageReplyText(true), isNull);
    expect(pageReplyText('x' * 301), isNull);
    expect(pageAskRequest({'id': 'a', 'text': ' why? '}), ('a', 'why?'));
    expect(pageAskRequest({'id': 'a' * 65, 'text': 'why'}), isNull);
    expect(
      pageLinkRequest({'url': 'https://example.com/a'}),
      'https://example.com/a',
    );
    expect(
      pageLinkRequest({'url': 'mailto:a@example.com'}),
      'mailto:a@example.com',
    );
    for (final bad in [
      'javascript:alert(1)',
      'https:///x',
      'file:///etc/passwd',
      'intent://x',
    ]) {
      expect(pageLinkRequest({'url': bad}), isNull, reason: bad);
    }
    expect(
      pageStateRequest({
        'values': {'tab': 1},
      }),
      {'tab': 1},
    );
    expect(
      pageStateRequest({
        'values': [1],
      }),
      isNull,
    );
    expect(
      pageStateRequest({
        'values': {'__proto__': 1},
      }),
      isNull,
    );
    expect(
      pageReviewSections({
        'anchors': [
          {'section': 'A', 'sectionOccurrence': 0},
          {'section': '', 'sectionOccurrence': 0},
          {'section': 'B', 'sectionOccurrence': true},
        ],
      }),
      [(section: 'A', occurrence: 0)],
    );
  });
}
