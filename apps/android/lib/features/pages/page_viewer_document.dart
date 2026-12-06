// The page viewer document and the bridge parsers (09 §9.4.8), the same bytes as the server's
// packages/agent-runtime/src/lonora_agent/pages/viewer.py builds for the shared link viewer
// (test/features/pages/page_viewer_document_test.dart reads tests/fixtures/pages/).
import 'dart:convert';

const sandboxedPageCsp =
    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; "
    "media-src data: blob:; font-src data:; form-action 'none'; base-uri 'none'";

const pageSectionsMax = 80;
const pageAskIdMaxLength = 64;
const pageAskMaxLength = 2000;
const pageCopyMaxLength = 20000;
const pageReplyMaxLength = 300;
const pageLinkMaxLength = 4096;
const pageSectionMax = 200;
const pageSectionOccurrenceMax = 79;
const pageStateMaxBytes = 64 * 1024;
const pageStateMaxKeys = 100;
const pageStateMaxDepth = 6;
const pageNotifyTitleMaxLength = 120;
const pageNotifyBodyMaxLength = 400;
final pageStateKey = RegExp(r'^(?!__proto__$)[A-Za-z0-9_.:-]{1,64}$');

/// What the runtime shows when the page's code fails, in the reader's language.
const pageErrorTitles = {
  'en': "This page couldn't be shown.",
  'ar': 'تعذّر عرض هذه الصفحة.',
};

final _closeScript = RegExp(r'</(script)', caseSensitive: false);

/// [images] maps a page's picture names to data: URIs; the page has no network.
String pageViewerDocument({
  required String runtimeJs,
  required String code,
  required String theme,
  required String lang,
  required Map<String, String> images,
  required Map<String, Object?>? state,
  required bool review,
  required String? reviewAnchor,
  required int? reviewAnchorOccurrence,
  required bool touch,
  required bool reply,
  required bool ask,
  required bool confirmActions,
  required int bottomInsetPx,
}) {
  final language = lang.startsWith('ar') ? 'ar' : 'en';
  final boot = <String, Object?>{
    'code': code,
    'theme': theme,
    'errorTitle': pageErrorTitles[language],
    'lang': language,
    'images': images,
    'state': ?state,
    if (review) ...{
      'review': true,
      'reviewAnchor': ?reviewAnchor,
      'reviewAnchorOccurrence': ?reviewAnchorOccurrence,
    },
  };
  final flags = [
    if (touch) ' data-touch',
    if (reply) ' data-reply',
    if (ask) ' data-ask',
    if (confirmActions) ' data-confirm-actions',
  ].join();
  final direction = language == 'ar' ? 'rtl' : 'ltr';
  final runtime = runtimeJs.replaceAllMapped(
    _closeScript,
    (m) => '<\\/${m[1]}',
  );
  final bootJson = jsonEncode(boot).replaceAll('<', r'\u003c');
  final inset = bottomInsetPx < 0 ? 0 : bottomInsetPx;
  return '<!doctype html><html lang="$language" dir="$direction" data-theme="$theme"$flags'
      ' style="--ln-bottom-inset:${inset}px"><head><meta charset="utf-8">'
      '<meta http-equiv="Content-Security-Policy" content="$sandboxedPageCsp">'
      '<meta name="viewport" content="width=device-width, initial-scale=1">'
      '<script>$runtime</script></head>'
      '<body><div id="root"></div><script>LonoraPage.mount($bootJson)</script></body></html>';
}

Map<String, Object?>? _object(Object? data) =>
    data is Map ? data.cast<String, Object?>() : null;

int _chars(String text) => text.runes.length;

/// A line for the chat's composer: whitespace collapsed, 1 to 300 characters.
String? pageReplyText(Object? value) {
  if (value is! String && value is! num) return null;
  final text = '$value'.trim().split(RegExp(r'\s+')).join(' ');
  final n = _chars(text);
  return n > 0 && n <= pageReplyMaxLength ? text : null;
}

(String, String)? pageAskRequest(Object? data) {
  final body = _object(data);
  final id = body?['id'], text = body?['text'];
  if (id is! String || id.isEmpty || _chars(id) > pageAskIdMaxLength) {
    return null;
  }
  if (text is! String) return null;
  final asked = text.trim();
  if (asked.isEmpty || _chars(asked) > pageAskMaxLength) return null;
  return (id, asked);
}

(String, String)? pageCopyRequest(Object? data) {
  final body = _object(data);
  final id = body?['id'], text = body?['text'];
  if (id is! String || text is! String) return null;
  return text.isNotEmpty && _chars(text) <= pageCopyMaxLength
      ? (id, text)
      : null;
}

/// http(s) with a host, or mailto with an address; nothing else leaves the page.
String? pageLinkRequest(Object? data) {
  final url = _object(data)?['url'];
  if (url is! String || url.isEmpty || _chars(url) > pageLinkMaxLength) {
    return null;
  }
  final parts = Uri.tryParse(url);
  if (parts == null) return null;
  if (parts.scheme == 'http' || parts.scheme == 'https') {
    return parts.host.isNotEmpty ? url : null;
  }
  return parts.scheme == 'mailto' && parts.path.isNotEmpty ? url : null;
}

int _depth(Object? value) {
  final items = value is Map
      ? value.values
      : value is List
      ? value
      : null;
  if (items == null) return 0;
  var deepest = 0;
  for (final item in items) {
    final d = _depth(item);
    if (d > deepest) deepest = d;
  }
  return 1 + deepest;
}

/// Checks every key and value, then drops the oldest keys until the state fits (as
/// reader_state.py `fit_page_state`).
Map<String, Object?>? pageStateRequest(Object? data) {
  final values = _object(_object(data)?['values']);
  if (values == null) return null;
  for (final MapEntry(:key, :value) in values.entries) {
    if (!pageStateKey.hasMatch(key) || _depth(value) > pageStateMaxDepth) {
      return null;
    }
  }
  final kept = Map<String, Object?>.of(values);
  while (kept.isNotEmpty &&
      (kept.length > pageStateMaxKeys ||
          utf8.encode(jsonEncode(kept)).length > pageStateMaxBytes)) {
    kept.remove(kept.keys.first);
  }
  return kept;
}

/// The headings a review can anchor to, each with its occurrence among same-named ones.
List<({String section, int occurrence})> pageReviewSections(Object? data) {
  final anchors = _object(data)?['anchors'];
  if (anchors is! List) return const [];
  return [
    for (final item in anchors.take(pageSectionsMax))
      if (_object(item) case final anchor?)
        if ((anchor['section'], anchor['sectionOccurrence'])
            case (final String section, final int occurrence)
            when section.isNotEmpty &&
                _chars(section) <= pageSectionMax &&
                occurrence >= 0 &&
                occurrence <= pageSectionOccurrenceMax)
          (section: section, occurrence: occurrence),
  ];
}

/// A local notification's text in app mode: `{title, body}` within 120 / 400 characters.
(String, String)? pageNotifyRequest(Object? data) {
  final body = _object(data);
  final title = body?['title'], text = body?['body'];
  if (title is! String || title.trim().isEmpty) return null;
  final shown = text is String ? text.trim() : '';
  if (_chars(title.trim()) > pageNotifyTitleMaxLength ||
      _chars(shown) > pageNotifyBodyMaxLength) {
    return null;
  }
  return (title.trim(), shown);
}
