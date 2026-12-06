// One open page (11 §11.6.2): reads the newest version, builds its viewer document with its
// pictures and the runtime, loads it into a fresh sandboxed WebView and answers its bridge
// messages (page_bridge.dart). A reload clears any pending tap and drops unanswered asks. A
// page opened once stays readable offline (page_runtime_cache.dart); a deleted or revoked page
// is gone.
import 'dart:async';

import 'package:dio/dio.dart' show CancelToken;
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart' show Clipboard, ClipboardData;
import 'package:flutter/widgets.dart' show Color;
import 'package:uuid/uuid.dart';

import '../../core/api/api_error.dart';
import 'page_bridge.dart';
import 'page_runtime_cache.dart';
import 'page_viewer_document.dart';
import 'pages_api.dart';
import 'sandboxed_web_view.dart';

enum PageStatus { loading, ready, gone, failed }

/// How the page is drawn: the reader's theme, language and the room under the page.
typedef PageLook = ({
  String theme,
  String lang,
  int bottomInset,
  Color background,
});

class PageHost extends ChangeNotifier {
  PageHost({
    required this.pageId,
    this.threadId,
    this.appToken,
    this.review = false,
    PageSurface Function()? surface,
    this.stateDelay = const Duration(milliseconds: 600),
  }) : _create = surface ?? WebViewPageSurface.new;

  final String pageId;

  /// The chat the page was opened from: a page's reply goes into its composer.
  final String? threadId;

  /// The home-screen app the page was opened from (app mode).
  String? appToken;

  /// Drawn for review: headings carry comment anchors; no ask or reply.
  final bool review;
  final PageSurface Function() _create;
  final Duration stateDelay;

  final taps = PageTapGate();

  /// Puts a page's line into the chat's composer; null when the page has no chat here.
  ValueChanged<String>? onReply;

  /// Asks the reader whether to open a page's link (the whole address shown).
  Future<bool> Function(String url)? confirmLink;

  /// Opens a confirmed link outside the app.
  Future<void> Function(String url)? openLink;

  /// A page's ask that did not run, with the server's sentence (a billing hold's notice).
  ValueChanged<String>? onAskFailed;

  /// Posts a page's local notification; called only in app mode.
  void Function(String title, String body)? onNotify;

  PageSurface? _surface;
  PageSurface get surface => _surface ??= _create();

  PageStatus status = PageStatus.loading;
  PageDetail? page;

  /// A ready revision's code, drawn in place of the newest version (the review's preview).
  String? draft;

  /// The heading a review scrolls to and marks.
  ({String section, int occurrence})? anchor;

  /// The headings the page reported, for a comment's anchor.
  List<({String section, int occurrence})> sections = const [];

  /// The page shown is the copy kept on this phone; the server did not answer.
  bool offline = false;
  Object? error;
  PageLook? _look;
  int _load = 0;
  final _asks = <CancelToken>[];
  Map<String, Object?>? _pendingState;
  Timer? _stateTimer;
  bool _disposed = false;

  /// Opened from its home-screen app, which the server still knows.
  bool get appMode => page?.appAbilities != null;

  bool get _askable =>
      !review &&
      page != null &&
      page!.owner &&
      (page!.appAbilities ?? page!.abilities).contains('ask');

  /// Reads the newest version and draws it with [look].
  Future<void> open(PageLook look) async {
    _look = look;
    final load = ++_load;
    taps.clear();
    for (final ask in _asks) {
      ask.cancel('page_reloaded');
    }
    _asks.clear();
    if (page == null) _set(PageStatus.loading);
    KeptPage? shown;
    try {
      final detail = await fetchPage(pageId, appToken: appToken);
      final images = await Future.wait([
        for (final MapEntry(:key, :value) in detail.images.entries)
          fetchPageImage(pageId, value).then((uri) => MapEntry(key, uri)),
      ]);
      shown = (page: detail, images: Map.fromEntries(images));
      offline = false;
      unawaited(keepPage(shown));
    } on ApiError catch (e) {
      if (e.status == 404 || e.status == 403) {
        unawaited(forgetPage(pageId));
        if (load == _load) {
          page = null;
          _set(PageStatus.gone);
        }
        return;
      }
      shown = await keptPage(pageId);
      offline = shown != null;
      error = e;
    } catch (e) {
      shown = await keptPage(pageId);
      offline = shown != null;
      error = e;
    }
    if (load != _load || _disposed) return;
    if (shown == null) {
      _set(PageStatus.failed);
      return;
    }
    try {
      final runtime = await pageRuntime();
      if (load != _load || _disposed) return;
      page = shown.page;
      await surface.load(
        pageViewerDocument(
          runtimeJs: runtime,
          code: draft ?? shown.page.code,
          theme: look.theme,
          lang: look.lang,
          images: shown.images,
          state: shown.page.readerState,
          review: review,
          reviewAnchor: review ? anchor?.section : null,
          reviewAnchorOccurrence: review ? anchor?.occurrence : null,
          touch: true,
          reply: !review && threadId != null && onReply != null,
          ask: _askable && !offline,
          confirmActions: false,
          bottomInsetPx: look.bottomInset,
        ),
        background: look.background,
        onMessage: receive,
        onError: (_) => _set(PageStatus.failed),
      );
      if (load == _load) _set(PageStatus.ready);
    } catch (e) {
      error = e;
      if (load == _load) _set(PageStatus.failed);
    }
  }

