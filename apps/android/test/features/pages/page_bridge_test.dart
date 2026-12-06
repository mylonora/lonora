// The page bridge (09 §9.5.2): a message that acts is honoured only within one second of a tap
// that moved at most 10 px, one action per tap; `state` and sizing need no tap; oversize and
// unknown messages and links that are not http(s) or mailto are dropped; the WebView may load
// nothing but its document.
import 'dart:convert';

import 'package:flutter/gestures.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/features/pages/page_bridge.dart';
import 'package:lonora/features/pages/sandboxed_web_view.dart';

String _m(Map<String, Object?> data) => jsonEncode(data);

void main() {
  test('one tap within a second and 10 px allows one action', () {
    var now = DateTime(2026, 12, 6, 12);
    final gate = PageTapGate(now: () => now);
    expect(gate.take(), isFalse);

    gate
      ..down(const PointerDownEvent(position: Offset(10, 10)))
      ..up(const PointerUpEvent(position: Offset(16, 18)));
    expect(gate.take(), isTrue);
    expect(gate.take(), isFalse, reason: 'one action per tap');

    gate
      ..down(const PointerDownEvent(position: Offset(10, 10)))
      ..up(const PointerUpEvent(position: Offset(30, 10)));
    expect(gate.take(), isFalse, reason: 'a drag is not a tap');

    gate
      ..down(const PointerDownEvent(position: Offset(10, 10)))
      ..up(const PointerUpEvent(position: Offset(10, 10)));
    now = now.add(const Duration(milliseconds: 1001));
    expect(gate.take(), isFalse, reason: 'too late');

    gate
      ..down(const PointerDownEvent(position: Offset(10, 10)))
      ..up(const PointerUpEvent(position: Offset(10, 10)))
      ..clear();
    expect(gate.take(), isFalse, reason: 'a reload clears the tap');
  });

  test('messages are parsed, capped and sorted into those that need a tap', () {
    final ask = parsePageMessage(
      _m({'type': 'lonora-page:ask', 'id': 'a', 'text': 'why?'}),
    );
    expect(ask, isA<PageAsk>());
    expect(pageMessageNeedsTap(ask!), isTrue);
    final state = parsePageMessage(
      _m({
        'type': 'lonora-page:state',
        'values': {'tab': 'b'},
      }),
    );
    expect(state, isA<PageState>());
    expect(pageMessageNeedsTap(state!), isFalse);
    expect(
      pageMessageNeedsTap(
        parsePageMessage(_m({'type': 'lonora-page:height', 'height': 400}))!,
      ),
      isFalse,
    );
    expect(
      parsePageMessage(
        _m({'type': 'lonora-page:open-link', 'url': 'javascript:alert(1)'}),
      ),
      isNull,
    );
    expect(parsePageMessage(_m({'type': 'lonora-page:trade'})), isNull);
    expect(parsePageMessage('not json'), isNull);
    final big = 'x' * (33 * 1024);
    expect(
      parsePageMessage(
        _m({'type': 'lonora-page:copy', 'id': 'c', 'text': big}),
      ),
      isNull,
    );
    expect(
      parsePageMessage(
        _m({
          'type': 'lonora-page:state',
          'values': {'k': big},
        }),
      ),
      isA<PageState>(),
      reason: 'state may be up to 64 KiB',
    );
  });

  test('answers reach the page as window messages, < escaped', () {
    expect(
      pageMessageScript({'type': 'lonora-page:answer', 'text': '</script>'}),
      r'window.postMessage({"type":"lonora-page:answer","text":"\u003c/script>"},"*")',
    );
  });

  test('the WebView loads its document and nothing else', () {
    expect(pageNavigationAllowed('about:blank'), isTrue);
    for (final url in [
      'https://example.com',
      'about:srcdoc',
      'file:///data',
      'intent://x',
      'lonora://pages/p1',
    ]) {
      expect(pageNavigationAllowed(url), isFalse, reason: url);
    }
    expect(pageNavigationAllowed('about:srcdoc', appShell: true), isTrue);
  });
}
