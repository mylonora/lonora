// The sandboxed page host (09 §9.5.1): a fresh WebView per open page, locked as the chart's is
// (kline_chart.dart). JavaScript runs for the page alone; every permission is denied; no file,
// content or location access; no zoom. The document is loaded as a string with no base URL
// (origin about:blank) and nothing else may load. The WebView holds no cookie and no token;
// its cache and storage are cleared when it goes. The reader's taps are counted here, outside
// the page (page_bridge.dart `PageTapGate`).
import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter/widgets.dart';
import 'package:webview_flutter/webview_flutter.dart';

import 'mcp_app_document.dart' show mcpAppHostChannel;
import 'page_bridge.dart';

/// Whether the page's WebView may go to [url]: the loaded document and, for an app shell's
/// frame, its srcdoc; nothing else.
bool pageNavigationAllowed(String url, {bool appShell = false}) =>
    url == 'about:blank' || (appShell && url == 'about:srcdoc');

/// What a page needs of a WebView: [WebViewPageSurface] in the app, a fake in tests.
abstract class PageSurface {
  /// Loads [document]. [onMessage] gets the forwarded kit messages; [onError] a failure.
  Future<void> load(
    String document, {
    required Color background,
    required ValueChanged<String> onMessage,
    required ValueChanged<String> onError,
  });

  /// Runs [javaScript] in the page.
  Future<void> run(String javaScript);

  Widget build(BuildContext context);

  /// Clears what the page kept (cache, storage).
  Future<void> dispose();
}

/// Makes a page's surface: the WebView; the web demo (lib/demo) draws pages in a frame instead.
PageSurface Function({bool appShell}) newPageSurface = WebViewPageSurface.new;

class WebViewPageSurface implements PageSurface {
  WebViewPageSurface({this.appShell = false});

  /// An MCP app's shell: its one srcdoc frame may load too.
  final bool appShell;

  final _web = WebViewController(
    onPermissionRequest: (request) => unawaited(request.deny()),
  );
  bool _set = false;

  @override
  Future<void> load(
    String document, {
    required Color background,
    required ValueChanged<String> onMessage,
    required ValueChanged<String> onError,
  }) async {
    if (!_set) {
      await _lockAndroid(_web.platform);
      await _web.setJavaScriptMode(JavaScriptMode.unrestricted);
      await _web.enableZoom(false);
      await _web.setBackgroundColor(background);
      await _web.addJavaScriptChannel(
        appShell ? mcpAppHostChannel : pageBridgeChannel,
        onMessageReceived: (message) => onMessage(message.message),
      );
      // The app shell relays its frame's messages itself.
      void forward(String _) => appShell
          ? null
          : unawaited(_web.runJavaScript(pageForwardScript).catchError((_) {}));
      await _web.setNavigationDelegate(
        NavigationDelegate(
          onNavigationRequest: (request) =>
              pageNavigationAllowed(request.url, appShell: appShell)
              ? NavigationDecision.navigate
              : NavigationDecision.prevent,
          onPageStarted: forward,
          onPageFinished: forward,
          onWebResourceError: (error) {
            if (error.isForMainFrame ?? true) onError('page_unavailable');
          },
        ),
      );
      _set = true;
    }
    await _web.loadHtmlString(document);
  }

  /// The settings webview_flutter's shared API does not reach (as kline_chart.dart).
  static Future<void> _lockAndroid(Object platform) async {
    if (defaultTargetPlatform != TargetPlatform.android) return;
    final dynamic android = platform;
    await android.setAllowFileAccess(false);
    await android.setAllowContentAccess(false);
    await android.setGeolocationEnabled(false);
  }

  @override
  Future<void> run(String javaScript) => _web.runJavaScript(javaScript);

  @override
  Widget build(BuildContext context) => WebViewWidget(
    controller: _web,
    gestureRecognizers: {
      Factory<EagerGestureRecognizer>(EagerGestureRecognizer.new),
    },
  );

  @override
  Future<void> dispose() async {
    await _web.clearCache();
    await _web.clearLocalStorage();
  }
}

/// The page's view: the surface, with the reader's taps counted on their way to it.
class LnSandboxedWebView extends StatelessWidget {
  const LnSandboxedWebView({
    super.key,
    required this.surface,
    required this.taps,
  });

  final PageSurface surface;
  final PageTapGate taps;

  @override
  Widget build(BuildContext context) => Listener(
    behavior: HitTestBehavior.translucent,
    onPointerDown: taps.down,
    onPointerUp: taps.up,
    child: surface.build(context),
  );
}
