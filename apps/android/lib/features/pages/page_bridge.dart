// The page bridge (09 §9.5.2): the kit's `window.parent.postMessage` reaches Dart through the
// JavaScript channel, size-capped and parsed; answers go back as window messages. A page acts
// only within one second of the reader's own tap, one action per tap ("One tap, one action").
// The table here is the whole bridge: it reaches no trading route (P-7).
import 'dart:convert';

import 'dart:ui' show Offset;

import 'package:flutter/gestures.dart' show PointerDownEvent, PointerUpEvent;

import 'page_viewer_document.dart';

/// The JavaScript channel the forwarder posts to.
const pageBridgeChannel = 'LonoraPageBridge';

/// Forwards the kit's messages to [pageBridgeChannel] (port of `FORWARD_WINDOW_MESSAGES`). In
/// a top-level WebView `window.parent` is the page itself, so the kit's posts arrive as its own
/// window messages; the flag keeps a second injection from forwarding twice.
const pageForwardScript =
    '(function(){if(window.__lnForward)return;window.__lnForward=true;'
    'window.addEventListener("message",function(e){if(e.source!==window)return;'
    'try{$pageBridgeChannel.postMessage(JSON.stringify(e.data));}catch(_){}});})();';

/// How long after a tap a page may act.
const pageActionWindow = Duration(milliseconds: 1000);

/// How far a touch may move and still count as a tap.
const pageTapSlop = 10.0;

const _messageMaxBytes = 32 * 1024;
const _stateMaxBytes = 64 * 1024 + 4 * 1024;

/// The reader's taps on the page, as Flutter sees them (the page cannot fake one).
class PageTapGate {
  PageTapGate({DateTime Function()? now}) : _now = now ?? DateTime.now;

  final DateTime Function() _now;
  Offset? _down;
  DateTime? _tapAt;

  void down(PointerDownEvent event) => _down = event.position;

  void up(PointerUpEvent event) {
    final start = _down;
    _down = null;
    if (start != null && (event.position - start).distance <= pageTapSlop) {
      _tapAt = _now();
    }
  }

  /// Spends the last tap when it is recent: true once per tap.
  bool take() {
    final at = _tapAt;
    _tapAt = null;
    return at != null && _now().difference(at) <= pageActionWindow;
  }

  /// A reload clears any pending tap.
  void clear() {
    _down = null;
    _tapAt = null;
  }
}

/// A page message the host acts on.
sealed class PageMessage {
  const PageMessage();
}

final class PageHeight extends PageMessage {
  const PageHeight(this.height);
  final double height;
}

final class PageSections extends PageMessage {
  const PageSections(this.sections);
  final List<({String section, int occurrence})> sections;
}

final class PageState extends PageMessage {
  const PageState(this.values);
  final Map<String, Object?> values;
}

final class PageAsk extends PageMessage {
  const PageAsk(this.id, this.text);
  final String id, text;
}

final class PageReply extends PageMessage {
  const PageReply(this.text);
  final String text;
}

final class PageCopy extends PageMessage {
  const PageCopy(this.id, this.text);
  final String id, text;
}

final class PageOpenLink extends PageMessage {
  const PageOpenLink(this.url);
  final String url;
}

final class PageNotify extends PageMessage {
  const PageNotify(this.title, this.body);
  final String title, body;
}

/// The messages that need the reader's tap.
bool pageMessageNeedsTap(PageMessage m) =>
    m is PageAsk || m is PageReply || m is PageCopy || m is PageOpenLink;

/// One forwarded message, or null when it is too large, malformed or unknown.
PageMessage? parsePageMessage(String raw) {
  final size = utf8.encode(raw).length;
  if (size > _stateMaxBytes) return null;
  final Object? data;
  try {
    data = jsonDecode(raw);
  } on FormatException {
    return null;
  }
  if (data is! Map) return null;
  final type = data['type'];
  if (type == 'lonora-page:state') {
    return pageStateRequest(data).pass(PageState.new);
  }
  if (size > _messageMaxBytes) return null;
  return switch (type) {
    'lonora-page:height' => switch (data['height']) {
      final num h when h.isFinite && h >= 0 => PageHeight(h.toDouble()),
      _ => null,
    },
    'lonora-page:sections' => PageSections(pageReviewSections(data)),
    'lonora-page:ask' => pageAskRequest(data).pass((r) => PageAsk(r.$1, r.$2)),
    'lonora-page:reply' => pageReplyText(data['text']).pass(PageReply.new),
    'lonora-page:copy' => pageCopyRequest(
      data,
    ).pass((r) => PageCopy(r.$1, r.$2)),
    'lonora-page:open-link' => pageLinkRequest(data).pass(PageOpenLink.new),
    'lonora-page:notify' => pageNotifyRequest(
      data,
    ).pass((r) => PageNotify(r.$1, r.$2)),
    _ => null,
  };
}

/// The script that hands [message] to the page as a window message.
String pageMessageScript(Map<String, Object?> message) =>
    'window.postMessage(${jsonEncode(message).replaceAll('<', r'\u003c')},"*")';

extension<T extends Object> on T? {
  R? pass<R>(R Function(T) f) {
    final self = this;
    return self == null ? null : f(self);
  }
}