  /// Reads the page again with the look it was drawn with.
  Future<void> reload() async {
    final look = _look;
    if (look != null) await open(look);
  }

  /// One forwarded message from the page.
  void receive(String raw) {
    final message = parsePageMessage(raw);
    if (message == null || _disposed) return;
    if (pageMessageNeedsTap(message) && !taps.take()) return;
    switch (message) {
      case PageState(:final values):
        _pendingState = values;
        _stateTimer?.cancel();
        _stateTimer = Timer(stateDelay, () => unawaited(flushState()));
      case PageAsk(:final id, :final text):
        unawaited(_ask(id, text));
      case PageReply(:final text):
        onReply?.call(text);
      case PageCopy(:final id, :final text):
        unawaited(_copy(id, text));
      case PageOpenLink(:final url):
        unawaited(_link(url));
      case PageSections(:final sections):
        this.sections = sections;
        notifyListeners();
      case PageNotify(:final title, :final body):
        if (appMode && page!.appAbilities!.contains('notify')) {
          onNotify?.call(title, body);
        }
      case PageHeight():
        // Sizing is for the card.
        break;
    }
  }

  /// Saves the reader's latest state; a failed save is tried again on resume.
  Future<void> flushState() async {
    final values = _pendingState;
    if (values == null || offline) return;
    try {
      await savePageState(pageId, values);
      if (identical(_pendingState, values)) _pendingState = null;
    } catch (_) {
      // Kept for the next resume.
    }
  }

  Future<void> _ask(String id, String text) async {
    if (!_askable || offline) {
      return _answer(id, ok: false, text: '');
    }
    final cancel = CancelToken();
    _asks.add(cancel);
    final load = _load;
    try {
      final result = await askPage(
        pageId,
        text,
        const Uuid().v4(),
        cancel: cancel,
      );
      if (load != _load) return;
      if (!result.ok && result.text.isNotEmpty) onAskFailed?.call(result.text);
      await _answer(id, ok: result.ok, text: result.text);
    } catch (_) {
      if (load == _load && !cancel.isCancelled) {
        await _answer(id, ok: false, text: '');
      }
    } finally {
      _asks.remove(cancel);
    }
  }

  Future<void> _answer(String id, {required bool ok, required String text}) =>
      _send({
        'type': 'lonora-page:answer',
        'id': id,
        'ok': ok,
        if (ok) 'text': text,
      });

  Future<void> _copy(String id, String text) async {
    var ok = true;
    try {
      await Clipboard.setData(ClipboardData(text: text));
    } catch (_) {
      ok = false;
    }
    await _send({'type': 'lonora-page:copied', 'id': id, 'ok': ok});
  }

  Future<void> _link(String url) async {
    final confirm = confirmLink, open = openLink;
    if (confirm == null || open == null) return;
    if (await confirm(url)) await open(url);
  }

  Future<void> _send(Map<String, Object?> message) async {
    if (_disposed) return;
    try {
      await surface.run(pageMessageScript(message));
    } catch (_) {
      // The page went away.
    }
  }

  void _set(PageStatus next) {
    status = next;
    if (!_disposed) notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    _stateTimer?.cancel();
    unawaited(flushState());
    for (final ask in _asks) {
      ask.cancel('page_closed');
    }
    unawaited(_surface?.dispose().catchError((Object _) {}));
    super.dispose();
  }
}
